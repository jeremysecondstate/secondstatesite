(() => {
  const root = document.querySelector(".inventory");
  const form = root?.querySelector(".proposal-roster");
  if (!form) return;
  const find = selector => root.querySelector(selector);
  const normalize = text => text.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "");
  const rows = [...form.querySelectorAll(".proposal-list li")].map(li => ({
    li, link: li.querySelector("a"), check: li.querySelector("input"),
    words: normalize([...li.querySelectorAll("strong,small")].map(node => node.textContent).join(" ")),
  }));
  const search = find("#find-work");
  const select = find("#select-visible");
  const clear = find("#clear-selection");
  const list = find(".proposal-list");
  const active = () => rows.find(row => row.link.hasAttribute("aria-current"));

  function estimateSummary(selected) {
    if (!selected.length) return "";
    const priced = selected.filter(row => row.check.dataset.low);
    if (!priced.length) return "Estimate pending";
    const sum = key => {
      const cents = priced.reduce((total, row) => total + Number(row.check.dataset[key]), 0);
      return (cents / 100).toLocaleString("en-US", {
        style: "currency", currency: "USD", minimumFractionDigits: cents % 100 ? 2 : 0,
      });
    };
    const label = priced.length === selected.length
      ? (selected.length === 1 ? "Estimate" : "Total")
      : `Subtotal (${priced.length} of ${selected.length} works)`;
    return `${label}: ${sum("low")}–${sum("high")}`;
  }

  function selection() {
    const selected = rows.filter(row => row.check.checked);
    const count = selected.length;
    find("#selected-count").textContent = count + " selected";
    find("#selection-estimate").textContent = estimateSummary(selected);
    form.querySelector("[type=submit]").disabled = clear.disabled = !count;
    select.disabled = rows.every(row => row.li.hidden || row.check.checked);
  }
  function filter() {
    const terms = normalize(search.value.trim()).split(/\s+/);
    for (const row of rows) row.li.hidden = !terms.every(term => row.words.includes(term));
    const count = rows.filter(row => !row.li.hidden).length;
    find("#inventory-count").textContent = count + (count === 1 ? " work" : " works");
    find("#no-results").hidden = count > 0;
    select.textContent = count === rows.length ? "Select all" : "Select matches";
    selection();
  }
  function reveal(row) {
    const bounds = list.getBoundingClientRect();
    const item = row.li.getBoundingClientRect();
    if (item.top < bounds.top || item.bottom > bounds.bottom)
      list.scrollTop += item.top - bounds.top - (bounds.height - item.height) / 2;
  }
  function preview(url) {
    const id = new URL(url).searchParams.get("work");
    const index = id ? rows.findIndex(row => row.check.value === id) : 0;
    const row = rows[index];
    if (!row) return;
    if (row.li.hidden) { search.value = ""; filter(); }
    active()?.link.removeAttribute("aria-current");
    row.link.setAttribute("aria-current", "page");
    find(".proposal-sheet").replaceWith(row.li.querySelector("template").content.cloneNode(true));
    find("#work-number").textContent = index + 1;
    for (const [button, target] of [[find("#previous-work"), rows[index-1]], [find("#next-work"), rows[index+1]]]) {
      button.hidden = !target;
      if (target) button.href = target.link.href;
      else button.removeAttribute("href");
    }
    find("#single-work").search = row.link.search;
    reveal(row);
  }
  root.addEventListener("click", event => {
    const link = event.target.closest("a[data-preview]");
    if (!link || event.button || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    event.preventDefault();
    if (location.href !== link.href) history.pushState(null, "", link.href);
    preview(link.href);
    if (window.matchMedia("(max-width: 700px)").matches)
      find(".proposal-stage").scrollIntoView({block: "start"});
  });
  window.addEventListener("popstate", () => preview(location.href));
  form.addEventListener("change", selection);
  form.addEventListener("reset", event => {
    event.preventDefault();
    rows.forEach(row => { row.check.checked = false; });
    selection();
  });
  select.addEventListener("click", () => {
    rows.forEach(row => { if (!row.li.hidden) row.check.checked = true; });
    selection();
  });
  search.addEventListener("input", filter);
  search.addEventListener("keydown", event => { if (event.key === "Enter") event.preventDefault(); });
  find(".inventory-search").hidden = select.hidden = clear.hidden = false;
  filter();
  reveal(active());
})();
