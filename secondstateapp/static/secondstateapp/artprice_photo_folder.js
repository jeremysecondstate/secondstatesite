/* Optional, read-only access to the folder where Chrome saves Artprice pages. */
(function (root) {
  "use strict";
  const storeName = "folders";
  const key = "artprice-saved-pages";
  const MB = 1024 * 1024;
  const supported = () => {
    try { return typeof root.showDirectoryPicker === "function" && Boolean(root.indexedDB); }
    catch (_) { return false; }
  };

  // Only the directory handle is stored. Permission is checked again on every use.
  const withStore = async (mode, action) => {
    const db = await new Promise((resolve, reject) => {
      const open = root.indexedDB.open("secondstate-artprice", 1);
      open.onupgradeneeded = () => open.result.createObjectStore(storeName);
      open.onerror = () => reject(open.error);
      open.onsuccess = () => resolve(open.result);
    });
    try {
      return await new Promise((resolve, reject) => {
        const tx = db.transaction(storeName, mode);
        const request = action(tx.objectStore(storeName));
        tx.oncomplete = () => resolve(request.result);
        tx.onabort = () => reject(tx.error);
      });
    } finally {
      db.close();
    }
  };
  const savedFolder = () => withStore("readonly", store => store.get(key));
  const describe = async folder => ({
    name: folder.name,
    permission: await folder.queryPermission({mode: "read"}),
  });
  const status = async () => {
    if (!supported()) return null;
    try {
      const folder = await savedFolder();
      return folder ? await describe(folder) : null;
    } catch (_) { return null; }
  };
  const connect = async (renew = false) => {
    if (!supported()) throw new Error("This browser cannot remember a photo folder.");
    if (renew) {
      const previous = await savedFolder();
      if (previous?.requestPermission && (await describe(previous)).permission === "prompt") {
        await previous.requestPermission({mode: "read"});
        return describe(previous);
      }
    }
    const folder = await root.showDirectoryPicker({id: key, mode: "read"});
    if (/_files$/i.test(folder.name)) throw new Error("Choose the folder containing the HTML pages.");
    const info = await describe(folder);
    if (info.permission !== "granted") throw new Error("Read access to the folder was not granted.");
    await withStore("readwrite", store => store.put(folder, key));
    return info;
  };
  const disconnect = async () => {
    if (supported()) await withStore("readwrite", store => store.delete(key));
    return null;
  };

  // The caller supplies decoded paths from the saved page's artwork tiles.
  // Each lookup must use a single filename, never a path or a directory listing.
  const safeName = name => typeof name === "string" && name.length > 0 && name.length <= 255
    && !/^[. ]|[. ]$|[<>:"/\\|?*#\x00-\x1f\x7f]|%[0-9a-f]{2}/i.test(name)
    && !/^(con|prn|aux|nul|com\d|lpt\d)(\.|$)/i.test(name);
  const photoName = name => safeName(name) && !/^img-non-dispo(\.|$)/i.test(name)
    && (/^xl(\(\d+\))?$/i.test(name) || /\.(jpe?g|png|webp)$/i.test(name));
  const raster = async file => {
    const head = String.fromCharCode(...new Uint8Array(await file.slice(0, 12).arrayBuffer()));
    return head.startsWith("\xff\xd8\xff") || head.startsWith("\x89PNG\r\n\x1a\n")
      || (head.startsWith("RIFF") && head.slice(8) === "WEBP");
  };
  const samePage = async (page, local) => {
    if (local.size !== page.size || local.name !== page.name) return false;
    const left = new Uint8Array(await page.arrayBuffer());
    const right = new Uint8Array(await local.arrayBuffer());
    return left.every((byte, index) => byte === right[index]);
  };
  const match = async (page, paths) => {
    const images = new Map();
    if (!supported() || !safeName(page?.name) || !/\.html?$/i.test(page.name)
        || !page.size || page.size > 5 * MB || !Array.isArray(paths)) return images;
    const folderName = page.name.replace(/\.html?$/i, "_files");
    const prefix = folderName + "/";
    const names = new Set();
    for (const path of paths) {
      if (typeof path !== "string" || !path.startsWith(prefix)) continue;
      const name = path.slice(prefix.length);
      if (photoName(name)) names.add(name);
      if (names.size + 1 > 100) return images;
    }
    if (!names.size) return images;
    try {
      const parent = await savedFolder();
      if (!parent || (await describe(parent)).permission !== "granted") return images;
      const local = await (await parent.getFileHandle(page.name)).getFile();
      if (!await samePage(page, local)) return images;
      const folder = await parent.getDirectoryHandle(folderName);
      let bytes = page.size;
      for (const name of names) {
        try {
          const file = await (await folder.getFileHandle(name)).getFile();
          if (file.name !== name || file.size > 512 * 1024 || !await raster(file)) continue;
          bytes += file.size;
          if (bytes > 25 * MB) return new Map();
          images.set(prefix + name, file);
        } catch (error) {
          if (error.name !== "NotFoundError") throw error;
        }
      }
      return images;
    } catch (_) {
      // Missing, revoked or unavailable handles must not block an HTML-only upload.
      return new Map();
    }
  };
  root.ArtpricePhotoFolder = {supported, connect, disconnect, status, match};
  if (typeof module === "object" && module.exports) module.exports = root.ArtpricePhotoFolder;
})(typeof window === "object" ? window : globalThis);
