/* Discoveries keeps the legacy collection=random links and its own paging and filters. */
function createRandomLotsGallery(document, window, renderCard, updatePrices,
    {showCatalog, days = [], openCalendarDayLink} = {}) {
  const element = (id) => document.getElementById(id);
  const catalog = element("day-gallery-catalog");
  const panel = element("random-lots-panel");
  const open = element("random-lots-open");
  const catalogToggle = element("catalog-view-toggle");
  const earlier = element("discoveries-earlier");
  const later = element("discoveries-later");
  const heading = element("random-lots-title");
  const status = element("random-lots-status");
  const grid = element("random-lots-grid");
  const pagination = element("random-lots-pagination");
  const previous = element("random-lots-previous");
  const next = element("random-lots-next");
  const retry = element("random-lots-retry");
  const countBadge = element("random-lots-count");
  const attributionToggle = element("random-lots-hide-attributed");
  const orderSelect = element("random-lots-sort");
  const sortNote = element("random-lots-sort-note");
  const artistSearch = element("random-lots-artist-search");
  const facetControls = {
    house: {details: element("random-lots-houses"), list: element("random-lots-house-filters"),
      summary: element("random-lots-houses-summary"), all: "All houses"},
    artist: {details: element("random-lots-artists"), list: element("random-lots-artist-filters"),
      summary: element("random-lots-artists-summary"), all: "All artists"},
  };
  const recommendations = {
    priority: "Priority Research", curatorial: "Curatorial Picks",
    market: "Market Opportunities", watch: "Artists to Watch",
  };
  const baseline = "Picks require evidence of the artist’s hand signature or a documented prewar impression.";
  const smallRun = "editions of " + panel.dataset.limitedMax + " or fewer";
  const guides = {
    all: "Worth a look highlights market mismatches, analyst picks and " + smallRun + ". " + baseline,
    picks: "Market mismatches, priority research, market opportunities, curatorial picks and " + smallRun + ". " + baseline,
    mismatch: "Each review cites at least two comparable sales by the artist and explains why another auction house fits better.",
    limited: "Only " + smallRun + ". The total run matters, so 5/22 can qualify and 20/500 cannot. " + baseline,
    priority: "The analyst recommends researching these lots first. Each note explains what to check.",
    curatorial: "The analyst selected these works for their artistic or historical interest.",
    market: "The analyst sees a market opportunity worth investigating. Check the evidence and cautions on each lot.",
    watch: "“Consider tracking artist” saves feedback. “Track artist” adds the artist to the BULK-3A saved search.",
  };
  const focuses = Object.keys(guides);
  const orders = new Set(["catalog", "explore", "artist", "house", "estimate-desc", "estimate-asc"]);
  let currentView = "";
  let saleDay = "";
  let loadedDay = "";
  let loadedOrder = "catalog";
  let filters = {house: "", artist: "", hideAttributed: false, focus: "all"};
  let choices = {houses: [], artists: []};
  let lots = [];
  let page = 0;
  let pending = null;

  function filtersChanged(selection) {
    return selection.house !== filters.house || selection.artist !== filters.artist ||
      selection.hideAttributed !== filters.hideAttributed || selection.focus !== filters.focus;
  }

  function writeLocation(number, method, order = loadedOrder, selection = filters) {
    const url = new URL(window.location.href);
    if (number) {
      url.searchParams.set("view", "catalog");
      url.searchParams.set("collection", "random");
    } else url.searchParams.delete("collection");
    if (number && selection.focus && selection.focus !== "all") url.searchParams.set("collection_focus", selection.focus);
    else url.searchParams.delete("collection_focus");
    if (number > 1) url.searchParams.set("collection_page", number);
    else url.searchParams.delete("collection_page");
    if (number && order !== "catalog") url.searchParams.set("collection_sort", order);
    else url.searchParams.delete("collection_sort");
    for (const name of Object.keys(facetControls)) {
      if (number && selection[name]) url.searchParams.set("collection_" + name, selection[name]);
      else url.searchParams.delete("collection_" + name);
    }
    // Inherit the Catalog setting until overridden, including an explicit “show all”.
    const inherited = url.searchParams.get("hide_attributed") === "1";
    if (number && selection.hideAttributed != null && selection.hideAttributed !== inherited) {
      url.searchParams.set("collection_hide_attributed", selection.hideAttributed ? "1" : "0");
    } else {
      url.searchParams.delete("collection_hide_attributed");
    }
    window.history[method](window.history.state, "", url);
  }

  function dayLink(link, day) {
    if (!day) {
      link.removeAttribute("href");
      link.setAttribute("aria-disabled", "true");
      link.title = "";
      return;
    }
    const url = new URL(window.location.href);
    url.searchParams.set("day", day);
    url.searchParams.set("month", day.slice(0, 7));
    for (const key of ["collection_page", "collection_house", "collection_artist", "filter", "artist"]) {
      url.searchParams.delete(key);
    }
    link.href = url.href;
    link.setAttribute("aria-disabled", "false");
    link.title = "Discoveries for " + day;
  }

  function showCounts(counts) {
    for (const key of focuses) {
      element("discovery-" + key + "-count").textContent = counts?.[key] == null ? "–" : String(counts[key]);
    }
    if (!counts) return;
    const keys = Object.keys(recommendations);
    const hasMatches = keys.some(key => counts[key] > 0);
    element("discovery-analyst").hidden = !keys.some(key => counts[key] != null);
    element("discovery-recommendations").hidden = !hasMatches && !keys.includes(filters.focus);
    element("discovery-analyst-empty").hidden = hasMatches || keys.includes(filters.focus);
  }

  const searchText = text => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim();

  function sameOptions(left, right) {
    return left === right || (left.length === right.length && left.every((option, index) => {
      const other = right[index];
      return option.key === other.key && option.label === other.label && option.count === other.count;
    }));
  }

  function renderChoices(name) {
    const control = facetControls[name];
    const {details, list, summary, all} = control;
    const options = name === "artist" ? choices.artists : choices.houses;
    const selected = filters[name];
    const current = options.find(option => option.key === selected);
    const available = options.filter(option => option.count > 0).length;
    const selectionLabel = selected ? (current?.label ?? `Selected ${name} unavailable`) : all;
    summary.textContent = `${available} ${name}${available === 1 ? "" : "s"} · ${selectionLabel}`;
    if (!details.open) return;
    const query = name === "artist" ? searchText(artistSearch.value) : "";
    const last = control.rendered;
    if (last && selected === last.selected && query === last.query && sameOptions(options, last.options)) return;
    control.rendered = {options, selected, query};
    const count = options.reduce((total, option) => total + option.count, 0);
    const focusedKey = list.contains(document.activeElement) ? document.activeElement.dataset.key : undefined;
    const searchTerms = query.split(/[\s,]+/).filter(Boolean);
    let focusTarget;
    const buttons = [];
    for (const {key, label, count: optionCount} of [{key: "", label: all, count}, ...options]) {
      if (key && searchTerms.length) {
        const nameText = searchText(label);
        if (!searchTerms.every(term => nameText.includes(term))) continue;
      }
      const button = document.createElement("button");
      button.className = "day-gallery-filter";
      button.type = "button";
      button.dataset.key = key;
      button.setAttribute("aria-pressed", String(key === selected));
      const title = document.createElement("span");
      title.className = "day-gallery-filter-name";
      title.textContent = label;
      const badge = document.createElement("span");
      badge.className = "day-gallery-filter-count";
      badge.textContent = String(optionCount);
      button.append(title, badge);
      button.addEventListener("click", () => {
        if (filters[name] === key) return;
        writeLocation(1, "pushState", loadedOrder, {...filters, [name]: key});
        syncPanel();
      });
      buttons.push(button);
      if (key === focusedKey) focusTarget = button;
    }
    if (query && buttons.length === 1) {
      const empty = document.createElement("p");
      empty.className = "day-gallery-sort-note";
      empty.textContent = "No artists match your search.";
      buttons.push(empty);
    }
    list.replaceChildren(...buttons);
    if (focusedKey !== undefined) (focusTarget || buttons[0]).focus({preventScroll: true});
  }

  const reviewDate = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/Los_Angeles", month: "short", day: "numeric", year: "numeric",
  });

  function node(tag, className, text) {
    const item = document.createElement(tag);
    item.className = className;
    if (text) item.textContent = text;
    return item;
  }

  function analystNote(review) {
    const names = Object.keys(recommendations).filter(key => review.labels.includes(key)).map(key => recommendations[key]);
    const note = node("section", "discovery-review");
    note.setAttribute("aria-label", "Analyst review");
    const title = node("div", "discovery-review-heading");
    title.append(node("strong", "", names.join(" · ") || "Analyst note"));
    const when = new Date(review.reviewed_at);
    if (review.reviewed_at && Number.isFinite(when.getTime())) {
      const time = node("time", "", reviewDate.format(when));
      time.dateTime = when.toISOString();
      title.append(time);
    }
    note.append(title);
    // Full reviews can run to several thousand characters. Keep the lead and
    // any cautions visible while users compare neighboring cards.
    if (review.reason.length > 340) {
      const lead = review.reason.slice(0, 260).replace(/\s+\S*$/, "");
      const detail = node("details", "");
      detail.append(node("summary", "", "Full review"), node("p", "", review.reason));
      note.append(node("p", "discovery-review-lead", lead + "…"), detail);
    } else if (review.reason) note.append(node("p", "", review.reason));
    if (review.cautions) note.append(node("p", "discovery-cautions", "Caution — " + review.cautions));
    const links = [];
    for (const source of review.sources) {
      let url;
      try { url = new URL(source.url); } catch { continue; }
      if (!["https:", "http:"].includes(url.protocol) || url.username || url.password) continue;
      const link = node("a", "", (source.label || url.hostname) + " ↗");
      link.href = url.href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      links.push(link);
      const evidence = source.object_evidence;
      if (evidence) {
        const label = evidence.kind === "historical" ? "Period impression (" + evidence.year + ")" : "Artist’s signature";
        note.append(node("p", "", label + " — " + evidence.observation));
      }
    }
    if (links.length) {
      const sources = node("details", "discovery-sources");
      sources.append(node("summary", "", "Sources (" + links.length + ")"), ...links);
      note.append(sources);
    }
    return note;
  }

  const saving = new Map();
  const visibleControls = new Map();
  let trackingArtist = "";
  const feedbackNames = {interesting: "Interesting", pass: "Pass", track: "Consider tracking artist"};

  // Refresh tracking status on all matching cards and show the confirmation once.
  if (window.history.state?.discoveryTrackedArtist) {
    const {discoveryTrackedArtist, ...state} = window.history.state;
    element("discovery-tracked-artist").textContent = discoveryTrackedArtist;
    element("discovery-track-status").hidden = false;
    window.history.replaceState(state, "", window.location.href);
  }

  function postDiscovery(url, payload) {
    return window.fetch(url, {
      method: "POST", credentials: "same-origin",
      headers: {"X-CSRFToken": element("calendar-csrf-token").dataset.token,
        "Content-Type": "application/json", Accept: "application/json"},
      body: JSON.stringify(payload),
    });
  }

  async function saveFeedback(id, fingerprint, feedback) {
    const response = await postDiscovery(panel.dataset.feedbackUrl, {id, fingerprint, feedback});
    if (response.status === 409) return {stale: true};
    if (!response.ok) throw new Error("Feedback unavailable");
    const result = await response.json();
    if (!result.ok || result.id !== id || result.feedback !== feedback) throw new Error("Unexpected feedback");
    return result;
  }

  function syncActions() {
    for (const control of visibleControls.values()) control.update();
  }

  async function trackArtist(id, artist) {
    // Don't interrupt another write with a page refresh.
    if (trackingArtist || saving.size || !visibleControls.has(id)) return;
    trackingArtist = artist;
    syncActions();
    visibleControls.get(id).message.textContent = "";
    let error = "Couldn’t confirm tracking. Refresh the Calendar to check the watchlist.";
    let confirmed;
    try {
      const response = await postDiscovery(panel.dataset.trackArtistUrl, {lot_id: id, artist});
      if (response.redirected || response.status === 403 || response.status === 401) {
        error = "Refresh the Calendar and sign in again to track this artist.";
      } else {
        const result = await response.json();
        if (response.ok && result.ok === true && result.bulk === "BULK-3A" && typeof result.artist === "string") {
          confirmed = result.artist.trim();
        }
        if (result.ok === false && typeof result.error === "string" && result.error) error = result.error;
      }
    } catch {
      // A connection failure after the POST does not tell us whether the artist was added.
    }
    const message = visibleControls.get(id)?.message || status;
    if (confirmed) {
      message.textContent = `Now tracking ${confirmed}. Refreshing the Calendar…`;
      window.history.replaceState({...window.history.state, discoveryTrackedArtist: confirmed}, "", window.location.href);
      window.location.reload();
      return;
    }
    trackingArtist = "";
    syncActions();
    message.textContent = error;
  }

  function feedbackControls(lot) {
    const review = lot.discovery;
    const artist = typeof review.track_artist === "string" ? review.track_artist.trim() : "";
    const key = () => lot.id + "/" + review.fingerprint;
    const group = node("div", "discovery-feedback");
    group.setAttribute("role", "group");
    group.setAttribute("aria-label", "Discovery actions for " + (lot.title || "lot " + lot.id));
    const message = node("div", "discovery-feedback-status");
    message.setAttribute("role", "status");
    const buttons = Object.entries(feedbackNames).map(([value, name]) => {
      const button = node("button", "", name);
      button.type = "button";
      button.value = value;
      if (value === "track") button.title = "Saves feedback only. Your artist watchlist stays unchanged.";
      button.addEventListener("click", () => {
        const version = key();
        if (trackingArtist || saving.has(version)) return;
        const next = review.feedback === value ? "" : value;
        const request = saveFeedback(lot.id, review.fingerprint, next).finally(() => saving.delete(version));
        saving.set(version, request);
        follow(request);
      });
      return button;
    });
    group.append(...buttons);
    let trackButton;
    if (review.artist_tracked) {
      group.append(node("span", "discovery-feedback-status", "Already tracked in BULK-3A."));
    } else if (artist && panel.dataset.trackArtistUrl) {
      trackButton = node("button", "discovery-track-artist", "Track artist");
      trackButton.type = "button";
      trackButton.setAttribute("aria-label", "Track artist " + artist);
      trackButton.title = `Add ${artist} to the BULK-3A saved search. Matching lots stay in Discoveries until the published Calendar roster includes this artist.`;
      trackButton.addEventListener("click", () => trackArtist(lot.id, artist));
      group.append(trackButton);
    }
    group.append(message);
    function update() {
      const busy = Boolean(trackingArtist) || saving.has(key());
      for (const button of buttons) {
        button.setAttribute("aria-pressed", String(review.feedback === button.value));
        button.setAttribute("aria-disabled", String(busy));
      }
      if (trackButton) {
        trackButton.setAttribute("aria-disabled", String(Boolean(trackingArtist || saving.size)));
        trackButton.textContent = trackingArtist === artist ? "Tracking…" : "Track artist";
      }
    }
    async function follow(request) {
      syncActions();
      message.textContent = "Saving…";
      try {
        const result = await request;
        if (result.stale) {
          message.textContent = "This lot changed. Refresh the page before saving feedback.";
          return;
        }
        review.feedback = result.feedback;
        if (result.fingerprint) review.fingerprint = result.fingerprint;
        message.textContent = review.feedback === "track" ? "Feedback saved. The watchlist is unchanged."
          : review.feedback ? "Feedback saved." : "Feedback removed.";
      } catch {
        message.textContent = "Couldn’t save feedback. Please try again.";
      } finally {
        syncActions();
      }
    }
    // Keep the controls in sync when filtering redraws a card while saving.
    visibleControls.set(lot.id, {message, update});
    if (saving.has(key())) follow(saving.get(key()));
    else update();
    return group;
  }

  function discoveryCard(lot) {
    const card = renderCard(lot);
    if (lot.discovery) {
      const controls = card.querySelector(".lot-controls");
      if (lot.discovery.reviewed_at) controls.before(analystNote(lot.discovery));
      controls.before(feedbackControls(lot));
    }
    return card;
  }

  async function loadPrices(url, request) {
    if (!lots.some(window.CalendarCurrency.hasForeignPrices)) return;
    const priceUrl = new URL(url);
    priceUrl.searchParams.delete("facets");
    priceUrl.searchParams.set("prices", "usd");
    let quotes = [];
    try {
      const response = await window.fetch(priceUrl, {
        credentials: "same-origin", headers: {Accept: "application/json"}, signal: request.signal,
      });
      if (response.ok) {
        const payload = await response.json();
        if (payload.day === loadedDay && payload.page === page &&
            (payload.sort == null || payload.sort === loadedOrder) && Array.isArray(payload.lots)) quotes = payload.lots;
      }
    } catch {
      // The original prices stay visible when an exchange-rate source is unavailable.
    }
    if (request === pending) updatePrices(grid, lots, quotes);
  }

  async function loadPage(number, order = loadedOrder, selection = filters) {
    pending?.abort();
    const request = new AbortController();
    pending = request;
    const day = saleDay;
    const changedDay = day !== loadedDay;
    const changedFilters = filtersChanged(selection);
    loadedDay = day;
    loadedOrder = order;
    filters = selection;
    if (changedDay || changedFilters) {
      showCounts(null);
      if (changedDay) {
        choices = {houses: [], artists: []};
        artistSearch.value = "";
      }
      renderChoices("house");
      renderChoices("artist");
    }
    page = number;
    lots = [];
    visibleControls.clear();
    grid.replaceChildren();
    grid.setAttribute("aria-busy", "true");
    pagination.hidden = true;
    retry.hidden = true;
    status.textContent = "Loading discoveries…";
    const url = new URL(panel.dataset.url, window.location.origin);
    url.searchParams.set("day", day);
    url.searchParams.set("page", number);
    url.searchParams.set("sort", order);
    url.searchParams.set("facets", "1");
    url.searchParams.set("collection_focus", selection.focus);
    if (selection.hideAttributed) url.searchParams.set("collection_hide_attributed", "1");
    for (const name of Object.keys(facetControls)) {
      if (selection[name]) url.searchParams.set("collection_" + name, selection[name]);
    }
    try {
      const response = await window.fetch(url, {
        credentials: "same-origin", headers: {Accept: "application/json"}, signal: request.signal,
      });
      if (request !== pending) return;
      if (number > 1 && response.status === 404) {
        writeLocation(1, "replaceState");
        return loadPage(1);
      }
      if (!response.ok) throw new Error("Discoveries unavailable");
      const data = await response.json();
      if (request !== pending) return;
      if (data.day !== day) throw new Error("Unexpected sale date");
      if (data.sort != null && data.sort !== order) throw new Error("Unexpected sort order");
      showCounts(data.focus_counts);
      if (data.facets) {
        choices = data.facets;
        renderChoices("house");
        renderChoices("artist");
      }
      lots = data.lots;
      grid.replaceChildren(...lots.map(discoveryCard));
      grid.setAttribute("aria-busy", "false");
      page = data.page;
      if (number !== page) writeLocation(page, "replaceState");
      const filtered = Boolean(selection.house || selection.artist || selection.hideAttributed || selection.focus !== "all");
      if (data.day_total != null || !filtered) countBadge.textContent = String(data.day_total ?? data.total);
      if (filtered && data.day_total !== 0) {
        status.textContent = data.total
          ? `${data.total} matching lot${data.total === 1 ? "" : "s"} of ${countBadge.textContent} discoveries`
          : "No discoveries match these filters.";
      } else {
        status.textContent = data.total
          ? `${data.total} lot${data.total === 1 ? "" : "s"} beyond the watchlist`
          : "No discoveries for this date.";
      }
      if (selection.hideAttributed && data.attribution_hidden) {
        status.textContent += `${data.total ? " · " : " "}${data.attribution_hidden} After / Attributed hidden`;
      }
      element("random-lots-page").textContent = `Page ${page} of ${data.pages}`;
      previous.disabled = page <= 1;
      next.disabled = page >= data.pages;
      pagination.hidden = data.pages <= 1;
      await loadPrices(url, request);
    } catch {
      if (request !== pending) return;
      status.textContent = "Discoveries couldn’t load.";
      retry.hidden = false;
    } finally {
      if (request === pending) {
        pending = null;
        grid.setAttribute("aria-busy", "false");
      }
    }
  }

  function syncPanel() {
    const location = new URL(window.location.href);
    const params = location.searchParams;
    const visible = currentView === "catalog" && Boolean(saleDay) && params.get("collection") === "random";
    const wasVisible = !panel.hidden;
    panel.hidden = !visible;
    open.setAttribute("aria-pressed", String(visible));
    catalogToggle.setAttribute("aria-pressed", String(currentView === "catalog" && !visible));
    catalog.classList.toggle("is-random-lots-open", visible);
    catalog.setAttribute("aria-labelledby", visible ? "random-lots-title" : "day-gallery-title");
    if (visible) {
      if (["signed", "numbered"].includes(params.get("collection_focus"))) {
        params.delete("collection_focus");
        params.delete("collection_page");
        window.history.replaceState(window.history.state, "", location);
      }
      const requested = Number(params.get("collection_page"));
      const number = Number.isSafeInteger(requested) && requested > 0 ? requested : 1;
      const requestedOrder = params.get("collection_sort");
      const order = orders.has(requestedOrder) ? requestedOrder : "catalog";
      const selection = {
        focus: focuses.includes(params.get("collection_focus")) ? params.get("collection_focus") : "all",
        house: params.get("collection_house") || "",
        artist: params.get("collection_artist") || "",
        hideAttributed: (params.get("collection_hide_attributed") ?? params.get("hide_attributed")) === "1",
      };
      for (const key of focuses) element("discovery-" + key).setAttribute("aria-pressed", String(selection.focus === key));
      dayLink(earlier, days.findLast(day => day < saleDay));
      dayLink(later, days.find(day => day > saleDay));
      const priority = selection.focus === "picks" && order === "catalog";
      element("discovery-guide").textContent = priority
        ? "Market mismatches come first, then priority research, market opportunities, curatorial picks and " + smallRun + ". " + baseline
        : guides[selection.focus];
      element("discovery-default-order").textContent = selection.focus === "picks" ? "Priority order" : "Catalog order";
      element("discovery-explore-note").hidden = order !== "explore";
      element("discovery-explore").hidden = order === "explore" || selection.focus !== "all";
      attributionToggle.setAttribute("aria-pressed", String(selection.hideAttributed));
      orderSelect.value = order;
      sortNote.hidden = !order.startsWith("estimate-");
      if (loadedDay !== saleDay || number !== page || order !== loadedOrder || filtersChanged(selection)) {
        loadPage(number, order, selection);
      }
      if (!wasVisible) heading.focus({preventScroll: true});
    } else if (wasVisible) {
      pending?.abort();
      pending = null;
      page = 0;
      lots = [];
      visibleControls.clear();
      artistSearch.value = "";
      grid.replaceChildren();
      if (currentView === "catalog") catalogToggle.focus({preventScroll: true});
    }
  }

  function syncView(view, day, count, dayLabel = day) {
    currentView = view;
    if (day !== saleDay) countBadge.textContent = String(count || 0);
    saleDay = day;
    open.hidden = !["calendar", "catalog"].includes(view) || !day;
    element("random-lots-date").textContent = dayLabel;
    syncPanel();
  }

  open.addEventListener("click", () => {
    if (!panel.hidden) return;
    writeLocation(1, "pushState", "catalog", {});
    if (currentView !== "catalog") showCatalog();
    else syncPanel();
  });
  function close() {
    if (new URL(window.location.href).searchParams.get("collection") !== "random") return;
    writeLocation(0, "pushState");
    syncPanel();
  }
  element("random-lots-back").addEventListener("click", close);
  if (openCalendarDayLink) {
    earlier.addEventListener("click", openCalendarDayLink);
    later.addEventListener("click", openCalendarDayLink);
  }
  for (const focus of focuses) {
    element("discovery-" + focus).addEventListener("click", () => {
      if (filters.focus === focus) return;
      writeLocation(1, "pushState", focus === "picks" ? "catalog" : loadedOrder, {...filters, focus});
      syncPanel();
    });
  }
  attributionToggle.addEventListener("click", () => {
    writeLocation(1, "pushState", loadedOrder, {...filters, hideAttributed: !filters.hideAttributed});
    syncPanel();
  });
  orderSelect.addEventListener("change", () => {
    writeLocation(1, "replaceState", orderSelect.value);
    syncPanel();
  });
  element("discovery-explore").addEventListener("click", () => {
    writeLocation(1, "pushState", "explore");
    syncPanel();
    orderSelect.focus({preventScroll: true});
  });
  artistSearch.addEventListener("input", () => renderChoices("artist"));
  for (const [name, control] of Object.entries(facetControls)) {
    control.details.addEventListener("toggle", () => {
      if (control.details.open) renderChoices(name);
    });
  }
  function goToPage(number) {
    writeLocation(number, "replaceState");
    loadPage(number);
    heading.focus();
  }
  previous.addEventListener("click", () => goToPage(page - 1));
  next.addEventListener("click", () => goToPage(page + 1));
  retry.addEventListener("click", () => loadPage(page));
  return {syncView, close, get lots() { return lots; }};
}

if (typeof module !== "undefined" && module.exports) module.exports = {createRandomLotsGallery};
