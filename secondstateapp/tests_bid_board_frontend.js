// Run with node --test. Exercise the public board views against the server contract.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {test} = require("node:test");

class Element {
  constructor(tagName = "div") {
    this.tagName = tagName;
    this.children = [];
    this.attributes = {};
    this.events = {};
    this.dataset = {};
    this.className = "";
    this.value = "";
    this.disabled = false;
    this.classList = {
      contains: name => this.className.split(/\s+/).includes(name),
      add: (...names) => {this.className = [...new Set([...this.className.split(/\s+/).filter(Boolean), ...names])].join(" ");},
      remove: (...names) => {this.className = this.className.split(/\s+/).filter(name => !names.includes(name)).join(" ");},
      toggle: (name, enabled) => enabled ? this.classList.add(name) : this.classList.remove(name),
    };
  }
  set textContent(value) {this.text = String(value); this.children = [];}
  get textContent() {return (this.text || "") + this.children.map(node => node.textContent).join(" ");}
  get childElementCount() {return this.children.length;}
  append(...nodes) {nodes.forEach(node => {node.parentElement = this; this.children.push(node);});}
  appendChild(node) {this.append(node); return node;}
  contains(node) {return node === this || this.children.some(child => child.contains(node));}
  prepend(...nodes) {nodes.forEach(node => {node.parentElement = this;}); this.children.unshift(...nodes);}
  replaceChildren(...nodes) {this.children = []; this.text = ""; this.append(...nodes);}
  setAttribute(name, value) {this.attributes[name] = String(value);}
  removeAttribute(name) {delete this.attributes[name];}
  addEventListener(name, handler) {(this.events[name] ||= []).push(handler);}
  async dispatch(name, event = {}) {for (const handler of this.events[name] || []) await handler({target: this, ...event});}
  querySelectorAll(selector) {return descendants(this).filter(node => selector.startsWith(".") ? node.classList.contains(selector.slice(1)) : node.tagName === selector);}
  querySelector(selector) {return this.querySelectorAll(selector)[0] || null;}
  closest() {return null;}
  checkValidity() {return true;}
  focus() {}
  showModal() {this.open = true;}
}
const descendants = node => node.children.flatMap(child => [child, ...descendants(child)]);

const detail = {
  bid: "300.00", case_key: "working", all_in_acquisition: "300.00", gross_resale_hammer: "1000.00",
  net_resale_proceeds: "1000.00", net_profit: "700.00", return_on_cost_pct: "233.33", profit_on_gross_pct: "70.00",
  buyer_premium: "0.00", purchase_tax: "0.00", purchase_tax_basis_amount: "300.00", selling_commission: "0.00", break_even_resale: "300.00",
  qualifies: true, profit_500: true, profit_1000: false,
  one_more_bid: {available: false, bid: null, additional_all_in_cost: null, profit_reduction: null, reason: "Bid rules above $300.00 are unknown."},
};
function board(overrides = {}) {
  return {
    assumptions: {starting_hammer: "100.00", starting_basis: "opening", increment_mode: "tiers", fixed_increment: "100.00", tiers: [{up_to: "300.00", increment: "100.00"}],
      minimum_profit: "100.00", minimum_return_pct: "10.00", buyer_premium_pct: "0.00", purchase_tax_pct: "0.00", purchase_tax_basis: "hammer_premium",
      acquisition_costs: "0.00", selling_commission_pct: "0.00", selling_costs: "0.00", downside_factor: "0.80", upside_factor: "1.20", resale_overrides: {working: "1000.00"}},
    cases: [{key: "working", resale_hammer: "1000.00", origin: "manual", basis: "Manual override"}],
    coverage_limit: "300.00", notices: ["Known bid tiers end at $300.00; higher bids are not evaluated."],
    shortlist: [{case_key: "working", label: "Working highest supported bid", bid: "300.00", coverage_limited: true, reason: "Higher bid rules are unknown.", detail}],
    selected_bid: "300.00", selected_case: "working", detail,
    rows: [{bid: "300.00", all_in_acquisition: "300.00", cells: [detail]}],
    pagination: {page: 0, page_count: 1, has_next: false},
    profit_targets: [{minimum_profit: "100.00", ceilings: {working: "300.00"}, coverage_limited: {working: true}}],
    ...overrides,
  };
}

function environment(payload) {
  const document = new Element("document");
  document.body = new Element("body"); document.append(document.body);
  document.createElement = tag => new Element(tag);
  const requests = [];
  const storage = new Map();
  const context = vm.createContext({
    document, URL, URLSearchParams, AbortController, setTimeout, clearTimeout,
    sessionStorage: {getItem: key => storage.get(key) || null, setItem: (key, value) => storage.set(key, value), removeItem: key => storage.delete(key)},
    window: {location: {href: "https://example.test/calendar/"}, history: {replaceState() {}}, addEventListener() {}, dispatchEvent() {}},
    CustomEvent: class {constructor(type, options) {this.type = type; Object.assign(this, options);}},
    fetch: async (url, options) => {requests.push({url, options}); return {ok: true, json: async () => payload};},
  });
  for (const file of ["archive_bid_board.js", "saved_bid_board.js", "calendar_research_images.js"]) vm.runInContext(fs.readFileSync(path.join(__dirname, "static/secondstateapp", file), "utf8"), context);
  const root = new Element(); document.body.append(root);
  return {context, root, requests};
}
async function mount(data) {
  const page = environment({ok: true, analysis: data});
  const view = page.context.window.ArchiveBidBoard.mount(page.root, {lot: {id: 1, bid_board_url: "/board/"}, getEvidence: async () => ({selected_ids: []})});
  await view.refresh();
  return page;
}

test("three-decimal tax is valid input and displays exactly in live and saved Boards", async () => {
  const data = board();
  data.assumptions.purchase_tax_pct = "8.875";
  const live = await mount(data);
  const tax = descendants(live.root).find(node => node.name === "purchase_tax_pct");
  assert.equal(tax.step, "0.001");
  assert.equal(tax.value, "8.875");
  assert.equal(descendants(live.root).find(node => node.name === "acquisition_costs").step, "0.01");
  assert.equal(descendants(live.root).find(node => node.name === "minimum_return_pct").step, "0.01");
  assert.match(live.root.textContent, /8\.875% tax on hammer \+ premium/);
  const {context} = environment({ok: true, board: {analysis: data, assumptions: data.assumptions, summary: {qualifying_bid: "300.00", qualifies: true, detail}}});
  await context.window.SavedBidBoard.open({id: 1, title: "Example", saved_bid_board_url: "/saved/"});
  assert.match(context.document.body.textContent, /8\.875%/);
  assert.doesNotMatch(context.document.body.textContent, /8\.88%/);
});

test("finite coverage labels the supported ceiling and stops next-bid arithmetic", async () => {
  const {root} = await mount(board());
  assert.match(root.textContent, /Known bid tiers end at \$300\.00/);
  assert.match(root.textContent, /Working highest supported bid/);
  assert.match(root.textContent, /Higher bid rules are unknown/);
  assert.match(root.textContent, /At known tier limit/);
  assert.match(root.textContent, /Bid rules above \$300\.00 are unknown/);
  assert.doesNotMatch(root.textContent, /Next bid Unavailable|Unavailable more acquisition/);
  assert.equal(root.querySelectorAll("button").find(node => node.textContent === "One more bid →").disabled, true);
  assert.equal(root.querySelectorAll("button").find(node => node.textContent === "Later bids →").disabled, true);
});

test("a finite ladder with no supported next bid keeps the save control available", async () => {
  const {root, requests} = await mount(board({rows: [], selected_bid: null, detail: null, shortlist: [], empty_reason: "The next bid is outside the known tier limits."}));
  assert.match(root.textContent, /The next bid is outside the known tier limits/);
  assert.match(root.textContent, /No supported bid is available from this starting hammer/);
  assert.doesNotMatch(root.textContent, /Opening hammer is available as the first bid/);
  assert.equal(root.querySelectorAll("button").find(node => node.textContent === "Save Bid Board").disabled, false);
  assert.equal(JSON.parse(requests[1].options.body).selected_bid, null);
  assert.equal(root.querySelectorAll("button").some(node => node.textContent === "One more bid →"), false);
});

test("open-ended schedules retain the next-bid comparison without a coverage cap", async () => {
  const {root} = await mount(board({coverage_limit: null, notices: [],
    shortlist: [{case_key: "working", label: "Working-case ceiling", bid: "300.00", detail}],
    profit_targets: [{minimum_profit: "100.00", ceilings: {working: "300.00"}}],
    detail: {...detail, one_more_bid: {available: true, bid: "400.00", additional_all_in_cost: "100.00", profit_reduction: "100.00"}},
  }));
  assert.match(root.textContent, /Next bid \$400\.00: \$100\.00 more acquisition cost \/ \$100\.00 less profit/);
  assert.doesNotMatch(root.textContent, /At known tier limit|Higher bid rules are unknown/);
  assert.equal(root.querySelectorAll("button").find(node => node.textContent === "One more bid →").disabled, false);
});

test("saved catalog summary identifies a coverage-capped qualifying bid", () => {
  const {root, context} = environment({});
  const summary = {qualifying_bid: "300.00", qualifying_coverage_limited: true, qualifies: true};
  context.window.SavedBidBoard.mountSummary(root, {lot: {id: 1, title: "Example", saved_bid_board: summary}});
  assert.match(root.textContent, /Qualifying Bid: \$300\.00/);
  assert.match(root.textContent, /At known tier limit; higher bids not evaluated/);
  root.updateSavedBoard({...summary, qualifying_coverage_limited: false});
  assert.doesNotMatch(root.textContent, /At known tier limit/);
});

test("MAX BID and researched house ranges stay distinct and open the corresponding report entries", () => {
  const {root, context} = environment({});
  const report = {report_url: "/calendar/lots/1/resale-report/", venues: [
    {house: "First house", low_usd: "1000.00", high_usd: "1200.00"},
    {house: "Second house", low_usd: "900", high_usd: "1100"},
  ]};
  const lot = {id: 1, title: "Print", max_bid_label: true, resale_research: report};
  context.window.SavedBidBoard.mountSummary(root, {lot});
  assert.match(root.textContent, /MAX BID No saved board/);
  assert.doesNotMatch(root.textContent, /Delete Bid Board/);
  assert.deepEqual(root.querySelectorAll(".sb-venue-row").map(node => node.href), [report.report_url + "#venue-1", report.report_url + "#venue-2"]);
  assert.match(root.textContent, /First house \$1,000–\$1,200/);
  assert.equal(root.querySelector(".sb-report-link").href, report.report_url);
  lot.saved_bid_board = {qualifying_bid: "275.50", selected_bid: "150", qualifying_coverage_limited: true};
  root.updateSavedBoard(lot.saved_bid_board);
  assert.match(root.textContent, /MAX BID \$275\.50/);
  assert.match(root.textContent, /At known tier limit/);
  assert.doesNotMatch(root.textContent, /Qualifying Bid:/);
});

test("saved viewer preserves finite coverage and supported-bid labels", async () => {
  const data = board();
  const summary = {qualifying_bid: "300.00", qualifying_coverage_limited: true, selected_case: "working", selected_bid: "300.00", qualifies: true, detail};
  const {context} = environment({ok: true, board: {analysis: data, assumptions: data.assumptions, summary}});
  await context.window.SavedBidBoard.open({id: 1, title: "Example", saved_bid_board_url: "/saved/"});
  const text = context.document.body.textContent;
  assert.match(text, /highest supported bid at the known tier limit; higher bids not evaluated/);
  assert.match(text, /Working highest supported bid/);
  assert.match(text, /Higher bid rules are unknown/);
  assert.doesNotMatch(text, /highest saved bid meeting both minimums/);
});

test("saved sales show each record's own photo, safe sale link, lot number and hammer without refreshing research", async () => {
  const api = "https://api.liveart.ai/v1/lots?id=65&limit=1";
  const live = {provider: "LiveArt", title: "Print", provider_url: api, lot_number: "168", hammer_usd: "8000.00",
    auction_house: "Phillips", sale_date: "2023-10-25", image_url: "https://images.liveart.ai/print.jpg"};
  const records = [
    {...live, lot_url: "https://auction.example/lot/168", sale_url: "https://auction.example/sale/36"},
    {...live, lot_url: "javascript:alert(1)", sale_url: "https://auction.example/sale/36"},
    {provider: "Auction archive", provider_url: "https://archive.example/print/97"},
    {provider: "Artprice", source_url: "https://www.artprice.com/visual-search/lot/12", image_url: "/calendar/artprice-images/" + "a".repeat(64) + ".jpg"},
    {provider: "LiveArt", provider_url: api},
    {title: "<img src=unsafe>", provider_url: "https://user:secret@auction.example/lot", source_url: "data:text/html,x",
      lot_url: "file:///local", sale_url: "//example.org/", image_url: "blob:untrusted"},
  ];
  const before = JSON.stringify(records);
  const {context, requests} = environment({ok: true, board: {analysis: board(), evidence_snapshot: {selected_records: records}}});
  await context.window.SavedBidBoard.open({id: 1, title: "Example", saved_bid_board_url: "/saved/"});
  const list = context.document.body.querySelector(".sb-evidence-list");
  const rows = list.querySelectorAll("li");
  assert.match(list.parentElement.textContent, /Saved comparable sales \(6\)/);
  assert.match(rows[0].textContent, /Phillips · 2023-10-25 · Lot 168/);
  assert.match(rows[0].textContent, /\$8,000\.00 USD hammer/);
  assert.deepEqual(list.querySelectorAll("a").map(a => a.href),
    [records[0].lot_url, records[1].sale_url, records[2].provider_url, records[3].source_url, api]);
  for (const link of list.querySelectorAll("a")) {
    assert.equal(link.target, "_blank");
    assert.equal(link.rel, "noopener noreferrer");
  }
  assert.match(rows[4].textContent, /LiveArt API record/);
  assert.equal(rows[0].querySelector("img").src, live.image_url);
  assert.equal(rows[3].querySelector("img").src, records[3].image_url);
  await rows[3].querySelector("button").dispatch("click");
  assert.equal(rows[3].querySelector("dialog").querySelector("img").src, records[3].image_url);
  assert.match(rows[5].textContent, /Image unavailable/);
  assert.equal(rows[5].querySelector("img"), null);
  assert.equal(JSON.stringify(records), before);
  assert.deepEqual(requests.map(r => r.url), ["/saved/"]);
});

test("expanding saved sales looks up only Artprice photos once and keeps the exact sale when a file is missing", async () => {
  const sale = {provider: "Artprice", title: "Print", image_url: "https://imgprivate2.artprice.com/lots/1/xl"};
  const records = [{...sale, provider_id: "11"}, {...sale, provider_id: "22"}, {provider: "LiveArt", provider_id: "22"}];
  const {context, requests} = environment({ok: true, board: {analysis: board(), evidence_snapshot: {selected_records: records}}});
  const file = new Blob(["photo"]);
  const reads = [];
  context.window.ArtpricePhotoFolder = {async matchSales(selected, signal) {
    reads.push({selected, signal});
    return new Map([["22", file]]);
  }};
  await context.window.SavedBidBoard.open({id: 1, title: "Example", saved_bid_board_url: "/saved/"});
  const list = context.document.body.querySelector(".sb-evidence-list"), section = list.parentElement;
  assert.equal(reads.length, 0);
  for (const open of [true, false, true]) {
    section.open = open;
    await section.dispatch("toggle");
  }
  assert.equal(reads.length, 1);
  assert.deepEqual([...reads[0].selected], records.slice(0, 2));
  assert.equal(reads[0].signal, requests[0].options.signal);
  const images = list.querySelectorAll("img");
  assert.equal(images.length, 2);
  assert.equal(images[0].src, sale.image_url);
  assert.match(images[1].src, /^blob:/);
  URL.revokeObjectURL(images[1].src);
});

test("saved viewer explains an exhausted finite range without asking for existing inputs", async () => {
  const data = board({rows: [], shortlist: [], selected_bid: null, detail: null, empty_reason: "No available bid remains within the provided bid rules."});
  const {context} = environment({ok: true, board: {analysis: data, assumptions: data.assumptions, summary: {qualifying_bid: null, qualifies: null}}});
  await context.window.SavedBidBoard.open({id: 1, title: "Example", saved_bid_board_url: "/saved/"});
  assert.match(context.document.body.textContent, /No available bid remains within the provided bid rules/);
  assert.doesNotMatch(context.document.body.textContent, /Save a starting hammer and resale case/);
});

test("live and saved Boards count auction archive evidence separately from LiveArt", async () => {
  const data = board({source_summary: {artprice_included_count: 0, liveart_selected_count: 2, archive_selected_count: 1, combined_comp_count: 3}});
  const live = await mount(data);
  assert.match(live.root.textContent, /2 LiveArt \+ 1 auction archive · 3 unique sales used/);
  const {context} = environment({ok: true, board: {analysis: data, assumptions: data.assumptions, summary: {qualifying_bid: "300.00", qualifies: true, detail}}});
  await context.window.SavedBidBoard.open({id: 1, title: "Example", saved_bid_board_url: "/saved/"});
  assert.match(context.document.body.textContent, /2 LiveArt \+ 1 auction archive · 3 unique sales used/);
});

function fiveCaseBoard() {
  const cases = [
    {key: "conservative", label: "Conservative", resale_hammer: "1040.00", origin: "evidence"},
    {key: "working", label: "Working case", resale_hammer: "2200.00", origin: "evidence"},
    {key: "upside_one_third", label: "Upside ⅓", resale_hammer: "4766.67", origin: "interpolated", basis: "One-third between working and optimistic resale assumptions."},
    {key: "upside_two_thirds", label: "Upside ⅔", resale_hammer: "7333.33", origin: "interpolated", basis: "Two-thirds between working and optimistic resale assumptions."},
    {key: "optimistic", label: "Optimistic", resale_hammer: "9900.00", origin: "evidence"},
  ];
  const cells = cases.map(c => ({...detail, bid: "2600.00", case_key: c.key, gross_resale_hammer: c.resale_hammer, all_in_acquisition: "3450.00"}));
  return board({
    cases, rows: [{bid: "2600.00", all_in_acquisition: "3450.00", cells}],
    shortlist: cases.map((c, index) => ({case_key: c.key, label: `${c.label} ceiling`, bid: "2600.00", detail: cells[index]})),
    selected_bid: "2600.00", selected_case: "upside_one_third", detail: cells[2],
    profit_targets: [{minimum_profit: "100.00", ceilings: Object.fromEntries(cases.map(c => [c.key, "2600.00"]))}],
  });
}

test("five cases render in order and intermediate cells remain selectable without new override inputs", async () => {
  const data = fiveCaseBoard();
  const {root, requests} = await mount(data);
  const grid = root.querySelector(".ab-grid"), rows = grid.querySelectorAll("tr");
  assert.equal(rows[0].children.length, 7);
  assert.equal(rows[1].children.length, 7);
  assert.deepEqual(rows[0].children.slice(2).map((th, index) => th.textContent.startsWith(data.cases[index].label)), [true, true, true, true, true]);
  assert.match(rows[0].children[4].textContent, /Resale \$4,766\.67.*Interpolated assumption/);
  assert.match(rows[0].children[5].textContent, /Resale \$7,333\.33.*Interpolated assumption/);
  assert.equal(grid.classList.contains("ab-expanded-cases"), true);
  assert.equal(root.querySelector(".ab-targets").querySelector("tr").children.length, 6);
  assert.equal(root.querySelector(".ab-shortlist").children.length, 5);
  assert.equal(root.querySelector(".ab-resale-fields").querySelectorAll("input").length, 3);
  assert.match(root.querySelector(".ab-detail").textContent, /hammer · Upside ⅓/);
  const intermediate = root.querySelectorAll(".ab-cell").find(cell => cell.dataset.caseKey === "upside_two_thirds");
  assert.match(intermediate.attributes["aria-label"], /Upside ⅔/);
  await intermediate.dispatch("click");
  await new Promise(resolve => setImmediate(resolve));
  const request = JSON.parse(requests.at(-1).options.body);
  assert.equal(request.selected_case, "upside_two_thirds");
  assert.equal(request.selected_bid, "2600.00");
  assert.deepEqual(Object.keys(request.assumptions.resale_overrides), ["conservative", "working", "optimistic"]);
});

test("choosing an intermediate case preserves the grid's horizontal scroll after recalculation", async () => {
  const {root} = await mount(fiveCaseBoard());
  const previousWrap = root.querySelector(".ab-grid").parentElement;
  previousWrap.scrollLeft = 480;
  const intermediate = root.querySelectorAll(".ab-cell").find(cell => cell.dataset.caseKey === "upside_two_thirds");
  await intermediate.dispatch("click");
  await new Promise(resolve => setImmediate(resolve));
  const refreshedWrap = root.querySelector(".ab-grid").parentElement;
  assert.notEqual(refreshedWrap, previousWrap);
  assert.equal(refreshedWrap.scrollLeft, 480);
});

test("saved five-case snapshots show intermediate labels, values and the saved selected cell", async () => {
  const data = fiveCaseBoard();
  const summary = {qualifying_bid: "2600.00", selected_bid: "2600.00", selected_case: "upside_one_third", qualifies: true, detail: data.detail};
  const {context} = environment({ok: true, board: {analysis: data, assumptions: data.assumptions, summary}});
  await context.window.SavedBidBoard.open({id: 1, title: "Example", saved_bid_board_url: "/saved/"});
  const grid = context.document.body.querySelector(".ab-grid"), rows = grid.querySelectorAll("tr");
  assert.equal(rows[0].children.length, 7);
  assert.equal(rows[1].children.length, 7);
  assert.match(rows[0].children[4].textContent, /Upside ⅓.*Resale \$4,766\.67/);
  assert.match(rows[0].children[5].textContent, /Upside ⅔.*Resale \$7,333\.33/);
  assert.match(context.document.body.querySelector(".sb-saved-selection").textContent, /Upside ⅓/);
  assert.match(rows[1].children[4].textContent, /Selected/);
  assert.equal(rows[1].children[4].classList.contains("sb-selected-cell"), true);
  assert.doesNotMatch(context.document.body.textContent, /undefined/);
});

test("existing three-case saved snapshots keep their original three scenario columns", async () => {
  const source = fiveCaseBoard(), keys = ["conservative", "working", "optimistic"];
  const data = {...source, cases: source.cases.filter(c => keys.includes(c.key)),
    rows: source.rows.map(row => ({...row, cells: row.cells.filter(cell => keys.includes(cell.case_key))})),
    shortlist: source.shortlist.filter(pick => keys.includes(pick.case_key)), selected_case: "working"};
  const {context} = environment({ok: true, board: {analysis: data, assumptions: data.assumptions,
    summary: {qualifying_bid: "2600.00", selected_bid: "2600.00", selected_case: "working", qualifies: true}}});
  await context.window.SavedBidBoard.open({id: 1, title: "Existing board", saved_bid_board_url: "/saved/"});
  const grid = context.document.body.querySelector(".ab-grid"), rows = grid.querySelectorAll("tr");
  assert.equal(rows[0].children.length, 5);
  assert.equal(rows[1].children.length, 5);
  assert.equal(grid.classList.contains("ab-expanded-cases"), false);
  assert.doesNotMatch(grid.textContent, /Upside ⅓|Upside ⅔/);
});

const calendarTemplate = fs.readFileSync(path.join(__dirname, "../templates/calendar/calendar.html"), "utf8");
function calendarBlock(startMarker, endMarker) {
  const start = calendarTemplate.indexOf(startMarker);
  const end = calendarTemplate.indexOf(endMarker, start);
  assert.ok(start >= 0 && end > start, `Missing Calendar block: ${startMarker}`);
  return calendarTemplate.slice(start, end);
}

function retainedBoard(id, source, qualifyingBid) {
  return {id, source, title: `${source} saved title`, artist: "Sonia Delaunay", auction_house: "Forum Auctions", lot_number: "126",
    research_url: `/calendar/?view=research&lot=${id}`, saved_bid_board_url: `/calendar/lots/${id}/saved-bid-board/`,
    bid_board_email_url: `/calendar/lots/${id}/bid-board-email/`,
    saved_bid_board: {qualifying_bid: qualifyingBid, qualifies: true, include_in_email: source === "Drouot"}};
}

function renderRetained(page, lot) {
  Object.assign(page.context, {retainedLot: lot, retainedRoot: page.root, csrfToken: "retained-csrf", inOliverScope: () => false,
    galleryResearchUrl: work => `/calendar/?view=research&lot=${work.id}`,
    appendText(parent, tag, className, textContent) {
      return parent.appendChild(Object.assign(new Element(tag), {className, textContent}));
    }});
  vm.runInContext(calendarBlock("  const externalLink =", "  const appendArtistLabel =")
    + calendarBlock("  const appendRetainedSavedWork =", "  const galleryCard =")
    + "appendLotControls(retainedRoot, retainedLot);", page.context);
}

for (const openIndex of [0, 1]) {
  test(`retained board ${openIndex + 1} is displayed on the canonical card and opens its original saved snapshot`, async () => {
    const retained = [retainedBoard(10, "Drouot", "300.00"), retainedBoard(11, "Invaluable", "500.00")];
    const lot = {id: 123, title: "Humanité", retained_saved_work: retained};
    const before = JSON.stringify(lot);
    const page = environment({ok: true, board: {analysis: board(), summary: retained[openIndex].saved_bid_board}});
    renderRetained(page, lot);
    const summaries = page.root.querySelectorAll(".sb-catalog-summary");
    assert.equal(summaries.length, 2);
    assert.deepEqual(summaries.map(node => node.hidden), [false, false]);
    assert.match(summaries[0].textContent, /Qualifying Bid: \$300\.00/);
    assert.match(summaries[1].textContent, /Qualifying Bid: \$500\.00/);
    assert.deepEqual(summaries.map(node => node.querySelector("input").checked), [true, false]);
    assert.deepEqual(page.root.querySelectorAll("a").map(node => node.href), retained.map(work => work.research_url));
    assert.equal(JSON.stringify(lot), before, "displaying saved boards must not change saved state");
    const button = summaries[openIndex].querySelector(".sb-view-button");
    assert.equal(button.textContent, "See Bid Board");
    assert.equal(button.dataset.savedBoardOpenLotId, String(retained[openIndex].id));
    await button.dispatch("click");
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(page.requests.length, 1);
    assert.equal(page.requests[0].url, retained[openIndex].saved_bid_board_url);
    assert.equal(page.requests[0].options.method, undefined, "opening a saved board is read-only");
    assert.match(page.context.document.body.querySelector(".sb-dialog").textContent,
      new RegExp(retained[openIndex].title));
  });
}

test("retained research does not repeat its own board and keeps other retained boards visible", () => {
  const retained = [retainedBoard(10, "Drouot", "300.00"), retainedBoard(11, "Invaluable", "500.00")];
  const page = environment({});
  renderRetained(page, {...retained[0], retained_saved_work: retained});
  assert.deepEqual(page.root.querySelectorAll(".sb-catalog-summary").map(node => node.dataset.savedBidBoardLotId), ["10", "11"]);
  assert.equal(page.root.querySelectorAll("a").length, 1, "the other original research link remains accessible beside the current listing board");
});

test("a saved-board deep link restores a retained snapshot with its original owner", () => {
  const retained = retainedBoard(11, "Invaluable", "500.00");
  const opened = [];
  const context = vm.createContext({
    initialParams: new URLSearchParams("saved_bid_board=11"), csrfToken: "test-csrf", inOliverScope: () => true,
    data: {"2026-11-18": []}, startingDay: "2026-11-18", loadCurrencyPrices() {},
    dayLots: () => [{id: 123, retained_saved_work: [retained]}],
    window: {SavedBidBoard: {open: (lot, options) => opened.push({lot, options})}},
  });
  vm.runInContext(calendarBlock("  const requestedSavedBoard =", "\n})();"), context);
  assert.equal(opened.length, 1);
  assert.equal(opened[0].lot, retained);
  assert.equal(opened[0].options.oliver, true);
  assert.equal(opened[0].lot.saved_bid_board_url, "/calendar/lots/11/saved-bid-board/");
});
