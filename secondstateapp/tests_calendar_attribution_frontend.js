// Run with node --test. Render the production Calendar functions without a browser.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {test} = require("node:test");

const template = fs.readFileSync(path.join(__dirname, "../templates/calendar/calendar.html"), "utf8");
function productionBlock(startText, endText) {
  const start = template.indexOf(startText);
  const end = template.indexOf(endText, start);
  assert.ok(start >= 0 && end > start, `production block ${startText} must be present`);
  return template.slice(start, end);
}

class Element {
  constructor(tagName) {
    Object.assign(this, {tagName, children: [], attributes: {}, dataset: {}, events: {}});
    this._text = "";
  }
  set textContent(value) { this._text = String(value); this.children = []; }
  get textContent() { return this._text + this.children.map(child => child.textContent).join(""); }
  append(...children) {
    for (const child of children) { child.parent = this; this.children.push(child); }
  }
  appendChild(child) { this.append(child); return child; }
  replaceChildren(...children) { this.children = []; this.append(...children); }
  contains(node) { return node === this || this.children.some(child => child.contains(node)); }
  setAttribute(name, value) { this.attributes[name] = value; }
  addEventListener(name, listener) { this.events[name] = listener; }
}

function descendants(element) {
  return element.children.flatMap(child => [child, ...descendants(child)]);
}
function withClass(element, className) {
  return descendants(element).filter(child => (child.className || "").split(/\s+/).includes(className));
}

const document = {createElement: tag => new Element(tag)};
function renderer() {
  const emailCalls = [];
  const appendText = (parent, tag, className, text) => {
    const child = Object.assign(new Element(tag), {className, textContent: text});
    return parent.appendChild(child);
  };
  const source = productionBlock("  const externalLink =", "  const formatAnalysisMoney =")
    + productionBlock("  const appendRetainedSavedWork =", "  const galleryCard =")
    + productionBlock("  const galleryCard =", "  const renderGalleryCards =");
  const render = new Function("document", "appendText", "galleryResearchUrl", "galleryImage",
    "updateGalleryEmailButton", "toggleGalleryEmail", "appendCurrencyPrice", "window", "galleryArtists", "csrfToken",
    source + "\nreturn {appendArtistLabel, galleryCard};")(
      document, appendText, lot => `https://secondstate.test/calendar/?lot=${lot.id}`,
      () => [new Element("img")], () => {},
      (lot, index) => emailCalls.push({id: lot.id, index}),
      (parent, lot, kind, className) => appendText(parent, "p", className, lot[kind]),
      {CalendarArtists: require("./static/secondstateapp/calendar_artists.js")}, {dataset: {timeZone: "America/Los_Angeles"}}, "test-csrf",
    );
  return {...render, emailCalls};
}

const artistUrl = "https://www.artprice.com/artist/22796/pablo-picasso/lots/pasts?idcategory=2&p=1&sort=datesale_desc";
function lot(overrides = {}) {
  return {
    id: 123, artist: "After Picasso, Pablo", artist_artprice_url: artistUrl,
    attribution_label: "After", title: "Bouquet de Fleurs", lot_number: "40111",
    auction_house: "Heritage Auctions", sale_title: "Prints & Multiples",
    medium: "Lithograph", time: "Time TBA", estimate: "$1,000–1,500 estimate", bid: "No bids",
    url: "https://example.test/auction/40111", artist_invaluable_url: "https://www.invaluable.com/search?artistName=Picasso",
    ...overrides,
  };
}

test("market mismatch details explain the finding and link its evidence on the flagged lot", () => {
  const finding = {sale_market: "Regional Irish sale", stronger_market: "Mexican modern prints",
    reason: "Comparable prints recur in dedicated sales.", sources: [
      {label: "Sale catalog", url: "https://auction.example/lot/2"},
      {label: "Comparable print", url: "https://market.example/sale/12"},
      {label: "Invalid URL", url: "javascript:example()"},
    ]};
  const render = renderer();
  const card = render.galleryCard(lot({market_mismatch: finding}), 0);
  const [details] = withClass(card, "lot-market-mismatch");
  assert.equal(details.tagName, "details");
  assert.equal(details.children[0].textContent, "Market mismatch");
  for (const value of [finding.sale_market, finding.stronger_market, finding.reason]) assert.ok(details.textContent.includes(value));
  const links = descendants(details).filter(node => node.tagName === "a");
  assert.deepEqual(links.map(node => [node.textContent, node.href]), finding.sources.slice(0, 2).map(source => [source.label, source.url]));
  assert.equal(withClass(render.galleryCard(lot(), 0), "lot-market-mismatch").length, 0);
});

test("sale evidence identifies the comparable, price basis, market and difference", () => {
  const finding = {reason: "Print sales in Nice.", sources: [
    {label: "Archive", url: "https://auction.example/lot/3", sold_result: {
      artist: "Artist", work: "Coast", medium: "Etching", house: "House", location: "Nice",
      date: "2023-03-12", lot: "3", price: "350", currency: "EUR", basis: "incl_premium",
      match: "same_work", target_market: true, comparison: "Earlier state, tighter margins.",
    }},
    {label: "Catalogue", url: "https://auction.example/print", historical_exception: {
      artist: "Artist", year: 1910, observation: "Unsigned lifetime state.",
    }},
  ]};
  const [details] = withClass(renderer().galleryCard(lot({market_mismatch: finding}), 0), "lot-market-mismatch");
  for (const text of ["Same work", "Nice", "2023-03-12", "lot 3", "EUR 350 (with premium)",
    "Proposed market", "Earlier state, tighter margins.", "1910", "Unsigned lifetime state."]) {
    assert.ok(details.textContent.includes(text), text);
  }
});

test("the resale auction house is linked once, alongside the cultural connection and autograph evidence", () => {
  const url = "https://auction.example/sales/prints-12";
  const finding = {sale_market: "Paris, France", stronger_market: "Saint-André-de-la-Roche, France",
    reason: "A Nice auctioneer has offered prints from this portfolio.",
    resale_auction_houses: [{name: "Example Auctions", location: "Nice, France", url}],
    sources: [
      {label: "Source lot", url: "https://other.example/lot/310",
        artist_signature: {artist: "Test artist", observation: "Pencil monogram at lower right."}},
      {label: "Resale auction house · Example Auctions · Nice, France", url},
    ]};
  const [details] = withClass(renderer().galleryCard(lot({market_mismatch: finding}), 0), "lot-market-mismatch");
  assert.match(details.textContent, /Market connection · Saint-André-de-la-Roche, France/);
  assert.match(details.textContent, /Resale auction house · Example Auctions · Nice, France/);
  assert.match(details.textContent, /Artist’s hand signature · Test artist · Pencil monogram/);
  const candidates = descendants(details).filter(node => node.tagName === "a" && node.href === url);
  assert.equal(candidates.length, 1);
  assert.equal(candidates[0].textContent, "Example Auctions · Nice, France");
  assert.equal(candidates[0].rel, "noopener noreferrer");
});

test("every catalog lot exposes an estimated arrival separately from the listed time without requiring a board", () => {
  for (const saved_bid_board of [null, {qualifying_bid: "300"}, {qualifying_bid: null}]) {
    const source = lot({event_at: "2026-11-04T13:00:00Z", time: "5:00 AM", lot_number: "39", saved_bid_board});
    const before = JSON.stringify(source), card = renderer().galleryCard(source, 0);
    assert.equal(withClass(card, "day-gallery-lot-arrival")[0].textContent, "Est. lot arrival: ≈ 5:39 AM");
    assert(withClass(card, "day-gallery-meta").some(node => node.textContent.includes("5:00 AM")), "listed source time remains visible");
    assert.equal(JSON.stringify(source), before);
  }
  const unknown = renderer().galleryCard(lot({event_at: null}), 0);
  assert.equal(withClass(unknown, "day-gallery-lot-arrival")[0].textContent, "Est. lot arrival: Unavailable");
});

test("published arrival blocks have an explicit source link and retain source time and saved controls", () => {
  const source = lot({event_at: "2026-11-06T08:00:00Z", time: "12:00 AM", lot_number: "3466", won_by_us: true,
    research_queue_selected: true, arrival_schedule: {
      kind: "published_timetable", at: "2026-11-06T13:30:00Z", session_start_at: "2026-11-06T13:00:00Z",
      first_lot: 3446, last_lot: 3467, source_url: "https://www.dobiaschofsky.com/g246.html",
    }});
  const before = JSON.stringify(source);
  const card = renderer().galleryCard(source, 0);
  assert.equal(withClass(card, "day-gallery-lot-arrival")[0].textContent, "House timetable: ≈ 5:30 AM · lots 3446–3467");
  const link = withClass(card, "day-gallery-auction-link").find(node => node.textContent === "House timetable ↗");
  assert.equal(link.href, "https://www.dobiaschofsky.com/g246.html");
  assert.equal(link.target, "_blank");
  assert.equal(link.rel, "noopener noreferrer");
  assert(withClass(card, "day-gallery-meta").some(node => node.textContent.includes("Listed auction: 12:00 AM")));
  assert.equal(withClass(card, "lot-won-badge").length, 1);
  assert.equal(withClass(card, "lot-attribution-badge")[0].textContent, "After");
  assert.equal(JSON.stringify(source), before);
});

test("published lot closing cards show the exact time without approximation or added minutes", () => {
  const url = "https://www.sothebys.com/en/buy/auction/2026/modern-contemporary-discoveries-de2640/untitled?locale=en";
  const source = lot({event_at: "2026-11-12T13:36:00Z", time: "5:36 AM", lot_number: "37",
    lot_url: url, url, won_by_us: true, research_queue_selected: true,
    arrival_schedule: {kind: "published_closing", at: "2026-11-12T13:36:00Z", source_url: url}});
  const before = JSON.stringify(source), card = renderer().galleryCard(source, 0);
  assert.equal(withClass(card, "day-gallery-lot-arrival")[0].textContent, "Lot closes: 5:36 AM");
  assert(withClass(card, "day-gallery-auction-link").some(node => node.href === url));
  assert.equal(withClass(card, "lot-won-badge").length, 1);
  assert.equal(withClass(card, "lot-attribution-badge")[0].textContent, "After");
  assert.equal(JSON.stringify(source), before);
});

test("Heritage pace estimates link to their basis while preserving source times and saved controls", () => {
  const source = lot({event_at: "2026-11-11T16:50:00Z", time: "8:50 AM", lot_number: "79087", won_by_us: true,
    research_queue_selected: true, arrival_estimate: {session_start_at: "2026-11-11T17:00:00Z",
      first_lot: 79001, last_lot: 79230, lots_per_hour: 54,
      source_url: "https://fineart.ha.com/c/auction-home.zx?saleNo=8256"}});
  const before = JSON.stringify(source);
  const card = renderer().galleryCard(source, 0);
  assert.equal(withClass(card, "day-gallery-lot-arrival")[0].textContent, "Est. lot arrival: ≈ 10:35 AM");
  const link = withClass(card, "day-gallery-auction-link").find(node => node.textContent === "Estimate basis ↗");
  assert.equal(link.href, source.arrival_estimate.source_url);
  assert.equal(link.target, "_blank");
  assert.equal(link.rel, "noopener noreferrer");
  assert(withClass(card, "day-gallery-meta").some(node => node.textContent.includes("Listed auction: 8:50 AM")));
  assert.equal(withClass(card, "lot-won-badge").length, 1);
  assert.equal(withClass(card, "lot-attribution-badge")[0].textContent, "After");
  assert.equal(JSON.stringify(source), before);
});

test("Moran 2061 displays the verified start, an approximate same-day arrival and the house source", () => {
  const source = lot({auction_house: "John Moran Auctioneers", lot_number: "2061", time: "10:00 AM",
    event_at: "2026-12-15T19:00:00Z", arrival_estimate: {kind: "catalog_estimate", lot_number: "2061",
      minutes: 60, session_start_at: "2026-12-15T18:00:00Z", basis: "Lot 61 of 416.",
      source_url: "https://www.johnmoran.com/auction/no359a/"}});
  const card = renderer().galleryCard(source, 0);
  assert(withClass(card, "day-gallery-meta").some(node => node.textContent.includes("Listed auction: 10:00 AM")));
  const [label] = withClass(card, "day-gallery-lot-arrival");
  assert.equal(label.textContent, "Est. lot arrival: ≈ 11:00 AM");
  assert.equal(label.title, source.arrival_estimate.basis);
  assert(withClass(card, "day-gallery-auction-link").some(node => node.href === source.arrival_estimate.source_url));
});

test("Millea SELECT cards link the published pace and show one estimate for the first lot", () => {
  const render = renderer();
  const start = "2026-12-11T15:00:00+00:00", sourceUrl = "https://www.milleabros.com/faq/";
  for (const [number, arrival] of [
    [3001, "≈ 7:00 AM"], [3213, "≈ 10:02 AM–10:32 AM"], [3215, "≈ 10:03 AM–10:34 AM"],
  ]) {
    const source = lot({auction_house: "Millea Bros Ltd", event_at: start, time: "7:00 AM", lot_number: String(number),
      arrival_estimate: {kind: "published_pace_range", session_start_at: start,
        first_lot: 3001, last_lot: 3306, preceding_lots: number - 3001,
        min_lots_per_hour: 60, max_lots_per_hour: 70, source_url: sourceUrl}});
    const card = render.galleryCard(source, 0);
    const [label] = withClass(card, "day-gallery-lot-arrival");
    assert.equal(label.textContent, `Est. lot arrival: ${arrival}`);
    assert.match(label.title, /published pace of 60–70 lots per hour.*3001/);
    assert.doesNotMatch(label.title, /Clars|Friday Gallery/);
    const link = withClass(card, "day-gallery-auction-link").find(node => node.textContent === "Estimate basis ↗");
    assert.equal(link.href, sourceUrl);
    assert(withClass(card, "day-gallery-meta").some(node => node.textContent.includes("Listed auction: 7:00 AM")));
  }
});

for (const attribution of ["After", "Attributed to"]) {
  test(`${attribution} is readable without changing the artist name or Artprice link`, () => {
    const parent = new Element("div");
    const source = lot({attribution_label: attribution});
    const original = JSON.stringify(source);
    renderer().appendArtistLabel(parent, source);
    const name = withClass(parent, "lot-artist")[0];
    const link = withClass(parent, "lot-artist-link")[0];
    const badge = withClass(parent, "lot-attribution-badge")[0];
    assert.equal(name.textContent, source.artist, "audit text must contain only the supplied artist name");
    assert.equal(link.href, artistUrl);
    assert.equal(link.target, "_blank");
    assert.equal(link.rel, "noopener noreferrer");
    assert.equal(link.attributes["aria-label"], `View ${source.artist} on Artprice (opens in a new tab)`);
    assert.equal(badge.textContent, attribution);
    assert.equal(badge.parent, parent, "badge must be a sibling, outside the artist-name paragraph");
    assert.ok(!descendants(name).includes(badge));
    assert.equal(JSON.stringify(source), original, "rendering must not rewrite source data");
  });
}

test("unqualified payloads remain unflagged even when a work title contains After", () => {
  for (const attribution_label of [undefined, ""]) {
    const render = renderer();
    const card = render.galleryCard(lot({artist: "Warhol, Andy", title: "After the Party", attribution_label}), 0);
    assert.equal(withClass(card, "lot-attribution-badge").length, 0);
    assert.ok(!card.className.split(/\s+/).includes("has-attribution"));
    assert.equal(withClass(card, "lot-artist")[0].textContent, "Warhol, Andy");
  }
});

test("a qualified artist without a saved Artprice URL retains its plain name and badge", () => {
  const parent = new Element("div");
  renderer().appendArtistLabel(parent, lot({artist_artprice_url: ""}));
  assert.equal(withClass(parent, "lot-artist-link").length, 0);
  assert.equal(withClass(parent, "lot-artist")[0].textContent, "After Picasso, Pablo");
  assert.equal(withClass(parent, "lot-attribution-badge")[0].textContent, "After");
});

test("flagged gallery cards remain visible with their auction and research actions", () => {
  const render = renderer();
  const card = render.galleryCard(lot(), 7);
  assert.ok(card.className.split(/\s+/).includes("has-attribution"));
  assert.equal(card.hidden, undefined);
  assert.equal(card.dataset.galleryLotId, "123");
  assert.equal(withClass(card, "lot-attribution-badge")[0].textContent, "After");
  assert.equal(withClass(card, "day-gallery-title")[0].textContent, "Bouquet de Fleurs");
  assert.equal(withClass(card, "day-gallery-quick-look")[0].href, "https://secondstate.test/calendar/?lot=123");
  assert.deepEqual(withClass(card, "day-gallery-auction-link").map(link => link.href),
    ["https://example.test/auction/40111", "https://www.invaluable.com/search?artistName=Picasso"]);
  withClass(card, "day-gallery-email")[0].events.click();
  assert.deepEqual(render.emailCalls, [{id: 123, index: 7}]);
});

test("attribution does not remove confirmed-purchase or ended state", () => {
  const card = renderer().galleryCard(lot({won_by_us: true, ended: true, attribution_label: "Attributed to"}), 0);
  const classes = card.className.split(/\s+/);
  for (const state of ["day-gallery-work", "has-attribution", "is-won", "is-ended"]) assert.ok(classes.includes(state));
  assert.equal(withClass(card, "lot-won-badge")[0].textContent, "✓ Won by SECONDSTATE");
  assert.equal(withClass(card, "lot-attribution-badge")[0].textContent, "Attributed to");
  assert.equal(withClass(card, "lot-artist-link")[0].href, artistUrl);
});

test("a canonical card exposes each retained provider's saved work without adding another card or changing state", () => {
  const source = lot({retained_saved_work: [
    {id: 10, source: "Drouot", research_url: "/calendar/?view=research&day=2026-11-04&lot=10", saved_bid_board: true},
    {id: 11, source: "Invaluable", research_url: "/calendar/?view=research&day=2026-11-04&lot=11", saved_bid_board: true, email_tray_selected: true},
  ]});
  const before = JSON.stringify(source);
  const card = renderer().galleryCard(source, 0);
  const retained = descendants(card).filter(node => node.tagName === "a" && /Saved with/.test(node.textContent));
  assert.equal(card.dataset.galleryLotId, "123");
  assert.equal(retained.length, 2);
  assert.deepEqual(retained.map(link => link.href), source.retained_saved_work.map(work => `https://secondstate.test/calendar/?lot=${work.id}`));
  assert.match(retained[0].textContent, /Saved with Drouot/);
  assert.match(retained[1].textContent, /Saved with Invaluable/);
  retained.forEach(link => { assert.equal(link.target, "_blank"); assert.equal(link.rel, "noopener noreferrer"); });
  assert.equal(JSON.stringify(source), before);
});
