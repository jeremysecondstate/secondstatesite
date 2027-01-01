/* Read-only artist summaries for the selected day's complete catalog. */
((root, factory) => {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.CalendarArtists = api;
})(typeof window === "undefined" ? null : window, () => {
  "use strict";

  const artistName = (lot) => String(lot.artist || "").normalize("NFC").trim().replace(/\s+/g, " ") || "Artist unknown";
  const artistKey = (lot) => artistName(lot).toLocaleLowerCase("en");
  const sourceKey = (value) => String(value || "").normalize("NFC").trim().replace(/\s+/g, " ").toLocaleLowerCase("en");

  const resolveArtistKey = (lots, requested) => {
    const key = sourceKey(requested);
    if (!key) return null;
    if (lots.some((lot) => artistKey(lot) === key)) return key;
    // Existing bookmarks can contain the prior natural-order display label.
    // Resolve only an exact retained source credit with one displayed target.
    const matches = new Set(lots.filter((lot) => sourceKey(lot.artist_source) === key).map(artistKey));
    return matches.size === 1 ? matches.values().next().value : null;
  };

  const knownInstant = (value) => {
    if (typeof value !== "string") return null;
    const event = value.trim();
    if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})$/i.test(event)) return null;
    const calendarDate = new Date(event.slice(0, 10) + "T00:00:00Z");
    if (!Number.isFinite(calendarDate.getTime()) || calendarDate.toISOString().slice(0, 10) !== event.slice(0, 10)) return null;
    const time = Date.parse(event);
    return Number.isFinite(time) ? time : null;
  };

  // Catalog order is resolved on the server against a specific sale and its full running order.
  // Do not reinterpret stock numbers, missing numbers or inserts as elapsed minutes.
  const catalogArrival = (lot, printed, time, estimate) => {
    const start = knownInstant(estimate.session_start_at);
    const {preceding_lots: position, lots_per_hour: pace, first_lot: first, source_url: sourceUrl, basis} = estimate;
    const match = /^(\d+)(?:[a-z]+|-[a-z0-9]+)?$/i.exec(printed);
    const trusted = /^https:\/\/(?:www\.auctionzip\.com|www\.liveauctioneers\.com|drouot\.com|fineart\.ha\.com|fernandoduran\.com)\//;
    const directCatalog = (lot.source === "Doyle" && sourceUrl === "https://doyle.com/auction/search/?au=9281")
      || (lot.source === "Maison Vergeau" && lot.auction_house === lot.source && sourceUrl === lot.sale_url
        && sourceUrl === "https://maison-vergeau.com/ventes/patrimonia-2" && lot.lot_url === sourceUrl + "/lots/" + printed
        && start === Date.UTC(2027, 0, 14, 13) && time === start && first === "1" && pace === 60
        && position < 153 && printed === String(position + 1))
      || (lot.source === "ArtLaRosa" && lot.auction_house === lot.source && sourceUrl === lot.sale_url
        && sourceUrl === "https://www.artlarosa.com/uk/auction-0202/modern-art.asp?action=reset"
        && start === Date.UTC(2027, 0, 8, 16) && time === start && first === "1" && pace === 60
        && position < 167 && printed === String(position + 1))
      || (lot.source === "Drouot" && lot.auction_house === "Rhoswens"
        && sourceUrl === "https://www.bidsquare.com/auctions/rhoswens/the-winter-fine-art-rugs-auction-26016"
        && start === Date.UTC(2027, 0, 17, 18) && time === start && first === "100"
        && pace === 60 && position < 355 && Number(printed) >= 100 && Number(printed) <= 550 && printed !== "465")
      || (lot.source === "Heritage" && sourceUrl === "https://movieposters.ha.com/c/auction-home.zx?saleNo=42196"
        && start === Date.UTC(2027, 0, 16, 18) && first === "8001" && pace === 94 && position <= 182
        && Number(printed) === 8001 + position)
      || (lot.source === "Easy Live Auction" && /^https:\/\/www\.easyliveauction\.com\/catalogue\/[a-f0-9]{32}\/[a-f0-9]{32}\/[a-z0-9-]+\/\?currentPage=\d+$/.test(sourceUrl))
      || (lot.source === "Mainichi Auction" && lot.auction_house === lot.source && sourceUrl === lot.sale_url
        && first === "0001" && /^\d{4}$/.test(printed) && start === time && pace === 125
        && estimate.min_lots_per_hour === 100 && estimate.max_lots_per_hour === 150
        && ((sourceUrl === "https://www.my-auction.co.jp/en/schedule/work_init/5145"
          && start === Date.UTC(2027, 0, 14, 4) && position < 449)
          || (sourceUrl === "https://www.my-auction.co.jp/en/schedule/work_init/872"
          && start === Date.UTC(2027, 0, 15, 1) && position < 738)))
      || (lot.source === "Invaluable" && /^https:\/\/www\.invaluable\.com\/catalog\/[A-Z0-9]{10}$/.test(sourceUrl));
    const dateOnly = lot.source === "Tiroche Auction House" && lot.event_at === null
      && start === Date.UTC(2027, 0, 3, 17) && lot.calendar_day === "2027-01-03";
    const resumed = lot.source === "Drouot" && sourceUrl === "https://drouot.com/en/v/187686"
      && first === "131" && time === Date.UTC(2027, 0, 13, 9, 30) && start === Date.UTC(2027, 0, 13, 13);
    if (!match || estimate.lot_number !== printed || (!trusted.test(sourceUrl) && !directCatalog) || !basis
      || start === null || (!dateOnly && !resumed && (time === null || Math.abs(time - start) > 7200000))
      || !Number.isSafeInteger(position) || position < 0 || position > 100000
      || !Number.isFinite(pace) || pace <= 0 || pace > 1000 || !first || (position === 0) !== (first === printed)) return null;
    const minutes = position * 60 / pace;
    const result = {number: Number(match[1]), time: start + Math.round(minutes) * 60000,
      startTime: start, kind: estimate.kind, sourceUrl, minutes, basis, firstLot: first};
    const {min_lots_per_hour: slow, max_lots_per_hour: fast} = estimate;
    if (slow != null || fast != null) {
      if (!Number.isFinite(slow) || !Number.isFinite(fast) || slow <= 0 || slow > pace || fast < pace) return null;
      result.arrivalWindow = [fast, slow].map(rate => start + Math.round(position * 60 / rate) * 60000);
    }
    return result;
  };

  const ebthFinalDays = new Map([
    ["89788-the-modern-mix", "2026-12-26"], ["90062-eclectic-atelier", "2026-12-26"],
    ["90128-stately-living", "2026-12-26"], ["89789-modern-estate", "2026-12-27"],
    ["89853-earthy-elegance", "2026-12-27"], ["89935-curated-world-masterpieces", "2026-12-27"],
    ["89999-hobby-vault", "2026-12-27"], ["90129-timeless-charm", "2026-12-27"],
    ["90752-landmark-encore", "2026-12-28"], ["89790-pop-art-retro-chic", "2026-12-29"],
    ["89791-fine-modern-art", "2026-12-30"],
    ["90298-literary-grand-tour-signed-first-editions-with-global-accoutrements", "2026-12-31"],
    ["87928-killer-mod", "2027-01-01"], ["89793-pop-portraits-big-sparkle", "2027-01-01"],
    ["90770-this-week-s-sensational-finds", "2027-01-01"],
  ]);

  // December 2026 final clocks keyed to the original UTC slot and exact sale.
  // Each entry gives the catalog, day, UTC hour, minute, and extension in minutes.
  const bukowskisCloses = new Map([
    ["1763156", ["", 28, 18, 42, 3]], ["1759282", ["", 28, 19, 18, 9]],
    ["1761365", ["F947", 29, 20, 16, 3]], ["1761312", ["F947", 29, 20, 40, 3]],
    ["1761335", ["F947", 29, 20, 46, 9]], ["1761350", ["F947", 29, 20, 48, 6]],
    ["1762393", ["E1420", 30, 11, 33, 3]], ["1758670", ["E1420", 30, 11, 57, 6]],
    ["1745626", ["E1420", 30, 16, 54, 21]], ["1750266", ["F925", 30, 19, 14, 3]],
    ["1678718", ["", 30, 10, 0, 3]],
  ]);

  const dorotheumCloses = new Map([
    ["26", ["10469686", 8, 10]], ["76", ["10469836", 25, 27]], ["98", ["10469902", 32, 38]],
  ]);

  const scheduledArrival = (lot, printed, time, schedule) => {
    const at = knownInstant(schedule.at);
    const {kind, source_url: sourceUrl} = schedule;
    if (!printed || schedule.lot_number !== printed || at === null || time === null) return null;
    if (kind === "closing_start") {
      if (lot.source !== "Drouot" || lot.auction_house !== "COLLECTive Hudson"
        || !/^https:\/\/(?:www\.)?drouot\.com\/[a-z]{2}\/v\/190203(?:-[^/]+)?\/?$/.test(lot.sale_url)
        || sourceUrl !== "https://timed.collectivehudson.com/#new-year-sale"
        || at !== Date.UTC(2027, 0, 10, 16) || (time !== Date.UTC(2027, 0, 10, 15) && time !== at)
        || !/^[1-9]\d{0,2}$/.test(printed) || Number(printed) > 460) return null;
    } else if (kind === "house_call") {
      const cuxhaven = lot.auction_house === "Auktionshalle Cuxhaven" && ["Drouot", "Auktionshalle Cuxhaven"].includes(lot.source)
        && sourceUrl === "https://www.auktionshalle-cuxhaven.com/378-varia-versteigerung--search-1-block-145-browse.html";
      const setdart = lot.auction_house === "Setdart.com" && ["Drouot", "Setdart.com"].includes(lot.source)
        && /^https:\/\/www\.setdart\.com\/subasta\/catalogo\/[a-z0-9-]+\/cm=(?:2556|2505\/cmg=45[01]|2568)\/$/.test(sourceUrl)
        && at >= time && at - time < 7 * 3600000;
      if (!setdart && !(cuxhaven && Math.abs(at - time) <= 21600000)) return null;
    } else {
      if (!["published_closing", "scheduled_close", "extended_bidding"].includes(kind)
        || sourceUrl !== lot.lot_url || !/^https:\/\//.test(sourceUrl)) return null;
      if (lot.source === "Invaluable") {
        const m = /^https:\/\/(?:www\.)?invaluable\.com\/auction-lot\/[^/]+-(\d+[a-z]*)-c-[a-f0-9]{10}\/?$/i.exec(sourceUrl);
        if (!m || m[1].toLowerCase() !== printed.toLowerCase() || Math.abs(at - time) >= 86400000) return null;
      } else if (lot.source === "Dorotheum" && schedule.final_close === true) {
        const slot = dorotheumCloses.get(printed);
        if (!slot || kind !== "published_closing" || lot.sale_url !== "https://www.dorotheum.com/en/a/127669"
          || sourceUrl.replace(/\/$/, "") !== "https://www.dorotheum.com/en/l/" + slot[0]
          || time !== Date.UTC(2026, 11, 30, 16, slot[1]) || at !== Date.UTC(2026, 11, 30, 16, slot[2])) return null;
      } else if (lot.source === "Dorotheum" && kind === "published_closing" && time === Date.UTC(2027, 0, 5, 13) && at !== time) {
        const number = Number(printed);
        if (!Number.isInteger(number) || number < 15 || number > 133 || number === 121
          || sourceUrl.replace(/\/$/, "") !== "https://www.dorotheum.com/en/l/" + (10453753 + 3 * number)
          || at !== time + Math.floor(number / 3) * 60000) return null;
      } else if (lot.source === "Bukowskis" && schedule.final_close === true) {
        const slot = bukowskisCloses.get(printed);
        if (!slot || kind !== "published_closing") return null;
        const [catalog, day, hour, minute, extension] = slot;
        const base = "https://www.bukowskis.com/en/";
        const sale = catalog ? base + "auctions/online/" + catalog + "/lots" : base + "lots";
        const items = catalog ? base + "auctions/" + catalog + "/lots" : base + "lots";
        if (lot.sale_url !== sale || !sourceUrl.startsWith(items + "/" + printed + "-")
          || time !== Date.UTC(2026, 11, day, hour, minute) || at !== time + extension * 60000) return null;
      } else if (lot.source === "ArtBid" && schedule.final_close === true
          && lot.sale_url === "https://artbid.pt/en/auction/5176/furniture-decoration") {
        if (kind !== "published_closing" || printed !== "39"
          || sourceUrl !== "https://artbid.pt/en/lot/270758-reproducao-promocional-de-herding-sheep-in-snow-c-1910"
          || time !== Date.UTC(2026, 11, 28, 23, 19, 30) || at !== Date.UTC(2026, 11, 28, 23, 18, 30)) return null;
      } else if (lot.source === "ArtBid" && schedule.final_close === true
          && lot.sale_url === "https://artbid.pt/en/auction/5178/modern-contemporary-art") {
        const confirmed = (printed === "21" && time === Date.UTC(2026, 11, 29, 23, 10)
            && sourceUrl.startsWith("https://artbid.pt/en/lot/270941-"))
          || (printed === "58" && time === Date.UTC(2026, 11, 29, 23, 28, 30)
            && sourceUrl.startsWith("https://artbid.pt/en/lot/271178-"));
        if (!confirmed || kind !== "published_closing" || at - time !== 180000) return null;
      } else if (lot.source === "ArtBid" && schedule.final_close === true) {
        if (kind !== "published_closing" || lot.sale_url !== "https://artbid.pt/en/auction/5175/modern-contemporary-art"
          || !/^https:\/\/artbid\.pt\/en\/lot\/\d+-/.test(sourceUrl)
          || time < Date.UTC(2026, 11, 27, 23) || at >= Date.UTC(2026, 11, 28) || at - time !== 180000) return null;
      } else if (lot.source === "EBTH" && schedule.final_close === true) {
        // A verified final item clock can supersede the original 20-second grid.
        const sale = /^https:\/\/www\.ebth\.com\/sales\/([a-z0-9-]+)$/.exec(lot.sale_url);
        const day = sale && ebthFinalDays.get(sale[1]);
        const midnight = day && Date.parse(day + "T00:00:00Z");
        if (kind !== "published_closing" || !/^https:\/\/www\.ebth\.com\/items\/\d+-/.test(sourceUrl)
          || !Number.isFinite(midnight) || time < midnight || at <= time || at >= midnight + 3 * 3600000) return null;
      } else if (lot.source === "EBTH" && kind === "published_closing" && time % 60000 === 0
        && /^https:\/\/www\.ebth\.com\/items\/\d+-/.test(sourceUrl)) {
        if (![0, 20000, 40000].includes(at - time)) return null;
      } else if (at !== time) return null;
    }
    // EBTH and Bruun supply item codes. Keep the complete printed identifier in summaries.
    return {number: Number.parseInt(printed, 10) || 0, time: at, startTime: at, kind, sourceUrl, minutes: null};
  };

  // Published closing/block times and sale-specific pace take precedence. Otherwise an explicitly supplied
  // numbering baseline offsets the one-minute estimate; never infer one from
  // the watched subset, number length, or another sale.
  const lotArrivalDetails = (lot) => {
    if (!lot || lot.is_all_day) return null;
    const time = knownInstant(lot.event_at);
    // A verified display suffix must not change the existing source-number estimate.
    const printed = String(lot.arrival_lot_number ?? lot.lot_number ?? "").trim();
    if (lot.arrival_schedule?.lot_number != null) return scheduledArrival(lot, printed, time, lot.arrival_schedule);
    // A catalog position is computed from the full sale, never from the
    // selected cards. Only this verified path accepts inserted lot numbers.
    if (lot.arrival_schedule == null && lot.arrival_estimate?.kind === "catalog_estimate") {
      const estimate = lot.arrival_estimate;
      if (estimate.preceding_lots != null) return catalogArrival(lot, printed, time, estimate);
      const start = knownInstant(estimate.session_start_at);
      const {minutes, source_url: sourceUrl, basis} = estimate;
      const match = /^([1-9]\d{0,3})(?:-(?:1|bis|A))?$/.exec(printed);
      const trusted = /^https:\/\/(?:www\.johnmoran\.com|leonardauction\.com|www\.estatesales\.net|www\.arsvalue\.com|www\.crait-muller\.com|mirabaud-mercier\.com|www\.vermotetassocies\.com|il\.bidspirit\.com|www\.subastassegre\.es)\//;
      if (!match || estimate.lot_number !== printed || !trusted.test(sourceUrl)
        || time === null || start === null || start < Date.UTC(2026, 11, 15, 8) || start >= Date.UTC(2026, 11, 16, 8)
        || time < start || time >= Date.UTC(2026, 11, 16, 8)
        || !Number.isSafeInteger(minutes) || minutes < 0 || minutes >= 1440 || !basis) return null;
      return {number: Number(match[1]), time: start + minutes * 60000, startTime: start,
        kind: estimate.kind, sourceUrl, minutes, basis};
    }
    const match = /^(\d+)[a-z]*$/i.exec(printed);
    const number = match ? Number(match[1]) : null;
    if (time === null || !Number.isSafeInteger(number) || number <= 0) return null;
    if (lot.arrival_schedule != null) {
      const schedule = lot.arrival_schedule;
      const at = knownInstant(schedule.at);
      if (schedule.kind === "published_closing") {
        const invaluableLot = /^https:\/\/(?:www\.)?invaluable\.com\/auction-lot\/[a-z0-9_-]+-(\d+[a-z]*)-c-[a-f0-9]{10}\/?$/i.exec(schedule.source_url);
        const kanerz = /^https:\/\/(?:www\.)?drouot\.com\/[a-z]{2}\/l\/(\d+)(?:-[^/]+)?\/?$/.exec(schedule.source_url);
        const verifiedSource = /^https:\/\/(?:www\.)?sothebys\.com\/en\/buy\/auction\/2026\/modern-contemporary-discoveries-de2640\/[^/?#]+\/?(?:\?[^#]*)?$/.test(schedule.source_url)
          || (kanerz && lot.source === "Drouot" && lot.auction_house === "Kanerz Art Luxembourg"
            && number <= 509 && String(number) === printed && Number(kanerz[1]) === 36436213 + number
            && at === Date.UTC(2026, 11, 15, 13) + number * 30000)
          || /^https:\/\/onlinesale\.kettererkunst\.com\/item\.php\?id=[0-9]+$/.test(schedule.source_url)
          || (invaluableLot && invaluableLot[1].toLowerCase() === match[0].toLowerCase());
        if (at !== time || schedule.source_url !== lot.lot_url || !verifiedSource) return null;
        return {number, time, startTime: time, kind: schedule.kind, sourceUrl: schedule.source_url, minutes: null};
      }
      const start = knownInstant(schedule.session_start_at);
      const franke = schedule.source_url === "https://www.auktionshaus-franke.de/de/Zeitplan"
        && lot.auction_house === "Auktionshaus Franke" && ["Drouot", "Auktionshaus Franke"].includes(lot.source)
        && [Date.UTC(2027, 0, 15, 9), Date.UTC(2027, 0, 16, 9)].includes(start)
        && (time === start || time === at) && at < start + 86400000;
      const bossard = schedule.source_url === "https://www.auktionshaus-bossard.de/de/a120_120_auktion_kunst_antiquitaeten_varia/a/37"
        && lot.auction_house === "Auktionshaus Bossard" && lot.source === "Invaluable"
        && time === start && start === Date.UTC(2027, 0, 15, 9) && at <= Date.UTC(2027, 0, 15, 18, 30)
        && String(number) === printed && number <= 1426;
      if (schedule.kind !== "published_timetable" || at === null || start === null || at < start
        || !Number.isSafeInteger(schedule.first_lot) || !Number.isSafeInteger(schedule.last_lot)
        || number < schedule.first_lot || number > schedule.last_lot
        || (!franke && !bossard && schedule.source_url !== "https://www.dobiaschofsky.com/g246.html")) return null;
      return {number, time: at, startTime: start, kind: schedule.kind, sourceUrl: schedule.source_url,
        firstLot: schedule.first_lot, lastLot: schedule.last_lot, minutes: null};
    }
    if (lot.arrival_estimate != null) {
      const estimate = lot.arrival_estimate;
      const start = knownInstant(estimate.session_start_at);
      const kind = estimate.kind ?? "published_pace";
      if (kind === "published_pace_range") {
        const {first_lot: first, last_lot: last, preceding_lots: preceding,
          min_lots_per_hour: slow, max_lots_per_hour: fast} = estimate;
        const clars = estimate.source_url === "https://clars.com/resources/first-time-bidders/"
          && first === 4000 && last === 4673 && slow === 80 && fast === 120;
        const millea = estimate.source_url === "https://www.milleabros.com/faq/"
          && start === Date.UTC(2026, 11, 11, 15) && first === 3001 && last === 3306
          && slow === 60 && fast === 70 && preceding === number - first && /^\d{4}$/.test(match[0]);
        if ((!clars && !millea) || start === null || number < first || number > last
          || !Number.isSafeInteger(preceding) || preceding < 0 || preceding > last - first) return null;
        const minutes = preceding * 60 / ((slow + fast) / 2);
        return {number, time: start + minutes * 60000, startTime: start, kind,
          sourceUrl: estimate.source_url, firstLot: first, lastLot: last, minutes,
          arrivalWindow: [fast, slow].map(pace => start + Math.round(preceding * 60 / pace) * 60000),
          paceLabel: `${slow}–${fast} lots per hour`};
      }
      const verifiedBasis = kind === "published_pace"
        ? estimate.source_url === "https://fineart.ha.com/c/auction-home.zx?saleNo=8256"
          || (estimate.source_url === "https://historia.de/en/auction/182-auction/" && estimate.lots_per_hour === 80)
        : kind === "session_estimate" && estimate.lots_per_hour === 60
          && estimate.source_url === "https://veilinggebouw.dezwaan.nl/wp-content/uploads/Orde-der-veiling-V117-2.pdf";
      if (start === null || !Number.isSafeInteger(estimate.first_lot) || estimate.first_lot <= 0
        || !Number.isSafeInteger(estimate.last_lot) || estimate.last_lot < estimate.first_lot
        || number < estimate.first_lot || number > estimate.last_lot
        || !Number.isFinite(estimate.lots_per_hour) || estimate.lots_per_hour <= 0
        || !verifiedBasis) return null;
      const minutes = (number - estimate.first_lot) * 60 / estimate.lots_per_hour;
      const at = start + minutes * 60000;
      return Number.isFinite(new Date(at).getTime())
        ? {number, time: at, startTime: start, kind, sourceUrl: estimate.source_url,
          firstLot: estimate.first_lot, lastLot: estimate.last_lot, lotsPerHour: estimate.lots_per_hour, minutes}
        : null;
    }
    const baseline = lot.numbering_baseline ?? 0;
    if (!Number.isSafeInteger(baseline) || baseline < 0 || baseline > number) return null;
    const minutes = number - baseline;
    const at = time + minutes * 60000;
    return Number.isFinite(new Date(at).getTime())
      ? {number, time: at, startTime: time, kind: "estimate", sourceUrl: "", minutes, baseline} : null;
  };

  const summarize = (lots) => {
    const groups = new Map();
    lots.forEach((lot) => {
      const name = artistName(lot);
      // Group display labels only. Surname sort keys omit attribution ("After",
      // etc.) and must not be used to combine distinct artist labels.
      const key = artistKey(lot);
      if (!groups.has(key)) groups.set(key, {
        key, name, sortKey: String(lot.artist_sort_key || name), count: 0,
        earliestTime: null, timeLabel: "Time TBA",
        arrivalTime: null, arrivalLotNumber: null, arrivalDisplayLotNumber: null, arrivalHouse: "", arrivalStartTime: null,
        arrivalKind: "", arrivalSourceUrl: "", arrivalMinutes: null,
      });
      const group = groups.get(key);
      group.count += 1;
      const details = lotArrivalDetails(lot);
      const time = details && (details.kind === "catalog_estimate" || lot.arrival_schedule?.lot_number != null
        || (details.kind === "published_timetable" && lot.auction_house === "Auktionshaus Franke")) ? details.startTime
        : typeof lot.event_at === "string" && lot.event_at.trim() ? Date.parse(lot.event_at) : NaN;
      if (Number.isFinite(time) && (group.earliestTime === null || time < group.earliestTime)) {
        group.earliestTime = time;
        // The server formats this in the Calendar timezone, not the browser's.
        group.timeLabel = lot.time || "Time unavailable";
      }
      // Keep the listed time intact, but compare verified sessions when a
      // provider lists the whole day and another lists only the afternoon.
      const start = details ? details.startTime : time;
      if (Number.isFinite(start) && (group.arrivalStartTime === null || start < group.arrivalStartTime)) {
        group.arrivalStartTime = start;
        group.arrivalTime = null;
        group.arrivalLotNumber = null;
        group.arrivalDisplayLotNumber = null;
        group.arrivalHouse = "";
        group.arrivalKind = "";
        group.arrivalSourceUrl = "";
        group.arrivalMinutes = null;
      }
      const number = details?.number ?? null;
      if (details && start === group.arrivalStartTime && number !== null
        && (group.arrivalTime === null || details.time < group.arrivalTime
          || (details.time === group.arrivalTime && number < group.arrivalLotNumber))) {
        group.arrivalTime = details.time;
        group.arrivalLotNumber = number;
        group.arrivalDisplayLotNumber = lot.arrival_lot_number != null || details.kind === "catalog_estimate"
          || lot.arrival_schedule?.lot_number != null ? lot.lot_number : number;
        group.arrivalHouse = lot.auction_house || "";
        group.arrivalKind = details.kind;
        group.arrivalSourceUrl = details.sourceUrl;
        group.arrivalMinutes = details.minutes;
        group.arrivalLotsPerHour = details.lotsPerHour;
        group.arrivalWindow = details.arrivalWindow;
        group.arrivalPaceLabel = details.paceLabel;
        group.arrivalBasis = details.basis;
        group.arrivalFirstLot = details.firstLot;
        group.arrivalLastLot = details.lastLot;
      }
    });
    return Array.from(groups.values());
  };

  const compareNames = (a, b) => a.sortKey.localeCompare(b.sortKey, "en", {sensitivity: "base"})
    || a.name.localeCompare(b.name, "en", {sensitivity: "base"});

  const sorted = (artists, order) => [...artists].sort((a, b) => {
    if (order === "count_desc") return b.count - a.count || compareNames(a, b);
    if (order === "count_asc") return a.count - b.count || compareNames(a, b);
    if (order === "artist_desc") return compareNames(b, a);
    if (order === "time_asc" || order === "arrival_asc") {
      const key = order === "arrival_asc" ? "arrivalTime" : "earliestTime";
      if (a[key] == null) return b[key] == null ? compareNames(a, b) : 1;
      if (b[key] == null) return -1;
      return a[key] - b[key] || compareNames(a, b);
    }
    return compareNames(a, b);
  });

  const formatArrival = (artist, timeZone) => {
    if (artist.arrivalTime == null || !Number.isFinite(artist.arrivalTime)) return "Unavailable";
    const dateFormat = new Intl.DateTimeFormat("en-US", {timeZone, year: "numeric", month: "2-digit", day: "2-digit"});
    const times = artist.arrivalWindow || [artist.arrivalTime];
    const crossesDay = times.some(at => dateFormat.format(artist.earliestTime) !== dateFormat.format(at));
    const clock = new Intl.DateTimeFormat("en-US", {
      timeZone, hour: "numeric", minute: "2-digit", hour12: true,
      second: artist.arrivalKind === "published_closing" && new Date(artist.arrivalTime).getUTCSeconds() ? "2-digit" : undefined,
      ...(crossesDay ? {month: "short", day: "numeric"} : {}),
    });
    return [...new Set(times.map(at => clock.format(at)))].join("–");
  };

  const estimateLotArrival = (lot) => lotArrivalDetails(lot)?.time ?? null;

  const arrivalLabel = (kind) => kind === "published_closing" ? "Lot closes"
    : kind === "closing_start" ? "Lots begin closing"
    : kind === "scheduled_close" ? "Scheduled close"
    : kind === "extended_bidding" ? "Extended bidding starts"
    : kind === "house_call" ? "House call time"
    : kind === "published_timetable" ? "House timetable" : "Est. lot arrival";

  const formatLotArrival = (lot, timeZone) => {
    const details = lotArrivalDetails(lot);
    if (details === null) return "Unavailable";
    return formatArrival({earliestTime: details.startTime, arrivalTime: details.time, arrivalKind: details.kind,
      arrivalWindow: details.arrivalWindow}, timeZone);
  };

  return {artistKey, resolveArtistKey, summarize, sorted, formatArrival, estimateLotArrival, formatLotArrival, lotArrivalDetails, arrivalLabel};
});
