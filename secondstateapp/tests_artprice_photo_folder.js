// Run with node --test. No local directories or permission prompts are used.
const assert = require("node:assert/strict");
const {test} = require("node:test");
const {File} = require("node:buffer");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const script = fs.readFileSync(path.join(__dirname, "static/secondstateapp/artprice_photo_folder.js"), "utf8");
const jpeg = Buffer.from("ffd8ffe00010", "hex");
const file = (name, data = jpeg) => new File([data], name);
const page = file("Fuji print.HTML", "<p>Fuji</p>");
const prefix = "Fuji print_files/";
const load = window => {
  vm.runInNewContext(script, {window});
  return window.ArtpricePhotoFolder;
};

function browser() {
  const stored = new Map(), photos = new Map(), lookups = [], picks = [];
  const entries = {
    get: key => ({result: stored.get(key)}),
    put(value, key) { stored.set(key, value); return {result: key}; },
    delete(key) { stored.delete(key); return {}; },
  };
  const db = {
    transaction() {
      const tx = {objectStore: () => entries};
      queueMicrotask(() => tx.oncomplete());
      return tx;
    },
    close() {},
  };
  function lookup(name, value) {
    lookups.push(name);
    if (!value) throw Object.assign(new Error(), {name: "NotFoundError"});
    return {getFile: async () => value};
  }
  const folder = {
    name: "artprice-html", permission: "granted", local: page,
    queryPermission({mode}) { assert.equal(mode, "read"); return this.permission; },
    getFileHandle(name) { return lookup(name, this.local); },
    getDirectoryHandle(name) {
      lookups.push(name);
      return {getFileHandle: name => lookup(name, photos.get(name))};
    },
  };
  const window = {
    indexedDB: {open() {
      const request = {result: db};
      queueMicrotask(() => request.onsuccess());
      return request;
    }},
    async showDirectoryPicker(options) { picks.push({...options}); return folder; },
  };
  return {window, folder, photos, lookups, picks, api: load(window)};
}

test("only a user connection opens the picker, and disconnect forgets the handle across loads", async () => {
  const b = browser();
  assert.equal(b.api.supported(), true);
  assert.equal(await b.api.status(), null);
  assert.equal((await b.api.match(page, [prefix + "xl"])).size, 0);
  const connected = await b.api.connect();
  assert.deepEqual({...connected}, {name: "artprice-html", permission: "granted"});
  assert.deepEqual(b.picks, [{id: "artprice-saved-pages", mode: "read"}]);
  const reopened = load(b.window);
  for (const permission of ["granted", "denied", "prompt"]) {
    b.folder.permission = permission;
    assert.deepEqual({...await reopened.status()}, {name: "artprice-html", permission});
    if (permission !== "granted") assert.equal((await reopened.match(page, [prefix + "xl"])).size, 0);
  }
  assert.equal(await reopened.disconnect(), null);
  assert.equal(await b.api.status(), null);
  assert.deepEqual(b.lookups, []);
  assert.equal(b.picks.length, 1);
});

test("a saved-page folder can be reauthorized without picking it again", async () => {
  const b = browser();
  b.folder.name = "fuji_files";
  await assert.rejects(b.api.connect(), /containing the HTML/);
  assert.equal(await b.api.status(), null);
  b.folder.name = "artprice-html";
  await b.api.connect();
  b.folder.permission = "prompt";
  b.folder.requestPermission = ({mode}) => {
    assert.equal(mode, "read");
    b.folder.permission = "granted";
  };
  assert.equal((await b.api.connect(true)).permission, "granted");
  assert.equal(b.picks.length, 2);
});

test("a different saved copy with the same name and size cannot supply photos", async () => {
  const b = browser();
  await b.api.connect();
  for (const source of [file(page.name, "<p>FujI</p>"), file(page.name, "<p>Other print</p>"), null]) {
    b.folder.local = source;
    assert.equal((await b.api.match(page, [prefix + "xl"])).size, 0);
  }
  assert.deepEqual(b.lookups, [page.name, page.name, page.name]);
});

test("only direct referenced raster thumbnails from the matching folder are returned", async () => {
  const b = browser();
  await b.api.connect();
  b.folder.local = file(page.name, await page.arrayBuffer());
  b.photos.set("xl(1)", file("xl(1)"));
  b.photos.set("other.png", file("other.png", Buffer.from("89504e470d0a1a0a", "hex")));
  b.photos.set("third.webp", file("third.webp", "RIFF....WEBP"));
  b.photos.set("fake.jpg", file("fake.jpg", "<svg>"));
  b.photos.set("large.jpg", file("large.jpg", Buffer.concat([jpeg, Buffer.alloc(512 * 1024)])));
  b.photos.set("unlisted.jpg", file("unlisted.jpg"));
  const listed = ["xl", "xl(1)", "other.png", "third.webp", "fake.jpg", "large.jpg"];
  const matches = await b.api.match(page, [...listed, "xl(1)"].map(name => prefix + name));
  assert.deepEqual([...matches.keys()], ["xl(1)", "other.png", "third.webp"].map(name => prefix + name));
  assert.equal(matches.get(prefix + "xl(1)"), b.photos.get("xl(1)"));
  assert.deepEqual(b.lookups, [page.name, "Fuji print_files", ...listed]);
});

test("unsafe paths and oversize batches are rejected before touching the directory", async () => {
  const b = browser();
  await b.api.connect();
  const paths = ["../xl", ".hidden.jpg", "nested/photo.jpg", "other\\test.jpg", "xl:abc.jpg", "a.jpg#x",
    "a?.jpg", "a\0.jpg", "%2e%2e%2fabc.jpg", "photo.svg", "img-non-dispo.jpg", "NUL.png", "token", ""]
    .map(name => prefix + name);
  paths.push("another_files/xl", "/" + prefix + "xl", "https://example.org/art.jpg", null);
  assert.equal((await b.api.match(page, paths)).size, 0);
  assert.equal((await b.api.match(page, Array.from({length: 100}, (_, i) => prefix + "xl(" + i + ")"))).size, 0);
  assert.equal((await b.api.match(file("../Fuji print.HTML"), ["../" + prefix + "xl"])).size, 0);
  assert.equal((await b.api.match({name: page.name, size: 5 * 1024 * 1024 + 1}, [prefix + "xl"])).size, 0);
  assert.deepEqual(b.lookups, []);
});

test("a photo batch over 25 MB including the HTML is never returned partially", async () => {
  const b = browser();
  await b.api.connect();
  const paths = Array.from({length: 50}, (_, index) => {
    const name = "xl(" + index + ")";
    b.photos.set(name, {name, size: 512 * 1024, slice: () => file(name)});
    return prefix + name;
  });
  assert.equal((await b.api.match(page, paths.slice(1))).size, 49);
  assert.equal((await b.api.match(page, paths)).size, 0);
});

test("unsupported browsers, blocked storage and cancelled connections preserve HTML-only uploads", async () => {
  const unsupported = load({});
  assert.equal(unsupported.supported(), false);
  assert.equal(await unsupported.status(), null);
  assert.equal((await unsupported.match(page, [prefix + "xl"])).size, 0);
  const b = browser();
  await b.api.connect();
  b.window.showDirectoryPicker = () => { throw Object.assign(new Error(), {name: "AbortError"}); };
  await assert.rejects(b.api.connect(), {name: "AbortError"});
  assert.equal((await b.api.status()).name, "artprice-html");
  b.window.indexedDB.open = () => { throw new Error("unavailable"); };
  assert.equal(await b.api.status(), null);
  assert.equal((await b.api.match(page, [prefix + "xl"])).size, 0);
  assert.deepEqual(b.lookups, []);
});
