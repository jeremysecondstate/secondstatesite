// Run with node --test. No browser permissions, real clipboard writes, or network calls.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {test} = require("node:test");

const script = fs.readFileSync(path.join(__dirname, "static/secondstateapp/calendar_visual_search.js"), "utf8");
const visualUrl = "https://www.artprice.com/visual-search/search?filter_idartists=19928&filter_idcategories=2";
// Distinct 16 × 16 PNGs stand in for the two Miró lots.
const photos = [
  "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAAAAAA6mKC9AAAAD0lEQVR4nGMQQwMMI1sAALG1FgGeaEUIAAAAAElFTkSuQmCC",
  "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAAAAAA6mKC9AAAAD0lEQVR4nGM4hgYYRrYAADc3xgEWaTobAAAAAElFTkSuQmCC",
].map(value => Buffer.from(value, "base64"));
const endpoint = id => `/calendar/lots/${id}/clipboard-image/?v=sample`;

function browser({denied, blocked, stale, pending} = {}) {
  const requests = [], writes = [], tabs = [];
  const location = new URL("https://secondstate.test/calendar/");
  class ClipboardItem {
    constructor(data) { this.data = data; }
  }
  const clipboard = {async write([item]) {
    writes.push(item.data);
    if (denied) throw new Error("Clipboard denied");
    await item.data["image/png"];
    await pending;
  }};
  const fetch = async (url, options) => {
    requests.push([url, options.mode, options.redirect]);
    if (stale) return new Response(null, {status: 404});
    return new Response(photos[url === endpoint(4043) ? 0 : 1], {headers: {"Content-Type": "image/png"}});
  };
  const document = {createElement: () => ({
    setAttribute() {}, remove() { this.removed = true; },
    replaceChildren(message, action) { Object.assign(this, {message, action}); },
  })};
  const window = {ClipboardItem, open(url, target) {
    if (blocked) return null;
    const tab = {url, target, document: {createElement: () => ({
      click() { tab.url = this.href; tab.rel = this.rel; },
    })}};
    tabs.push(tab);
    return tab;
  }};
  new Function("window", "document", "navigator", "location", "fetch", "ClipboardItem", script)(
    window, document, {clipboard}, location, fetch, ClipboardItem,
  );
  const link = id => {
    const photo = {src: `https://cdn.drouot.com/d/lot/ftall/${id}`};
    const anchor = {
      title: "Open Artprice Visual Search for Joan Miró", href: visualUrl, isConnected: true,
      setAttribute() {}, addEventListener(name, callback) { this[name] = callback; },
      parentElement: {querySelector() {}, appendChild(node) { anchor.status = node; }},
      closest: () => ({querySelector: () => photo}),
    };
    window.CalendarVisualSearch.attach(anchor, {images: [photo.src], clipboard_image_url: endpoint(id)});
    return anchor;
  };
  return {requests, writes, tabs, link};
}

const primary = () => ({button: 0, preventDefault() { this.defaultPrevented = true; }});

test("the same artist's two cards copy distinct PNGs before opening the filtered search", async () => {
  let finish;
  const {link, requests, writes, tabs} = browser({pending: new Promise(resolve => { finish = resolve; })});
  const cards = [link(4043), link(4044)];
  assert.deepEqual(requests, [], "rendering makes no photo requests");
  for (const [i, card] of cards.entries()) {
    const event = primary();
    const clicking = card.click(event);
    assert.ok(event.defaultPrevented);
    assert.equal(writes.length, i + 1, "write starts during the user gesture");
    assert.deepEqual(Object.keys(writes[i]), ["image/png"]);
    const blob = await writes[i]["image/png"];
    assert.equal(blob.type, "image/png");
    assert.deepEqual(Buffer.from(await blob.arrayBuffer()), photos[i]);
    if (!i) {
      assert.equal(tabs.length, 0, "the tab waits for clipboard permission and completion");
      finish();
    }
    await clicking;
    assert.equal(tabs[i].target, "_blank");
    assert.equal(tabs[i].opener, null);
    assert.equal(tabs[i].rel, "noreferrer");
    assert.equal(tabs[i].url, visualUrl);
    assert.ok(card.status.removed);
  }
  assert.deepEqual(requests, [4043, 4044].map(id => [endpoint(id), "same-origin", "error"]));
});

test("a second lot cancels the pending copy without opening a stale tab", async () => {
  const {link, writes, tabs} = browser();
  const first = link(4043), second = link(4044);
  const slow = first.click(primary());
  await first.click(primary());
  const latest = second.click(primary());
  await Promise.all([slow, latest]);
  assert.equal(writes.length, 2);
  await assert.rejects(writes[0]["image/png"], {name: "AbortError"});
  assert.ok(first.status.removed);
  assert.equal(tabs.length, 1);
  assert.equal(tabs[0].url, second.href);
});

test("modifier clicks leave the native link and clipboard alone", async () => {
  const {link, requests, writes, tabs} = browser();
  const card = link(4043);
  for (const modifier of ["ctrlKey", "metaKey", "shiftKey", "altKey"]) {
    const event = {...primary(), [modifier]: true};
    await card.click(event);
    assert.ok(!event.defaultPrevented);
  }
  assert.deepEqual([requests, writes, tabs], [[], [], []]);
});

test("a rejected copy, stale photo, or blocked popup leaves the exact manual destination", async () => {
  for (const failure of ["denied", "stale", "blocked"]) {
    const {link, requests, tabs} = browser({[failure]: true});
    const card = link(4043);
    await card.click(primary());
    assert.equal(tabs.length, 0);
    assert.equal(requests.length, 1);
    assert.match(card.status.message, failure === "blocked" ? /Image copied/ : /Copy image/);
    assert.equal(card.status.action.href, visualUrl);
    assert.equal(card.status.action.target, "_blank");
    assert.equal(card.status.action.rel, "noopener noreferrer");
  }
});
