"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const core = require("./invaluable_export_snapshot.js");
globalThis.SecondStateInvaluableSnapshot = core;
const rules = require("../browser_extensions/invaluable_collector/state.js");
const names = ["BULK-1A", "BULK-1B", "BULK-2A", "BULK-2B", "BULK-3A", "BULK-3B"];
const decode = (text) => text.replaceAll("&amp;", "&");
const exported = rules.bookmarkEntries(fs.readFileSync(path.join(__dirname, "../docs/artist-links.html"), "utf8"), decode);
const selected = names.map((name) => exported.find((entry) => entry.title === name));
const legacy = ["BULK 1", "BULK 2"].map((title, i) => ({ title, url: selected[i].url }));
const singleton = { title: "BULK-3A", url: "https://www.invaluable.com/search?artistName=Taro%2520Okamoto"
  + "&Fine%20Art=Prints&Fine%20Art=Drawings&Fine%20Art=Mixed%2520Media&Fine%20Art=Posters&Fine%20Art=General"
  + "&sort=endDateAsc&query=fine%2520art&keyword=fine%2520art" };

test("the current export queues all six named bookmarks with their own artist and category filters", () => {
  const bookmarks = rules.selectIntakeBookmarks([...legacy, ...exported, { title: "Individual", url: singleton.url }]);
  assert.deepEqual(bookmarks, selected);
  const watches = rules.normalizeWatches(bookmarks);
  assert.deepEqual(watches.map((watch) => watch.bulkTitle), names);
  for (const name of ["Taro Okamoto", "Alice Neel", "Man Ray", "Marino Marini"]) {
    assert.ok(watches[4].artists.includes(name));
  }
  for (const name of ["Hiroshige (1797)", "Kiyoshi Saito", "Tsuchiya Koitsu"]) {
    assert.ok(watches[3].artists.includes(name) && watches[5].artists.includes(name));
  }
  for (const name of ["Kawase Hasui", "Hasui Kawase", "Hiroshige (1826)", "Utagawa (1786) Kunisada"]) {
    assert.ok(watches[5].artists.includes(name));
  }
  for (const [i, watch] of watches.entries()) {
    const spec = core.searchSpec(watch.url);
    const bookmarked = new URL(selected[i].url);
    for (const key of ["artistName", "Fine Art", "supercategoryName"]) {
      assert.deepEqual(new URL(watch.url).searchParams.getAll(key), bookmarked.searchParams.getAll(key));
    }
    const categories = watch.bulkTitle === "BULK-3A" ? ["Drawings", "General", "Mixed Media", "Posters", "Prints"]
      : ["Drawings", "Mixed Media", "Prints"];
    const categoryGroup = watch.bulkTitle === "BULK-3B" ? ["supercategoryName:Asian Art & Antiques"]
      : categories.map((value) => "Fine Art:" + value);
    const artists = bookmarked.searchParams.getAll("artistName").map(decodeURIComponent).sort();
    assert.deepEqual(spec.facets, [artists.map((name) => "artistName:" + name), categoryGroup]);
    assert.equal(spec.query, "fine art");
    assert.equal(spec.index, "upcoming_lots_dateTimeUTCUnix_asc_prod");
    assert.ok(new URL(watch.url).searchParams.getAll("artistName").some((name) => name.includes("%20")));
  }
});

test("OLD folders, including nested copies of a named list, are excluded without dropping legacy-only exports", () => {
  const entries = rules.bookmarkEntries(`<DL><p><DT><H3>OLD</H3><DL><p><H3>Archived</H3><DL>
    <A HREF="${selected[0].url}">BULK-3A</A></DL></DL>
    <DT><A HREF='${singleton.url}'>BULK-3A</A></DL>`, decode);
  assert.deepEqual(entries, [singleton]);
  assert.throws(() => rules.selectIntakeBookmarks([...entries, ...legacy]), /incomplete/);
  const old = rules.normalizeWatches(rules.selectIntakeBookmarks([...legacy, { title: "Artist", url: singleton.url }]));
  assert.deepEqual(old.map((watch) => watch.artists), legacy.map(({ url }) => core.searchSpec(url).artists));
  assert.equal(rules.normalizeWatches([singleton.url])[0].artist, "Taro Okamoto");
});

test("BULK-3A remains a bulk run with one artist and scales to more artists without a code change", () => {
  for (const more of ["", "&artistName=Another%2520Artist"]) {
    const entries = [...selected.slice(0, 4), { ...singleton, url: singleton.url + more }, selected[5]];
    const queue = rules.selectIntakeBookmarks(entries);
    const run = rules.makeRun(JSON.parse(JSON.stringify(queue)),
      { start_date: "2026-12-14", end_date: "2026-12-14", time_zone: "America/New_York" }, "id", "2026-12-14T08:00:00Z");
    assert.deepEqual(run.watches.map((watch) => watch.bulkTitle), names);
    const last = run.watches[4];
    assert.deepEqual(last.artists, more ? ["Another Artist", "Taro Okamoto"] : ["Taro Okamoto"]);
    assert.equal(rules.pageLimit(last), rules.MAX_BULK_PAGES);
    assert.equal(rules.pageLimit(rules.normalizeSearch(singleton.url)), rules.MAX_PAGES);
    assert.throws(() => rules.makeRun(queue.slice(0, 4), run.window, run.id, run.created_at), /BULK-3A/);
    assert.throws(() => rules.makeRun(queue.slice(0, 5), run.window, run.id, run.created_at), /BULK-3B/);
    const snapshot = { source_url: last.url, captured_at: run.created_at, results: [{
      page: 0, nbPages: 1, nbHits: 1, hitsPerPage: 96, hits: [{ lotRef: "abc", lotTitle: "Taro Okamoto print" }],
    }] };
    const validate = () => rules.validatedSnapshot(snapshot, last.url, run.created_at);
    assert.throws(validate, /could not be verified/);
    snapshot.results[0].hits[0].artistName = "Unrelated Artist";
    assert.throws(validate, /could not be verified/);
    const artist = more ? "Another Artist" : "Taro Okamoto";
    snapshot.results[0].hits[0].artistName = artist;
    assert.equal(validate().results[0].hits[0].artistName, artist);
    snapshot.source_url = last.url.replace("&Fine+Art=Posters", "");
    assert.throws(validate, /does not match/);
  }
});

test("BULK-3B preserves its own scope even when one or all its artists appear on another list", () => {
  const counterpart = new URL(selected[3].url);
  const base = new URL(selected[5].url);
  base.searchParams.delete("artistName");
  const makeQueue = (url) => rules.normalizeWatches([...selected.slice(0, 5), { title: "BULK-3B", url }]);
  for (const name of counterpart.searchParams.getAll("artistName")) {
    base.searchParams.append("artistName", name);
    if (base.searchParams.getAll("artistName").length === 1) {
      const single = makeQueue(base.href)[5];
      assert.deepEqual(single.artists, [decodeURIComponent(name)]);
      assert.equal(rules.pageLimit(single), rules.MAX_BULK_PAGES);
    }
  }
  const watches = makeQueue(base.href);
  assert.deepEqual(watches.map((watch) => watch.bulkTitle), names);
  assert.deepEqual(watches[3].artists, watches[5].artists);
  assert.equal(rules.sameScope(watches[3].url, watches[5].url), false);
  assert.equal(rules.sameScope(watches[5].url, base.href + "&keyword=fine%2520art"), true);
  base.searchParams.append("artistName", "New artist");
  assert.ok(makeQueue(base.href)[5].artists.includes("New artist"));
  for (const values of [[], ["Fine Art"], ["Asian Art & Antiques", "Fine Art"]]) {
    base.searchParams.delete("supercategoryName");
    for (const value of values) base.searchParams.append("supercategoryName", value);
    assert.throws(() => makeQueue(base.href), /Asian Art & Antiques/);
  }
});

test("missing, conflicting, invalid, or identical named searches cannot silently fall back to older bulks", () => {
  for (const title of names) {
    assert.throws(() => rules.selectIntakeBookmarks([...legacy, ...exported.filter((entry) => entry.title !== title)]), /incomplete/);
  }
  assert.throws(() => rules.selectIntakeBookmarks([{ ...singleton, title: names[0] }, ...selected.slice(1)]), /bulk artist/);
  assert.throws(() => rules.selectIntakeBookmarks([...selected.slice(0, 4), { ...singleton, url: "https://www.invaluable.com/search?query=Okamoto" }]), /one or more artists/);
  assert.throws(() => rules.selectIntakeBookmarks([...exported, { ...selected[0], url: selected[1].url }]), /Conflicting/);
  assert.throws(() => rules.selectIntakeBookmarks(selected.map((entry, i) => i ? entry : { ...entry, url: entry.url + "&token=private" })), /unsupported/);
  assert.throws(() => rules.selectIntakeBookmarks(selected.map((entry) => ({ ...entry, url: selected[0].url }))), /distinct/);
  assert.equal(rules.selectIntakeBookmarks([...exported, selected[0]]).length, names.length);
  for (const url of ["not-a-url", "https://example.com/search"])
    assert.throws(() => rules.selectIntakeBookmarks([...selected.map((entry) => ({ ...entry, url })),
      ...legacy]), /search URL/);
});

test("category order and duplicates canonicalize, but request narrowing, widening and AND groups are rejected", () => {
  const spec = core.searchSpec(selected[0].url);
  const reordered = new URL(selected[0].url);
  reordered.searchParams.delete("Fine Art");
  for (const category of ["Drawings", "Prints", "Mixed Media", "Prints"]) reordered.searchParams.append("Fine Art", category);
  assert.equal(core.searchSpec(reordered.href).sourceURL, spec.sourceURL);
  const params = { query: "fine art", page: 0, hitsPerPage: 96, facetFilters: spec.facets,
    filters: "banned:false AND channelIDs:1 AND unlotted:false AND onlineOnly:false AND closed:false AND NOT subcategoryRef:7IA742QGM5" };
  const body = { isCatalogPageRequest: false, requests: [{ indexName: spec.index, params }] };
  assert.equal(core.matchingRequests(body, spec)[0].zeroOnly, false);
  for (const facets of [
    [spec.facets[0], ["Fine Art:Prints"]],
    [spec.facets[0], [...spec.facets[1], "Fine Art:Painting"]],
    [spec.facets[0], ...spec.facets[1].map((value) => [value])],
    [[...spec.facets[0], ...spec.facets[1]]],
  ]) assert.deepEqual(core.matchingRequests({ ...body, requests: [{ indexName: spec.index, params: { ...params, facetFilters: facets } }] }, spec), []);
});
