// Run with node --test. Exercise the Workbench upload form without making requests.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {test} = require("node:test");

const html = fs.readFileSync(path.join(__dirname, "../templates/calendar/calendar.html"), "utf8");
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
function uploadForm() {
  const requests = [];
  const context = vm.createContext({
    idPrefix: "workbench-", lot: {id: 441}, maxBidMethodLabels: {}, maxBidDefaults: {}, requests,
    document: {createElement: () => new Element()}, validateAssumptions: () => true,
    buildAssumptionData: action => { assert.equal(action, "add_sources"); return new URLSearchParams(); },
    busy: false, setBusy() {}, setStatus() {}, updateActionState() {},
    analyzeButton: {}, recalculateButton: {}, deleteButton: {}, csrfToken: "token",
    artpriceAnalysisCache: new Map(), artpriceAnalysisInstances: {}, syncLotInstances() {},
    liveart: {refresh() {}},
    requestAnalysisJson(url, options) { requests.push(options.body); return {}; },
  });
  const controls = block('const form = document.createElement("form");', 'const advanced = document.createElement("details");');
  const handlers = block("const postAnalysis =", 'recalculateButton.addEventListener("click"');
  return vm.runInContext(controls + handlers + `
    ({artist: fields.artprice_html, visual: fields.artprice_visual_html, folder: companionInput,
      grid, requests, submit: () => form.submit({preventDefault() {}})})
  `, context);
}
const MB = 1024 * 1024;
const file = (name, size = 1024) => ({name, size, toString: () => name});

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
