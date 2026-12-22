const assert = require("node:assert/strict");
const {setImmediate: completeRequests} = require("node:timers/promises");
const {test} = require("node:test");
const {createRandomLotsGallery} = require("./static/secondstateapp/calendar_random_lots.js");
const CalendarCurrency = require("./static/secondstateapp/calendar_currency.js");

function gallery(search, fetchPage, options, initialState) {
  const elements = new Map();
  function createElement(tagName) {
    const node = new EventTarget();
    return Object.assign(node, {
      tagName, value: "",
      dataset: {},
      children: [],
      classList: {toggle() {}},
      setAttribute(name, value) { this[name] = value; },
      removeAttribute(name) { delete this[name]; },
      replaceChildren(...children) { this.children = children; },
      append(...children) { this.children.push(...children); },
      contains(target) { return this === target || this.children.some(child => child?.contains?.(target)); },
      focus() { this.focused = true; document.activeElement = this; },
    });
  }
  function element(id) {
    if (!elements.has(id)) {
      const node = createElement();
      node.hidden = true;
      elements.set(id, node);
    }
    return elements.get(id);
  }
  const document = {getElementById: element, createElement, activeElement: null};
  element("random-lots-panel").dataset.url = "/calendar/random-lots/";
  element("random-lots-panel").dataset.limitedMax = "25";
  element("random-lots-panel").dataset.feedbackUrl = "/calendar/discoveries/feedback/";
  element("random-lots-panel").dataset.trackArtistUrl = "/calendar/discoveries/track-artist/";
  element("calendar-csrf-token").dataset.token = "calendar-token";
  const location = new URL("/calendar/?" + search, "https://secondstate.art");
  const reloads = [];
  location.reload = () => reloads.push(location.href);
  const navigate = (state, _title, url) => { history.state = state; location.href = url; };
  const history = {state: initialState, pushState: navigate, replaceState: navigate};
  const window = {location, history, fetch: fetchPage, CalendarCurrency};
  const prices = [];
  const controller = createRandomLotsGallery(document, window, lot => {
    if (!lot.discovery) return lot.id;
    const card = createElement("article");
    card.querySelector = selector => {
      assert.equal(selector, ".lot-controls");
      return {before: child => card.append(child)};
    };
    return card;
  },
    (_grid, lots, quotes) => prices.push({lots, quotes}), options);
  return {
    element, location, history, reloads, controller, prices, document,
    click: id => element(id).dispatchEvent(new Event("click")),
  };
}

function response(day, page, total = 25) {
  return {ok: true, json: async () => ({
    day, page, total, pages: Math.max(1, Math.ceil(total / 24)),
    lots: total ? [{id: page === 1 ? 31796 : 31342}] : [],
  })};
}

test("analyst recommendations are distinct from catalog signals and preserve sorting and history", async () => {
  const day = "2026-12-18";
  const g = gallery(`view=catalog&day=${day}&collection=random&collection_sort=artist&collection_page=3`, async url => ({
    ok: true, json: async () => ({
      day, page: Number(url.searchParams.get("page")), pages: 3, total: 55, day_total: 55, lots: [],
      focus_counts: {all: 55, picks: 24, priority: 1, curatorial: 4, market: 2, watch: 0},
    }),
  }), {days: [day, "2026-12-19"]});
  g.controller.syncView("catalog", day, 55);
  await completeRequests();
  assert.equal(g.element("discovery-analyst").hidden, false);
  assert.equal(g.element("discovery-recommendations").hidden, false);
  assert.equal(g.element("discovery-analyst-empty").hidden, true);
  assert.equal(g.element("discovery-picks-count").textContent, "24");
  for (const [key, total] of [["priority", "1"], ["curatorial", "4"], ["market", "2"], ["watch", "0"]]) {
    g.click("discovery-" + key);
    await completeRequests();
    assert.equal(g.element("discovery-" + key + "-count").textContent, total);
    assert.equal(g.element("discovery-" + key)["aria-pressed"], "true");
    assert.equal(g.element("discovery-picks")["aria-pressed"], "false");
    assert.equal(g.location.searchParams.get("collection_focus"), key);
    assert.equal(g.location.searchParams.get("collection_sort"), "artist");
    assert.equal(g.location.searchParams.has("collection_page"), false);
    assert.equal(new URL(g.element("discoveries-later").href).searchParams.get("collection_focus"), key);
  }
  g.click("discovery-all");
  assert.equal(g.location.searchParams.has("collection_focus"), false);
  g.location.searchParams.set("collection_focus", "priority");
  g.controller.syncView("catalog", day, 55);
  await completeRequests();
  assert.equal(g.element("discovery-priority")["aria-pressed"], "true");
  assert.match(g.element("discovery-guide").textContent, /researching/);
});

const review = {
  labels: ["priority", "watch"], reason: "<script>catalog wording</script>", cautions: "Confirm signature",
  sources: [
    {label: "<b>House</b>", url: "https://example.com/lot/1"},
    {label: "Bad", url: "javascript:bad()"}, {label: "Bad", url: "/local"},
    {label: "Bad", url: "https://spoof@example.com/"},
  ],
  feedback: "interesting", fingerprint: "abc", reviewed_at: "2026-12-19T03:45:00Z",
};

function feedbackGallery(discovery, post) {
  const day = "2026-12-18";
  const g = gallery(`view=catalog&day=${day}&collection=random`, async (url, options) => {
    if (options.method === "POST") return post(url, options);
    return {ok: true, json: async () => ({
      day, total: 1, page: 1, pages: 1, focus_counts: {all: 1, priority: 0, curatorial: 0, market: 0, watch: 0},
      lots: [{id: 11, title: "Untitled", discovery: {...discovery}}],
    })};
  });
  g.controller.syncView("catalog", day, 1);
  return g;
}

test("review labels, Pacific dates, cautions and public links render as safe text", async () => {
  const g = feedbackGallery(review);
  await completeRequests();
  const [note, feedback] = g.element("random-lots-grid").children[0].children;
  const [heading, reason, warning, sources] = note.children;
  assert.equal(heading.children[0].textContent, "Priority Research · Artists to Watch");
  assert.equal(heading.children[1].textContent, "Dec 18, 2026");
  assert.equal(reason.textContent, review.reason);
  assert.match(warning.textContent, /Confirm signature/);
  assert.equal(sources.children.length, 2);
  const link = sources.children[1];
  assert.equal(link.href, review.sources[0].url);
  assert.equal(link.rel, "noopener noreferrer");
  assert.equal(link.textContent, "<b>House</b> ↗");
  assert.equal(feedback.children[0]["aria-pressed"], "true");
});

test("analyst evidence describes a prewar exception without interpreting markup", async () => {
  const source = {...review.sources[0], object_evidence: {
    kind: "historical", year: 1923, observation: "<em>Unsigned</em> first issue.",
  }};
  const g = feedbackGallery({...review, sources: [source]});
  await completeRequests();
  const [note] = g.element("random-lots-grid").children[0].children;
  assert.equal(note.children[3].textContent, "Period impression (1923) — <em>Unsigned</em> first issue.");
});

test("unreviewed lots still save, replace and clear feedback with staff CSRF and lot identity", async () => {
  const calls = [];
  const g = feedbackGallery({feedback: "", fingerprint: "abc", reviewed_at: null}, (url, options) => {
    calls.push([url, options]);
    const {id, feedback, fingerprint} = JSON.parse(options.body);
    return {ok: true, json: async () => ({ok: true, id, feedback, fingerprint: fingerprint + "x"})};
  });
  await completeRequests();
  assert.equal(g.element("discovery-recommendations").hidden, true);
  assert.equal(g.element("discovery-analyst-empty").hidden, false);
  const card = g.element("random-lots-grid").children[0];
  assert.equal(card.children.length, 1);
  const [interesting, pass, track, message] = card.children[0].children;
  for (const [button, feedback] of [[interesting, "interesting"], [pass, "pass"], [track, "track"], [track, ""]]) {
    button.dispatchEvent(new Event("click"));
    assert.equal(button["aria-disabled"], "true");
    button.dispatchEvent(new Event("click"));
    await completeRequests();
    const [url, options] = calls.at(-1);
    assert.equal(url, "/calendar/discoveries/feedback/");
    assert.equal(options.credentials, "same-origin");
    assert.equal(options.headers["X-CSRFToken"], "calendar-token");
    assert.deepEqual(JSON.parse(options.body), {id: 11, feedback, fingerprint: "abc" + "x".repeat(calls.length - 1)});
    assert.equal(g.controller.lots[0].discovery.feedback, feedback);
    assert.equal(button["aria-disabled"], "false");
    assert.equal(button["aria-pressed"], String(Boolean(feedback)));
    if (feedback === "track") assert.match(message.textContent, /watchlist is unchanged/);
  }
  assert.equal(calls.length, 4);
  assert.match(message.textContent, /removed/);
});

test("feedback conflicts and failed responses preserve the saved decision", async () => {
  const responses = [{ok: false, status: 409}, {ok: true, json: async () => ({ok: true, id: 42, feedback: "pass"})}];
  const g = feedbackGallery(review, () => responses.shift());
  await completeRequests();
  const [interesting, pass, , message] = g.element("random-lots-grid").children[0].children[1].children;
  for (const error of [/Refresh/, /try again/]) {
    pass.dispatchEvent(new Event("click"));
    await completeRequests();
    assert.match(message.textContent, error);
    assert.equal(interesting["aria-pressed"], "true");
    assert.equal(pass["aria-pressed"], "false");
  }
});

test("only a safe server suggestion enables tracking, independently of staff feedback", async () => {
  for (const track_artist of ["", "  ", null, false]) {
    const g = feedbackGallery({...review, track_artist});
    await completeRequests();
    const controls = g.element("random-lots-grid").children[0].children[1].children;
    assert.deepEqual(controls.filter(item => item.tagName === "button").map(item => item.textContent),
      ["Interesting", "Pass", "Consider tracking artist"]);
  }
});

test("Artists to Watch explains the immediate Catalog move and feedback-only option", async () => {
  const g = feedbackGallery({...review, track_artist: "Émile Bernard"});
  g.click("discovery-watch");
  await completeRequests();
  const guide = g.element("discovery-guide").textContent;
  assert.match(guide, /“Track artist” immediately moves matching lots to Jeremy’s Catalog.*BULK-3A/);
  assert.match(guide, /“Consider tracking artist” saves feedback only/);
});

test("Track artist posts once with CSRF and refreshes the same selection with a one-time confirmation", async () => {
  const day = "2026-12-18";
  const artist = "Émile Bernard";
  const query = `view=catalog&day=${day}&collection=random&collection_sort=artist&collection_focus=watch&collection_artist=bernard`;
  const calls = [];
  let finish;
  const g = gallery(query, async (url, options) => {
    if (options.method === "POST") {
      calls.push({url, options});
      return new Promise(resolve => { finish = resolve; });
    }
    return {ok: true, json: async () => ({
      day, page: 1, pages: 1, total: 2, day_total: 3,
      lots: [11, 12].map(id => ({
        id, artist: "Attributed to Émile Bernard", discovery: {...review, feedback: "track", track_artist: artist},
      })),
    })};
  }, {}, {researchEntry: true});
  g.controller.syncView("catalog", day, 3);
  await completeRequests();
  const actions = () => g.element("random-lots-grid").children.map(card => card.children[1].children);
  const [, pass, consider, track] = actions()[0];
  assert.equal(consider["aria-pressed"], "true");
  assert.equal(track.textContent, "Track artist");
  assert.match(track.title, /BULK-3A saved search.*Matching lots move to Jeremy’s Catalog immediately/);
  assert.equal(track["aria-label"], "Track artist " + artist);
  assert.equal(track["aria-pressed"], undefined);
  track.dispatchEvent(new Event("click"));
  assert.equal(track.textContent, "Tracking…");
  assert.equal(track["aria-disabled"], "true");
  assert.equal(actions()[1][3]["aria-disabled"], "true");
  for (const button of [track, pass, actions()[1][3]]) button.dispatchEvent(new Event("click"));
  g.click("discovery-all");
  await completeRequests();
  assert.equal(actions()[0][3]["aria-disabled"], "true");
  actions()[0][3].dispatchEvent(new Event("click"));
  assert.equal(calls.length, 1);
  const [{url, options}] = calls;
  assert.equal(url, "/calendar/discoveries/track-artist/");
  assert.equal(options.credentials, "same-origin");
  assert.equal(options.headers["X-CSRFToken"], "calendar-token");
  assert.equal(options.headers["Content-Type"], "application/json");
  assert.deepEqual(JSON.parse(options.body), {lot_id: 11, artist});
  assert.deepEqual(g.reloads, []);
  const here = g.location.href;
  const savedName = "Émile BERNARD";
  finish({ok: true, json: async () => ({ok: true, artist: savedName, bulk: "BULK-3A", url: "https://www.invaluable.com/"})});
  await completeRequests();
  assert.deepEqual(g.reloads, [here]);
  assert.equal(g.controller.lots[0].discovery.feedback, "track");
  // Both matching lots moved to the Catalog. A different artist remains on this day.
  const refreshed = gallery(g.location.search.slice(1), async () => ({
    ok: true, json: async () => ({day, page: 1, pages: 1, total: 0, day_total: 1, lots: []}),
  }), {}, g.history.state);
  refreshed.controller.syncView("catalog", day, 1);
  await completeRequests();
  assert.equal(refreshed.element("discovery-track-status").hidden, false);
  assert.equal(refreshed.element("discovery-tracked-artist").textContent, savedName);
  assert.deepEqual(refreshed.history.state, {researchEntry: true});
  assert.equal(refreshed.element("random-lots-count").textContent, "1");
  assert.equal(refreshed.location.searchParams.get("collection_artist"), "bernard");
  assert.equal(refreshed.element("random-lots-status").textContent, "No discoveries match these filters.");
  assert.deepEqual(refreshed.controller.lots, []);
  assert.equal(refreshed.location.href, here);
});

test("tracking errors and sign-in redirects preserve feedback, show safe text and release the controls", async () => {
  const responses = [
    {ok: false, status: 409, json: async () => ({ok: false, error: "Changed <artist>. Refresh Discoveries."})},
    {ok: true, redirected: true},
    {ok: false, status: 403},
    {ok: true, json: async () => ({ok: true, artist: "", bulk: "BULK-3A"})},
    {ok: true, json: async () => { throw new SyntaxError(); }},
    new Error("Connection lost"),
  ];
  const g = feedbackGallery({...review, track_artist: "Émile Bernard"}, () => {
    const response = responses.shift();
    if (response instanceof Error) throw response;
    return response;
  });
  await completeRequests();
  const [interesting, , , track, message] = g.element("random-lots-grid").children[0].children[1].children;
  for (const expected of [/<artist>/, /sign in/, /sign in/, /confirm tracking/, /confirm tracking/, /confirm tracking/]) {
    track.dispatchEvent(new Event("click"));
    await completeRequests();
    assert.match(message.textContent, expected);
    assert.equal(track["aria-disabled"], "false");
    assert.equal(track.textContent, "Track artist");
    assert.equal(interesting["aria-pressed"], "true");
    assert.equal(g.controller.lots[0].discovery.feedback, "interesting");
    assert.deepEqual(g.reloads, []);
  }
});

test("Consider tracking artist saves only feedback and blocks tracking until the save finishes", async () => {
  const calls = [];
  let finish;
  const g = feedbackGallery({...review, track_artist: "Émile Bernard"}, (url, options) => {
    calls.push(url);
    return new Promise(resolve => {
      finish = () => resolve({ok: true, json: async () => ({ok: true, ...JSON.parse(options.body)})});
    });
  });
  await completeRequests();
  const [, , consider, track, message] = g.element("random-lots-grid").children[0].children[1].children;
  consider.dispatchEvent(new Event("click"));
  assert.equal(track["aria-disabled"], "true");
  track.dispatchEvent(new Event("click"));
  finish();
  await completeRequests();
  assert.deepEqual(calls, ["/calendar/discoveries/feedback/"]);
  assert.equal(track["aria-disabled"], "false");
  assert.equal(consider["aria-pressed"], "true");
  assert.match(message.textContent, /watchlist is unchanged/);
  assert.deepEqual(g.reloads, []);
});

test("Discoveries opens from Jeremy’s Calendar and stays separate from both Oliver views", async () => {
  const day = "2026-12-18";
  const g = gallery(`day=${day}`, async () => response(day, 1), {
    days: ["2026-12-17", day, "2027-01-02"],
    showCatalog() { g.controller.syncView("catalog", day, 25); },
  });
  const trigger = g.element("random-lots-open");
  const catalog = g.element("catalog-view-toggle");
  g.controller.syncView("calendar", day, 25);
  assert.equal(trigger.hidden, false);
  g.click("random-lots-open");
  await completeRequests();
  assert.equal(g.location.searchParams.get("view"), "catalog");
  assert.equal(trigger["aria-pressed"], "true");
  assert.equal(catalog["aria-pressed"], "false");
  assert.equal(new URL(g.element("discoveries-later").href).searchParams.get("month"), "2027-01");
  g.controller.close();
  assert.equal(catalog["aria-pressed"], "true");
  assert.equal(trigger["aria-pressed"], "false");
  assert.equal(g.location.searchParams.has("collection"), false);
  for (const view of ["oliver", "oliver-calendar", "research"]) {
    g.controller.syncView(view, day, 25);
    assert.equal(trigger.hidden, true);
    assert.equal(g.element("random-lots-panel").hidden, true);
  }
});

test("retired signature and numbering links open All lots and Limited edition follows the day", async () => {
  const day = "2026-12-18";
  for (const focus of ["signed", "numbered"]) {
    const requests = [];
    const g = gallery("view=catalog&day=" + day + "&collection=random&collection_focus=" + focus, async url => {
      requests.push(url.searchParams.get("collection_focus"));
      return response(day, 1);
    }, {days: [day, "2026-12-20"]});
    g.controller.syncView("catalog", day, 25);
    await completeRequests();
    assert.equal(g.element("discovery-all")["aria-pressed"], "true");
    assert.equal(g.location.searchParams.has("collection_focus"), false);
    g.click("discovery-limited");
    await completeRequests();
    assert.deepEqual(requests, ["all", "limited"]);
    assert.equal(g.element("discovery-limited")["aria-pressed"], "true");
    assert.match(g.element("discovery-guide").textContent, /25 or fewer.*5\/22.*20\/500.*prewar/);
    assert.equal(new URL(g.element("discoveries-later").href).searchParams.get("collection_focus"), "limited");
  }
});

test("Worth a look resets paging, restores focus on back and lets you browse one artist at a time", async () => {
  const day = "2026-12-18";
  const query = `view=catalog&day=${day}&collection=random&collection_page=2&collection_house=finarte`;
  const requests = [];
  const g = gallery(query, async url => {
    const focus = url.searchParams.get("collection_focus");
    const sort = url.searchParams.get("sort");
    const page = Number(url.searchParams.get("page"));
    requests.push([focus, sort, page]);
    return {ok: true, json: async () => ({
      day, page, sort, total: focus === "picks" ? 10 : 50, day_total: 100, pages: 3,
      focus_counts: {all: 50, picks: 10, limited: 8, mismatch: 1},
      lots: [{id: 12, discovery_signals: ["limited"], discovery_pick: "limited", discovery_edition_size: 20}],
    })};
  }, {days: [day, "2026-12-20"]});
  g.controller.syncView("catalog", day, 100);
  await completeRequests();
  assert.equal(g.element("discovery-picks-count").textContent, "10");
  assert.equal(g.element("discovery-limited-count").textContent, "8");
  g.click("discovery-picks");
  await completeRequests();
  assert.equal(g.element("random-lots-count").textContent, "100");
  assert.equal(g.element("discovery-picks")["aria-pressed"], "true");
  assert.match(g.element("discovery-guide").textContent, /come first.*priority.*market.*curatorial.*25 or fewer/);
  assert.equal(g.location.searchParams.get("collection_focus"), "picks");
  assert.equal(g.location.searchParams.has("collection_page"), false);
  const next = new URL(g.element("discoveries-later").href);
  assert.equal(next.searchParams.get("collection_focus"), "picks");
  assert.equal(next.searchParams.has("collection_house"), false);
  const sort = g.element("random-lots-sort");
  sort.value = "explore";
  sort.dispatchEvent(new Event("change"));
  await completeRequests();
  assert.equal(g.element("discovery-explore-note").hidden, false);
  assert.doesNotMatch(g.element("discovery-guide").textContent, /come first/);
  g.location.search = query;
  g.controller.syncView("catalog", day, 100);
  await completeRequests();
  assert.equal(g.element("discovery-all")["aria-pressed"], "true");
  assert.equal(g.element("discovery-explore").hidden, false);
  assert.deepEqual(requests, [["all", "catalog", 2], ["picks", "catalog", 1], ["picks", "explore", 1], ["all", "catalog", 2]]);
  g.click("discovery-explore");
  await completeRequests();
  assert.deepEqual(requests.at(-1), ["all", "explore", 1]);
  assert.equal(g.element("discovery-explore").hidden, true);
  assert.equal(g.document.activeElement, sort);
});

test("opening and paging the saved collection preserves the selected catalog day and house", async () => {
  const search = "view=catalog&day=2026-11-24&house=AZ+Auction&hide_attributed=1";
  const requests = [];
  const g = gallery(search, async url => {
    const day = url.searchParams.get("day");
    const page = Number(url.searchParams.get("page"));
    assert.equal(url.searchParams.get("collection_hide_attributed"), "1");
    requests.push([day, page]);
    return response(day, page);
  });
  g.controller.syncView("catalog", "2026-11-24", 25);
  assert.equal(g.element("random-lots-open").hidden, false);
  assert.equal(String(g.element("random-lots-count").textContent), "25");
  assert.equal(g.element("random-lots-panel").hidden, true);
  assert.equal(requests.length, 0);

  g.click("random-lots-open");
  await completeRequests();
  assert.equal(g.element("random-lots-hide-attributed")["aria-pressed"], "true");
  assert.equal(g.element("random-lots-panel").hidden, false);
  assert.deepEqual(g.element("random-lots-grid").children, [31796]);
  assert.equal(g.element("random-lots-previous").disabled, true);
  assert.equal(g.location.searchParams.get("collection"), "random");

  g.click("random-lots-next");
  await completeRequests();
  assert.deepEqual(requests, [["2026-11-24", 1], ["2026-11-24", 2]]);
  assert.deepEqual(g.element("random-lots-grid").children, [31342]);
  assert.equal(g.element("random-lots-next").disabled, true);
  assert.equal(g.location.searchParams.get("collection_page"), "2");
  g.click("random-lots-back");
  assert.equal(g.element("random-lots-panel").hidden, true);
  assert.equal(g.location.searchParams.toString(), search);
});

test("Discoveries can show attributions independently of the Catalog and restore a filtered page", async () => {
  const day = "2026-12-17";
  const catalog = `view=catalog&day=${day}&hide_attributed=1&sale_region=us&sort=price_asc`;
  const query = catalog + "&collection=random&collection_sort=estimate-desc&collection_page=2&collection_house=house&collection_artist=artist";
  const requests = [];
  const g = gallery(query, async url => {
    const params = url.searchParams;
    const hide = params.get("collection_hide_attributed") === "1";
    const page = Number(params.get("page"));
    requests.push([hide, page, params.has("prices")]);
    assert.equal(params.get("collection_house"), "house");
    assert.equal(params.get("collection_artist"), "artist");
    assert.equal(params.get("sort"), "estimate-desc");
    assert.equal(params.has("hide_attributed"), false);
    return {ok: true, json: async () => ({
      day, page, pages: 2, day_total: 50, total: hide ? 25 : 30, attribution_hidden: hide ? 7 : 0,
      lots: [{id: hide ? 1 : 2, currency: "EUR", estimate_low: "50"}],
    })};
  });
  const toggle = g.element("random-lots-hide-attributed");
  g.controller.syncView("catalog", day, 50);
  await completeRequests();
  const original = g.location.href;
  assert.equal(toggle["aria-pressed"], "true");
  assert.match(g.element("random-lots-status").textContent, /25 matching.*7 After \/ Attributed hidden/);
  assert.equal(g.element("random-lots-count").textContent, "50");
  toggle.focus();
  g.click("random-lots-hide-attributed");
  await completeRequests();
  assert.equal(g.document.activeElement, toggle);
  assert.equal(toggle["aria-pressed"], "false");
  assert.equal(g.location.searchParams.get("hide_attributed"), "1");
  assert.equal(g.location.searchParams.get("collection_hide_attributed"), "0");
  assert.equal(g.location.searchParams.has("collection_page"), false);
  assert.deepEqual(g.element("random-lots-grid").children, [2]);
  assert.doesNotMatch(g.element("random-lots-status").textContent, /hidden/);
  g.location.href = original;
  g.controller.syncView("catalog", day, 50);
  await completeRequests();
  assert.equal(toggle["aria-pressed"], "true");
  assert.deepEqual(g.element("random-lots-grid").children, [1]);
  assert.deepEqual(requests, [
    [true, 2, false], [true, 2, true], [false, 1, false], [false, 1, true], [true, 2, false], [true, 2, true],
  ]);
  g.click("random-lots-back");
  assert.equal(g.location.searchParams.toString(), catalog);
});

test("a Discoveries-only attribution toggle cancels stale cards and can undo an empty result", async () => {
  const day = "2026-12-17";
  const catalog = `view=catalog&day=${day}`;
  let finish;
  const g = gallery(catalog + "&collection=random", async url => {
    if (url.searchParams.get("collection_hide_attributed") === "1") {
      return {ok: true, json: async () => ({
        day, page: 1, pages: 1, total: 0, day_total: 2, attribution_hidden: 2, lots: [],
      })};
    }
    if (!finish) return new Promise(resolve => { finish = resolve; });
    return response(day, 1, 2);
  });
  g.controller.syncView("catalog", day, 2);
  assert.equal(g.element("random-lots-hide-attributed")["aria-pressed"], "false");
  g.click("random-lots-hide-attributed");
  await completeRequests();
  finish(response(day, 1, 2));
  await completeRequests();
  assert.equal(g.location.searchParams.get("collection_hide_attributed"), "1");
  assert.equal(g.location.searchParams.has("hide_attributed"), false);
  assert.deepEqual(g.controller.lots, []);
  assert.match(g.element("random-lots-status").textContent, /No discoveries match.*2 After \/ Attributed hidden/);
  assert.equal(g.element("random-lots-count").textContent, "2");
  g.click("random-lots-hide-attributed");
  await completeRequests();
  assert.equal(g.location.searchParams.has("collection_hide_attributed"), false);
  assert.deepEqual(g.element("random-lots-grid").children, [31796]);
  g.click("random-lots-back");
  assert.equal(g.location.searchParams.toString(), catalog);
});

test("cards are usable before USD conversion and a late quote cannot change the next page", async () => {
  const day = "2026-11-26";
  const savedLots = [1, 2].map(id => ({id, currency: "EUR", estimate_low: "30.00"}));
  const pendingPrices = new Map();
  const g = gallery(`view=catalog&day=${day}&collection=random`, async url => {
    const page = Number(url.searchParams.get("page"));
    if (url.searchParams.get("prices") === "usd") {
      return new Promise(resolve => pendingPrices.set(page, resolve));
    }
    return {ok: true, json: async () => ({day, page, pages: 2, total: 25, lots: [savedLots[page - 1]]})};
  });
  g.controller.syncView("catalog", day, 25);
  await completeRequests();
  assert.deepEqual(g.element("random-lots-grid").children, [1]);
  assert.equal(g.element("random-lots-grid")["aria-busy"], "false");
  g.click("random-lots-next");
  await completeRequests();
  assert.deepEqual(g.element("random-lots-grid").children, [2]);
  pendingPrices.get(1)({ok: true, json: async () => ({day, page: 1, lots: [{id: 1}]})});
  pendingPrices.get(2)({ok: true, json: async () => ({day, page: 2, lots: [{id: 2}]})});
  await completeRequests();
  assert.deepEqual(g.prices, [{lots: [savedLots[1]], quotes: [{id: 2}]}]);
  assert.deepEqual(g.controller.lots, [savedLots[1]]);
});

test("a direct page link supports retry and safely discards a response after leaving the gallery", async () => {
  let attempts = 0;
  let resolveRetry;
  const g = gallery("view=catalog&day=2026-11-26&collection=random&collection_page=2", async url => {
    assert.equal(url.searchParams.get("day"), "2026-11-26");
    assert.equal(url.searchParams.get("page"), "2");
    if (++attempts === 1) return {ok: false};
    return new Promise(resolve => { resolveRetry = resolve; });
  });
  g.controller.syncView("catalog", "2026-11-26", 25);
  await completeRequests();
  assert.equal(g.element("random-lots-retry").hidden, false);
  g.click("random-lots-retry");
  assert.equal(attempts, 2);
  g.click("random-lots-back");
  resolveRetry(response("2026-11-26", 2));
  await completeRequests();
  assert.equal(g.element("random-lots-panel").hidden, true);
  assert.deepEqual(g.element("random-lots-grid").children, []);
});

test("changing the saved-lot sort resets pagination and keeps cards and quotes in the selected order", async () => {
  const day = "2026-11-30";
  const catalogQuery = `view=catalog&day=${day}&sort=artist-desc`;
  const requests = [];
  let finishOldQuotes;
  const g = gallery(`${catalogQuery}&collection=random&collection_page=2&collection_sort=artist`, async url => {
    const sort = url.searchParams.get("sort");
    const page = Number(url.searchParams.get("page"));
    const isQuote = url.searchParams.get("prices") === "usd";
    const id = sort === "artist" ? 12 : page + 20;
    requests.push([sort, page, isQuote]);
    const payload = {day, page, pages: 2, total: 26, lots: [{id, currency: "EUR", estimate_low: "75"}]};
    if (isQuote && sort === "artist") {
      return new Promise(resolve => { finishOldQuotes = () => resolve({ok: true, json: async () => payload}); });
    }
    return {ok: true, json: async () => payload};
  });
  g.controller.syncView("catalog", day, 26);
  await completeRequests();
  const sort = g.element("random-lots-sort");
  assert.equal(sort.value, "artist");
  sort.value = "estimate-desc";
  sort.dispatchEvent(new Event("change"));
  await completeRequests();
  finishOldQuotes();
  await completeRequests();
  assert.deepEqual(requests, [
    ["artist", 2, false], ["artist", 2, true],
    ["estimate-desc", 1, false], ["estimate-desc", 1, true],
  ]);
  assert.equal(g.location.searchParams.get("collection_page"), null);
  assert.equal(g.location.searchParams.get("collection_sort"), "estimate-desc");
  assert.deepEqual(g.element("random-lots-grid").children, [21]);
  assert.deepEqual(g.prices.map(result => result.quotes[0].id), [21]);
  g.click("random-lots-next");
  await completeRequests();
  assert.deepEqual(requests.slice(-2), [["estimate-desc", 2, false], ["estimate-desc", 2, true]]);
  g.click("random-lots-back");
  assert.equal(g.location.searchParams.toString(), catalogQuery);
});

test("changing the date with an open gallery replaces its count and ignores the previous day's late response", async () => {
  const oldDay = "2026-11-26";
  const newDay = "2026-11-27";
  let finishOldRequest;
  const requests = [];
  const g = gallery(`day=${oldDay}&view=catalog&collection=random`, async url => {
    const day = url.searchParams.get("day");
    requests.push([day, url.searchParams.get("page")]);
    if (day === oldDay) return new Promise(resolve => { finishOldRequest = resolve; });
    return response(day, 1, 0);
  });
  g.controller.syncView("catalog", oldDay, 25, "November 26, 2026");
  g.location.searchParams.set("day", newDay);
  g.controller.syncView("catalog", newDay, 0, "November 27, 2026");
  await completeRequests();
  assert.deepEqual(requests, [[oldDay, "1"], [newDay, "1"]]);
  assert.equal(String(g.element("random-lots-count").textContent), "0");
  assert.match(g.element("random-lots-date").textContent, /November 27/);
  finishOldRequest(response(oldDay, 1));
  await completeRequests();
  assert.deepEqual(g.element("random-lots-grid").children, []);
  assert.match(g.element("random-lots-status").textContent, /no discoveries/i);
  assert.equal(g.element("random-lots-pagination").hidden, true);
  assert.equal(g.element("random-lots-retry").hidden, true);
});

function choice(g, name, key) {
  return g.element(`random-lots-${name}-filters`).children.find(node => node.dataset.key === key);
}

function showChoices(g, name) {
  const details = g.element(`random-lots-${name}s`);
  details.open = true;
  details.dispatchEvent(new Event("toggle"));
}

function choose(g, name, key) {
  const button = choice(g, name, key);
  assert.ok(button, `Missing ${name} choice ${key}`);
  button.focus();
  button.dispatchEvent(new Event("click"));
}

test("saved-lot facets combine across pages, preserve catalog settings and search accented artist names", async () => {
  const day = "2026-11-30";
  const catalog = `view=catalog&day=${day}&house=Main+House&artist=Main+Artist&sort=time_asc`;
  const requests = [];
  const houses = [{key: "h:2 / α", label: "House Two", count: 27}, {key: "h1", label: "House One", count: 25}];
  const artists = [{key: "a:é", label: "Müller, Émilie", count: 25}, {key: "other", label: "Marc", count: 27}];
  const g = gallery(catalog + "&collection=random&collection_page=2&collection_sort=estimate-desc", async url => {
    const params = url.searchParams;
    const house = params.get("collection_house");
    const artist = params.get("collection_artist");
    const prices = params.has("prices");
    const page = Number(params.get("page"));
    requests.push({house, artist, prices, page});
    assert.equal(params.has("house") || params.has("artist"), false);
    assert.equal(params.get("facets"), prices ? null : "1");
    assert.equal(params.get("sort"), "estimate-desc");
    const total = house && artist ? 17 : house ? 27 : artist ? 25 : 52;
    return {ok: true, json: async () => ({
      day, page, total, day_total: 52, pages: Math.ceil(total / 24),
      lots: [{id: 7, currency: "EUR", estimate_low: "100"}],
      facets: prices ? undefined : {
        houses: artist ? [{...houses[0], count: 17}, {...houses[1], count: 8}] : houses,
        artists: house ? [{...artists[0], count: 17}, {...artists[1], count: 10}] : artists,
      },
    })};
  });
  g.controller.syncView("catalog", day, 52);
  await completeRequests();
  assert.equal(g.element("random-lots-houses-summary").textContent, "2 houses · All houses");
  assert.equal(g.element("random-lots-artists-summary").textContent, "2 artists · All artists");
  assert.equal(choice(g, "artist", ""), undefined);
  showChoices(g, "house");
  showChoices(g, "artist");
  assert.equal(choice(g, "house", "")["aria-pressed"], "true");
  assert.equal(choice(g, "artist", "").children[1].textContent, "52");
  choose(g, "house", houses[0].key);
  await completeRequests();
  assert.equal(choice(g, "house", houses[0].key)["aria-pressed"], "true");
  assert.equal(g.document.activeElement, choice(g, "house", houses[0].key));
  assert.equal(g.location.searchParams.get("collection_page"), null);
  assert.equal(g.location.searchParams.get("house"), "Main House");
  assert.equal(g.location.searchParams.get("sort"), "time_asc");
  assert.equal(choice(g, "artist", "").children[1].textContent, "27");

  const search = g.element("random-lots-artist-search");
  const numberOfRequests = requests.length;
  search.value = "emilie muller";
  search.focus();
  search.dispatchEvent(new Event("input"));
  assert.ok(choice(g, "artist", artists[0].key));
  assert.equal(choice(g, "artist", "other"), undefined);
  assert.equal(g.document.activeElement, search);
  assert.equal(requests.length, numberOfRequests);
  choose(g, "artist", artists[0].key);
  await completeRequests();
  assert.equal(g.location.searchParams.get("artist"), "Main Artist");
  assert.equal(g.location.searchParams.get("collection_artist"), artists[0].key);
  assert.equal(g.element("random-lots-artists-summary").textContent, "2 artists · " + artists[0].label);
  assert.equal(g.element("random-lots-count").textContent, "52");
  assert.match(g.element("random-lots-status").textContent, /17 matching/);
  assert.deepEqual(requests.slice(-2), [
    {house: houses[0].key, artist: artists[0].key, prices: false, page: 1},
    {house: houses[0].key, artist: artists[0].key, prices: true, page: 1},
  ]);
  choose(g, "house", "");
  await completeRequests();
  assert.equal(g.location.searchParams.has("collection_house"), false);
  assert.equal(g.location.searchParams.get("collection_artist"), artists[0].key);
  g.click("random-lots-back");
  assert.equal(g.location.searchParams.toString(), catalog);
});

test("restoring filter history cancels stale cards and keeps zero-match filters clearable on a nonempty day", async () => {
  const day = "2026-11-30";
  const nextDay = "2026-12-01";
  let finishStale;
  const g = gallery(`view=catalog&collection=random&day=${day}&collection_artist=stale`, async url => {
    const params = url.searchParams;
    if (params.get("collection_artist") === "stale") return new Promise(resolve => { finishStale = resolve; });
    const date = params.get("day");
    const hasArtist = params.has("collection_artist");
    return {ok: true, json: async () => ({
      day: date, page: 1, pages: 1, total: hasArtist || date === nextDay ? 0 : 2,
      day_total: date === day ? 2 : 0, lots: [],
      facets: {houses: [{key: "h", label: "House", count: hasArtist ? 0 : 2}], artists: []},
    })};
  });
  g.controller.syncView("catalog", day, 2);
  showChoices(g, "artist");
  g.location.searchParams.set("collection_artist", "gone");
  g.controller.syncView("catalog", day, 2);
  await completeRequests();
  finishStale({ok: true, json: async () => ({
    day, page: 1, pages: 1, total: 90, day_total: 90, lots: [{id: 9}],
    facets: {houses: [], artists: [{key: "stale", label: "Late artist", count: 90}]},
  })});
  await completeRequests();
  assert.equal(g.element("random-lots-count").textContent, "2");
  assert.match(g.element("random-lots-status").textContent, /No discoveries match/);
  assert.equal(choice(g, "artist", "stale"), undefined);
  assert.equal(choice(g, "artist", "")["aria-pressed"], "false");
  assert.deepEqual(g.element("random-lots-grid").children, []);
  choose(g, "artist", "");
  await completeRequests();
  assert.equal(g.element("random-lots-status").textContent, "2 lots beyond the watchlist");
  assert.equal(choice(g, "artist", "")["aria-pressed"], "true");
  g.location.searchParams.set("day", nextDay);
  g.location.searchParams.set("collection_artist", "gone");
  g.controller.syncView("catalog", nextDay, 0);
  await completeRequests();
  assert.equal(g.element("random-lots-count").textContent, "0");
  assert.equal(g.element("random-lots-status").textContent, "No discoveries for this date.");
});
