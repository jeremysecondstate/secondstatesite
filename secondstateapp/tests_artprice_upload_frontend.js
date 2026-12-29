// Run with node --test. Exercise the Workbench upload form without making requests.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {test} = require("node:test");

const html = fs.readFileSync(path.join(__dirname, "../templates/calendar/calendar.html"), "utf8");
const folderScript = fs.readFileSync(path.join(__dirname, "static/secondstateapp/artprice_photo_folder.js"), "utf8");
const panel = html.slice(html.indexOf("const buildArtpriceAnalysisPanel ="));
function block(start, end) {
  const a = panel.indexOf(start), b = panel.indexOf(end, a + start.length);
  assert(a >= 0 && b > a, `Missing upload form block: ${start}`);
  return panel.slice(a, b);
}
class Element {
  constructor() { this.children = []; this.files = []; this.webkitdirectory = false; }
  append(...children) { this.children.push(...children); }
  appendChild(child) { this.append(child); }
  getAttribute(name) { return this[name]; }
  setAttribute(name, value) { this[name] = value; }
  addEventListener(name, callback) { this[name] = callback; }
  setCustomValidity(message) { this.error = message; }
  reportValidity() { return !this.error; }
  choose(...files) {
    this.files = files;
    this.value = files[0]?.name || "";
    this.change();
  }
}
function uploadForm(photoFolder, tiles = [], response = {}) {
  const requests = [];
  const status = [];
  const context = vm.createContext({
    idPrefix: "workbench-", lot: {id: 441}, maxBidMethodLabels: {}, maxBidDefaults: {}, requests,
    window: {}, status,
    document: {createElement: name => name === "template"
      ? {content: {querySelectorAll: () => tiles}} : new Element()}, validateAssumptions: () => true,
    buildAssumptionData: action => { assert.equal(action, "add_sources"); return new URLSearchParams(); },
    busy: false, setBusy() {}, setStatus(...args) { status.push(args); }, updateActionState() {},
    analyzeButton: {}, recalculateButton: {}, deleteButton: {}, csrfToken: "token",
    artpriceAnalysisCache: new Map(), artpriceAnalysisInstances: {}, syncLotInstances() {},
    liveart: {refresh() {}},
    requestAnalysisJson(url, options) { requests.push(options.body); return response; },
  });
  vm.runInContext(folderScript, context);
  Object.assign(context.window.ArtpricePhotoFolder, photoFolder);
  const controls = block('const form = document.createElement("form");', 'const advanced = document.createElement("details");');
  const handlers = block("const postAnalysis =", 'recalculateButton.addEventListener("click"');
  return vm.runInContext(controls + handlers + `
    ({artist: fields.artprice_html, visual: fields.artprice_visual_html, folder: companionInput,
      grid, requests, status, connectFolder, disconnectFolder, folderState,
      submit: () => form.submit({preventDefault() {}})})
  `, context);
}
const MB = 1024 * 1024;
const file = (name, size = 1024) => ({name, size, toString: () => name});

function visualTile(src, price = "$ 395", href = "/visual-search/lot/123") {
  const tile = {
    classList: {contains: name => name === "ai-result-card"},
    querySelector: selector => selector.endsWith("badge--adjudication"),
    querySelectorAll: selector => selector.endsWith("__price")
      ? [{querySelector: label => ({textContent: label.endsWith("-label") ? "Hammer price" : price})}]
      : [{getAttribute: () => src, closest: el => el === "a" ? {getAttribute: () => href} : tile}],
  };
  return tile;
}

test("connecting once attaches only the selected Visual Search pages' sold artwork", async () => {
  let connection = null;
  const pathsRead = [];
  const folder = {
    supported: () => true, status: async () => connection,
    connect: async () => connection = {name: "artprice-html", permission: "granted"},
    disconnect: async () => connection = null,
    match: async (page, paths) => {
      pathsRead.push([page.name, ...paths]);
      return new Map(paths.map(path => [path, file(path.split("/")[1])]));
    },
  };
  const p = uploadForm(folder, [
    visualTile("./fuji_files/xl%281%29"), visualTile("./fuji_files/xl(2)", "Not sold"),
    visualTile("./fuji_files/xl(3)", "$ 2,000", "https://example.com/visual-search/lot/987"),
    visualTile("./fuji_files/../other.jpg"), visualTile("./fuji_files/logo.svg"),
    visualTile("./village_files/xl"), visualTile("./different_files/xl"),
  ]);
  await p.connectFolder.click();
  assert.equal(p.connectFolder.hidden, true);
  assert.match(p.folderState.textContent, /artprice-html/);
  const visual = name => ({...file(name), text: async () => "ai-result-card"});
  p.visual.choose(visual("fuji.html"), visual("village.htm"));
  p.artist.choose({...file("artist.html"), text: async () => "lot-123"});
  await p.submit();
  assert.deepEqual(pathsRead, [["fuji.html", "fuji_files/xl(1)"], ["village.htm", "village_files/xl"]]);
  assert.deepEqual(p.requests[0].getAll("artprice_companion_path"), ["fuji_files/xl(1)", "village_files/xl"]);
  assert.deepEqual(p.requests[0].getAll("artprice_companion_image"), ["xl(1)", "xl"]);
  await p.disconnectFolder.click();
  assert.equal(p.disconnectFolder.hidden, true);
  p.visual.choose(visual("fuji.html"));
  await p.submit();
  assert.equal(p.requests[1].has("artprice_companion_image"), false);
});

test("a one-time folder takes precedence and missing photos have recovery instructions", async () => {
  const page = {...file("fuji.html"), text: async () => "ai-result-card"};
  const folder = {supported: () => true, status: async () => ({permission: "prompt"}),
    match: () => assert.fail("Do not read an unauthorized directory")};
  const p = uploadForm(folder, [visualTile("./fuji_files/xl")], {
    analysis: {comparables: [{provider_url: "https://www.artprice.com/visual-search/lot/123"}]},
    visual_photo_status: {saved: 0, missing: 1, unavailable: 2},
  });
  p.visual.choose(page);
  await p.submit();
  assert.equal(p.requests[0].has("artprice_companion_image"), false);
  assert.match(p.status.at(-1)[0], /1 Visual Search photo is missing/);
  assert.match(p.status.at(-1)[0], /matching _files folder/);
  assert.equal(p.status.at(-1)[1], "warning");
  p.visual.choose(page);
  p.folder.choose({...file("xl"), webkitRelativePath: "fuji_files/xl"});
  await p.submit();
  assert.deepEqual(p.requests[1].getAll("artprice_companion_path"), ["fuji_files/xl"]);
});

test("explicit no-photo sales do not prompt a redundant upload", async () => {
  const p = uploadForm(undefined, [], {
    analysis: {comparables: [{provider_url: "https://www.artprice.com/visual-search/lot/123"}]},
    visual_photo_status: {saved: 28, missing: 0, unavailable: 2},
  });
  p.visual.choose(file("fuji.html"));
  await p.submit();
  assert.match(p.status.at(-1)[0], /28 photos saved\. Artprice supplied no photo for 2 sales\./);
  assert.doesNotMatch(p.status.at(-1)[0], /missing|_files/);
  assert.equal(p.status.at(-1)[1], "success");
});

test("artist history artwork remains available for a manual upload without folder access", async () => {
  const tile = {
    id: "lot-123", classList: {contains: () => false},
    querySelectorAll: selector => selector === ".lot-img img[src]"
      ? [{getAttribute: () => "./artist_files/xl", closest: () => tile}] : [],
  };
  const p = uploadForm(undefined, [tile]);
  p.artist.choose({...file("artist.html"), text: async () => "lot-123"});
  p.folder.choose({...file("xl"), webkitRelativePath: "artist_files/xl"});
  await p.submit();
  assert.deepEqual(p.requests[0].getAll("artprice_companion_path"), ["artist_files/xl"]);
});

test("either Artprice input accepts HTML or ZIP, and combined selections post once and reset", async () => {
  for (const [artist, visual] of [[["artist.html"], []], [[], ["fuji.html"]], [["artist.htm"], ["fuji.html", "other.zip"]]]) {
    const p = uploadForm();
    assert.match(p.grid.children[1].children[0].textContent, /Visual Search/);
    for (const input of [p.artist, p.visual]) {
      assert(!input.required);
      assert(input.multiple);
      assert.match(input.accept, /\.html,\.htm,\.zip/);
    }
    p.artist.choose(...artist.map(name => file(name)));
    p.visual.choose(...visual.map(name => file(name)));
    await p.submit();
    assert.equal(p.requests.length, 1);
    assert.deepEqual(p.requests[0].getAll("artprice_html"), [...artist, ...visual]);
    assert.equal(p.artist.value, "");
    assert.equal(p.visual.value, "");
  }
});

test("the page boxes share limits and changing either one clears stale form errors", async () => {
  const p = uploadForm();
  await p.submit();
  assert.match(p.artist.error, /either box/);
  p.visual.choose(file("image.png"));
  assert.equal(p.artist.error, "");
  await p.submit();
  assert.match(p.visual.error, /\.html/);
  p.visual.choose(file("page.HTML", 5 * MB + 1));
  await p.submit();
  assert.match(p.visual.error, /5 MB/);
  p.artist.choose(file("a.zip", 15 * MB));
  p.visual.choose(file("b.zip", 10 * MB + 1));
  await p.submit();
  assert.match(p.visual.error, /25 MB/);
  p.visual.choose(...Array.from({length: 10}, (_, i) => file(`${i}.html`)));
  await p.submit();
  assert.match(p.visual.error, /10 files/);
  assert.equal(p.requests.length, 0);
  p.artist.choose();
  assert.equal(p.visual.error, "");
  await p.submit();
  assert.equal(p.requests[0].getAll("artprice_html").length, 10);
});
