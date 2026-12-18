// Run with node --test. Exercise the production scoped gallery and research functions.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {test} = require("node:test");
const CalendarCurrency = require("./static/secondstateapp/calendar_currency.js");
const CalendarArtists = require("./static/secondstateapp/calendar_artists.js");

const template = fs.readFileSync(path.join(__dirname, "../templates/calendar/calendar.html"), "utf8");
const oliverHouseNames = JSON.parse(fs.readFileSync(
  path.join(__dirname, "data/oliver_auction_houses.json"), "utf8"
)).houses.map(house => house.name);

function declaration(name) {
  const marker = `  const ${name} =`;
  const start = template.indexOf(marker);
  assert.notEqual(start, -1, `Missing production function: ${name}`);
  // Read one top-level statement, so adjacent event listeners are not executed.
  let depth = 0;
  let quote = "";
  let escaped = false;
  let comment = "";
  for (let i = start; i < template.length; i += 1) {
    const character = template[i];
    if (comment === "line") { if (character === "\n") comment = ""; continue; }
    if (comment === "block") {
      if (character === "*" && template[i + 1] === "/") { comment = ""; i += 1; }
      continue;
    }
    if (quote) {
      if (escaped) escaped = false;
      else if (character === "\\") escaped = true;
      else if (character === quote) quote = "";
      continue;
    }
    if (character === "/" && template[i + 1] === "/") { comment = "line"; i += 1; continue; }
    if (character === "/" && template[i + 1] === "*") { comment = "block"; i += 1; continue; }
    if (["\"", "'", "`"].includes(character)) { quote = character; continue; }
    if ("({[".includes(character)) depth += 1;
    if (")}]".includes(character)) depth -= 1;
    if (character === ";" && depth === 0) return template.slice(start, i + 1);
  }
  throw new Error(`Unterminated production function: ${name}`);
}

function between(start, end) {
  const first = template.indexOf(start);
  const last = template.indexOf(end, first + start.length);
  assert(first >= 0 && last > first, `Missing production snippet: ${start}`);
  return template.slice(first, last);
}

class Element {
  constructor(tag = "div") {
    this.tag = tag;
    this.children = [];
    this.dataset = {};
    this.attributes = {};
    this.hidden = false;
    this.textContent = "";
    this.value = "";
    this.classList = {toggle() {}};
  }
  append(...nodes) { this.children.push(...nodes); }
  appendChild(node) { this.children.push(node); return node; }
  replaceChildren(...nodes) { this.children = [...nodes]; }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  getAttribute(name) { return this.attributes[name] ?? null; }
  addEventListener(name, callback) { this[name] = callback; }
  focus(options) { this.focused = true; this.focusOptions = options; }
  querySelectorAll() { return []; }
  querySelector() { return null; }
  scrollIntoView(options) { this.scrollOptions = options; }
}

const dayA = "2026-10-24";
const dayB = "2026-10-25";
const dayC = "2026-10-26";
const dayD = "2026-10-27";
const lot = (id, house, eligible, overrides = {}) => ({
  id, auction_house: house, oliver_house: eligible, currency: "USD",
  title: `Artwork ${id}`, artist: `Artist ${id}`, artist_sort_key: `artist ${id}`,
  event_at: `${dayA}T15:00:00Z`, time: "8:00 AM", lot_number: String(id), ...overrides,
});

function page(data, view = "oliver") {
  const elements = new Map();
  const document = {
    createElement: tag => new Element(tag),
    getElementById: id => {
      if (!elements.has(id)) elements.set(id, new Element());
      return elements.get(id);
    },
    querySelectorAll: () => [],
  };
  const context = vm.createContext({
    marketReviewStart: "2026-11-20",
    catalogNavigation: {
      catalog: Object.keys(data).filter(day => data[day].length).sort(),
      oliver: Object.keys(data).filter(day => data[day].some(l => l.oliver_house === true)).sort(),
    },
    dayCounts: Object.fromEntries(Object.entries(data).map(([day, lots]) =>
      [day, {lots: lots.length, oliver_lots: lots.filter(l => l.oliver_house === true).length}])),
    withCalendarDay(_day, ready) { ready(); },
    data, document, oliverHouseNames, retainedResearchLot: null, refreshLotControls() {}, selectedDay: Object.keys(data)[0], activeView: view, researchScope: "",
    researchLook: "dossier", researchIndex: 0, galleryFilter: "all", galleryVisibleCount: 24,
    galleryHideAttributed: false, galleryAttributionToggle: new Element(), galleryAttributionStatus: new Element(),
    galleryArtistsDay: "", galleryArtistsExpanded: false, URL, URLSearchParams,
    window: {
      CalendarCurrency, CalendarArtists,
      location: {href: "https://secondstate.art/calendar/", pathname: "/calendar/", origin: "https://secondstate.art"},
      history: {state: {}, replaceState(state, _title, url) { this.state = state; this.url = String(url); }},
      matchMedia: () => ({matches: false}),
    },
    galleryGroup: Object.assign(new Element("select"), {value: ""}),
    gallerySort: Object.assign(new Element("select"), {value: "catalog"}),
    galleryArtistSort: Object.assign(new Element("select"), {value: "count_desc"}),
    galleryGrid: new Element(), galleryMore: new Element(), gallerySortNote: new Element(),
    galleryDescription: new Element(), galleryResults: new Element(), galleryCatalog: new Element(),
    galleryFilters: new Element(), galleryHouseFilters: new Element(), galleryHousesSummary: new Element(),
    gallerySendLaunch: new Element("button"), galleryArtists: Object.assign(new Element(), {dataset: {timeZone: "America/Los_Angeles"}}),
    galleryArtistSummary: new Element(), galleryArtistList: new Element(), galleryArtistsMore: new Element(),
    galleryArtistClear: new Element("button"),
    researchSearch: new Element("input"), researchLotCard: new Element(),
    renderResearchWorkspace() { context.lastResearchLot = context.data[context.selectedDay]?.find(l => l.id === context.lastResearchLot?.id); },
    updateCalendarLocation() {}, loadCurrencyPrices() {}, refreshCurrencyPrices() {}, restoringHistory: false,
    renderCalendarScope() {}, renderDaySales() {}, formatCalendarDay: day => day,
    oliverCalendarViewToggle: new Element(), sidebarRenderedScope: "",
    lotBrowserLaunch: new Element(), researchLaunch: new Element(),
    galleryCard: (item, index) => ({id: item.id, index}),
    appendText(parent, tag, className, text) {
      const node = Object.assign(new Element(tag), {className, textContent: text});
      parent.appendChild(node);
      return node;
    },
  });
  const functions = ["hasQualifyingBid", "savedBoardFilterMembership", "isGalleryView", "inOliverScope", "dayLots", "updateSidebarLaunches"];
  vm.runInContext(functions.map(declaration).join("\n"), context);
  vm.runInContext(between("  const galleryPrice =", "  const renderGalleryFilters ="), context);
  vm.runInContext(declaration("renderGalleryFilters"), context);
  vm.runInContext(declaration("renderGalleryCards"), context);
  vm.runInContext(declaration("renderGalleryArtists"), context);
  vm.runInContext(declaration("chooseGalleryArtist"), context);
  vm.runInContext(between('  galleryArtistClear.addEventListener("click"',
    '  galleryArtistsMore.addEventListener("click"'), context);
  context.run = expression => vm.runInContext(expression, context);
  context.ids = expression => Array.from(context.run(expression), item => item.id);
  return context;
}

test("Oliver scopes by explicit eligibility while all views share the original lot objects", () => {
  const outsider = lot(1, "Other house", false);
  const partner = lot(2, "Phillips", true);
  const unverified = lot(3, "Unknown", "true");
  const data = {[dayA]: [outsider, partner, unverified]};
  const before = JSON.stringify(data);
  const context = page(data);
  assert.deepEqual(context.ids("dayLots()"), [2]);
  assert.equal(context.run("dayLots()[0]"), partner);
  context.run("dayLots()[0].email_tray_selected = true");
  assert.equal(partner.email_tray_selected, true, "selection is shared with the ordinary Calendar");
  delete partner.email_tray_selected;
  context.activeView = "catalog";
  assert.equal(context.run("dayLots()"), data[dayA]);
  context.activeView = "research";
  context.researchScope = "oliver";
  assert.deepEqual(context.ids("dayLots()"), [2]);
  context.researchScope = "";
  assert.deepEqual(context.ids("dayLots()"), [1, 2, 3]);
  assert.equal(JSON.stringify(data), before, "view changes must not rewrite or reorder source lots");
});

test("Oliver retains all catalog sort modes and cannot reveal a filtered-out house", () => {
  const data = {[dayA]: [
    lot(1, "Other", false, {estimate_low: "1", artist_sort_key: "a", event_at: `${dayA}T00:00:00Z`}),
    lot(2, "Phillips", true, {estimate_low: "900", artist_sort_key: "z", event_at: `${dayA}T18:00:00Z`}),
    lot(3, "Bradford's", true, {estimate_low: "90", artist_sort_key: "a", event_at: `${dayA}T15:00:00Z`}),
    lot(4, "Phillips", true, {estimate_low: null, artist_sort_key: "m", event_at: null}),
  ]};
  const context = page(data);
  const expected = {
    catalog: [2, 3, 4], artist: [3, 4, 2], house: [3, 2, 4],
    price_asc: [3, 2, 4], price_desc: [2, 3, 4],
    time_asc: [3, 2, 4], time_desc: [2, 3, 4],
  };
  for (const [sort, ids] of Object.entries(expected)) {
    context.gallerySort.value = sort;
    const entries = Array.from(context.run("visibleGalleryLots()"));
    assert.deepEqual(entries.map(entry => entry.lot.id), ids, sort);
    for (const entry of entries) assert.equal(context.run("dayLots()")[entry.index], entry.lot);
  }
  context.galleryFilter = "house:Other";
  assert.equal(context.run("visibleGalleryLots().length"), 0);
  context.activeView = "catalog";
  assert.deepEqual(context.ids("visibleGalleryLots().map(entry => entry.lot)"), [1]);
});

test("lot number sorting is numeric, handles suffixes and ties, and keeps missing numbers last in both galleries", () => {
  const lots = [
    lot(1, "Phillips", true, {lot_number: "100"}),
    lot(2, "Bradford's", true, {lot_number: "2"}),
    lot(3, "Phillips", true, {lot_number: "10A"}),
    lot(4, "Phillips", true, {lot_number: "10"}),
    lot(5, "Other", false, {lot_number: "1"}),
    lot(6, "Phillips", true, {lot_number: "10a"}),
    lot(7, "Phillips", true, {lot_number: ""}),
    lot(8, "Phillips", true, {lot_number: null}),
  ];
  const context = page({[dayA]: lots});
  const before = JSON.stringify(lots);
  context.gallerySort.value = "lot_asc";
  assert.deepEqual(context.ids("visibleGalleryLots().map(entry => entry.lot)"), [2, 4, 3, 6, 1, 7, 8]);
  context.gallerySort.value = "lot_desc";
  assert.deepEqual(context.ids("visibleGalleryLots().map(entry => entry.lot)"), [1, 3, 6, 4, 2, 7, 8]);
  context.activeView = "catalog";
  context.gallerySort.value = "lot_asc";
  assert.deepEqual(context.ids("visibleGalleryLots().map(entry => entry.lot)"), [5, 2, 4, 3, 6, 1, 7, 8]);
  assert.equal(JSON.stringify(lots), before);
});

test("Oliver house, artist and Email Tray counts use its complete scoped day before pagination", () => {
  const lots = Array.from({length: 60}, (_, index) => lot(index + 1,
    index % 2 ? "Phillips" : "Other", index % 2 === 1, {
      artist: index % 2 ? "Marc Chagall" : "Unrelated Artist",
      estimate_low: String(60 - index), email_tray_selected: index % 3 === 0,
    }));
  const context = page({[dayA]: lots});
  context.gallerySort.value = "price_asc";
  context.run("renderGalleryFilters(); renderGalleryArtists(); renderGalleryCards()");
  assert.equal(context.galleryHouseFilters.children.length, 19);
  const phillips = context.galleryHouseFilters.children.find(button => button.dataset.galleryFilter === "house:Phillips");
  assert.equal(phillips.children[1].textContent, "30");
  assert.equal(context.galleryFilters.children[1].children[1].textContent, "10");
  assert.match(context.galleryArtistSummary.textContent, /1 artist.*30 watched lots/);
  assert.equal(context.galleryArtistList.children.length, 1);
  assert.equal(context.galleryGrid.children.length, 24);
  assert.equal(context.galleryGrid.children[0].id, 60);
  assert.equal(context.galleryMore.hidden, false);
  context.galleryVisibleCount += 24;
  context.run("renderGalleryCards()");
  assert.equal(context.galleryGrid.children.length, 30);
  assert.equal(context.galleryMore.hidden, true);
  context.galleryFilter = "tray";
  context.run("renderGalleryCards()");
  assert.equal(context.galleryGrid.children.length, 10);
  assert(context.galleryGrid.children.every(card => lots[card.id - 1].oliver_house));
});

test("Oliver always shows all 18 configured houses in stable order, including zero counts and empty days", () => {
  const context = page({
    [dayA]: [lot(1, "Phillips", true), lot(2, "Other", false)],
    [dayB]: [lot(3, "Other", false)],
  });
  assert.equal(oliverHouseNames.length, 18);
  context.run("renderGalleryFilters()");
  const labels = () => context.galleryHouseFilters.children.slice(1).map(button => button.children[0].textContent);
  const counts = () => context.galleryHouseFilters.children.slice(1).map(button => button.children[1].textContent);
  assert.deepEqual(labels(), oliverHouseNames);
  assert.deepEqual(counts(), oliverHouseNames.map(name => name === "Phillips" ? "1" : "0"));
  assert.equal(context.galleryFilters.children[0].children[1].textContent, String(context.run("dayLots().length")));
  assert.match(context.galleryHousesSummary.textContent, /^18 houses · 1 with lots/);
  context.selectedDay = dayB;
  context.run("renderGalleryFilters()");
  assert.deepEqual(labels(), oliverHouseNames, "house order must survive day changes");
  assert.deepEqual(counts(), Array(18).fill("0"));
  assert.equal(context.galleryFilters.children[0].children[1].textContent, String(context.run("dayLots().length")));
  assert.match(context.galleryHousesSummary.textContent, /^18 houses · 0 with lots/);
});

test("Oliver combines verified aliases under one canonical house while regular Gallery keeps actual source names", () => {
  const lots = [
    lot(1, "Rago Arts and Auction Center", true, {oliver_house_name: "Rago Auctions"}),
    lot(2, "Rago Auctions", true, {oliver_house_name: "Rago Auctions"}),
    lot(3, "Other", false),
  ];
  const before = JSON.stringify(lots);
  const context = page({[dayA]: lots});
  context.run("renderGalleryFilters()");
  const rago = context.galleryHouseFilters.children.find(button => button.dataset.galleryFilter === "house:Rago Auctions");
  assert.equal(context.galleryHouseFilters.children.length, 19);
  assert.equal(rago.children[1].textContent, "2");
  assert.equal(context.galleryHouseFilters.children.some(button => button.children[0].textContent === "Rago Arts and Auction Center"), false);
  rago.click();
  assert.deepEqual(context.ids("visibleGalleryLots().map(entry => entry.lot)"), [1, 2]);
  context.activeView = "catalog";
  context.galleryFilter = "all";
  context.run('galleryOrganization.house = ""');
  context.run("renderGalleryFilters()");
  assert.deepEqual(context.galleryHouseFilters.children.map(button => button.children[0].textContent),
    ["All auction houses", "Rago Arts and Auction Center", "Rago Auctions", "Other"]);
  assert.deepEqual(context.galleryHouseFilters.children.map(button => button.children[1].textContent), ["3", "1", "1", "1"]);
  assert.equal(context.galleryFilters.children[0].children[1].textContent, "3");
  assert.equal(JSON.stringify(lots), before, "canonical labels must not rewrite source names or lot records");
});

test("a zero-count Oliver house stays selected with no lot cards and All houses restores eligible lots", () => {
  const context = page({[dayA]: [lot(1, "Phillips", true), lot(2, "Other", false)]});
  for (const name of ["galleryDate", "gallerySummary", "galleryPrevious", "galleryNext", "galleryBrowserLaunch"]) {
    context[name] = new Element();
  }
  context.document.getElementById("day-gallery-title").firstChild = new Element();
  context.formatCalendarDay = day => day;
  context.previousGalleryDay = () => undefined;
  context.nextGalleryDay = () => undefined;
  vm.runInContext(declaration("renderGalleryCatalog"), context);
  context.run("renderGalleryCatalog()");
  assert.match(context.gallerySummary.textContent, /1 of 18 auction houses with lots/);
  const zeroHouse = oliverHouseNames.find(name => name !== "Phillips");
  context.galleryHouseFilters.children.find(button => button.dataset.galleryFilter === `house:${zeroHouse}`).click();
  context.run("renderGalleryCatalog()");
  assert.equal(context.run("galleryOrganization.house"), zeroHouse, "a full catalog refresh preserves the independent zero-count house");
  assert.equal(context.run("visibleGalleryLots().length"), 0);
  assert.equal(context.galleryGrid.children.filter(card => card.id !== undefined).length, 0);
  assert.equal(context.galleryResults.textContent, "Matching filters: 0 of 1 day lots · 0 cards shown");
  const selected = context.galleryHouseFilters.children.find(button => button.dataset.galleryFilter === `house:${zeroHouse}`);
  assert.equal(selected.getAttribute("aria-pressed"), "true");
  assert.equal(selected.children[1].textContent, "0");
  assert(context.galleryGrid.children[0].textContent.includes(zeroHouse));
  context.galleryHouseFilters.children.find(button => button.dataset.galleryFilter === "house:").click();
  assert.equal(context.galleryFilter, "all");
  assert.deepEqual(context.galleryGrid.children.map(card => card.id), [1]);
  assert.equal(context.galleryFilters.children[0].getAttribute("aria-pressed"), "true");
});

test("an empty watched catalog can open Discoveries without promoting a saved lot", () => {
  const p = page({[dayA]: []}, "catalog");
  for (const name of ["galleryDate", "gallerySummary", "galleryPrevious", "galleryNext", "galleryBrowserLaunch"]) {
    p[name] = new Element();
  }
  p.document.getElementById("day-gallery-title").firstChild = new Element();
  p.previousGalleryDay = p.nextGalleryDay = () => undefined;
  p.randomLotsByDay = {[dayA]: 27};
  let opened = 0;
  p.document.getElementById("random-lots-open").click = () => { opened++; };
  p.run(declaration("renderGalleryCatalog"));
  p.run(between('  galleryBrowserLaunch.addEventListener("click"', '  lotBrowserClose.addEventListener("click"'));
  p.run("renderGalleryCatalog()");
  assert.equal(p.gallerySummary.textContent, "0 watched lots this day · 0 auction houses");
  assert.equal(p.galleryFilters.children[0].children[1].textContent, "0");
  assert.equal(p.galleryBrowserLaunch.disabled, false);
  assert.match(p.galleryBrowserLaunch.textContent, /Discoveries \(27\)/);
  p.galleryBrowserLaunch.click();
  assert.equal(opened, 1);
  assert.deepEqual(p.ids("dayLots()"), []);
  p.activeView = "oliver";
  p.run("renderGalleryCatalog()");
  assert.equal(p.galleryBrowserLaunch.disabled, true);
  assert.doesNotMatch(p.galleryBrowserLaunch.textContent, /Discoveries/);
});

test("a random dossier requests its own price without filling the watched day's cache", async () => {
  const watched = lot(1, "Phillips", true, {currency: "EUR", estimate_low: 10});
  const saved = lot(2, "Other", false, {currency: "EUR", estimate_low: 20, random_research: true, calendar_day: dayA});
  const requests = [];
  const p = page({[dayA]: [watched]}, "research");
  Object.assign(p, {retainedResearchId: saved.id, retainedResearchLot: saved, currencyDays: new Map(),
    AbortController, setTimeout, clearTimeout, fetch: async url => {
      const params = new URLSearchParams(url.split("?")[1]);
      requests.push(Object.fromEntries(params));
      const item = params.has("lot") ? saved : watched;
      return {ok: true, json: async () => ({day: dayA, lots: [{id: item.id}]})};
    }});
  p.window.location.search = "?artists=all";
  p.run(["randomPriceLot", "applyCurrencyQuotes", "loadCurrencyPrices"].map(declaration).join("\n"));
  await p.run("loadCurrencyPrices(selectedDay)");
  assert.equal(saved.usd_prices.id, saved.id);
  assert.equal(watched.usd_prices, undefined);
  p.activeView = "catalog";
  await p.run("loadCurrencyPrices(selectedDay)");
  assert.equal(watched.usd_prices.id, watched.id);
  p.activeView = "research";
  await p.run("loadCurrencyPrices(selectedDay)");
  assert.deepEqual(requests, [{day: dayA, view: "research", collection: "random", lot: "2"}, {day: dayA}]);
});

test("Oliver previous and next days skip dates containing only unrelated houses", () => {
  const context = page({
    [dayA]: [lot(1, "Phillips", true)],
    [dayB]: [lot(2, "Other", false)],
    [dayC]: [lot(3, "Bradford's", true)],
    [dayD]: [lot(4, "Other", false)],
  });
  vm.runInContext(between("  const galleryDays =", "  const updateGalleryEmailButton ="), context);
  assert.equal(context.run("nextGalleryDay()"), dayC);
  context.selectedDay = dayC;
  assert.equal(context.run("previousGalleryDay()"), dayA);
  assert.equal(context.run("nextGalleryDay()"), undefined);
  context.activeView = "catalog";
  assert.equal(context.run("previousGalleryDay()"), dayB);
  assert.equal(context.run("nextGalleryDay()"), dayD);
});

test("previous and next open the nearest eligible month with the current catalog settings", () => {
  const p = page({[dayA]: [lot(1, "Phillips", true)]});
  p.dayButtons = [{dataset: {calendarDay: dayA}}];
  p.catalogNavigation = {
    catalog: ["2026-10-24", "2027-01-28", "2027-02-04"],
    oliver: ["2026-10-24", "2027-02-04"],
  };
  p.selectedDay = "2027-02-04";
  p.window.location.assign = href => { p.destination = new URL(href); };
  p.selectCalendarDay = day => { p.inPage = day; };
  vm.runInContext(between("  const galleryDays =", "  const updateGalleryEmailButton ="), p);
  vm.runInContext(declaration("openCatalogDay"), p);
  p.run("openCatalogDay(previousGalleryDay())");
  assert.equal(p.inPage, dayA);
  assert.equal(p.destination, undefined);
  p.activeView = "catalog";
  p.galleryFilter = "qualifying";
  p.galleryHideAttributed = true;
  p.gallerySort.value = "artist";
  p.run('galleryOrganization.region = "us"; openCatalogDay(previousGalleryDay())');
  assert.deepEqual(Object.fromEntries(p.destination.searchParams), {
    month: "2027-01", day: "2027-01-28", view: "catalog", filter: "qualifying",
    hide_attributed: "1", sale_region: "us", sort: "artist",
  });
  p.activeView = "oliver";
  p.selectedDay = dayA;
  p.run("openCatalogDay(nextGalleryDay())");
  assert.equal(p.destination.searchParams.get("day"), "2027-02-04");
  assert.equal(p.destination.searchParams.get("view"), "oliver");
});

function dayLoaderPage() {
  const p = page({[dayA]: [lot(1, "Phillips", true)]});
  p.dayCounts[dayB] = {lots: 1, oliver_lots: 0};
  p.dayCounts[dayC] = {lots: 1, oliver_lots: 1};
  p.catalogNavigation = {catalog: [dayA, dayB, dayC], oliver: [dayA, dayC]};
  const requests = [];
  Object.assign(p, {
    AbortController, setTimeout, clearTimeout,
    currencyLotsById: new Map(), savedBoardMembership: new Map(), visits: [],
    fetch: (url, options) => new Promise((resolve) => requests.push({url, options, resolve})),
    showDay: (day) => p.visits.push(day),
  });
  vm.runInContext(between("  const dayStatus =", "  const setCalendarView ="), p);
  vm.runInContext(between("  const galleryDays =", "  const updateGalleryEmailButton ="), p);
  return {p, requests, select: day => p.run(`selectCalendarDay("${day}")`)};
}

test("unloaded dates remain navigable and late day responses cannot replace a newer selection", async () => {
  const {p, requests, select} = dayLoaderPage();
  assert.equal(p.run("nextGalleryDay()"), dayC);
  p.activeView = "catalog";
  assert.equal(p.run("nextGalleryDay()"), dayB);
  const older = select(dayB);
  const newer = select(dayC);
  assert.equal(requests[0].options.signal.aborted, true);
  const source = lot(12, "Phillips", true, {
    saved_bid_board: {qualifying_bid: "12"},
    retained_saved_work: [{id: 15, saved_bid_board: {}}],
  });
  requests[1].resolve({ok: true, json: async () => ({day: dayC, lots: [source]})});
  await newer;
  requests[0].resolve({ok: true, json: async () => ({day: dayB, lots: [lot(2, "Other", false)]})});
  await older;
  assert.deepEqual(p.visits, [dayC]);
  assert.equal(p.currencyLotsById.get("12"), source);
  assert.equal(p.savedBoardMembership.get("12"), 2);
  assert.equal(p.savedBoardMembership.get("15"), 1);
  await select(dayC);
  await select(dayD);
  assert.equal(requests.length, 2, "cached dates and empty grid days require no requests");
  assert.deepEqual(p.visits, [dayC, dayC, dayD]);
});

test("a failed or mismatched day can be retried without losing existing lot edits", async () => {
  const {p, requests, select} = dayLoaderPage();
  const savedLot = p.data[dayA][0];
  savedLot.email_tray_selected = true;
  const failed = select(dayB);
  requests[0].resolve({ok: true, json: async () => ({day: dayC, lots: []})});
  await failed;
  assert.equal(p.run("dayRetry.hidden"), false);
  assert.deepEqual(p.visits, []);
  const retry = p.run("dayRetry.onclick()");
  requests[1].resolve({ok: true, json: async () => ({day: dayB, lots: [lot(2, "Other", false)]})});
  await retry;
  assert.equal(p.run("dayStatus.hidden"), true);
  assert.deepEqual(p.visits, [dayB]);
  assert.equal(p.data[dayA][0], savedLot);
  assert.equal(savedLot.email_tray_selected, true);
});

test("history can load a retained research owner without replacing its cached canonical listing", async () => {
  const {p, requests} = dayLoaderPage();
  const canonical = p.data[dayA][0];
  const owner = {id: 99, retained_listing: {canonical_id: canonical.id}};
  const loadOwner = () => p.run(`withCalendarDay("${dayA}", () => visits.push(retainedResearchLot.id), 99)`);
  const load = loadOwner();
  const query = new URLSearchParams(requests[0].url.split("?")[1]);
  assert.deepEqual(Object.fromEntries(query), {day: dayA, view: "research", lot: "99"});
  requests[0].resolve({ok: true, json: async () => ({day: dayA, lots: [{id: 1}], retained_research_lot: owner})});
  await load;
  await loadOwner();
  assert.equal(requests.length, 1);
  assert.equal(p.data[dayA][0], canonical);
  assert.deepEqual(p.visits, [99, 99]);
});

test("Oliver artwork links keep the exact lot ID and existing research stage with scope", () => {
  const context = page({[dayA]: [lot(87, "Phillips", true)]});
  vm.runInContext(declaration("galleryResearchUrl"), context);
  context.researchLook = "bidboard";
  let url = new URL(context.run("galleryResearchUrl(dayLots()[0])"));
  assert.equal(url.pathname, "/calendar/");
  assert.equal(url.searchParams.get("lot"), "87");
  assert.equal(url.searchParams.get("look"), "bidboard");
  assert.equal(url.searchParams.get("scope"), "oliver");
  context.activeView = "catalog";
  url = new URL(context.run("galleryResearchUrl(dayLots()[0])"));
  assert.equal(url.searchParams.has("scope"), false);
  assert.equal(url.searchParams.get("lot"), "87");
});

test("Oliver and scoped research URLs retain their view across month links and clear scope on exit", () => {
  const context = page({[dayA]: [
    lot(1, "Other", false), lot(2, "Phillips", true), lot(4, "Bradford's", true),
  ]});
  const links = [{href: "https://secondstate.art/calendar/?month=2026-11&day=2026-10-24&lot=1"}];
  context.document.querySelectorAll = selector => selector === ".month-nav a" ? links : [];
  vm.runInContext(declaration("updateCalendarLocation"), context);
  context.galleryFilter = "tray";
  context.run("updateCalendarLocation()");
  let current = new URL(context.window.history.url);
  assert.equal(current.searchParams.get("view"), "oliver");
  assert.equal(current.searchParams.get("filter"), "tray");
  assert.equal(new URL(links[0].href).searchParams.get("view"), "oliver");
  assert.equal(new URL(links[0].href).searchParams.has("lot"), false);
  const artistKey = CalendarArtists.artistKey({artist: "Miró, Joan"});
  context.galleryFilter = `artist:${artistKey}`;
  context.run("updateCalendarLocation()");
  current = new URL(context.window.history.url);
  assert.equal(current.searchParams.get("artist"), artistKey);
  assert.equal(current.searchParams.has("filter"), false, "artist navigation replaces the Email Tray filter");
  assert.equal(new URL(links[0].href).searchParams.has("artist"), false, "month navigation starts with all artists");
  context.activeView = "research";
  context.researchScope = "oliver";
  context.researchLook = "workbench";
  context.researchIndex = 1;
  context.run("updateCalendarLocation()");
  current = new URL(context.window.history.url);
  assert.equal(current.searchParams.get("lot"), "4");
  assert.equal(current.searchParams.get("scope"), "oliver");
  assert.equal(current.searchParams.get("look"), "workbench");
  assert.equal(current.searchParams.has("artist"), false);
  const month = new URL(links[0].href);
  assert.equal(month.searchParams.get("scope"), "oliver");
  assert.equal(month.searchParams.get("view"), "research");
  assert.equal(month.searchParams.get("look"), "workbench");
  assert.equal(month.searchParams.has("day"), false);
  context.activeView = "catalog";
  context.run("updateCalendarLocation()");
  current = new URL(context.window.history.url);
  assert.equal(current.searchParams.get("view"), "catalog");
  for (const key of ["scope", "lot", "look"]) assert.equal(current.searchParams.has(key), false);
  assert.equal(new URL(links[0].href).searchParams.has("scope"), false);
});

test("browser Back from Oliver research restores the artist selection and Oliver month links after popstate", () => {
  const context = page({[dayA]: [lot(1, "Other", false), lot(2, "Phillips", true)]});
  for (const name of ["calendarLayout", "researchWorkspace", "researchTitle", "auctionCalendar",
    "calendarPageShell", "calendarViewToggle", "catalogViewToggle", "oliverViewToggle"]) context[name] = new Element();
  context.dayButtons = [];
  context.researchLookButtons = [];
  context.renderResearchDays = () => {};
  context.renderGalleryCatalog = () => {};
  context.renderResearchWorkspace = () => {};
  const monthLinks = [{href: "https://secondstate.art/calendar/?month=2026-11"}];
  context.document.querySelectorAll = selector => selector === ".month-nav a" ? monthLinks : [];
  const listeners = new Map();
  context.window.addEventListener = (name, callback) => listeners.set(name, callback);
  let pushes = 0;
  const setLocation = url => {
    const next = new URL(String(url));
    context.window.location.href = next.href;
    context.window.location.search = next.search;
  };
  context.window.history.replaceState = function(state, _title, url) {
    this.state = state;
    this.url = String(url);
    setLocation(url);
  };
  context.window.history.pushState = function(state, _title, url) {
    pushes += 1;
    this.replaceState(state, _title, url);
  };
  vm.runInContext(["updateCalendarLocation", "setCalendarView", "openResearchWorkspace"].map(declaration).join("\n"), context);
  vm.runInContext(between('  window.addEventListener("popstate"',
    '  researchPrevious.addEventListener("click"'), context);
  context.galleryFilter = `artist:${CalendarArtists.artistKey({artist: "Artist 2"})}`;
  context.run('setCalendarView("oliver")');
  const oliverUrl = context.window.location.href;
  assert.equal(new URL(oliverUrl).searchParams.get("artist"), "artist 2");
  context.run("openResearchWorkspace()");
  assert.equal(new URL(monthLinks[0].href).searchParams.get("view"), "research");
  assert.equal(new URL(monthLinks[0].href).searchParams.get("scope"), "oliver");
  setLocation(oliverUrl);
  context.window.history.state = {};
  listeners.get("popstate")();
  const restoredMonth = new URL(monthLinks[0].href);
  assert.equal(context.activeView, "oliver");
  assert.equal(context.galleryFilter, "artist:artist 2");
  assert.deepEqual(context.ids("visibleGalleryLots().map(entry => entry.lot)"), [2]);
  assert.equal(context.restoringHistory, false);
  assert.equal(restoredMonth.searchParams.get("view"), "oliver");
  for (const key of ["scope", "look", "lot"]) assert.equal(restoredMonth.searchParams.has(key), false);
  assert.equal(new URL(context.window.location.href).searchParams.get("view"), "oliver");
  assert.equal(context.document.getElementById("day-gallery-title").focused, true);
  assert.equal(pushes, 1, "restoring history must not add another navigation entry");
});

test("switching Oliver, research and regular Calendar reuses the same gallery and correct lot set", () => {
  const context = page({[dayA]: [lot(1, "Other", false), lot(2, "Phillips", true)]}, "catalog");
  for (const name of ["calendarLayout", "researchWorkspace", "researchTitle", "researchDaySelect", "researchBack",
    "auctionCalendar", "calendarPageShell", "calendarViewToggle", "catalogViewToggle",
    "oliverViewToggle"]) context[name] = new Element();
  context.sidebarRenderedDay = "";
  context.renderGalleryCatalog = () => { context.galleryLotIds = context.ids("dayLots()"); };
  context.renderResearchWorkspace = () => { context.researchLotIds = context.ids("dayLots()"); };
  context.renderSidebarLots = lots => { context.sidebarLotIds = lots.map(item => item.id); };
  context.formatCalendarDay = day => day;
  context.window.history.pushState = function(state, _title, url) { this.state = state; this.url = String(url); };
  vm.runInContext(between("  const galleryDays =", "  const updateGalleryEmailButton ="), context);
  vm.runInContext(["updateCalendarLocation", "setCalendarView", "openResearchWorkspace"].map(declaration).join("\n"), context);
  context.galleryFilter = "artist:artist 1";
  context.galleryVisibleCount = 72;
  context.run('setCalendarView("oliver")');
  assert.equal(context.galleryFilter, "all", "changing house scope clears an artist from the prior scope");
  assert.equal(context.galleryVisibleCount, 24);
  assert.equal(context.activeView, "oliver");
  assert.equal(context.oliverViewToggle.getAttribute("aria-pressed"), "true");
  assert.equal(context.galleryCatalog.hidden, false);
  assert.deepEqual(context.galleryLotIds, [2]);
  context.run("openResearchWorkspace()");
  assert.equal(context.activeView, "research");
  assert.equal(context.researchScope, "oliver");
  assert.deepEqual(context.researchLotIds, [2]);
  assert.equal(new URL(context.window.history.url).searchParams.get("lot"), "2");
  context.run('setCalendarView("calendar")');
  assert.equal(context.researchScope, "");
  assert.equal(context.calendarLayout.hidden, false);
  assert.equal(context.galleryCatalog.hidden, true);
  assert.deepEqual(context.sidebarLotIds, [1, 2]);
  context.run('setCalendarView("catalog")');
  assert.deepEqual(context.galleryLotIds, [1, 2]);
});

test("an empty Oliver day preserves the regular Calendar's Research and Browse launch controls", () => {
  const context = page({
    [dayA]: [lot(1, "Phillips", true)],
    [dayB]: [lot(2, "Unrelated house", false)],
  });
  for (const name of ["title", "list", "lotBrowserLaunch", "researchLaunch", "calendarLayout",
    "researchWorkspace", "auctionCalendar", "calendarPageShell", "calendarViewToggle",
    "catalogViewToggle", "oliverViewToggle"]) context[name] = new Element();
  context.dayButtons = [];
  context.researchDaySelection = new Map();
  context.sidebarRenderedDay = "";
  context.researchRenderedKey = "";
  context.formatCalendarDay = day => day;
  context.renderDaySales = () => {};
  context.renderResearchDays = () => {};
  context.renderGalleryCatalog = () => { context.galleryLotIds = context.ids("dayLots()"); };
  context.renderSidebarLots = lots => { context.sidebarLotIds = lots.map(item => item.id); };
  vm.runInContext(["showDay", "setCalendarView"].map(declaration).join("\n"), context);
  context.galleryFilter = "artist:artist 1";
  context.galleryVisibleCount = 72;
  context.run(`showDay("${dayB}")`);
  assert.equal(context.galleryFilter, "all", "changing dates clears the previous day's artist selection");
  assert.equal(context.galleryVisibleCount, 24);
  assert.deepEqual(context.galleryLotIds, [], "the selected day has no Oliver lots");
  assert.equal(context.researchLaunch.hidden, false);
  assert.equal(context.researchLaunch.textContent, "Research this lot");
  assert.equal(context.lotBrowserLaunch.hidden, false);
  assert.equal(context.lotBrowserLaunch.textContent, "Browse this lot");
  context.run('setCalendarView("calendar")');
  assert.deepEqual(context.sidebarLotIds, [2]);
  assert.equal(context.researchLaunch.hidden, false, "switching back does not call showDay again");
  assert.equal(context.lotBrowserLaunch.hidden, false);
});

test("research next and previous stay within Oliver houses without changing lot identity", () => {
  const context = page({[dayA]: [
    lot(1, "Other", false), lot(2, "Phillips", true),
    lot(3, "Other", false), lot(4, "Bradford's", true),
  ]}, "research");
  context.researchScope = "oliver";
  vm.runInContext(declaration("matchesResearchSearch") + "\n" + declaration("moveResearchLot"), context);
  context.run("moveResearchLot(1)");
  assert.equal(context.researchIndex, 1);
  assert.equal(context.run("dayLots()[researchIndex].id"), 4);
  context.run("moveResearchLot(1)");
  assert.equal(context.researchIndex, 1, "last eligible lot is the research boundary");
  context.run("moveResearchLot(-1)");
  assert.equal(context.run("dayLots()[researchIndex].id"), 2);
});

test("Oliver email dialog includes only selected relationship lots and declares its server scope", () => {
  const context = page({[dayA]: [
    lot(1, "Other", false, {email_tray_selected: true}),
    lot(2, "Phillips", true, {email_tray_selected: true}),
    lot(3, "Bradford's", true, {email_tray_selected: false}),
  ]});
  const fields = new Map();
  context.catalogEmailForm = {elements: {namedItem(name) {
    if (!fields.has(name)) fields.set(name, {value: ""});
    return fields.get(name);
  }}};
  context.catalogEmailDialog = {showModal() { this.open = true; }};
  context.formatCalendarDay = day => day;
  vm.runInContext(between('  gallerySendLaunch.addEventListener("click"',
    '  document.getElementById("catalog-email-close")'), context);
  context.gallerySendLaunch.click();
  assert.equal(fields.get("scope_houses").value, "oliver");
  assert.equal(fields.get("return_view").value, "oliver");
  assert.equal(fields.get("scope_day").value, dayA);
  assert.deepEqual(context.document.getElementById("catalog-email-lot-ids").children.map(x => x.value), ["2"]);
  assert.equal(context.catalogEmailDialog.open, true);
  context.activeView = "catalog";
  context.gallerySendLaunch.click();
  assert.equal(fields.get("scope_houses").value, "");
  assert.equal(fields.get("return_view").value, "catalog");
  assert.deepEqual(context.document.getElementById("catalog-email-lot-ids").children.map(x => x.value), ["1", "2"]);
});

function artistButton(context, name) {
  const text = node => [node.textContent || "", ...node.children.map(text)].join(" ");
  const row = context.galleryArtistList.children.find(node => text(node).includes(name));
  assert(row, `Artist summary is rendered for ${name}`);
  const descendants = node => [node, ...node.children.flatMap(descendants)];
  const button = descendants(row).find(node => node.tag === "button");
  assert(button, `The ${name} card contains a native button`);
  return button;
}

test("an artist card reveals its full-day lots before pagination and preserves sort and research identities", () => {
  const lots = Array.from({length: 60}, (_, index) => lot(index + 1,
    index % 2 ? "Phillips" : "Swann", true, {
      artist: index % 3 ? "Max, Peter" : "Other artist",
      estimate_low: String(1000 - index), email_tray_selected: index % 5 === 0,
    }));
  const before = JSON.stringify(lots);
  const context = page({[dayA]: lots}, "catalog");
  context.galleryFilter = "house:Phillips";
  context.gallerySort.value = "price_asc";
  context.galleryVisibleCount = 72;
  context.run("renderGalleryArtists()");
  const button = artistButton(context, "Max, Peter");
  assert.equal(button.type, "button");
  assert.equal(button.getAttribute("aria-pressed"), "false");
  assert.equal(button.getAttribute("aria-controls"), "day-gallery-grid");
  assert.equal(button.getAttribute("aria-label"), "Show 40 lots by Max, Peter");
  button.click();
  const matching = lots.filter(item => item.artist === "Max, Peter").reverse();
  assert.equal(context.galleryFilter, `artist:${CalendarArtists.artistKey({artist: "Max, Peter"})}`);
  assert.equal(context.gallerySort.value, "price_asc");
  assert.equal(context.galleryVisibleCount, 24);
  assert.deepEqual(context.galleryGrid.children.map(card => card.id), matching.slice(0, 24).map(item => item.id));
  assert.equal(context.galleryMore.hidden, false);
  assert.match(context.galleryResults.textContent, /Matching filters: 40 of \d+ day lots · 24 cards shown/);
  assert.equal(artistButton(context, "Max, Peter").getAttribute("aria-pressed"), "true");
  assert.equal(context.galleryDescription.focused, true);
  assert.equal(context.galleryDescription.scrollOptions.block, "start");
  assert.equal(context.galleryArtistClear.hidden, false);
  context.galleryVisibleCount += 24;
  context.run("renderGalleryCards()");
  assert.deepEqual(context.galleryGrid.children.map(card => card.id), matching.map(item => item.id));
  for (const card of context.galleryGrid.children) assert.equal(lots[card.index].id, card.id);
  assert.equal(context.galleryMore.hidden, true);
  assert.equal(JSON.stringify(lots), before, "artist navigation cannot rewrite lots or Email Tray membership");
});

test("artist navigation uses the summary's normalized label without merging attribution or accents", () => {
  const context = page({[dayA]: [
    lot(1, "Phillips", true, {artist: "  Miró,\tJoan  ", artist_sort_key: "miro, joan"}),
    lot(2, "Phillips", true, {artist: "MIRÓ, JOAN", artist_sort_key: "miro, joan"}),
    lot(3, "Swann", true, {artist: "Miro\u0301, Joan", artist_sort_key: "miro, joan"}),
    lot(4, "Swann", true, {artist: "Miro, Joan", artist_sort_key: "miro, joan"}),
    lot(5, "Phillips", true, {artist: "After Miró, Joan", artist_sort_key: "miro, joan"}),
    lot(6, "Phillips", true, {artist: "", artist_sort_key: ""}),
    lot(7, "Phillips", true, {artist: null, artist_sort_key: ""}),
  ]}, "catalog");
  context.galleryFilter = "tray";
  context.run("renderGalleryArtists()");
  artistButton(context, "Miró, Joan").click();
  assert.deepEqual(context.galleryGrid.children.map(card => card.id), [1, 2, 3]);
  context.run(`chooseGalleryArtist(${JSON.stringify(CalendarArtists.artistKey({artist: "After Miró, Joan"}))})`);
  assert.deepEqual(context.galleryGrid.children.map(card => card.id), [5]);
  context.run(`chooseGalleryArtist(${JSON.stringify(CalendarArtists.artistKey({artist: ""}))})`);
  assert.deepEqual(context.galleryGrid.children.map(card => card.id), [6, 7]);
  assert(context.galleryGrid.children.every(card => context.run("dayLots()")[card.index].id === card.id));
});

test("clearing the artist restores all lots and respects reduced motion when moving focus", () => {
  const context = page({[dayA]: [
    lot(1, "Phillips", true, {artist: "Max, Peter", estimate_low: "400"}),
    lot(2, "Swann", true, {artist: "Other artist", estimate_low: "900"}),
  ]}, "catalog");
  context.window.matchMedia = () => ({matches: true});
  context.gallerySort.value = "price_desc";
  context.run(`chooseGalleryArtist(${JSON.stringify(CalendarArtists.artistKey({artist: "Max, Peter"}))})`);
  assert.equal(context.galleryDescription.scrollOptions.behavior, "auto");
  context.galleryArtistClear.click();
  assert.equal(context.galleryFilter, "all");
  assert.deepEqual(context.galleryGrid.children.map(card => card.id), [2, 1]);
  assert.equal(context.galleryArtistClear.hidden, true);
  assert.equal(artistButton(context, "Max, Peter").getAttribute("aria-pressed"), "false");
  assert.equal(context.galleryDescription.focused, true);
});

test("an artist card in Oliver's Calendar never reveals the same artist at unrelated houses", () => {
  const context = page({[dayA]: [
    lot(1, "Other", false, {artist: "Max, Peter"}),
    lot(2, "Phillips", true, {artist: "Max, Peter"}),
    lot(3, "Swann", true, {artist: "Another artist"}),
  ]}, "oliver");
  context.run("renderGalleryArtists()");
  artistButton(context, "Max, Peter").click();
  assert.deepEqual(context.galleryGrid.children.map(card => card.id), [2]);
  assert.match(context.galleryArtistSummary.textContent, /2 artists.*2 watched lots/);
  assert.equal(context.run("dayLots()[0].id"), 2);
  context.run('chooseGalleryArtist("")');
  assert.deepEqual(context.galleryGrid.children.map(card => card.id), [2, 3]);
});

test("a full catalog refresh preserves the selected artist and house selection intersects it while tray replaces it", () => {
  const context = page({[dayA]: [
    lot(1, "Phillips", true, {artist: "Max, Peter"}),
    lot(2, "Swann", true, {artist: "Max, Peter"}),
    lot(3, "Phillips", true, {artist: "Another artist", email_tray_selected: true}),
  ]}, "catalog");
  for (const name of ["galleryDate", "gallerySummary", "galleryPrevious", "galleryNext", "galleryBrowserLaunch"]) {
    context[name] = new Element();
  }
  context.document.getElementById("day-gallery-title").firstChild = new Element();
  context.formatCalendarDay = day => day;
  context.previousGalleryDay = () => undefined;
  context.nextGalleryDay = () => undefined;
  vm.runInContext(declaration("renderGalleryCatalog"), context);
  context.run('chooseGalleryArtist("max, peter"); renderGalleryCatalog()');
  assert.equal(context.galleryFilter, "artist:max, peter");
  assert.deepEqual(context.galleryGrid.children.map(card => card.id), [1, 2]);
  context.galleryHouseFilters.children.find(button => button.dataset.galleryFilter === "house:Phillips").click();
  assert.deepEqual(context.galleryGrid.children.map(card => card.id), [1]);
  assert.equal(artistButton(context, "Max, Peter").getAttribute("aria-pressed"), "true");
  assert.equal(context.galleryArtistClear.hidden, false);
  context.run('chooseGalleryArtist("max, peter")');
  context.galleryFilters.children.find(button => button.dataset.galleryFilter === "tray").click();
  assert.deepEqual(context.galleryGrid.children.map(card => card.id), [3]);
  assert.equal(artistButton(context, "Max, Peter").getAttribute("aria-pressed"), "false");
  assert.equal(context.galleryArtistClear.hidden, true);
});

for (const view of ["catalog", "oliver"]) {
  test(`${view} Bid Boards counts the full scoped day and replaces artist selection before pagination`, () => {
    const lots = Array.from({length: 80}, (_, index) => lot(index + 1,
      index % 2 ? "Phillips" : "Other", index % 2 === 1, {
        artist: index % 2 ? "Max, Peter" : "Another artist", estimate_low: String(80 - index),
        saved_bid_board: index % 5 === 0 ? null : {qualifies: [true, false, null][index % 3], qualifying_bid: null},
        email_tray_selected: index % 7 === 0,
      }));
    const before = JSON.stringify(lots);
    const context = page({[dayA]: lots}, view);
    const matching = lots.filter(item => item.saved_bid_board && (view !== "oliver" || item.oliver_house)).reverse();
    const filter = key => context.galleryFilters.children.find(button => button.dataset.galleryFilter === key);
    context.galleryCatalog.querySelectorAll = () => [...context.galleryFilters.children, ...context.galleryHouseFilters.children];
    context.gallerySort.value = "price_asc";
    context.run('chooseGalleryArtist("max, peter")');
    context.galleryVisibleCount = 72;
    const button = filter("bidboards");
    assert.equal(button.tag, "button");
    assert.equal(button.type, "button");
    assert.equal(button.children[0].textContent, "Bid Boards");
    assert.equal(button.children[1].textContent, String(matching.length), "counts include saved boards outside the current artist selection");
    assert.equal(button.getAttribute("aria-pressed"), "false");
    button.click();
    assert.equal(context.galleryFilter, "bidboards");
    assert.equal(context.galleryVisibleCount, 24);
    assert.equal(context.gallerySort.value, "price_asc");
    assert.equal(filter("bidboards").getAttribute("aria-pressed"), "true");
    assert.equal(filter("bidboards").focused, true, "filter replacement restores native keyboard focus");
    assert.equal(context.galleryArtistClear.hidden, true);
    assert.equal(artistButton(context, "Max, Peter").getAttribute("aria-pressed"), "false");
    assert.equal(context.gallerySendLaunch.hidden, true);
    assert.match(context.galleryDescription.textContent, /research/i);
    assert.deepEqual(context.galleryGrid.children.map(card => card.id), matching.slice(0, 24).map(item => item.id));
    assert.equal(context.galleryMore.hidden, false);
    context.galleryVisibleCount += 48;
    context.run("renderGalleryCards()");
    assert.deepEqual(context.galleryGrid.children.map(card => card.id), matching.map(item => item.id));
    for (const card of context.galleryGrid.children) assert.equal(context.run("dayLots()")[card.index].id, card.id);
    assert.equal(context.galleryMore.hidden, true);
    filter("all").click();
    assert.equal(context.galleryFilter, "all");
    assert.equal(filter("bidboards").getAttribute("aria-pressed"), "false");
    assert.equal(context.galleryVisibleCount, 24);
    assert.equal(JSON.stringify(lots), before, "filtering does not modify outcomes, Email Tray or original lots");
  });
}

test("Bid Boards preserves an empty filter through full catalog refresh and never counts unsaved research", () => {
  const context = page({[dayA]: [
    lot(1, "Other", false, {saved_bid_board: {qualifies: true}}),
    lot(2, "Phillips", true, {saved_bid_board: null, email_tray_selected: true, artprice_url: "https://example.test/sale", saved_bid_board_url: "/saved/2/"}),
    lot(3, "Phillips", true, {liveart_research: {selected_ids: ["source-sale"]}}),
  ]});
  for (const name of ["galleryDate", "gallerySummary", "galleryPrevious", "galleryNext", "galleryBrowserLaunch"]) context[name] = new Element();
  context.document.getElementById("day-gallery-title").firstChild = new Element();
  context.formatCalendarDay = day => day;
  context.previousGalleryDay = () => undefined;
  context.nextGalleryDay = () => undefined;
  vm.runInContext(declaration("renderGalleryCatalog"), context);
  context.run("renderGalleryFilters()");
  context.galleryFilters.children.find(button => button.dataset.galleryFilter === "bidboards").click();
  context.run("renderGalleryCatalog()");
  assert.equal(context.galleryFilter, "bidboards");
  const button = context.galleryFilters.children.find(button => button.dataset.galleryFilter === "bidboards");
  assert.equal(button.children[1].textContent, "0");
  assert.equal(button.getAttribute("aria-pressed"), "true");
  assert.equal(context.galleryGrid.children.length, 1);
  assert.match(context.galleryGrid.children[0].textContent, /selected for research/i);
  assert.equal(context.galleryResults.textContent, "Matching filters: 0 of 2 day lots · 0 cards shown");
  assert.equal(context.galleryMore.hidden, true);
});

for (const view of ["catalog", "oliver"]) {
  test(`${view} Bid Boards URL initializes and restores after Back from research`, () => {
    const context = page({[dayA]: [
      lot(1, "Other", false, {saved_bid_board: {qualifies: false, qualifying_bid: null}}),
      lot(2, "Phillips", true, {saved_bid_board: {qualifies: null, qualifying_bid: null}}),
      lot(3, "Phillips", true, {saved_bid_board: null}),
    ]}, view);
    for (const name of ["calendarLayout", "researchWorkspace", "researchTitle", "auctionCalendar",
      "calendarPageShell", "calendarViewToggle", "catalogViewToggle", "oliverViewToggle"]) context[name] = new Element();
    context.dayButtons = [];
    context.researchLookButtons = [];
    context.renderResearchDays = () => {};
    context.renderGalleryCatalog = () => context.run("renderGalleryFilters(); renderGalleryArtists(); renderGalleryCards()");
    context.renderResearchWorkspace = () => {};
    const listeners = new Map();
    context.window.addEventListener = (name, callback) => listeners.set(name, callback);
    let pushes = 0;
    const setLocation = url => {
      const next = new URL(String(url));
      context.window.location.href = next.href;
      context.window.location.search = next.search;
    };
    context.window.history.replaceState = function(state, _title, url) {
      this.state = state;
      this.url = String(url);
      setLocation(url);
    };
    context.window.history.pushState = function(state, _title, url) {
      pushes += 1;
      this.replaceState(state, _title, url);
    };
    vm.runInContext(["updateCalendarLocation", "setCalendarView", "openResearchWorkspace"].map(declaration).join("\n"), context);
    vm.runInContext(between('  window.addEventListener("popstate"', '  researchPrevious.addEventListener("click"'), context);
    context.initialParams = new URLSearchParams({view, day: dayA, filter: "bidboards"});
    context.requestedView = view;
    vm.runInContext(between('  galleryFilter = initialParams.get("artist")', '  const requestedSavedBoard ='), context);
    assert.equal(context.galleryFilter, "bidboards", "the actual initial filter parser accepts bookmarked Bid Boards");
    const galleryUrl = context.window.location.href;
    assert.equal(new URL(galleryUrl).searchParams.get("filter"), "bidboards");
    assert.equal(new URL(galleryUrl).searchParams.has("artist"), false);
    context.run("openResearchWorkspace()");
    assert.equal(new URL(context.window.location.href).searchParams.has("filter"), false);
    setLocation(galleryUrl);
    context.window.history.state = {};
    listeners.get("popstate")();
    assert.equal(context.activeView, view);
    assert.equal(context.galleryFilter, "bidboards");
    assert.deepEqual(context.galleryGrid.children.map(card => card.id), view === "oliver" ? [2] : [1, 2]);
    assert.equal(new URL(context.window.location.href).searchParams.get("filter"), "bidboards");
    assert.equal(context.restoringHistory, false);
    assert.equal(context.document.getElementById("day-gallery-title").focused, true);
    assert.equal(pushes, 1, "restoring the saved filter must not create another history entry");
    context.run("renderGalleryFilters()");
    context.galleryFilters.children.find(button => button.dataset.galleryFilter === "all").click();
    assert.equal(new URL(context.window.location.href).searchParams.has("filter"), false);
  });
}

function houseNavigationPage(lots, view) {
  const context = page({[dayA]: lots}, view);
  for (const name of ["calendarLayout", "researchWorkspace", "researchTitle", "auctionCalendar",
    "calendarPageShell", "calendarViewToggle", "catalogViewToggle", "oliverViewToggle",
    "galleryDate", "gallerySummary", "galleryPrevious", "galleryNext", "galleryBrowserLaunch"]) context[name] = new Element();
  context.document.getElementById("day-gallery-title").firstChild = new Element();
  context.formatCalendarDay = day => day;
  context.previousGalleryDay = () => undefined;
  context.nextGalleryDay = () => undefined;
  context.dayButtons = [];
  context.researchLookButtons = [];
  context.renderResearchDays = () => {};
  context.renderResearchWorkspace = () => {};
  const monthLinks = [{href: "https://secondstate.art/calendar/?month=2026-11"}];
  context.document.querySelectorAll = selector => selector === ".month-nav a" ? monthLinks : [];
  const listeners = new Map();
  context.window.addEventListener = (name, callback) => listeners.set(name, callback);
  let pushes = 0;
  const setLocation = url => {
    const next = new URL(String(url));
    context.window.location.href = next.href;
    context.window.location.search = next.search;
  };
  context.window.history.replaceState = function(state, _title, url) {
    this.state = state;
    this.url = String(url);
    setLocation(url);
  };
  context.window.history.pushState = function(state, _title, url) {
    pushes += 1;
    this.replaceState(state, _title, url);
  };
  vm.runInContext(["renderGalleryCatalog", "updateCalendarLocation", "setCalendarView", "openResearchWorkspace"].map(declaration).join("\n"), context);
  vm.runInContext(between('  window.addEventListener("popstate"', '  researchPrevious.addEventListener("click"'), context);
  vm.runInContext(between('  galleryAttributionToggle.addEventListener("click"', '  gallerySort.addEventListener("change"'), context);
  return {
    context, monthLinks, setLocation, pushes: () => pushes,
    initialize(filter, extra = {}) {
      setLocation(`https://secondstate.art/calendar/?${new URLSearchParams({month: "2026-10", day: dayA, view, filter, ...extra})}`);
      vm.runInContext(between("  const initialParams =", "  const requestedView ="), context);
      context.requestedView = view;
      vm.runInContext(between('  galleryFilter = initialParams.get("artist")', '  const requestedSavedBoard ='), context);
    },
    restore(url) {
      setLocation(url);
      context.window.history.state = {};
      listeners.get("popstate")();
    },
  };
}

for (const view of ["catalog", "oliver"]) {
  test(`${view} old artist bookmarks canonicalize on initial load and browser history without losing other filters`, () => {
    const lots = [
      lot(1, "Phillips", true, {artist: "Ensor, James", artist_source: "James Ensor", attribution_label: "After", email_tray_selected: true}),
      lot(2, "Bonhams", true, {artist: "Ensor, James", artist_source: "James Ensor"}),
      lot(3, "Phillips", true, {artist: "Fini, Leonor", artist_source: "Leonor Fini"}),
      lot(4, "Other", false, {artist: "Ensor, James", artist_source: "James Ensor"}),
    ];
    const before = JSON.stringify(lots);
    const navigation = houseNavigationPage(lots, view);
    const {context} = navigation;
    const oldUrl = `https://secondstate.art/calendar/?${new URLSearchParams({
      month: "2026-10", day: dayA, view, artist: "james ensor", house: "Phillips", hide_attributed: "1",
    })}`;
    navigation.initialize("all", {artist: "james ensor", house: "Phillips", hide_attributed: "1"});
    assert.equal(context.galleryFilter, "artist:ensor, james");
    assert.equal(context.run("galleryOrganization.house"), "Phillips");
    assert.equal(context.galleryResults.textContent, `Matching filters: 0 of ${view === "oliver" ? 3 : 4} day lots · 0 cards shown`, "hidden/other-house lots still resolve the saved artist");
    assert.equal(new URL(context.window.location.href).searchParams.get("artist"), "ensor, james");
    context.galleryAttributionToggle.click();
    assert.deepEqual(context.galleryGrid.children.map(card => card.id), [1]);
    context.run("openResearchWorkspace()");
    navigation.restore(oldUrl);
    assert.equal(context.galleryFilter, "artist:ensor, james");
    assert.equal(context.galleryHideAttributed, true);
    assert.equal(new URL(context.window.location.href).searchParams.get("artist"), "ensor, james");
    assert.equal(new URL(context.window.location.href).searchParams.get("house"), "Phillips");
    assert.equal(navigation.pushes(), 1, "canonicalizing history does not create a second history entry");
    const finiUrl = new URL(oldUrl);
    finiUrl.searchParams.set("artist", "leonor fini");
    navigation.restore(finiUrl.href);
    assert.equal(context.galleryFilter, "artist:fini, leonor");
    assert.deepEqual(context.galleryGrid.children.map(card => card.id), [3]);
    assert.equal(JSON.stringify(lots), before, "browsing preserves every source field and saved selection");
  });
}

for (const view of ["catalog", "oliver"]) {
  test(`${view} house URL restores initial and history state with attribution hiding and clears on All houses`, () => {
    const lots = [
      lot(1, "Other", false, {email_tray_selected: true}),
      lot(2, "Phillips", true, {email_tray_selected: true, saved_bid_board: {qualifies: false}}),
      lot(3, "Phillips", true, {attribution_label: "After", won_by_us: true, email_tray_selected: true}),
      lot(4, "Bonhams", true),
    ];
    const before = JSON.stringify(lots);
    const navigation = houseNavigationPage(lots, view);
    const {context} = navigation;
    navigation.initialize("house:Phillips", {hide_attributed: "1"});
    assert.equal(context.galleryFilter, "house:Phillips");
    assert.equal(context.galleryHideAttributed, true);
    assert.deepEqual(context.galleryGrid.children.map(card => card.id), [2]);
    const galleryUrl = context.window.location.href;
    assert.equal(new URL(galleryUrl).searchParams.get("filter"), "house:Phillips");
    assert.equal(new URL(galleryUrl).searchParams.get("hide_attributed"), "1");
    assert.equal(context.galleryHouseFilters.children.find(button => button.dataset.galleryFilter === "house:Phillips").getAttribute("aria-pressed"), "true");
    context.galleryAttributionToggle.click();
    assert.equal(context.galleryFilter, "house:Phillips");
    assert.deepEqual(context.galleryGrid.children.map(card => card.id), [2, 3]);
    context.galleryAttributionToggle.click();
    context.run("openResearchWorkspace()");
    const researchUrl = context.window.location.href;
    assert.equal(new URL(researchUrl).searchParams.has("filter"), false);
    assert.equal(new URL(researchUrl).searchParams.get("hide_attributed"), "1");
    for (let repeat = 0; repeat < 2; repeat += 1) {
      navigation.restore(galleryUrl);
      assert.equal(context.activeView, view);
      assert.equal(context.galleryFilter, "house:Phillips");
      assert.equal(context.galleryHideAttributed, true);
      assert.deepEqual(context.galleryGrid.children.map(card => card.id), [2]);
      assert.equal(context.restoringHistory, false);
      assert.equal(context.document.getElementById("day-gallery-title").focused, true);
      assert.equal(new URL(context.window.location.href).searchParams.get("filter"), "house:Phillips");
      if (repeat === 0) navigation.restore(researchUrl);
    }
    assert.equal(navigation.pushes(), 1, "Back and Forward must not create history entries");
    const month = new URL(navigation.monthLinks[0].href);
    assert.equal(month.searchParams.get("view"), view);
    assert.equal(month.searchParams.get("hide_attributed"), "1");
    assert.equal(month.searchParams.has("filter"), false, "month navigation keeps its existing fresh-filter behavior");
    context.galleryHouseFilters.children.find(button => button.dataset.galleryFilter === "house:").click();
    assert.equal(context.galleryFilter, "all");
    assert.equal(new URL(context.window.location.href).searchParams.has("filter"), false);
    assert.equal(new URL(context.window.location.href).searchParams.get("hide_attributed"), "1");
    assert.deepEqual(context.galleryGrid.children.map(card => card.id), view === "oliver" ? [2, 4] : [1, 2, 4]);
    assert.equal(JSON.stringify(lots), before, "URL and browsing changes must preserve saved lot state");
  });
}

for (const [view, house] of [["catalog", "L'Atelier & Co.: Z\u00fcrich"], ["oliver", "Bradford's Auction Galleries"]]) {
  test(`${view} house URLs round-trip punctuation and encoded characters without rewriting source names`, () => {
    const lots = [lot(1, house, true), lot(2, "Phillips", true)];
    const before = JSON.stringify(lots);
    const navigation = houseNavigationPage(lots, view);
    navigation.initialize(`house:${house}`);
    const {context} = navigation;
    assert.equal(context.galleryFilter, `house:${house}`);
    assert.equal(new URL(context.window.location.href).searchParams.get("filter"), `house:${house}`);
    assert.deepEqual(context.galleryGrid.children.map(card => card.id), [1]);
    const galleryUrl = context.window.location.href;
    context.run("openResearchWorkspace()");
    navigation.restore(galleryUrl);
    assert.equal(context.galleryFilter, `house:${house}`);
    assert.deepEqual(context.galleryGrid.children.map(card => card.id), [1]);
    assert.equal(JSON.stringify(lots), before);
  });
}

for (const view of ["catalog", "oliver"]) {
  test(`${view} legacy house link keeps its house when Qualifying bids is selected`, () => {
    const lots = [
      lot(1, "Phillips", true, {saved_bid_board: {qualifying_bid: "100"}}),
      lot(2, "Phillips", true, {saved_bid_board: {qualifying_bid: null}}),
      lot(3, "Bonhams", true, {saved_bid_board: {qualifying_bid: "200"}}),
      lot(4, "Other", false, {saved_bid_board: {qualifying_bid: "300"}}),
    ];
    const before = JSON.stringify(lots), navigation = houseNavigationPage(lots, view), {context} = navigation;
    navigation.initialize("house:Phillips");
    assert.equal(context.run("galleryOrganization.house"), "Phillips");
    const qualifying = () => context.galleryFilters.children.find(node => node.dataset.galleryFilter === "qualifying");
    assert.equal(qualifying().children[1].textContent, "1");
    qualifying().click();
    assert.equal(context.galleryFilter, "qualifying");
    assert.deepEqual(context.galleryGrid.children.filter(node => node.id).map(node => node.id), [1]);
    const url = new URL(context.window.location.href);
    assert.equal(url.searchParams.get("house"), "Phillips");
    assert.equal(url.searchParams.get("filter"), "qualifying");
    context.galleryHouseFilters.children.find(node => node.dataset.galleryFilter === "house:").click();
    assert.equal(context.galleryFilter, "qualifying");
    assert.deepEqual(context.galleryGrid.children.filter(node => node.id).map(node => node.id), view === "oliver" ? [1, 3] : [1, 3, 4]);
    assert.equal(JSON.stringify(lots), before);
  });
}

test("Oliver URL validation retains a valid zero-count house but rejects unknown and wrong-scope houses", () => {
  for (const house of ["Sotheby's", "Unknown house", "Other", ""]) {
    const navigation = houseNavigationPage([lot(1, "Phillips", true), lot(2, "Other", false)], "oliver");
    navigation.initialize(`house:${house}`);
    const {context} = navigation;
    const expected = house === "Sotheby's" ? `house:${house}` : "all";
    assert.equal(context.galleryFilter, expected);
    assert.deepEqual(context.galleryGrid.children.map(card => card.id).filter(id => id !== undefined), expected === "all" ? [1] : []);
    if (expected !== "all") {
      const selected = context.galleryHouseFilters.children.find(button => button.dataset.galleryFilter === expected);
      assert.equal(selected.getAttribute("aria-pressed"), "true");
      assert.equal(selected.children[1].textContent, "0");
    } else assert.equal(new URL(context.window.location.href).searchParams.has("filter"), false);
  }
  const navigation = houseNavigationPage([lot(1, "Phillips", true)], "catalog");
  navigation.initialize("house:Unknown house");
  assert.equal(navigation.context.galleryFilter, "all");
  assert.equal(new URL(navigation.context.window.location.href).searchParams.has("filter"), false);
});

test("Oliver clears a Jeremy-only independent house on scope changes without clearing other organization state", () => {
  const lots = [
    lot(1, "Jeremy-only House", false, {saved_bid_board: {qualifying_bid: "100"}}),
    lot(2, "Phillips", true, {saved_bid_board: {qualifying_bid: "200"}}),
    lot(3, "Bonhams", true, {attribution_label: "After", saved_bid_board: {qualifying_bid: "300"}}),
  ];
  const before = JSON.stringify(lots);
  const navigation = houseNavigationPage(lots, "catalog"), {context} = navigation;
  navigation.initialize("qualifying", {house: "Jeremy-only House", group: "house", sort: "price_desc", hide_attributed: "1"});
  assert.deepEqual(context.ids("visibleGalleryLots().map(entry => entry.lot)"), [1]);
  context.run('setCalendarView("oliver")');
  assert.equal(context.run("galleryOrganization.house"), "");
  assert.equal(context.galleryFilter, "qualifying");
  assert.equal(context.run("galleryOrganization.group"), "house");
  assert.equal(context.gallerySort.value, "price_desc");
  assert.equal(context.galleryHideAttributed, true);
  assert.deepEqual(context.ids("visibleGalleryLots().map(entry => entry.lot)"), [2]);
  assert.equal(context.galleryHouseFilters.children.length, oliverHouseNames.length + 1);
  assert.equal(context.galleryHouseFilters.children.some(button => button.dataset.galleryFilter === "house:Jeremy-only House"), false);
  const url = new URL(context.window.location.href);
  assert.equal(url.searchParams.has("house"), false);
  for (const [key, value] of Object.entries({view: "oliver", filter: "qualifying", group: "house", sort: "price_desc", hide_attributed: "1"})) {
    assert.equal(url.searchParams.get(key), value);
  }
  context.galleryAttributionToggle.click();
  assert.deepEqual(context.ids("visibleGalleryLots().map(entry => entry.lot)"), [3, 2]);
  assert.equal(JSON.stringify(lots), before);
});

test("Oliver validates independent houses from initial URLs and history while preserving tray and qualifying filters", () => {
  const lots = [
    lot(1, "Other", false, {email_tray_selected: true, saved_bid_board: {qualifying_bid: "100"}}),
    lot(2, "Phillips", true, {email_tray_selected: true, saved_bid_board: {qualifying_bid: "200"}}),
    lot(3, "Bonhams", true, {email_tray_selected: true, attribution_label: "After", saved_bid_board: {qualifying_bid: "300"}}),
  ];
  const before = JSON.stringify(lots);
  for (const filter of ["tray", "qualifying"]) {
    const navigation = houseNavigationPage(lots, "oliver"), {context} = navigation;
    navigation.initialize(filter, {house: "Other", group: "house", sort: "arrival_desc", hide_attributed: "1"});
    const invalidUrl = `https://secondstate.art/calendar/?${new URLSearchParams({day: dayA, view: "oliver", filter, house: "Other", group: "house", sort: "arrival_desc", hide_attributed: "1"})}`;
    for (const restore of [false, true]) {
      if (restore) {
        navigation.restore(invalidUrl.replace("house=Other", "house=Phillips"));
        assert.equal(context.run("galleryOrganization.house"), "Phillips");
        navigation.restore(invalidUrl);
      }
      assert.equal(context.run("galleryOrganization.house"), "");
      assert.equal(context.galleryFilter, filter);
      assert.equal(context.run("galleryOrganization.group"), "house");
      assert.equal(context.gallerySort.value, "arrival_desc");
      assert.equal(context.galleryHideAttributed, true);
      assert.deepEqual(context.ids("visibleGalleryLots().map(entry => entry.lot)"), [2]);
      const url = new URL(context.window.location.href);
      assert.equal(url.searchParams.has("house"), false);
      assert.equal(url.searchParams.get("filter"), filter);
      assert.equal(context.restoringHistory, false);
    }
  }
  assert.equal(JSON.stringify(lots), before);
});

test("Oliver preserves shared and zero-count canonical independent house selections across scope changes", () => {
  const lots = [lot(1, "Other", false), lot(2, "Phillips", true)];
  const before = JSON.stringify(lots);
  for (const house of ["Phillips", "Sotheby's"]) {
    const navigation = houseNavigationPage(lots, "catalog"), {context} = navigation;
    navigation.initialize("all", {house});
    context.run('setCalendarView("oliver")');
    assert.equal(context.run("galleryOrganization.house"), house);
    assert.deepEqual(context.ids("visibleGalleryLots().map(entry => entry.lot)"), house === "Phillips" ? [2] : []);
    const selected = context.galleryHouseFilters.children.find(button => button.dataset.galleryFilter === `house:${house}`);
    assert.equal(selected.getAttribute("aria-pressed"), "true");
    assert.equal(selected.children[1].textContent, house === "Phillips" ? "1" : "0");
    assert.equal(new URL(context.window.location.href).searchParams.get("house"), house);
    assert.equal(context.galleryHouseFilters.children.length, oliverHouseNames.length + 1);
  }
  assert.equal(JSON.stringify(lots), before);
});

test("saved-board events tolerate publisher mutations and update membership without rerendering existing-board preferences", () => {
  const context = page({
    [dayA]: [lot(1, "Phillips", true, {saved_bid_board: null}), lot(2, "Phillips", true, {saved_bid_board: null})],
    [dayB]: [lot(3, "Phillips", true, {saved_bid_board: null})],
  }, "catalog");
  const listeners = new Map();
  context.window.addEventListener = (name, callback) => listeners.set(name, callback);
  vm.runInContext(between('  const savedBoardMembership =', '  const auctionCalendar ='), context);
  const emit = (lotId, savedBoard) => listeners.get("archive-bid-board-saved")({detail: {lotId, savedBoard}});
  const count = () => context.galleryFilters.children.find(button => button.dataset.galleryFilter === "bidboards").children[1].textContent;
  context.galleryFilter = "bidboards";
  context.run("renderGalleryFilters(); renderGalleryCards()");
  const firstBoard = {qualifies: null, qualifying_bid: null, include_in_email: false};
  context.data[dayA][1].saved_bid_board = firstBoard;
  emit("2", firstBoard);
  assert.equal(count(), "1");
  assert.deepEqual(context.galleryGrid.children.map(card => card.id), [2]);
  const cards = context.galleryGrid.children;
  const controls = context.galleryFilters.children;
  const updated = {qualifies: false, qualifying_bid: null, include_in_email: true};
  context.data[dayA][1].saved_bid_board = updated;
  emit(2, updated);
  assert.equal(context.data[dayA][1].saved_bid_board, updated);
  assert.equal(context.galleryGrid.children, cards, "preference/outcome updates must preserve active card controls and pending requests");
  assert.equal(context.galleryFilters.children, controls, "unchanged membership must preserve filter focus");
  emit(3, {qualifies: true, qualifying_bid: "100"});
  assert.equal(count(), "1", "a different auction date cannot enter this day's count");
  assert.deepEqual(context.galleryGrid.children.map(card => card.id), [2]);
  context.data[dayA][1].saved_bid_board = null;
  emit(2, null);
  assert.equal(count(), "0");
  assert.equal(context.galleryResults.textContent, "Matching filters: 0 of 2 day lots · 0 cards shown");
  assert.equal(context.galleryGrid.children.some(card => card.id !== undefined), false);
  context.galleryFilter = "all";
  context.run("renderGalleryFilters(); renderGalleryCards()");
  const unfilteredCards = context.galleryGrid.children;
  emit(1, {qualifies: true, qualifying_bid: "300"});
  assert.equal(count(), "1");
  assert.equal(context.galleryGrid.children, unfilteredCards, "other gallery filters need count updates without replacing cards");
});

test("retained saved-board updates keep full summaries and count each canonical lot once", () => {
  const retained = [
    {id: 10, saved_bid_board: {qualifying_bid: "300.00", include_in_email: false}},
    {id: 11, saved_bid_board: {qualifying_bid: "500.00", include_in_email: true}},
  ];
  const context = page({[dayA]: [lot(1, "Phillips", true, {retained_saved_work: retained})]}, "catalog");
  const listeners = new Map();
  context.window.addEventListener = (name, callback) => listeners.set(name, callback);
  vm.runInContext(between('  const savedBoardMembership =', '  const auctionCalendar ='), context);
  const emit = (lotId, savedBoard) => listeners.get("archive-bid-board-saved")({detail: {lotId, savedBoard}});
  const count = () => context.galleryFilters.children.find(button => button.dataset.galleryFilter === "bidboards").children[1].textContent;
  context.galleryFilter = "bidboards";
  context.run("renderGalleryFilters(); renderGalleryCards()");
  assert.equal(count(), "1");
  const cards = context.galleryGrid.children, controls = context.galleryFilters.children;
  const updated = {qualifying_bid: "700.00", include_in_email: true};
  retained[0].saved_bid_board = updated; // The widget publishes after updating its shared lot.
  emit("10", updated);
  assert.equal(retained[0].saved_bid_board, updated, "the full summary must survive the event");
  assert.equal(context.galleryGrid.children, cards);
  assert.equal(context.galleryFilters.children, controls, "preference updates preserve focused controls");
  retained[0].saved_bid_board = null;
  emit(10, null);
  assert.equal(count(), "1", "the second source still has a board");
  assert.deepEqual(context.galleryGrid.children.map(card => card.id), [1]);
  retained[1].saved_bid_board = null;
  emit(11, null);
  assert.equal(count(), "0");
  assert.equal(context.galleryGrid.children.some(card => card.id !== undefined), false);
  retained[1].saved_bid_board = updated;
  emit(11, updated);
  assert.equal(count(), "1");
  assert.deepEqual(context.galleryGrid.children.map(card => card.id), [1]);
  assert.equal(retained[1].saved_bid_board, updated);
});

for (const view of ["catalog", "oliver"]) {
  test(`${view} Bid Research requires a saved Max Bid, preserves sort and paginates before research indices`, () => {
    const lots = Array.from({length: 90}, (_, index) => lot(index + 1,
      index % 3 ? "Phillips" : "Other", index % 3 !== 0, {
        estimate_low: String(100 - index), artist: index % 2 ? "Artist A" : "Artist B",
        saved_bid_board: index % 5 === 0 ? null : {qualifying_bid: String(500 + index), qualifies: false, include_in_email: index % 2 === 0},
        resale_research: index % 10 === 0 ? {venues: [], report_url: "/calendar/lots/example/resale-report/"} : null,
        email_tray_selected: index % 7 === 0,
      }));
    const before = JSON.stringify(lots);
    const context = page({[dayA]: lots}, view);
    const matching = lots.filter(item => item.saved_bid_board && (view !== "oliver" || item.oliver_house)).reverse();
    const filter = key => context.galleryFilters.children.find(button => button.dataset.galleryFilter === key);
    context.galleryCatalog.querySelectorAll = () => [...context.galleryFilters.children, ...context.galleryHouseFilters.children];
    context.gallerySort.value = "price_asc";
    context.run('chooseGalleryArtist("artist a")');
    context.galleryVisibleCount = 72;
    assert.equal(filter("qualifying").children[0].textContent, "Bid Research");
    assert.equal(filter("qualifying").children[1].textContent, String(matching.length));
    assert.equal(filter("qualifying").getAttribute("aria-pressed"), "false");
    filter("qualifying").click();
    assert.equal(context.galleryFilter, "qualifying");
    assert.equal(context.galleryVisibleCount, 24);
    assert.equal(context.gallerySort.value, "price_asc");
    assert.equal(filter("qualifying").getAttribute("aria-pressed"), "true");
    assert.equal(filter("qualifying").focused, true);
    assert.equal(context.gallerySendLaunch.hidden, true);
    assert.deepEqual(context.galleryGrid.children.map(card => card.id), matching.slice(0, 24).map(item => item.id));
    context.galleryVisibleCount += 72;
    context.run("renderGalleryCards()");
    assert.deepEqual(context.galleryGrid.children.map(card => card.id), matching.map(item => item.id));
    for (const card of context.galleryGrid.children) assert.equal(context.run("dayLots()")[card.index].id, card.id);
    assert.equal(context.galleryMore.hidden, true);
    filter("all").click();
    assert.equal(context.galleryFilter, "all");
    assert.equal(filter("qualifying").getAttribute("aria-pressed"), "false");
    assert.equal(JSON.stringify(lots), before);
  });

  test(`${view} qualifying URL restores after research and remains selected on a day without qualifying bids`, () => {
    const lots = [
      lot(1, "Other", false, {saved_bid_board: {qualifying_bid: "100.00", qualifies: false}}),
      lot(2, "Phillips", true, {saved_bid_board: {qualifying_bid: "200.00", qualifies: false}}),
      lot(3, "Phillips", true, {saved_bid_board: {qualifying_bid: null, qualifies: true}}),
      lot(4, "Phillips", true, {attribution_label: "After", saved_bid_board: {qualifying_bid: "400.00"}}),
    ];
    const before = JSON.stringify(lots);
    const navigation = houseNavigationPage(lots, view);
    const {context} = navigation;
    navigation.initialize("qualifying", {hide_attributed: "1"});
    assert.equal(context.galleryFilter, "qualifying");
    assert.deepEqual(context.galleryGrid.children.map(card => card.id), view === "oliver" ? [2] : [1, 2]);
    const galleryUrl = context.window.location.href;
    assert.equal(new URL(galleryUrl).searchParams.get("filter"), "qualifying");
    assert.equal(new URL(navigation.monthLinks[0].href).searchParams.get("filter"), "qualifying");
    context.run("openResearchWorkspace()");
    assert.equal(new URL(context.window.location.href).searchParams.has("filter"), false);
    navigation.restore(galleryUrl);
    assert.equal(context.galleryFilter, "qualifying");
    assert.equal(context.galleryHideAttributed, true);
    assert.deepEqual(context.galleryGrid.children.map(card => card.id), view === "oliver" ? [2] : [1, 2]);
    assert.equal(context.restoringHistory, false);
    assert.equal(navigation.pushes(), 1);
    context.data[dayB] = [lot(5, "Phillips", true, {saved_bid_board: {qualifying_bid: null, qualifies: true}})];
    context.selectedDay = dayB;
    context.run("renderGalleryCatalog(); updateCalendarLocation()");
    assert.equal(context.galleryFilter, "qualifying");
    assert.equal(context.galleryResults.textContent, "Matching filters: 0 of 1 day lots · 0 cards shown");
    assert.match(context.galleryGrid.children[0].textContent, /After & Attributed/);
    context.galleryAttributionToggle.click();
    assert.match(context.galleryGrid.children[0].textContent, /Max Bid/i);
    assert.equal(context.galleryMore.hidden, true);
    assert.equal(new URL(context.window.location.href).searchParams.get("filter"), "qualifying");
    context.galleryFilters.children.find(button => button.dataset.galleryFilter === "bidboards").click();
    assert.deepEqual(context.galleryGrid.children.map(card => card.id), [5], "All Bid Boards still includes no-qualifying results");
    assert.equal(JSON.stringify(lots), before);
  });
}

test("qualifying membership refreshes after publisher mutations without replacing controls for preference-only saves", () => {
  const retained = [{id: 10, saved_bid_board: {qualifying_bid: null, qualifies: true}}];
  const context = page({
    [dayA]: [lot(1, "Phillips", true, {saved_bid_board: {qualifying_bid: null}, retained_saved_work: retained}),
      lot(2, "Phillips", true, {saved_bid_board: null})],
    [dayB]: [lot(3, "Phillips", true, {saved_bid_board: null})],
  }, "catalog");
  const listeners = new Map();
  context.window.addEventListener = (name, callback) => listeners.set(name, callback);
  vm.runInContext(between('  const savedBoardMembership =', '  const auctionCalendar ='), context);
  const emit = (lotId, savedBoard) => listeners.get("archive-bid-board-saved")({detail: {lotId, savedBoard}});
  const count = () => context.galleryFilters.children.find(button => button.dataset.galleryFilter === "qualifying").children[1].textContent;
  const ids = () => context.galleryGrid.children.filter(card => card.id !== undefined).map(card => card.id);
  context.galleryFilter = "qualifying";
  context.run("renderGalleryFilters(); renderGalleryCards()");
  assert.equal(count(), "0");
  const qualified = {qualifying_bid: "300.00", qualifies: false, include_in_email: false};
  context.data[dayA][0].saved_bid_board = qualified;
  emit(1, qualified);
  assert.equal(count(), "1");
  assert.deepEqual(ids(), [1]);
  const cards = context.galleryGrid.children, controls = context.galleryFilters.children;
  const preferenceOnly = {...qualified, qualifying_bid: "400.00", include_in_email: true};
  context.data[dayA][0].saved_bid_board = preferenceOnly;
  emit("1", preferenceOnly);
  assert.equal(context.galleryGrid.children, cards);
  assert.equal(context.galleryFilters.children, controls, "valid-to-valid and preference changes preserve focused controls");
  retained[0].saved_bid_board = qualified;
  emit(10, qualified);
  assert.equal(count(), "1", "two qualifying saved sources count once");
  const noQualifying = {qualifying_bid: null, qualifies: true};
  context.data[dayA][0].saved_bid_board = noQualifying;
  emit(1, noQualifying);
  assert.deepEqual(ids(), [1], "the retained board still makes the canonical card qualify");
  retained[0].saved_bid_board = noQualifying;
  emit(10, noQualifying);
  assert.equal(count(), "0");
  assert.deepEqual(ids(), []);
  context.data[dayB][0].saved_bid_board = qualified;
  emit(3, qualified);
  assert.equal(count(), "0", "another date cannot enter the selected day");
  context.data[dayA][1].saved_bid_board = qualified;
  emit(2, qualified);
  assert.deepEqual(ids(), [2]);
  context.data[dayA][1].saved_bid_board = null;
  emit(2, null);
  assert.equal(count(), "0");
  assert.deepEqual(ids(), []);
});

test("qualifying selection survives actual day navigation and both gallery scopes", () => {
  const navigation = houseNavigationPage([
    lot(1, "Phillips", true, {saved_bid_board: {qualifying_bid: "100.00"}}),
    lot(2, "Other", false, {saved_bid_board: {qualifying_bid: "200.00"}}),
  ], "catalog");
  const {context} = navigation;
  context.data[dayB] = [lot(3, "Phillips", true, {saved_bid_board: {qualifying_bid: null}}),
    lot(4, "Other", false, {saved_bid_board: {qualifying_bid: "400.00", qualifies: false}}),
    lot(5, "Phillips", true, {saved_bid_board: {qualifying_bid: "500.00"}})];
  const before = JSON.stringify(context.data);
  for (const name of ["title", "list", "lotBrowserLaunch", "researchLaunch"]) context[name] = new Element();
  Object.assign(context, {sidebarRenderedDay: "", researchRenderedKey: "", researchDaySelection: new Map(),
    renderDaySales() {}, renderSidebarLots() {}});
  vm.runInContext(declaration("showDay"), context);
  navigation.initialize("qualifying");
  context.galleryVisibleCount = 72;
  context.run(`showDay("${dayB}")`);
  assert.equal(context.selectedDay, dayB);
  assert.equal(context.galleryFilter, "qualifying");
  assert.deepEqual(context.galleryGrid.children.map(card => card.id), [4, 5]);
  assert.equal(new URL(context.window.location.href).searchParams.get("filter"), "qualifying");
  context.run('setCalendarView("oliver")');
  assert.equal(context.galleryFilter, "qualifying");
  assert.deepEqual(context.galleryGrid.children.map(card => card.id), [5]);
  context.run('setCalendarView("catalog")');
  assert.equal(context.galleryFilter, "qualifying");
  assert.deepEqual(context.galleryGrid.children.map(card => card.id), [4, 5]);
  context.run(`showDay("${dayA}")`);
  assert.deepEqual(context.galleryGrid.children.map(card => card.id), [1, 2]);
  assert.equal(JSON.stringify(context.data), before);
});
