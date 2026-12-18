/* A normal Visual Search click should leave a pasteable photograph on the clipboard. */
(() => {
  "use strict";

  const asPng = (image) => {
    const width = image.naturalWidth || image.width;
    const height = image.naturalHeight || image.height;
    if (!width || !height) throw new Error("Missing lot photo");
    const scale = Math.min(1, 1600 / Math.max(width, height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(width * scale));
    canvas.height = Math.max(1, Math.round(height * scale));
    canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
    return new Promise((resolve, reject) => {
      canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error("Photo unavailable")), "image/png");
    });
  };

  class StalePhotoError extends Error {}

  const photoPng = async (photo, source, endpoint, signal) => {
    const local = new URL(source, location.href).origin === location.origin;
    if (local && photo?.complete && photo.naturalWidth) return asPng(photo);
    // A cross-origin <img> may display normally but cannot be read from a canvas.
    // The staff route looks up the recorded photo by lot and verifies its version.
    if (!local && endpoint) {
      const response = await fetch(endpoint, {mode: "same-origin", redirect: "error", signal});
      if (response.ok && response.headers.get("Content-Type") === "image/png") return response.blob();
      if (response.status === 404) throw new StalePhotoError();
      if (response.status < 500 || response.status >= 600) throw new Error("Photo unavailable");
    }
    // Also works on image hosts that allow the browser to read the file directly.
    const response = await fetch(source, {
      mode: "cors", credentials: local ? "same-origin" : "omit", referrerPolicy: "no-referrer",
      redirect: "error", signal,
    });
    if (!response.ok) throw new Error("Photo unavailable");
    const bitmap = await createImageBitmap(await response.blob());
    try {
      return await asPng(bitmap);
    } finally {
      bitmap.close();
    }
  };

  // Opening a tab too early takes focus away from the clipboard write. Detect a
  // blocked popup after a slow download and keep the original destination usable.
  const openSearch = (href) => {
    const tab = window.open("", "_blank");
    if (!tab) return false;
    tab.opener = null;
    const search = tab.document.createElement("a");
    search.href = href;
    search.rel = "noreferrer";
    search.click();
    return true;
  };

  let pending = null;
  const attach = (link, lot) => {
    const first = lot.images?.[0] || lot.image_urls?.[0] || lot.image_url;
    if (!first) return;
    link.title = link.title.replace(/^Open /, "Copy the lot image and open ");
    link.setAttribute("aria-label", link.title + " (opens in a new tab)");
    link.addEventListener("click", async event => {
      if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      if (pending?.link === link) return;
      // A second lot supersedes a slow first download. Never open the previous search.
      pending?.controller.abort();
      pending?.status.remove();
      const actions = link.parentElement;
      actions.querySelector(".lot-copy-status")?.remove();
      const status = document.createElement("span");
      status.className = "lot-copy-status";
      status.setAttribute("role", "status");
      status.textContent = "Copying image…";
      actions.appendChild(status);
      const manual = (message) => {
        const open = document.createElement("a");
        open.href = link.href;
        open.target = "_blank";
        open.rel = "noopener noreferrer";
        open.textContent = "Open Artprice ↗";
        status.replaceChildren(message + " ", open);
      };
      const controller = new AbortController();
      pending = {link, status, controller};
      const timeout = setTimeout(() => controller.abort(), 12000);
      let photoError;
      try {
        if (!navigator.clipboard?.write || !window.ClipboardItem) throw new Error("Clipboard unavailable");
        const photo = link.closest("article")?.querySelector(
          ".day-gallery-image, .lot-browser-image, .archive-image-expand img"
        );
        const source = photo?.src || first;
        const endpoint = source === new URL(first, location.href).href ? lot.clipboard_image_url : null;
        // Start the write during the click, even if the PNG is still being prepared.
        const png = photoPng(photo, source, endpoint, controller.signal).then(blob => {
          controller.signal.throwIfAborted();
          return blob;
        });
        // Some browsers replace a failed image promise with a generic clipboard error.
        png.catch(error => { photoError = error; });
        await navigator.clipboard.write([new ClipboardItem({"image/png": png})]);
        if (pending?.controller !== controller || !link.isConnected) return;
        controller.signal.throwIfAborted();
      } catch {
        if (pending?.controller !== controller || !link.isConnected) return;
        if (photoError instanceof StalePhotoError) {
          manual("This photo is out of date. Refresh the page and try again.");
        } else if (photoError || controller.signal.aborted) {
          manual("Couldn’t load the photo. Try again or right-click the photo and choose “Copy image”.");
        } else {
          manual("Allow clipboard access and try again, or right-click the photo and choose “Copy image”.");
        }
        return;
      } finally {
        clearTimeout(timeout);
        controller.abort();
        if (pending?.controller === controller) pending = null;
      }
      if (openSearch(link.href)) status.remove();
      else manual("Image copied.");
    });
  };

  window.CalendarVisualSearch = {attach};
})();
