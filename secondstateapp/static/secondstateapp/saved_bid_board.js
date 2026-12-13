/* Saved snapshots only: this viewer never requests a live Bid Board preview. */
(() => {
  "use strict";
  const caseKeys = ["conservative", "working", "optimistic"];
  const labels = {conservative: "Conservative", working: "Working case", optimistic: "Optimistic"};
  const labelForCase = (key, list = []) => labels[key] || list.find(c => (c.key || c.case_key) === key)?.label || key;
  const parts = value => value == null || value === "" ? null : /^(-?)(\d+)(?:\.(\d{1,2}))?$/.exec(String(value));
  const grouped = digits => new Intl.NumberFormat("en-US").format(BigInt(digits));
  const money = value => {const match = parts(value); return match ? `${match[1]}$${grouped(match[2])}.${(match[3] || "").padEnd(2, "0")}` : "Unavailable";};
  const pct = value => {const match = value == null || value === "" ? null : /^(-?)(\d+)(?:\.(\d{1,3}))?$/.exec(String(value)); return match ? `${match[1]}${grouped(match[2])}${match[3]?.replace(/0+$/, "") ? `.${match[3].replace(/0+$/, "")}` : ""}%` : "Unavailable";};
  const el = (tag, text, className) => {const node = document.createElement(tag); if (text != null) node.textContent = text; if (className) node.className = className; return node;};
  const qualification = summary => summary.qualifies === true ? "Meets both minimums" : summary.qualifies === false ? "Below saved minimums" : "Qualification unavailable";
  const usesMaxBid = (lot, summary = lot.saved_bid_board) => Boolean(lot.max_bid_label ?? summary?.max_bid_label);
  const compactMoney = value => money(value).replace(/\.00$/, "");

  function ceilingLine(lot, summary) {
    const line = el("div", null, "sb-ceiling-line");
    if (!usesMaxBid(lot, summary)) {
      const value = summary?.qualifying_bid != null ? money(summary.qualifying_bid)
        : summary?.qualifies == null ? "Unavailable" : "No qualifying bid";
      line.append(el("strong", `Qualifying Bid: ${value}`, "sb-qualifying-bid"));
      return line;
    }
    const value = summary?.qualifying_bid != null ? compactMoney(summary.qualifying_bid)
      : !summary ? "No saved board" : summary.qualifies == null ? "Unavailable" : "No bid meets minimums";
    line.classList.add("sb-max-line");
    line.append(el("span", "MAX BID", "sb-max-label"), el("strong", value, "sb-max-value"));
    return line;
  }

  function setReportScope(link, oliver) {
    const [path, fragment] = link.dataset.resaleHref.split("#");
    link.href = path + (oliver ? "?scope=oliver" : "") + (fragment ? "#" + fragment : "");
  }

  function resaleVenues(lot, oliver) {
    const research = lot.resale_research;
    const section = el("section", null, "sb-resale-venues");
    const heading = el("div", null, "sb-resale-heading");
    heading.append(el("strong", "Resale houses"));
    if (research?.venues?.length) heading.append(el("span", "Est. USD hammer"));
    section.append(heading);
    if (!research?.venues?.length) {
      section.append(el("p", research ? "House estimates unavailable." : "No resale report yet.", "sb-resale-empty"));
      return section;
    }
    const list = el("ul", null, "sb-venue-list");
    research.venues.forEach((venue, index) => {
      const item = el("li"), row = el("a", null, "sb-venue-row");
      row.dataset.resaleHref = research.report_url + "#venue-" + (index + 1);
      setReportScope(row, oliver);
      const range = venue.low_usd != null && venue.high_usd != null
        ? `${compactMoney(venue.low_usd)}–${compactMoney(venue.high_usd)}` : "Unavailable";
      row.append(el("span", venue.house), el("span", range, "sb-venue-price"));
      item.append(row);
      list.append(item);
    });
    section.append(list);
    if (research.resale_unit) section.append(el("p", research.resale_unit, "sb-resale-unit"));
    return section;
  }

  function reportLink(lot, oliver) {
    const link = el("a", "Resale report ↗", "sb-report-link");
    link.dataset.resaleHref = lot.resale_research.report_url;
    setReportScope(link, oliver);
    link.setAttribute("aria-label", `View resale report for ${lot.title}`);
    return link;
  }
  const pending = new Map();
  const deleting = new Set();
  const saving = new Set();
  const busyControls = new Set();
  const deletionRevisions = new Map();
  const revisions = new Map();
  let activeDialog = null;

  function publish(lot, summary, focusOrigin = null) {
    lot.saved_bid_board = summary;
    window.dispatchEvent(new CustomEvent("archive-bid-board-saved", {detail: {lotId: lot.id, savedBoard: summary, ...(focusOrigin ? {focusOrigin} : {})}}));
  }

  const isBusy = lotId => pending.has(String(lotId)) || deleting.has(String(lotId)) || saving.has(String(lotId));
  const trackBusyControl = control => busyControls.add(new WeakRef(control));
  function syncBusy(lotId) {
    const busy = isBusy(lotId);
    // Archive views are cached while detached. Update their controls as well
    // as the visible view, without retaining discarded cards in memory.
    for (const ref of busyControls) {
      const control = ref.deref();
      if (!control) {busyControls.delete(ref); continue;}
      if (control.dataset.bidBoardEmailLotId === lotId) control.disabled = busy;
      if (control.dataset.savedBoardDeleteLotId === lotId) {
        control.disabled = busy;
        control.textContent = deleting.has(lotId) ? "Deleting…" : "Delete Bid Board";
      }
      if (control.dataset.bidBoardSaveLotId === lotId) control.disabled = busy || control.dataset.bidBoardLocalBusy === "true";
    }
  }
  function registerSaveButton(button) {
    trackBusyControl(button);
    syncBusy(button.dataset.bidBoardSaveLotId);
  }

  // Save and Delete share an owner even when their controls live in different
  // Calendar views. Hold this lock through the complete Save operation.
  function beginSave(lotId) {
    lotId = String(lotId);
    if (isBusy(lotId)) return false;
    saving.add(lotId);
    syncBusy(lotId);
    return true;
  }
  function endSave(lotId) {
    lotId = String(lotId);
    saving.delete(lotId);
    syncBusy(lotId);
  }

  function emailControl(lot, csrfToken) {
    const wrap = el("div", null, "sb-email-control"), label = el("label", null, "sb-email-label");
    const checkbox = el("input"); checkbox.type = "checkbox";
    checkbox.dataset.bidBoardEmailLotId = String(lot.id);
    trackBusyControl(checkbox);
    checkbox.checked = pending.get(String(lot.id)) ?? Boolean(lot.saved_bid_board?.include_in_email);
    checkbox.disabled = isBusy(lot.id);
    label.append(checkbox, el("span", `Include Bid Board & ${usesMaxBid(lot) ? "MAX BID" : "qualifying bid"} in this lot’s email`));
    const status = el("p", "", "sb-email-status"); status.setAttribute("role", "status");
    wrap.append(label, status);
    checkbox.addEventListener("change", async () => {
      const lotId = String(lot.id), requested = checkbox.checked;
      if (isBusy(lotId) || !lot.saved_bid_board) return;
      const deletionRevision = deletionRevisions.get(lotId) || 0;
      const restoreFocus = document.activeElement === checkbox;
      pending.set(lotId, requested);
      syncBusy(lotId);
      status.textContent = "Saving email preference…";
      status.classList.remove("is-error");
      try {
        if (!lot.bid_board_email_url) throw new Error("Reload the page to update this email preference.");
        const response = await fetch(lot.bid_board_email_url, {
          method: "POST", credentials: "same-origin",
          headers: {"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8", "X-CSRFToken": csrfToken, "X-Requested-With": "XMLHttpRequest"},
          body: new URLSearchParams({include_in_email: String(requested)}),
        });
        const payload = await response.json().catch(() => ({}));
        if (deletionRevision !== (deletionRevisions.get(lotId) || 0)) return;
        if (!response.ok || !payload.ok || !payload.saved_board) throw new Error(payload.error || "The email preference could not be saved. Please try again.");
        publish(lot, payload.saved_board);
        status.textContent = requested ? "Included when this lot is emailed." : "Bid Board excluded from this lot’s email.";
      } catch (error) {
        checkbox.checked = Boolean(lot.saved_bid_board?.include_in_email);
        status.textContent = error.message || "The email preference could not be saved.";
        status.classList.add("is-error");
      } finally {
        pending.delete(lotId);
        syncBusy(lotId);
        for (const ref of busyControls) {
          const input = ref.deref();
          if (input?.dataset.bidBoardEmailLotId === lotId) {
            input.checked = Boolean(lot.saved_bid_board?.include_in_email);
          }
        }
        const focus = document.activeElement;
        if (restoreFocus && checkbox.isConnected && (!focus || focus === document.body || focus === document.documentElement || focus === activeDialog)) checkbox.focus({preventScroll: true});
      }
    });
    return wrap;
  }

  async function remove(lot, csrfToken, status) {
    const lotId = String(lot.id);
    if (isBusy(lotId) || !lot.saved_bid_board) return;
    const focusOrigin = document.activeElement;
    deleting.add(lotId);
    syncBusy(lotId);
    status.textContent = "Deleting saved Bid Board…";
    status.classList.remove("is-error");
    try {
      if (!lot.saved_bid_board_url) throw new Error("Reload the page to delete this Bid Board.");
      const response = await fetch(lot.saved_bid_board_url, {
        method: "DELETE", credentials: "same-origin",
        headers: {"X-CSRFToken": csrfToken, "X-Requested-With": "XMLHttpRequest"},
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || !payload.ok || payload.saved_board !== null) throw new Error(payload.error || "The Bid Board could not be deleted. Please try again.");
      // Disabling or hiding the focused Delete button can move focus to body
      // before the Calendar replaces these controls. Retain its origin without
      // stealing focus when the user moved elsewhere while the request ran.
      const focus = document.activeElement;
      const restoreFocus = focusOrigin?.dataset?.savedBoardDeleteLotId === lotId
        && (!focus || focus === focusOrigin || focus === document.body || focus === document.documentElement);
      publish(lot, null, restoreFocus ? focusOrigin : null);
      status.textContent = "Bid Board deleted.";
    } catch (error) {
      status.textContent = error.message || "The Bid Board could not be deleted.";
      status.classList.add("is-error");
    } finally {
      deleting.delete(lotId);
      syncBusy(lotId);
      const focus = document.activeElement;
      if (lot.saved_bid_board && focusOrigin?.isConnected
          && focusOrigin.dataset?.savedBoardDeleteLotId === lotId
          && (!focus || focus === document.body || focus === document.documentElement)) {
        focusOrigin.focus({preventScroll: true});
      }
    }
  }

  function mountSummary(root, options) {
    const {lot, csrfToken, getOliverScope = () => false} = options;
    root.className = "sb-catalog-summary";
    root.dataset.savedBidBoardLotId = String(lot.id);
    const copy = el("div", null, "sb-catalog-copy"), actions = el("div", null, "sb-catalog-actions");
    const button = el("button", "See Bid Board", "sb-view-button"); button.type = "button";
    button.dataset.savedBoardOpenLotId = String(lot.id);
    button.setAttribute("aria-haspopup", "dialog");
    button.setAttribute("aria-label", `See saved Bid Board for ${lot.title}`);
    button.addEventListener("click", () => open(lot, {csrfToken, oliver: getOliverScope()}));
    const deleteButton = el("button", "Delete Bid Board", "sb-delete-button"); deleteButton.type = "button";
    deleteButton.dataset.savedBoardDeleteLotId = String(lot.id);
    trackBusyControl(deleteButton);
    deleteButton.setAttribute("aria-label", `Delete Bid Board for ${lot.title}`);
    const status = el("p", "", "sb-catalog-status"); status.setAttribute("role", "status");
    deleteButton.addEventListener("click", () => remove(lot, csrfToken, status));
    const email = emailControl(lot, csrfToken);
    let hasBoard;
    root.updateSavedBoard = summary => {
      lot.saved_bid_board = summary;
      root.hidden = !summary && !lot.resale_research;
      if (hasBoard !== Boolean(summary)) {
        hasBoard = Boolean(summary);
        actions.replaceChildren();
        if (lot.resale_research) actions.append(reportLink(lot, getOliverScope()));
        if (hasBoard) actions.append(button, deleteButton);
        root.replaceChildren(copy, actions, status);
        if (hasBoard) root.append(email);
      }
      deleteButton.disabled = isBusy(lot.id);
      deleteButton.textContent = deleting.has(String(lot.id)) ? "Deleting…" : "Delete Bid Board";
      copy.replaceChildren(ceilingLine(lot, summary));
      if (summary?.qualifying_coverage_limited) copy.append(el("small", "At known tier limit; higher bids not evaluated.", "sb-tier-note"));
      if (usesMaxBid(lot, summary) || lot.resale_research) copy.append(resaleVenues(lot, getOliverScope()));
      email.querySelector("input").checked = pending.get(String(lot.id)) ?? Boolean(summary?.include_in_email);
    };
    root.updateSavedBoard(lot.saved_bid_board);
  }

  function metrics(entries) {
    const list = el("dl", null, "ab-metrics");
    entries.forEach(([label, value]) => {const item = el("div"); item.append(el("dt", label), el("dd", value)); list.append(item);});
    return list;
  }

  function saleLink(record, title) {
    // A LiveArt API record is useful only when there is no public lot or sale page.
    let api = null;
    for (const value of [record.lot_url, record.source_url, record.provider_url, record.sale_url]) {
      if (typeof value !== "string" || !/^https?:\/\//i.test(value) || /[\\\x00-\x1f]/.test(value)) continue;
      let url;
      try { url = new URL(value); } catch (_) { continue; }
      if (url.username || url.password || !url.pathname.replaceAll("/", "")) continue;
      const isApi = url.hostname === "api.liveart.ai";
      if (isApi && url.pathname.replace(/\/$/, "") !== "/v1/lots") continue;
      const label = isApi ? "LiveArt API record" : "View sale";
      const link = el("a", label + " ↗", "sb-sale-link");
      link.href = url.href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.setAttribute("aria-label", [label, title, record.auction_house, record.sale_date, "opens in a new tab"].filter(Boolean).join(" · "));
      if (!isApi) return link;
      api = link;
    }
    return api;
  }

  function comparableSales(records, signal) {
    const evidence = el("details", null, "ab-disclosure");
    evidence.append(el("summary", `Saved comparable sales (${records.length})`));
    if (!records.length) {
      evidence.append(el("p", "No comparable sale records were captured. Review the saved manual resale assumptions.", "ab-muted"));
      return evidence;
    }
    const list = el("ul", null, "sb-evidence-list");
    const photos = [];
    for (const record of records) {
      const item = el("li"), copy = el("div"), price = el("div", null, "sb-sale-price");
      const title = [record.artist, record.title].filter(Boolean).join(" · ") || "Comparable sale";
      const lot = record.lot_number ? `Lot ${record.lot_number}` : "";
      const facts = [record.provider, record.auction_house, record.sale_date, lot].filter(Boolean);
      copy.append(el("strong", title), el("p", facts.join(" · "), "ab-muted"));
      const link = saleLink(record, title);
      if (link) copy.append(link);
      price.append(el("strong", money(record.hammer_usd)), el("small", "USD hammer", "ab-muted"));
      const artwork = el("div", null, "sb-sale-artwork");
      item.append(artwork, copy, price);
      list.append(item);
      if (!window.CalendarResearchImages?.create) {
        artwork.append(el("span", "Image unavailable", "research-sale-image-unavailable"));
        continue;
      }
      const show = file => artwork.append(window.CalendarResearchImages.create(document, record, {file, signal}));
      if (record.provider === "Artprice" && window.ArtpricePhotoFolder?.matchSales) {
        photos.push({record, show});
      } else show();
    }
    evidence.append(list);
    // Only consult the connected directory when the user opens this section.
    let started = false;
    if (photos.length) evidence.addEventListener("toggle", async () => {
      if (started || !evidence.open || signal.aborted) return;
      started = true;
      let files;
      try {
        files = await window.ArtpricePhotoFolder.matchSales(photos.map(photo => photo.record), signal);
      } catch (_) {
        // A missing or revoked folder still leaves the saved images available.
      }
      if (signal.aborted) return;
      for (const {record, show} of photos) show(files?.get(String(record.provider_id)));
    });
    return evidence;
  }

  function renderSnapshot(root, lot, board, csrfToken, oliver, signal) {
    const data = board.analysis || {}, summary = board.summary || lot.saved_bid_board || {};
    const assumptions = board.assumptions || data.assumptions || {};
    const detail = summary.detail || data.detail;
    const caseList = Array.isArray(data.cases) ? data.cases : caseKeys.map(key => ({key, ...data.cases?.[key]}));
    const displayKeys = caseList.map(c => c.key || c.case_key);
    const caseLabel = summary.selected_case_label || labelForCase(summary.selected_case || data.selected_case, caseList) || "Saved case";
    const selected = el("section", null, "sb-saved-selection");
    selected.append(el("span", "SAVED BID · USD HAMMER", "ab-overline"));
    if (usesMaxBid(lot, summary)) selected.append(ceilingLine(lot, summary));
    else selected.append(el("h3", summary.qualifying_bid == null ? (summary.qualifies == null ? "Qualifying Bid: Unavailable" : "No qualifying bid") : `Qualifying Bid: ${money(summary.qualifying_bid)}`));
    selected.append(el("p", `${caseLabel} · ${summary.qualifying_bid == null ? (data.empty_reason || (summary.qualifies == null ? "Save a starting hammer and resale case to calculate a qualifying bid." : "no available bid meets both saved minimums")) : summary.qualifying_coverage_limited ? "highest supported bid at the known tier limit; higher bids not evaluated" : "highest saved bid meeting both minimums"}`, "ab-muted"));
    if (summary.selected_bid != null) selected.append(el("p", `Selected bid: ${money(summary.selected_bid)} · ${qualification(summary)}`, "sb-saved-selected"));
    else selected.append(el("p", "No bid selected in this saved board.", "ab-muted"));
    if (detail) selected.append(metrics([
      ["Selected bid · all-in acquisition", money(detail.all_in_acquisition)], ["Gross resale hammer", money(detail.gross_resale_hammer)],
      ["Net resale proceeds", money(detail.net_resale_proceeds)], ["Selected bid · net profit / loss", money(detail.net_profit)],
      ["Return on cost", pct(detail.return_on_cost_pct)], ["Profit / gross resale", pct(detail.profit_on_gross_pct)],
    ]));
    if (lot.resale_research) selected.append(resaleVenues(lot, oliver), reportLink(lot, oliver));
    selected.append(emailControl(lot, csrfToken));
    root.append(selected);
    const notices = [...(data.notices || []), data.evidence_notice, data.message].filter(Boolean);
    notices.forEach(message => root.append(el("p", message, "ab-notice")));
    const source = board.evidence_snapshot?.source_summary || data.source_summary || {};
    root.append(el("p", `${source.artprice_included_count || 0} Artprice + ${source.liveart_selected_count || 0} LiveArt${source.archive_selected_count ? ` + ${source.archive_selected_count} auction archive` : ""} · ${source.combined_comp_count || 0} unique sales used`, "ab-muted"));

    const picks = el("section", null, "ab-shortlist sb-saved-shortlist");
    picks.classList.toggle("ab-expanded-cases", (data.shortlist || []).length > 3);
    (data.shortlist || []).forEach(pick => {
      const item = el("div", null, "ab-pick");
      item.append(el("span", pick.label || labelForCase(pick.case_key || pick.key, caseList)), el("strong", pick.bid == null ? (pick.reason === "Resale assumption unavailable" ? "Unavailable" : "No qualifying bid") : money(pick.bid)));
      if (pick.detail) item.append(el("small", `${money(pick.detail.net_profit)} profit · ${pct(pick.detail.return_on_cost_pct)} return`));
      if (pick.coverage_limited) item.append(el("small", pick.reason || "Limited by known bid tiers; higher bids have not been evaluated."));
      else if (pick.bid == null) item.append(el("small", pick.reason || "No bid meets both minimums."));
      picks.append(item);
    });
    root.append(picks);
    if (data.rows?.length) {
      root.append(el("h3", "Saved bid × resale grid"));
      root.append(el("p", `Saved page ${(data.pagination?.page || 0) + 1} of ${data.pagination?.page_count || 1} · ${data.rows.length} bid levels captured. Each cell shows profit and return on cost; ✓ meets both saved minimums.`, "ab-muted"));
      const wrap = el("div", null, "ab-table-wrap"); wrap.tabIndex = 0; wrap.setAttribute("role", "region"); wrap.setAttribute("aria-label", "Saved bid and resale scenarios; scroll horizontally on small screens");
      const table = el("table", null, "ab-grid"), head = el("thead"), header = el("tr"), body = el("tbody");
      table.classList.toggle("ab-expanded-cases", displayKeys.length > 3);
      ["Purchase hammer", "All-in cost", ...displayKeys.map(key => labelForCase(key, caseList))].forEach((label, index) => {
        const th = el("th", label); th.scope = "col";
        if (index > 1) th.append(el("small", `Resale ${money(caseList.find(c => (c.key || c.case_key) === displayKeys[index - 2])?.resale_hammer)}`));
        header.append(th);
      });
      head.append(header);
      data.rows.forEach(row => {
        const tr = el("tr"); tr.classList.toggle("ab-active-row", row.bid === summary.selected_bid);
        const th = el("th", money(row.bid)); th.scope = "row"; if (row.label) th.append(el("small", row.label));
        tr.append(th, el("td", money(row.all_in_acquisition)));
        displayKeys.forEach(key => {
          const cell = row.cells?.find(value => (value.case_key || value.key) === key), td = el("td");
          if (cell?.net_profit == null) td.append(el("span", "No resale evidence", "ab-muted"));
          else {
            td.append(el("strong", money(cell.net_profit), String(cell.net_profit).startsWith("-") ? "ab-loss" : ""), el("small", `${pct(cell.return_on_cost_pct)} return ${cell.qualifies ? "✓" : "×"}`));
            if (row.bid === summary.selected_bid && key === summary.selected_case) {td.classList.add("sb-selected-cell"); td.append(el("small", "Selected"));}
          }
          tr.append(td);
        });
        body.append(tr);
      });
      table.append(head, body); wrap.append(table); root.append(wrap);
    } else root.append(el("p", data.empty_reason || "No bid grid was available when this board was saved.", "ab-muted"));
    if (data.calculation_basis) root.append(el("p", data.calculation_basis, "ab-muted"));

    const costs = el("details", null, "ab-disclosure"); costs.append(el("summary", "Saved costs, resale cases & bid rules"));
    const taxBasis = {hammer: "Hammer", hammer_premium: "Hammer + buyer premium", acquisition: "Hammer + premium + acquisition costs"}[assumptions.purchase_tax_basis] || "Unavailable";
    costs.append(metrics([
      [assumptions.starting_basis === "opening" ? "Opening hammer" : "Current hammer reference", money(assumptions.starting_hammer)],
      ["Minimum net profit", money(assumptions.minimum_profit)], ["Minimum return on cost", pct(assumptions.minimum_return_pct)],
      ["Buyer premium", pct(assumptions.buyer_premium_pct)], ["Purchase tax", pct(assumptions.purchase_tax_pct)], ["Purchase tax applies to", taxBasis],
      ["Other acquisition costs", money(assumptions.acquisition_costs)], ["Selling commission", pct(assumptions.selling_commission_pct)], ["Other selling costs", money(assumptions.selling_costs)],
      ["Bid increments", assumptions.increment_mode === "tiers" ? "Configured auction tiers" : money(assumptions.fixed_increment)],
      ["Conservative evidence factor", assumptions.downside_factor == null ? "Unavailable" : `${assumptions.downside_factor}×`],
      ["Optimistic evidence factor", assumptions.upside_factor == null ? "Unavailable" : `${assumptions.upside_factor}×`],
    ]));
    if (detail) costs.append(metrics([["Selected bid · buyer premium", money(detail.buyer_premium)], ["Selected bid · purchase tax", money(detail.purchase_tax)], ["Selected bid · break-even resale", money(detail.break_even_resale)]]));
    if (assumptions.increment_mode === "tiers") (assumptions.tiers || []).forEach(tier => costs.append(el("p", `${tier.up_to == null ? "No upper limit" : `Up to ${money(tier.up_to)}`}: ${money(tier.increment)} increment`, "ab-muted")));
    if (data.increment_notice) costs.append(el("p", data.increment_notice, "ab-muted"));
    caseList.forEach(c => costs.append(el("p", `${labelForCase(c.key || c.case_key, caseList)}: ${money(c.resale_hammer)} · ${c.basis || "No resale evidence"}`, "ab-muted")));
    root.append(costs, comparableSales(board.evidence_snapshot?.selected_records || [], signal));
  }

  async function open(lot, {csrfToken, oliver = false} = {}) {
    if (activeDialog) activeDialog.close();
    const opener = document.activeElement, controller = new AbortController();
    const dialog = el("dialog", null, "sb-dialog"); activeDialog = dialog;
    dialog.dataset.savedBidBoardLotId = String(lot.id);
    dialog.setAttribute("aria-labelledby", "saved-bid-board-title");
    const inner = el("div", null, "archive-board sb-dialog-inner"), header = el("header", null, "sb-dialog-header");
    const heading = el("div");
    heading.append(el("span", "SAVED BID BOARD", "ab-overline"));
    const title = el("h2", lot.title); title.id = "saved-bid-board-title"; heading.append(title);
    heading.append(el("p", [lot.artist, lot.auction_house, lot.lot_number ? `Lot ${lot.lot_number}` : ""].filter(Boolean).join(" · "), "ab-muted"));
    const close = el("button", "Close ×", "sb-dialog-close"); close.type = "button"; close.autofocus = true; close.setAttribute("aria-label", "Close saved Bid Board");
    close.addEventListener("click", () => dialog.close());
    header.append(heading, close);
    const status = el("p", "Loading saved Bid Board…", "ab-status"); status.setAttribute("role", "status");
    const content = el("div", null, "sb-dialog-content");
    inner.append(header, status, content); dialog.append(inner); document.body.append(dialog);
    let backdropPressed = false;
    dialog.addEventListener("pointerdown", event => {backdropPressed = event.target === dialog;});
    dialog.addEventListener("click", event => {if (event.target === dialog && backdropPressed) dialog.close();});
    dialog.addEventListener("close", () => {
      controller.abort(); dialog.remove(); if (activeDialog === dialog) activeDialog = null;
      const url = new URL(window.location.href);
      if (url.searchParams.get("saved_bid_board") === String(lot.id)) {url.searchParams.delete("saved_bid_board"); window.history.replaceState(window.history.state, "", url);}
      const fallback = Array.from(document.querySelectorAll("[data-saved-board-open-lot-id]")).find(button => button.dataset.savedBoardOpenLotId === String(lot.id));
      (opener?.isConnected && opener !== document.body ? opener : fallback || document.getElementById("day-gallery-title"))?.focus({preventScroll: true});
    });
    dialog.showModal();
    const url = new URL(window.location.href); url.searchParams.set("saved_bid_board", String(lot.id)); window.history.replaceState(window.history.state, "", url);
    try {
      if (!lot.saved_bid_board_url) throw new Error("The saved Bid Board is unavailable. Reload this page to try again.");
      let payload;
      // A Save or email preference may already be in flight when the viewer
      // opens. Retry its snapshot once rather than publishing an older reply.
      for (let attempt = 0; attempt < 2; attempt++) {
        const revision = revisions.get(String(lot.id)) || 0;
        const response = await fetch(lot.saved_bid_board_url, {credentials: "same-origin", headers: {"X-Requested-With": "XMLHttpRequest"}, signal: controller.signal});
        payload = await response.json().catch(() => ({}));
        if (controller.signal.aborted) return;
        if (!response.ok || !payload.ok || !payload.board) throw new Error(payload.error || "This saved Bid Board could not be loaded. Close and try again.");
        if (revision === (revisions.get(String(lot.id)) || 0)) break;
        if (attempt) throw new Error("The saved Bid Board changed while loading. Close and reopen to see the latest saved board.");
      }
      if (controller.signal.aborted) return;
      if (payload.board.summary) publish(lot, payload.board.summary);
      const updated = payload.board.updated_at || payload.board.summary?.updated_at;
      const date = updated ? new Date(updated) : null;
      status.textContent = `Saved snapshot${date && !Number.isNaN(date.valueOf()) ? ` · ${date.toLocaleString()}` : ""}. Displays the bids, assumptions, and evidence saved with this lot.`;
      renderSnapshot(content, lot, payload.board, csrfToken, oliver, controller.signal);
    } catch (error) {
      if (error.name === "AbortError") return;
      status.textContent = error.message || "The saved Bid Board could not be loaded."; status.classList.add("is-error");
    }
  }

  window.addEventListener("archive-bid-board-saved", event => {
    const {lotId, savedBoard} = event.detail;
    revisions.set(String(lotId), (revisions.get(String(lotId)) || 0) + 1);
    if (!savedBoard) {
      deletionRevisions.set(String(lotId), (deletionRevisions.get(String(lotId)) || 0) + 1);
      if (activeDialog?.dataset.savedBidBoardLotId === String(lotId)) activeDialog.close();
    }
    document.querySelectorAll("[data-saved-bid-board-lot-id]").forEach(root => {if (root.dataset.savedBidBoardLotId === String(lotId)) root.updateSavedBoard?.(savedBoard);});
    for (const ref of busyControls) {
      const input = ref.deref();
      if (input?.dataset.bidBoardEmailLotId === String(lotId)) input.checked = pending.get(String(lotId)) ?? Boolean(savedBoard?.include_in_email);
    }
  });
  window.SavedBidBoard = {mountSummary, open, isBusy, beginSave, endSave, registerSaveButton, setReportScope};
})();
