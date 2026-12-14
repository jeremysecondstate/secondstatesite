"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const DIR = path.resolve(__dirname, "..");
const PAGE = "https://www.invaluable.com/search?artistName=Josef%20Albers&sort=endDateAsc";
const WINDOW = { start_date: "2026-10-21", end_date: "2026-11-01", time_zone: "America/New_York" };
function harness(shared = {}) {
  const listeners = {}; const navigations = []; const alarms = new Map(); let sequence = 0;
  const context = { TextEncoder, URL, URLSearchParams, Intl, Date, console,
    crypto: { randomUUID: () => `nonce-${++sequence}` },
    chrome: { runtime: { id: "collector", getURL: (name) => `chrome-extension://collector/${name}`,
      onMessage: { addListener: (fn) => { listeners.message = fn; } }, onStartup: { addListener: (fn) => { listeners.startup = fn; } } },
    storage: { local: { get: async (key) => ({ [key]: structuredClone(shared[key]) }),
      set: async (value) => { Object.assign(shared, structuredClone(value)); }, remove: async (key) => { delete shared[key]; } } },
    alarms: { create: async (name, spec) => { alarms.set(name, spec); }, clear: async (name) => alarms.delete(name),
      onAlarm: { addListener: (fn) => { listeners.alarm = fn; } } },
    tabs: { create: async (spec) => { navigations.push({ kind: "create", ...spec }); return { id: 42 }; },
      update: async (id, spec) => { navigations.push({ kind: "update", id, ...spec }); },
      reload: async (id) => { navigations.push({ kind: "reload", id }); },
      onRemoved: { addListener: (fn) => { listeners.removed = fn; } } } } };
  vm.createContext(context);
  context.importScripts = (...files) => files.forEach((name) => {
    const file = name === "snapshot-core.js" ? path.resolve(DIR, "../../scripts/invaluable_export_snapshot.js") : path.join(DIR, name);
    vm.runInContext(fs.readFileSync(file, "utf8"), context, { filename: name });
  });
  vm.runInContext(fs.readFileSync(path.join(DIR, "worker.js"), "utf8"), context);
  const ui = { id: "collector", url: "chrome-extension://collector/collector.html" };
  const send = (message, sender = ui) => new Promise((resolve) => listeners.message(message, sender, resolve));
  const source = (documentId = "doc-1") => ({ id: "collector", tab: { id: 42 }, frameId: 0,
    documentId, url: shared.secondstateCollectorRun.target?.url || PAGE });
  return { send, source, shared, listeners, navigations, alarms, rules: context.SecondStateCollector };
}
async function start(h) {
  assert.equal((await h.send({ type: "configure", urls: [PAGE], window: WINDOW })).ok, true);
  assert.equal((await h.send({ type: "start" })).ok, true);
}
function capture(h, nonce, id = "1", total = 1) {
  const run = h.shared.secondstateCollectorRun;
  return { type: "capture", nonce, page_url: run.target.url, snapshot: {
    source_url: run.target.source_url, captured_at: new Date().toISOString(), results: [{ page: run.target.page, nbPages: total, nbHits: total, hitsPerPage: 1,
      hits: [{ lotRef: `ref${id}`, objectID: id, lotTitle: "A print", artistName: "Josef Albers", dateTimeUTCUnix: 1792929600 }] }] } };
}
test("collector preview, configure and export retain every named list even for zero-result searches", async () => {
  const h = harness();
  const controls = new Map();
  const element = (id) => {
    if (!controls.has(id)) controls.set(id, {
      classList: { remove() {}, add() {} }, replaceChildren() {}, append() {},
      addEventListener(type, listener) { this[type] = listener; },
    });
    return controls.get(id);
  };
  const html = fs.readFileSync(path.join(DIR, "../../docs/artist-links.html"), "utf8");
  element("bookmarks").files = [{ size: html.length, text: async () => html }];
  element("time-zone").value = "America/New_York";
  vm.runInNewContext(fs.readFileSync(path.join(DIR, "collector.js"), "utf8"), {
    SecondStateCollector: h.rules, setInterval() {},
    chrome: { runtime: { sendMessage: (msg) => h.send(structuredClone(msg)) } },
    document: { getElementById: element, createElement(tag) {
      if (tag === "textarea") return { set innerHTML(value) { this.value = value.replaceAll("&amp;", "&"); } };
      return { dataset: {}, append() {} };
    } },
  });
  await element("bookmarks").change();
  assert.match(element("bookmark-note").textContent, /6 searches.*BULK-3A, BULK-3B/);
  await element("prepare").click();
  const names = ["BULK-1A", "BULK-1B", "BULK-2A", "BULK-2B", "BULK-3A", "BULK-3B"];
  assert.deepEqual(h.shared.secondstateCollectorRun.watches.map((w) => w.bulkTitle), names);
  assert.ok(h.shared.secondstateCollectorRun.watches[4].artists.includes("Taro Okamoto"));
  assert.ok(h.shared.secondstateCollectorRun.watches[5].artists.includes("Kawase Hasui"));
  await h.send({ type: "start" });
  for (const name of names) {
    const source = h.source(name);
    const hello = await h.send({ type: "hello", page_url: source.url }, source);
    assert.equal(hello.expected_page, 0);
    const page = capture(h, hello.nonce);
    Object.assign(page.snapshot.results[0], { hits: [], nbHits: 0, nbPages: 0 });
    assert.equal((await h.send(page, source)).ok, true);
  }
  assert.equal(h.shared.secondstateCollectorRun.status, "complete");
  const { bundle } = await h.send({ type: "export" });
  assert.equal(bundle.snapshots.length, names.length);
  assert.equal(bundle.progress.length, names.length);
  assert.ok(bundle.progress.every((row) => row.status === "captured" && row.reported_lots === 0));
  const scope = new URL(bundle.snapshots[5].source_url).searchParams;
  assert.equal(scope.get("supercategoryName"), "Asian Art & Antiques");
  assert.equal(scope.has("Fine Art"), false);
  assert.equal(scope.get("query"), "fine art");
  assert.deepEqual(scope.getAll("artistName"), h.shared.secondstateCollectorRun.watches[5].artists);
});

test("worker opens one normal tab and rejects UI controls from site content", async () => {
  const h = harness(); await start(h);
  assert.equal(h.navigations.length, 1); assert.equal(h.navigations[0].kind, "create");
  assert.equal((await h.send({ type: "reset" }, h.source())).ok, false);
  assert.equal((await h.send({ type: "hello", page_url: PAGE }, { ...h.source(), frameId: 1 })).ok, false);
  assert.equal((await h.send({ type: "hello", page_url: PAGE }, { ...h.source(), tab: { id: 99 } })).ok, false);
});
test("worker serializes duplicate capture messages and accepts only one current document capture", async () => {
  const h = harness(); await start(h); const source = h.source();
  const hello = await h.send({ type: "hello", page_url: source.url }, source);
  assert.equal(hello.ok, true);
  const item = capture(h, hello.nonce);
  const replies = await Promise.all([h.send(item, source), h.send(item, source)]);
  assert.equal(replies[0].ok, true); assert.equal(replies[1].ok, false);
  assert.equal(h.shared.secondstateCollectorRun.snapshots.length, 1);
  assert.equal(h.shared.secondstateCollectorRun.status, "complete");
  assert.equal(h.navigations.length, 1);
});
test("pause/resume reloads the owned tab and rejects old document messages", async () => {
  const h = harness(); await start(h); const source = h.source();
  const hello = await h.send({ type: "hello", page_url: source.url }, source); const old = capture(h, hello.nonce);
  await h.send({ type: "pause" }); await h.send({ type: "resume" });
  assert.equal(h.navigations[1].kind, "reload");
  assert.equal((await h.send(old, source)).ok, false);
  assert.equal((await h.send({ type: "hello", page_url: source.url }, source)).ok, false);
  const fresh = h.source("doc-2");
  assert.equal((await h.send({ type: "hello", page_url: fresh.url }, fresh)).ok, true);
});
test("worker restart loads captured state and browser startup pauses unfinished work", async () => {
  const first = harness(); await start(first);
  const second = harness(first.shared);
  assert.equal((await second.send({ type: "status" })).run.status, "running");
  second.listeners.startup();
  const status = await second.send({ type: "status" });
  assert.equal(status.run.status, "paused"); assert.match(status.run.note, /restarted/);
  assert.equal(second.navigations.length, 0);
});
test("expired timeout and closed owned tab pause while keeping local captures", async () => {
  const h = harness(); await start(h);
  h.shared.secondstateCollectorRun.target.deadline_at = 0;
  h.listeners.alarm({ name: "secondstate-collector-page-timeout" });
  const timeout = await h.send({ type: "status" });
  assert.equal(timeout.run.status, "paused"); assert.match(timeout.run.note, /90 seconds/);
  await h.send({ type: "resume" }); h.listeners.removed(42);
  const closed = await h.send({ type: "status" });
  assert.equal(closed.run.status, "paused"); assert.match(closed.run.note, /closed/);
});

test("later pages stay in one document and require the exact expected page and new nonce", async () => {
  const h = harness(); await start(h); const source = h.source();
  const first = await h.send({ type: "hello", page_url: source.url }, source);
  assert.equal(first.expected_page, 0);
  const firstCapture = capture(h, first.nonce, "1", 2);
  assert.equal((await h.send(firstCapture, source)).ok, true);
  assert.equal(h.navigations.length, 1, "no ?page navigation for Load more");
  const second = await h.send({ type: "hello", page_url: source.url }, source);
  assert.equal(second.expected_page, 1);
  assert.notEqual(second.nonce, first.nonce);
  assert.equal(new URL(second.source_url).searchParams.get("page"), "2");
  assert.equal((await h.send(firstCapture, source)).ok, false, "prior nonce cannot satisfy the next page");
  assert.equal((await h.send({ type: "hello", page_url: source.url }, h.source("foreign-document"))).ok, false);
  assert.equal((await h.send(capture(h, second.nonce, "2", 2), source)).ok, true);
  assert.equal(h.shared.secondstateCollectorRun.snapshots.length, 2);
  assert.equal(h.shared.secondstateCollectorRun.status, "complete");
  assert.equal(h.navigations.length, 1);
});

test("resume reloads page zero and keeps prior captures for sequential recapture", async () => {
  const h = harness(); await start(h); const source = h.source();
  const first = await h.send({ type: "hello", page_url: source.url }, source);
  await h.send(capture(h, first.nonce, "1", 2), source);
  assert.equal(h.shared.secondstateCollectorRun.target.page, 1);
  await h.send({ type: "pause" }); await h.send({ type: "resume" });
  assert.equal(h.shared.secondstateCollectorRun.target.page, 0);
  assert.equal(h.shared.secondstateCollectorRun.snapshots.length, 1);
  assert.equal(h.navigations[1].kind, "reload");
  assert.equal((await h.send({ type: "hello", page_url: source.url }, source)).ok, false);
  const fresh = h.source("doc-2");
  const hello = await h.send({ type: "hello", page_url: fresh.url }, fresh);
  assert.equal(hello.expected_page, 0);
  assert.equal((await h.send(capture(h, hello.nonce, "1", 2), fresh)).ok, true);
  assert.equal(h.shared.secondstateCollectorRun.snapshots.length, 1);
  assert.equal(h.shared.secondstateCollectorRun.target.page, 1);
});
