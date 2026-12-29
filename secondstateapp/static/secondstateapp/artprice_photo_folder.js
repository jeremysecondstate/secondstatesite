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

  // Automatic uploads still use only Visual Search. A manual selection or a
  // saved board can also identify artwork in an artist's sale history.
  function* artworkTiles(page, html, {manual, selected} = {}) {
    const folder = page.name.replace(/\.html?$/i, "_files");
    // Keep the saved markup inert. Never insert any of its nodes into the document.
    const template = document.createElement("template");
    template.innerHTML = html;
    const tiles = 'div[id^="lot-"], .ai-result-card';
    for (const tile of template.content.querySelectorAll(tiles)) {
      const visual = tile.classList.contains("ai-result-card");
      if (!visual && ((!manual && !selected) || !/^lot-[0-9]+$/.test(tile.id))) continue;
      if (visual) {
        if (!tile.querySelector(".ai-result-card__badge--adjudication")) continue;
        const sold = Array.from(tile.querySelectorAll(".ai-result-card__price")).some(row =>
          row.querySelector(".ai-result-card__price-label")?.textContent.trim().toLowerCase() === "hammer price"
          && /^(?:US\$|\$|USD)\s*\d/.test(row.querySelector(".ai-result-card__price-value")?.textContent.trim() || ""));
        if (!sold) continue;
      }
      const artwork = visual
        ? 'a.ai-result-card__main[href] .ai-result-card__image img[src]'
        : ".lot-img img[src]";
      for (const image of tile.querySelectorAll(artwork)) {
        if (image.closest(tiles) !== tile) continue;
        const id = visual
          ? /^(?:https:\/\/(?:www\.)?artprice\.com)?\/visual-search\/lot\/([0-9]+)\/?(?:[?#].*)?$/.exec(image.closest("a").getAttribute("href"))?.[1]
          : tile.id.slice(4);
        if (!id || (selected && !selected.has(id))) continue;
        const src = image.getAttribute("src");
        if (/[?#]/.test(src)) continue;
        let path;
        try { path = decodeURIComponent(src).replace(/^\.\//, ""); }
        catch (_) { continue; }
        const name = path.split("/").pop();
        if (!path.startsWith(folder + "/") || /[\\:]/.test(path)
            || /(^|\/)\.{1,2}(\/|$)/.test(path)
            || (/\./.test(name) && !/\.(jpe?g|png|webp)$/i.test(name))
            || /^img-non-dispo(?:\.|$)/i.test(name) || (manual && !manual.has(path))) continue;
        yield [id, path];
        break;
      }
    }
  }
  const artworkPaths = (page, html, manual) =>
    [...new Set(Array.from(artworkTiles(page, html, {manual}), ([, path]) => path))];

  // The caller supplies decoded paths from the saved page's artwork tiles.
  // Each lookup must use a single filename, never a path or a directory listing.
  const safeName = name => typeof name === "string" && name.length > 0 && name.length <= 255
    && !/^[. ]|[. ]$|[<>:"/\\|?*#\x00-\x1f\x7f]|%[0-9a-f]{2}/i.test(name)
    && !/^(con|prn|aux|nul|com\d|lpt\d)(\.|$)/i.test(name);
  // Chrome also saves Visual Search thumbnails under 22-character URL-safe IDs.
  // Only read referenced files, and check the raster signature before attaching.
  const photoName = name => safeName(name) && !/^img-non-dispo(\.|$)/i.test(name)
    && (/^(?:xl|[A-Za-z0-9_-]{22})(?:\(\d+\))?$/i.test(name) || /\.(jpe?g|png|webp)$/i.test(name));
  const pageName = name => safeName(name) && /\.html?$/i.test(name);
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
  const readPhotos = async (page, paths, verifiedFolder, signal) => {
    const images = new Map();
    if (!supported() || !pageName(page?.name)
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
      const parent = verifiedFolder || await savedFolder();
      if (!verifiedFolder) {
        if (!parent || (await describe(parent)).permission !== "granted") return images;
        const local = await (await parent.getFileHandle(page.name)).getFile();
        if (!await samePage(page, local)) return images;
      }
      const folder = await parent.getDirectoryHandle(folderName);
      let bytes = page.size;
      for (const name of names) {
        if (signal?.aborted) return new Map();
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
  const match = (page, paths) => readPhotos(page, paths);

  // A board retains the source filenames paired with the SHA-256 of each
  // uploaded page. A matching filename alone cannot identify the sale photos.
  const matchSales = async (records, signal) => {
    const images = new Map();
    if (!supported() || signal?.aborted || !Array.isArray(records)) return images;
    const pages = new Map();
    for (const record of records) {
      if (record?.provider !== "Artprice") continue;
      const id = String(record.provider_id || "");
      const {source_filenames: names, source_ids: hashes} = record;
      if (!/^\d+$/.test(id) || !Array.isArray(names) || !Array.isArray(hashes)
          || names.length !== hashes.length || names.length > 10) continue;
      names.forEach((name, index) => {
        const hash = hashes[index];
        if (!pageName(name) || !/^[0-9a-f]{64}$/.test(hash)) return;
        if (!pages.has(name)) pages.set(name, []);
        pages.get(name).push({id, hash});
      });
      if (pages.size > 10) return images;
    }
    if (!pages.size) return images;
    let parent;
    try {
      parent = await savedFolder();
      if (!parent || (await describe(parent)).permission !== "granted") return images;
    } catch (_) { return images; }
    let bytes = 0;
    for (const [name, sales] of pages) {
      if (signal?.aborted) return new Map();
      if (sales.every(sale => images.has(sale.id))) continue;
      try {
        const page = await (await parent.getFileHandle(name)).getFile();
        if (page.name !== name || !page.size || page.size > 5 * MB || signal?.aborted) continue;
        bytes += page.size;
        if (bytes > 25 * MB) break;
        const data = await page.arrayBuffer();
        const digest = await root.crypto.subtle.digest("SHA-256", data);
        const hash = Array.from(new Uint8Array(digest), n => n.toString(16).padStart(2, "0")).join("");
        const selected = new Set(sales.filter(sale => sale.hash === hash && !images.has(sale.id)).map(sale => sale.id));
        if (!selected.size || signal?.aborted) continue;
        const paths = new Map(artworkTiles(page, new TextDecoder().decode(data), {selected}));
        const photos = await readPhotos(page, [...paths.values()], parent, signal);
        for (const photo of photos.values()) bytes += photo.size;
        if (bytes > 25 * MB) break;
        for (const [id, path] of paths) {
          if (photos.has(path)) images.set(id, photos.get(path));
        }
      } catch (_) {
        // A missing or altered page must not prevent another source matching.
      }
    }
    return signal?.aborted ? new Map() : images;
  };
  root.ArtpricePhotoFolder = {supported, connect, disconnect, status, artworkPaths, match, matchSales};
  if (typeof module === "object" && module.exports) module.exports = root.ArtpricePhotoFolder;
})(typeof window === "object" ? window : globalThis);
