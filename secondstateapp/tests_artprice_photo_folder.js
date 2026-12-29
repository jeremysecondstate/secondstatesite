// Run with node --test. No local directories or permission prompts are used.
const assert = require("node:assert/strict");
const {test} = require("node:test");
const {File} = require("node:buffer");
const {createHash, webcrypto} = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const script = fs.readFileSync(path.join(__dirname, "static/secondstateapp/artprice_photo_folder.js"), "utf8");
const jpeg = Buffer.from("ffd8ffe00010", "hex");
const file = (name, data = jpeg) => new File([data], name);
const page = file("Fuji print.HTML", "<p>Fuji</p>");
const prefix = "Fuji print_files/";
const load = window => {
  vm.runInNewContext(script, {window, document: window.document, TextDecoder});
  return window.ArtpricePhotoFolder;
};

function browser(tiles = {}) {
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
    crypto: webcrypto,
    document: {createElement(tag) {
      assert.equal(tag, "template");
      const template = {content: {querySelectorAll: () => tiles[template.innerHTML] || []}};
      return template;
    }},
    indexedDB: {open() {
      const request = {result: db};
      queueMicrotask(() => request.onsuccess());
      return request;
    }},
    async showDirectoryPicker(options) { picks.push({...options}); return folder; },
  };
  return {window, folder, photos, lookups, picks, api: load(window)};
}

const hash = html => createHash("sha256").update(html).digest("hex");
const sale = (id, overrides) => ({
  provider: "Artprice", provider_id: id, source_filenames: [page.name], source_ids: [hash("<p>Fuji</p>")],
  ...overrides,
});
function tile(id, src, visual = false) {
  const row = {
    id: visual ? "" : "lot-" + id, classList: {contains: () => visual},
    querySelector: selector => selector.endsWith("badge--adjudication"),
    querySelectorAll: selector => selector.endsWith("__price")
      ? [{querySelector: label => ({textContent: label.endsWith("-label") ? "Hammer price" : "$ 500"})}]
      : [{getAttribute: () => src, closest: el => el === "a"
        ? {getAttribute: () => "https://www.artprice.com/visual-search/lot/" + id + "?idaisurvey=32"} : row}],
  };
  return row;
}

test("saved boards read only selected lot photos once per verified page, with overlapping sources", async () => {
  const b = browser({
    "<p>Fuji</p>": [
      tile("33", "./Fuji%20print_files/xl%283%29"), tile("22", prefix + "xl(2)"),
      tile("11", prefix + "xl"), tile("44", prefix + "xl(4)"),
      tile("55", "../Fuji print_files/xl(5)"), tile("66", prefix + "xl(6)"),
    ],
    "Visual": [tile("11", "visual_files/xl", true), tile("44", "visual_files/xl(1)", true)],
  });
  await b.api.connect();
  const overlapping = {source_filenames: [page.name, "visual.html"], source_ids: [hash("<p>Fuji</p>"), hash("Visual")]};
  const getPage = b.folder.getFileHandle;
  b.folder.getFileHandle = function (name) {
    this.local = name === page.name ? page : file(name, "Visual");
    return getPage.call(this, name);
  };
  for (const name of ["xl", "xl(1)", "xl(2)", "xl(3)"]) b.photos.set(name, file(name));
  b.photos.set("xl(6)", file("xl(6)", "<svg>"));
  const result = await b.api.matchSales([
    sale(11, overlapping), sale("33"), sale("44", overlapping), sale("55"), sale("66"),
    sale("22", {source_ids: [hash("Different page")]}),
  ]);
  assert.deepEqual([...result.keys()].sort(), ["11", "33", "44"]);
  assert.equal(result.get("11"), b.photos.get("xl"));
  assert.equal(result.get("33"), b.photos.get("xl(3)"));
  assert.equal(result.get("44"), b.photos.get("xl(1)"));
  assert.deepEqual(b.lookups, [
    page.name, "Fuji print_files", "xl(3)", "xl", "xl(4)", "xl(6)",
    "visual.html", "visual_files", "xl(1)",
  ]);
});

test("board lookups never prompt or try unsafe, unverified, unrelated or changed sources", async () => {
  const b = browser({"<p>Fuji</p>": [tile("1", prefix + "xl")]});
  await b.api.connect();
  b.photos.set("xl", file("xl"));
  await b.api.matchSales([
    sale("1", {provider: "LiveArt"}), sale("1", {source_filenames: ["../fuji.html"]}),
    sale("1", {source_ids: ["legacy-1"]}), sale("1", {source_ids: []}), sale("1x"), null,
  ]);
  for (const permission of ["prompt", "denied"]) {
    b.folder.permission = permission;
    assert.equal((await b.api.matchSales([sale("1")])).size, 0);
  }
  assert.equal(b.picks.length, 1);
  assert.deepEqual(b.lookups, []);
  b.folder.permission = "granted";
  await b.api.matchSales([sale("1", {source_ids: [hash("<p>FujI</p>")]})]);
  assert.deepEqual(b.lookups, [page.name]);
});

test("aborting an open board stops before the next local lookup", async () => {
  const b = browser({"<p>Fuji</p>": [tile("1", prefix + "xl")]});
  await b.api.connect();
  const controller = new AbortController();
  const getPage = b.folder.getFileHandle;
  b.folder.getFileHandle = function (name) {
    controller.abort();
    return getPage.call(this, name);
  };
  const records = [sale("1"), sale("2", {source_filenames: ["other.html"]})];
  assert.equal((await b.api.matchSales(records, controller.signal)).size, 0);
  await b.api.matchSales(records, controller.signal);
  assert.deepEqual(b.lookups, [page.name]);
});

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

test("extensionless Visual Search WebPs work for connected uploads and saved sales", async () => {
  const photo = "1ReTSQFcIoycMFALY8F46Q";
  const other = "-1MJ50uhH1VZOuwJ1LdmkQ";
  const invalid = "843vJ_cd1kYOiU2YOgbDRg";
  const html = "<p>Fuji</p>";
  const b = browser({[html]: [tile("11", prefix + photo, true), tile("22", prefix + other, true),
    tile("33", prefix + invalid, true), tile("44", prefix + "token", true)]});
  await b.api.connect();
  for (const name of [photo, other, "token", "unlisted.jpg"]) b.photos.set(name, file(name, "RIFF....WEBP"));
  b.photos.set(invalid, file(invalid, "<html></html>"));
  const matched = await b.api.match(page, b.api.artworkPaths(page, html));
  assert.deepEqual([...matched.keys()], [prefix + photo, prefix + other]);
  assert.deepEqual(b.lookups, [page.name, "Fuji print_files", photo, other, invalid]);
  b.lookups.length = 0;
  const board = await b.api.matchSales([sale("22"), sale("33")]);
  assert.deepEqual([...board.keys()], ["22"]);
  assert.equal(board.get("22"), b.photos.get(other));
  assert.deepEqual(b.lookups, [page.name, "Fuji print_files", other, invalid]);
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
