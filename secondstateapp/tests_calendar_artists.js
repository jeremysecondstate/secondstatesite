// Run with node --test. Artist summaries use the full selected day's saved lots.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {test} = require("node:test");
const CalendarArtists = require("./static/secondstateapp/calendar_artists.js");

const names = (artists) => artists.map((artist) => artist.name);

test("Ararity counts the lettered opening lots and gaps before Chagall 1440", () => {
  const zone = "America/Los_Angeles";
  const start = "2027-01-12T18:00:00Z";
  const cards = [["1A", 0, "10:00 AM"], ["2", 5, "10:05 AM"], ["1440", 193, "1:13 PM"]]
    .map(([number, position, clock]) => {
      const card = {source: "Invaluable", artist: number, lot_number: number, event_at: start,
        arrival_estimate: {kind: "catalog_estimate", session_start_at: start, lot_number: number,
          first_lot: "1A", preceding_lots: position, lots_per_hour: 60, basis: "Session order",
          source_url: "https://www.auctionzip.com/auction-catalog/lot_S727S6WXCW"}};
      assert.equal(CalendarArtists.formatLotArrival(card, zone), clock);
      assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), clock);
      assert.equal(CalendarArtists.lotArrivalDetails({...card, event_at: "2027-01-13T18:00:00Z"}), null);
      return card;
    });
  assert.deepEqual(names(CalendarArtists.sorted(CalendarArtists.summarize(cards.reverse()), "arrival_asc")),
    ["1A", "2", "1440"]);
});

test("Maison Vergeau PATRIMONIA I starts with lot one at 5 AM Pacific", () => {
  const zone = "America/Los_Angeles";
  const sale = "https://maison-vergeau.com/ventes/patrimonia-2";
  const start = "2027-01-14T13:00:00Z";
  for (const [number, clock] of [["1", "5:00 AM"], ["7", "5:06 AM"], ["34", "5:33 AM"], ["153", "7:32 AM"]]) {
    const card = {source: "Maison Vergeau", auction_house: "Maison Vergeau", artist: "Example", lot_number: number,
      sale_url: sale, lot_url: sale + "/lots/" + number, event_at: start,
      arrival_estimate: {kind: "catalog_estimate", session_start_at: start, lot_number: number, first_lot: "1",
        preceding_lots: Number(number) - 1, lots_per_hour: 60, source_url: sale, basis: "Sale order"}};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), clock);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), clock);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, event_at: "2027-01-15T13:00:00Z"}), null);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, sale_url: sale + "-other"}), null);
  }
});

test("December 31 Pacific EBTH extensions cross the UTC year boundary", () => {
  const zone = "America/Los_Angeles";
  const cards = [
    ["14664602", "ITMGV56936", "01:21", "01:25:47", "5:25:47 PM"],
    ["14664605", "ITMGV56945", "01:22", "01:23:53", "5:23:53 PM"],
  ].map(([id, number, initial, final, label]) => {
    const url = "https://www.ebth.com/items/" + id + "-print";
    const card = {source: "EBTH", artist: id, lot_number: number, lot_url: url, event_at: "2027-01-01T" + initial + "Z",
      sale_url: "https://www.ebth.com/sales/87928-killer-mod",
      arrival_schedule: {kind: "published_closing", final_close: true, lot_number: number, source_url: url,
        at: "2027-01-01T" + final + "Z"}};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), label);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), label);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, event_at: "2026-12-31T01:21Z"}), null);
    return card;
  });
  assert.deepEqual(names(CalendarArtists.sorted(CalendarArtists.summarize(cards), "arrival_asc")),
    ["14664605", "14664602"]);
});

test("January timed lots keep their individual Pacific clocks and shared soft close", () => {
  const zone = "America/Los_Angeles";
  const examples = [
    ["ArtBid", "111", "artbid.pt/en/lot/271721-portas-ornamentadas", "05T22:55:00", "2:55 PM"],
    ["Bukowskis", "1743659", "www.bukowskis.com/en/lots/1743659-carl-johan-de-geer-marie-louise-i-paris-1967",
      "08T14:55:00", "6:55 AM"],
    ["Éric Caudron", "191", "drouot.com/en/l/36658866", "14T14:35:00", "6:35 AM"],
    ["Auction Partners", "2651", "drouot.com/en/l/36659235", "17T14:14:00", "6:14 AM"],
    ["ArtBid", "94", "artbid.pt/en/lot/271795-album-dos-desenhos-das-antiguidades", "05T22:46:30", "2:46:30 PM"],
    ["Yellow Peacock", "320", "drouot.com/en/l/36656679-picasso", "19T15:40:00", "7:40 AM"],
    ["EBTH", "ITMGW21062", "www.ebth.com/items/14711698-after-henri-matisse-offset-lithograph-goldfish",
      "08T00:46:00", "4:46 PM"],
    ["Pristine Auction", "12257030", "www.pristineauction.com/a12257030-print", "08T03:00:00", "7:00 PM"],
  ];
  for (const [house, number, path, clock, label] of examples) {
    const url = "https://" + path;
    const event = "2027-01-" + clock + "Z";
    const kind = house === "Pristine Auction" ? "scheduled_close" : "published_closing";
    const card = {source: path.startsWith("drouot.com/") ? "Drouot" : house, auction_house: house, artist: "Artist",
      lot_number: number, event_at: event, lot_url: url,
      arrival_schedule: {kind, at: event, lot_number: number, source_url: url}};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), label);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), label);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, lot_number: "1"}), null);
  }
});

test("January 12 simultaneous sessions count their own insertions and omissions", () => {
  const start = "2027-01-12T18:00:00Z";
  const zone = "America/Los_Angeles";
  const cards = [
    ["OYTN616EO8", "524", 587, "7:47 PM"],
    ["P35A9NIPOS", "220", 218, "1:38 PM"],
    ["OYTN616EO8", "172", 185, "1:05 PM"],
    ["P35A9NIPOS", "1", 0, "10:00 AM"],
  ].map(([catalog, number, position, label]) => {
    const card = {source: "Invaluable", artist: number, lot_number: number, event_at: start,
      arrival_estimate: {kind: "catalog_estimate", session_start_at: start, lot_number: number, first_lot: "1",
        preceding_lots: position, lots_per_hour: 60, basis: "Catalog order",
        source_url: "https://www.auctionzip.com/auction-catalog/lot_" + catalog}};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), label);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), label);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, event_at: "2027-01-13T18:00:00Z"}), null);
    return card;
  });
  assert.deepEqual(names(CalendarArtists.sorted(CalendarArtists.summarize(cards), "arrival_asc")),
    ["1", "172", "220", "524"]);
  assert.equal(CalendarArtists.lotArrivalDetails({source: "Invaluable", lot_number: "1095",
    event_at: "2027-01-17T17:00:00Z", arrival_estimate: {kind: "unavailable"}}), null);
});

test("Williamson counts catalog positions from 7:30 AM Pacific and skips absent numbers", () => {
  const start = "2027-01-14T15:30:00Z";
  for (const [number, position, label] of [["1", 0, "7:30 AM"], ["491", 490, "3:40 PM"], ["646", 642, "6:12 PM"]]) {
    const card = {source: "Invaluable", artist: "Example", lot_number: number, event_at: start,
      arrival_estimate: {kind: "catalog_estimate", session_start_at: start, lot_number: number, first_lot: "1",
        preceding_lots: position, lots_per_hour: 60, basis: "Catalog order",
        source_url: "https://www.auctionzip.com/auction-catalog/lot_7Y6B4B0LKD"}};
    assert.equal(CalendarArtists.formatLotArrival(card, "America/Los_Angeles"), label);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], "America/Los_Angeles"), label);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, event_at: "2027-01-15T15:30:00Z"}), null);
  }
});

test("ArtLaRosa 202 uses the single January 8 session and HiBid keeps an unknown order", () => {
  const sale = "https://www.artlarosa.com/uk/auction-0202/modern-art.asp?action=reset";
  const start = "2027-01-08T16:00:00Z";
  const zone = "America/Los_Angeles";
  const cards = [["1", "8:00 AM"], ["134", "10:13 AM"], ["167", "10:46 AM"]].map(([number, label]) => {
    const card = {source: "ArtLaRosa", auction_house: "ArtLaRosa", artist: number, sale_url: sale,
      lot_number: number, event_at: start, arrival_estimate: {kind: "catalog_estimate", source_url: sale,
        session_start_at: start, lot_number: number, first_lot: "1", preceding_lots: Number(number) - 1,
        lots_per_hour: 60, basis: "One minute per lot from lot 1."}};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), label);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), label);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, event_at: "2027-01-09T16:00:00Z"}), null);
    return card;
  });
  assert.deepEqual(names(CalendarArtists.sorted(CalendarArtists.summarize(cards.reverse()), "arrival_asc")),
    ["1", "134", "167"]);
  for (const lot_number of ["403", "446"]) {
    assert.equal(CalendarArtists.lotArrivalDetails({source: "HiBid", lot_number,
      event_at: "2027-01-09T17:00:00Z", arrival_estimate: {kind: "unavailable"}}), null);
  }
});

test("Cuxhaven ended listings and January print closes never add the item ID", () => {
  const zone = "America/Los_Angeles";
  const house = "Auktionshalle Cuxhaven";
  const sale = "https://www.auktionshalle-cuxhaven.com/378-varia-versteigerung--search-1-block-145-browse.html";
  const unknown = {source: house, auction_house: house, lot_number: "5007", event_at: "2026-12-29T10:00Z",
    arrival_schedule: {kind: "unavailable", ended: true}};
  assert.equal(CalendarArtists.lotArrivalDetails(unknown), null);
  for (const [source, number, at, url, label] of [
    [house, "15511", "2026-12-29T16:24:43Z", sale, "8:24 AM"],
    ["ArtBid", "143", "2027-01-05T00:11Z",
      "https://artbid.pt/en/lot/271581-guerreiro-e-monge-romance-historico", "4:11 PM"],
    ["ArtBid", "48", "2027-01-07T22:23:30Z", "https://artbid.pt/en/lot/272133-silva-palmeira-1934", "2:23:30 PM"],
    ["Bukowskis", "1765476", "2027-01-05T16:28Z",
      "https://www.bukowskis.com/en/lots/1765476-antoni-tapies-pointilles", "8:28 AM"],
    ["Bukowskis", "1757548", "2027-01-06T17:56Z",
      "https://www.bukowskis.com/en/lots/1757548-maps-3-pcs", "9:56 AM"],
    ["Bukowskis", "1758041", "2027-01-06T20:20Z",
      "https://www.bukowskis.com/en/lots/1758041-george-rodrigue-untitled", "12:20 PM"],
    ["Bukowskis", "1765738", "2027-01-07T12:45Z",
      "https://www.bukowskis.com/en/lots/1765738-kaj-stenvall-spanish-duke", "4:45 AM"],
    ["Fuji Arts", "1233697", "2027-01-05T19:31Z",
      "https://www.fujiarts.com/edo-era-japanese-prints/hiroshige/1233697-lobster-and-shrimp", "11:31 AM"],
    ["Fuji Arts", "1233763", "2027-01-05T20:33Z",
      "https://www.fujiarts.com/contemporary-japanese-prints/masao-ido/1233763-hearth", "12:33 PM"],
    ["Fuji Arts", "1233768", "2027-01-05T20:38Z",
      "https://www.fujiarts.com/contemporary-japanese-prints/masao-ido/1233768-spring-sunshine-haru-no-hi", "12:38 PM"],
    ["Fuji Arts", "1234028", "2027-01-07T18:36Z",
      "https://www.fujiarts.com/contemporary-japanese-prints/masao-ido/1234028-miyama", "10:36 AM"],
    ["Fuji Arts", "1234130", "2027-01-07T20:18Z",
      "https://www.fujiarts.com/edo-era-japanese-prints/hiroshige/1234130-mishima", "12:18 PM"],
  ]) {
    const card = {source, auction_house: source, lot_number: number, event_at: at, artist: number, lot_url: url,
      arrival_schedule: {kind: source === house ? "house_call" : "published_closing",
        at, lot_number: number, source_url: url}};
    assert.equal(CalendarArtists.lotArrivalDetails(card).time, Date.parse(at));
    assert.equal(CalendarArtists.formatLotArrival(card, zone), label);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), label);
  }
});

test("Cuxhaven 7003 and January Premier use their individual Pacific clocks on cards and summaries", () => {
  const zone = "America/Los_Angeles";
  const house = "Auktionshalle Cuxhaven";
  const sale = "https://www.auktionshalle-cuxhaven.com/378-varia-versteigerung--search-1-block-145-browse.html";
  const cards = [
    [house, "7003", sale, "2026-12-29T10:52:00Z", "house_call", "2026-12-29T10:52:00Z", "2:52 AM"],
    ["EBTH", "ITMGV41720", "https://www.ebth.com/items/14707276-print", "2027-01-04T01:25:00Z",
      "published_closing", "2027-01-04T01:25:40Z", "5:25:40 PM"],
    ["EBTH", "ITMGV41724", "https://www.ebth.com/items/14707283-print", "2027-01-04T01:33:00Z",
      "published_closing", "2027-01-04T01:33:00Z", "5:33 PM"],
  ].map(([source, lot_number, source_url, event_at, kind, at, expected]) => {
    const card = {source, auction_house: source, artist: lot_number, lot_number, lot_url: source_url,
      event_at, arrival_schedule: {kind, at, lot_number, source_url}};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), expected);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), expected);
    return card;
  });
  const groups = CalendarArtists.summarize([...cards].reverse());
  assert.deepEqual(names(CalendarArtists.sorted(groups, "arrival_asc")), cards.map(c => c.artist));
});

test("Copake restarts on day two and counts inserted lots at the house pace", () => {
  const zone = "America/Los_Angeles";
  const cards = [
    ["XN2KONSLVV", 12, "1", "1", 0, "7:00 AM"],
    ["XN2KONSLVV", 12, "1", "498", 515, "12:09 PM"],
    ["U3NPFODR8L", 13, "681", "681", 0, "7:00 AM"],
    ["U3NPFODR8L", 13, "681", "1257", 579, "12:47 PM"],
  ].map(([catalog, day, first, number, position, clock]) => {
    const start = new Date(Date.UTC(2027, 1, day, 15)).toISOString();
    const card = {source: "Invaluable", artist: number, event_at: start, lot_number: number, arrival_estimate: {
      kind: "catalog_estimate", session_start_at: start, lot_number: number, first_lot: first,
      preceding_lots: position, lots_per_hour: 100, basis: "Session order",
      source_url: `https://www.auctionzip.com/auction-catalog/lot_${catalog}`,
    }};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), clock);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), clock);
    return card;
  });
  const groups = CalendarArtists.summarize([...cards].reverse());
  assert.deepEqual(names(CalendarArtists.sorted(groups, "arrival_asc")), cards.map(c => c.artist));
});

test("January sessions use the opening lot, inserted positions and Heritage pace in Pacific time", () => {
  const zone = "America/Los_Angeles";
  const poster = "https://movieposters.ha.com/c/auction-home.zx?saleNo=42196";
  for (const [source, url, day, hour, first, number, position, pace, clock] of [
    ["Heritage", poster, 16, 18, "8001", "8001", 0, 94, "10:00 AM"],
    ["Heritage", poster, 16, 18, "8001", "8154", 153, 94, "11:38 AM"],
    ["Drouot", "https://drouot.com/en/v/188742", 1, 13, "1", "1", 0, 60, "5:00 AM"],
    ["Drouot", "https://drouot.com/en/v/188742", 1, 13, "1", "175", 172, 60, "7:52 AM"],
    ["Drouot", "https://drouot.com/en/v/188742", 1, 13, "1", "255", 250, 60, "9:10 AM"],
    ["Drouot", "https://drouot.com/en/v/188742", 1, 13, "1", "298", 292, 60, "9:52 AM"],
    ["Drouot", "https://drouot.com/en/v/189809", 5, 8, "100188", "100188", 0, 60, "12:00 AM"],
    ["Drouot", "https://drouot.com/en/v/189809", 5, 8, "100188", "430494", 743, 60, "12:23 PM"],
    ["Drouot", "https://drouot.com/en/v/189809", 5, 8, "100188", "456486", 899, 60, "2:59 PM"],
    ["Drouot", "https://drouot.com/en/v/189809", 5, 8, "100188", "460092", 904, 60, "3:04 PM"],
    ["Drouot", "https://drouot.com/en/v/189287", 6, 14, "1", "1", 0, 60, "6:00 AM"],
    ["Drouot", "https://drouot.com/en/v/189287", 6, 14, "1", "44", 40, 60, "6:40 AM"],
    ["Drouot", "https://drouot.com/en/v/190191", 9, 8, "100014", "460414", 696, 120, "5:48 AM"],
    ["Drouot", "https://drouot.com/en/v/190095", 9, 13, "1", "16-a", 16, 60, "5:16 AM"],
    ["Drouot", "https://drouot.com/en/v/190160", 17, 13, "301", "319", 18, 60, "5:18 AM"],
    ["Drouot", "https://drouot.com/en/v/190162", 24, 13, "491", "520", 29, 60, "5:29 AM"],
    ["Drouot", "https://drouot.com/en/v/190474", 24, 13, "1", "1", 0, 60, "5:00 AM"],
    ["Drouot", "https://drouot.com/en/v/190474", 24, 13, "1", "7", 6, 60, "5:06 AM"],
    ["Drouot", "https://drouot.com/en/v/190474", 24, 13, "1", "200", 179, 60, "7:59 AM"],
    ["Invaluable", "https://www.auctionzip.com/auction-catalog/lot_G4Q4QODLPZ", 2, 17, "1000", "1000", 0, 60, "9:00 AM"],
    ["Invaluable", "https://www.auctionzip.com/auction-catalog/lot_G4Q4QODLPZ", 2, 17, "1000", "1183", 185, 60, "12:05 PM"],
    ["Invaluable", "https://www.auctionzip.com/auction-catalog/lot_G4Q4QODLPZ", 2, 17, "1000", "1185", 187, 60, "12:07 PM"],
    ["Invaluable", "https://www.auctionzip.com/auction-catalog/lot_G4Q4QODLPZ", 2, 17, "1000", "1202", 208, 60, "12:28 PM"],
    ["Invaluable", "https://www.auctionzip.com/auction-catalog/lot_2GWOM27V0V", 2, 17, "3000", "3000", 0, 60, "9:00 AM"],
    ["Invaluable", "https://www.auctionzip.com/auction-catalog/lot_2GWOM27V0V", 2, 17, "3000", "3333", 333, 60, "2:33 PM"],
    ["Invaluable", "https://www.auctionzip.com/auction-catalog/lot_D9VPNR01NX", 3, 17, "1", "200", 199, 60, "12:19 PM"],
    ["Invaluable", "https://www.invaluable.com/catalog/Q3KWMJBYMF", 13, 17, "1", "48", 47, 80, "9:35 AM"],
    ["Invaluable", "https://www.invaluable.com/catalog/Q3KWMJBYMF", 13, 17, "1", "160", 161, 80, "11:01 AM"],
    ["Invaluable", "https://www.auctionzip.com/auction-catalog/lot_LO0Z7E3QQ5", 16, 16, "2001", "2205", 204, 60, "11:24 AM"],
    ["Invaluable", "https://www.auctionzip.com/auction-catalog/lot_J4OQJ99DYM", 17, 16, "3001", "3001", 0, 60, "8:00 AM"],
    ["Invaluable", "https://www.auctionzip.com/auction-catalog/lot_J4OQJ99DYM", 17, 16, "3001", "3079", 78, 60, "9:18 AM"],
    ["Invaluable", "https://www.auctionzip.com/auction-catalog/lot_J4OQJ99DYM", 17, 16, "3001", "3517", 516, 60, "4:36 PM"],
    ["Invaluable", "https://www.invaluable.com/catalog/ZZC8YBLO7J", 3, 17, "1", "1", 0, 60, "9:00 AM"],
    ["Invaluable", "https://www.invaluable.com/catalog/ZZC8YBLO7J", 3, 17, "1", "162", 159, 60, "11:39 AM"],
    ["Invaluable", "https://www.invaluable.com/catalog/ZZC8YBLO7J", 3, 17, "1", "268", 263, 60, "1:23 PM"],
    ["Invaluable", "https://www.auctionzip.com/auction-catalog/lot_AZNLESYMV7", 17, 16, "1", "1", 0, 60, "8:00 AM"],
    ["Invaluable", "https://www.auctionzip.com/auction-catalog/lot_AZNLESYMV7", 17, 16, "1", "56", 55, 60, "8:55 AM"],
    ["Invaluable", "https://www.auctionzip.com/auction-catalog/lot_AZNLESYMV7", 17, 16, "1", "57", 56, 60, "8:56 AM"],
    ["Invaluable", "https://www.auctionzip.com/auction-catalog/lot_AZNLESYMV7", 17, 16, "1", "201", 199, 60, "11:19 AM"],
    ["Invaluable", "https://www.auctionzip.com/auction-catalog/lot_X1LAQQ0MXE", 10, 16, "1", "295", 360, 75, "12:48 PM"],
    ["Invaluable", "https://www.auctionzip.com/auction-catalog/lot_9I2U2P1GZY", 17, 17, "1", "149", 154, 60, "11:34 AM"],
  ]) {
    const start = new Date(Date.UTC(2027, 0, day, hour)).toISOString();
    const card = {source, artist: "Example", event_at: start, lot_number: number, arrival_estimate: {
      kind: "catalog_estimate", session_start_at: start, lot_number: number, first_lot: first,
      preceding_lots: position, lots_per_hour: pace, source_url: url, basis: "Session order",
    }};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), clock);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), clock);
    if (source === "Heritage") {
      card.arrival_estimate.source_url = poster.replace("42196", "42197");
      assert.equal(CalendarArtists.lotArrivalDetails(card), null);
    }
  }
});

test("Saint Val accounts for eight withdrawals and three inserts from the 5:10 AM Pacific opening", () => {
  const zone = "America/Los_Angeles";
  const start = "2027-01-01T13:10:00Z";
  for (const [number, position, label] of [
    ["1", 0, "5:10 AM"], ["88", 81, "6:31 AM"], ["190-2", 182, "8:12 AM"],
    ["265", 259, "9:29 AM"], ["313", 307, "10:17 AM"],
  ]) {
    const card = {source: "Drouot", artist: "Example", event_at: start, lot_number: number, arrival_estimate: {
      kind: "catalog_estimate", session_start_at: start, lot_number: number, first_lot: "1",
      preceding_lots: position, lots_per_hour: 60, source_url: "https://drouot.com/en/v/189459", basis: "Catalog order",
    }};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), label);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), label);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, event_at: "2027-01-02T13:10:00Z"}), null);
  }
});

test("COLLECTive Hudson shows when lots begin closing on January 10 without a lot offset", () => {
  const zone = "America/Los_Angeles";
  const source = "https://timed.collectivehudson.com/#new-year-sale";
  for (const number of ["1", "32", "256", "459", "460"]) {
    const card = {source: "Drouot", auction_house: "COLLECTive Hudson", artist: "Example",
      sale_url: "https://drouot.com/en/v/190203", lot_number: number, event_at: "2027-01-10T15:00:00Z",
      arrival_schedule: {kind: "closing_start", at: "2027-01-10T16:00:00Z", lot_number: number, source_url: source}};
    const artist = CalendarArtists.summarize([card])[0];
    assert.equal(CalendarArtists.formatLotArrival(card, zone), "8:00 AM");
    assert.equal(CalendarArtists.formatArrival(artist, zone), "8:00 AM");
    assert.equal(CalendarArtists.arrivalLabel(artist.arrivalKind), "Lots begin closing");
    assert.equal(CalendarArtists.lotArrivalDetails({...card, sale_url: "https://drouot.com/en/v/190204"}), null);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, event_at: "2027-01-11T15:00:00Z"}), null);
  }
});

test("Auction Partners item clocks keep seconds without a lot number offset", () => {
  const zone = "America/Los_Angeles";
  for (const [number, item, time, clock] of [
    ["3413", "36639582", "12:23:30", "4:23:30 AM"], ["4503", "36640339", "18:42:00", "10:42 AM"],
  ]) {
    const event = "2027-01-16T" + time + "Z";
    const url = "https://drouot.com/en/l/" + item;
    const card = {source: "Drouot", auction_house: "Auction Partners", artist: "Example", lot_number: number,
      lot_url: url, event_at: event, arrival_schedule: {
        kind: "published_closing", at: event, source_url: url, lot_number: number,
      }};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), clock);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), clock);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, event_at: "2027-01-16T11:00:00Z"}), null);
  }
});

test("Roland NY counts the full January 9 sale before the late prints", () => {
  const zone = "America/Los_Angeles";
  const start = "2027-01-09T15:00:00Z";
  for (const [number, position, clock] of [["1", 0, "7:00 AM"], ["629", 292, "11:52 AM"], ["726", 377, "1:17 PM"]]) {
    const card = {source: "Invaluable", auction_house: "Roland Auctions NY", artist: "Example", lot_number: number,
      event_at: start, arrival_estimate: {kind: "catalog_estimate", session_start_at: start, lot_number: number,
        first_lot: "1", preceding_lots: position, lots_per_hour: 60,
        source_url: "https://www.liveauctioneers.com/catalog/442406_january-9-estate-auction/", basis: "Sale order"}};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), clock);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), clock);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, event_at: "2027-01-10T15:00:00Z"}), null);
  }
});

test("Sala Retiro skips lots 77 and 170 in both the card and artist summary", () => {
  const zone = "America/Los_Angeles";
  const start = "2026-12-29T17:00:00Z";
  for (const [number, position, clock] of [
    ["1", 0, "9:00 AM"], ["80", 78, "10:18 AM"], ["181", 178, "11:58 AM"], ["188", 185, "12:05 PM"],
  ]) {
    const card = {source: "Drouot", auction_house: "Sala Retiro Subastas", artist: "Example", lot_number: number,
      event_at: start, arrival_estimate: {kind: "catalog_estimate", session_start_at: start, lot_number: number,
        first_lot: "1", preceding_lots: position, lots_per_hour: 60, source_url: "https://drouot.com/en/v/189873",
        basis: "Sale order"}};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), clock);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), clock);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, event_at: "2026-12-30T17:00:00Z"}), null);
  }
});

test("Rhoswens uses the house catalog order only for its January 17 session", () => {
  const zone = "America/Los_Angeles";
  const start = "2027-01-17T18:00:00Z";
  const source = "https://www.bidsquare.com/auctions/rhoswens/the-winter-fine-art-rugs-auction-26016";
  for (const [number, position, clock] of [
    ["100", 0, "10:00 AM"], ["154", 54, "10:54 AM"], ["162", 62, "11:02 AM"],
    ["284", 182, "1:02 PM"], ["286", 183, "1:03 PM"], ["301", 198, "1:18 PM"],
    ["464", 285, "2:45 PM"], ["466", 286, "2:46 PM"],
    ["487", 307, "3:07 PM"], ["488", 308, "3:08 PM"], ["494", 314, "3:14 PM"],
    ["500", 315, "3:15 PM"], ["536", 340, "3:40 PM"], ["550", 354, "3:54 PM"],
  ]) {
    const card = {source: "Drouot", auction_house: "Rhoswens", artist: "Example", lot_number: number,
      event_at: start, arrival_estimate: {kind: "catalog_estimate", session_start_at: start, lot_number: number,
        first_lot: "100", preceding_lots: position, lots_per_hour: 60, source_url: source, basis: "Session order"}};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), clock);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), clock);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, auction_house: "Other"}), null);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, event_at: "2027-01-18T18:00:00Z"}), null);
    assert.equal(CalendarArtists.lotArrivalDetails({...card,
      arrival_estimate: {...card.arrival_estimate, preceding_lots: 356}}), null);
  }
});

test("January 4 EBTH cards sort by item seconds within the same Pacific minute", () => {
  const zone = "America/Los_Angeles";
  const cards = [
    ["14707355", "ITMGV76752", "31", "20", "4:31:20 PM"],
    ["14701347", "ITMGV78006", "42", "00", "4:42 PM"],
    ["14698933", "ITMGV78880", "54", "20", "4:54:20 PM"],
    ["14698937", "ITMGV78893", "54", "40", "4:54:40 PM"],
  ].map(([item, number, minute, second, label]) => {
    const url = "https://www.ebth.com/items/" + item + "-print";
    const start = "2027-01-05T00:" + minute + ":";
    const card = {source: "EBTH", artist: item, lot_url: url, lot_number: number, event_at: start + "00Z",
      arrival_schedule: {kind: "published_closing", lot_number: number, source_url: url, at: start + second + "Z"}};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), label);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), label);
    return card;
  });
  const artists = CalendarArtists.summarize([...cards].reverse());
  assert.deepEqual(names(CalendarArtists.sorted(artists, "arrival_asc")), cards.map(card => card.artist));
});

test("January 1 EBTH cards and artist summaries use the Pacific item close", () => {
  const zone = "America/Los_Angeles";
  const cards = [
    ["14707277", "ITMGV41721", "00:30", "40", "4:30:40 PM"],
    ["14707279", "ITMGV41723", "00:38", "00", "4:38 PM"],
    ["14707278", "ITMGV41722", "00:51", "40", "4:51:40 PM"],
    ["14704884", "ITMA000OT2", "01:00", "20", "5:00:20 PM"],
    ["14692757", "ITMGV79457", "01:20", "20", "5:20:20 PM"],
  ].map(([item, number, slot, seconds, expected]) => {
    const url = `https://www.ebth.com/items/${item}-print`;
    const card = {source: "EBTH", artist: item, lot_url: url, lot_number: number, event_at: `2027-01-02T${slot}:00Z`,
      arrival_schedule: {kind: "published_closing", lot_number: number, source_url: url, at: `2027-01-02T${slot}:${seconds}Z`}};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), expected);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), expected);
    return card;
  });
  const artists = CalendarArtists.summarize([...cards].reverse());
  assert.deepEqual(names(CalendarArtists.sorted(artists, "arrival_asc")), cards.map(card => card.artist));
});

test("EBTH final closes replace the scheduled item clock only in the verified sales", () => {
  const zone = "America/Los_Angeles";
  const url = "https://www.ebth.com/items/14698523-after-corinne-hartley";
  const card = {source: "EBTH", lot_number: "ITMGV78814", lot_url: url, event_at: "2026-12-26T02:12:00Z",
    sale_url: "https://www.ebth.com/sales/90128-stately-living", artist: "Corinne Hartley",
    arrival_schedule: {kind: "published_closing", at: "2026-12-26T02:15:01Z", lot_number: "ITMGV78814",
      source_url: url, final_close: true}};
  assert.equal(CalendarArtists.formatLotArrival(card, zone), "6:15:01 PM");
  assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), "6:15:01 PM");
  assert.equal(CalendarArtists.lotArrivalDetails({...card, sale_url: "https://www.ebth.com/sales/90003-playtime-flashback"}), null);
  assert.equal(CalendarArtists.lotArrivalDetails({...card, event_at: "2026-12-27T02:12:00Z"}), null);
  assert.equal(CalendarArtists.lotArrivalDetails({...card, arrival_schedule: {...card.arrival_schedule, final_close: false}}), null);
});

test("December 28 final clocks use Pacific time, even for a renumbered ArtBid item", () => {
  const zone = "America/Los_Angeles";
  const bukowskis = "https://www.bukowskis.com/en/lots";
  const ebth = "https://www.ebth.com/sales/89790-pop-art-retro-chic";
  const cards = [
    ["EBTH", ebth, "ITMGV41683", "https://www.ebth.com/items/14704012-pablo-picasso-linoleum-cut-the-broken-lance-1962",
      "29T00:50:00", "29T00:50:22", "4:50:22 PM"],
    ["EBTH", ebth, "ITMGV41676", "https://www.ebth.com/items/14703970-pablo-picasso-linoleum-cut-femme-couchee-et-guitariste-1962",
      "29T01:01:00", "29T01:01:57", "5:01:57 PM"],
    ["ArtBid", "https://artbid.pt/en/auction/5176/furniture-decoration", "39",
      "https://artbid.pt/en/lot/270758-reproducao-promocional-de-herding-sheep-in-snow-c-1910",
      "28T23:19:30", "28T23:18:30", "3:18:30 PM"],
    ["Bukowskis", bukowskis, "1763156", bukowskis + "/1763156-lars-tunebo-the-lv-mystery",
      "28T18:42:00", "28T18:45:00", "10:45 AM"],
    ["Bukowskis", bukowskis, "1759282", bukowskis + "/1759282-helene-schjerfbeck-helene-schjerfbeck-portfolio",
      "28T19:18:00", "28T19:27:00", "11:27 AM"],
  ].map(([source, sale_url, number, url, initial, closed, label]) => {
    const card = {source, sale_url, artist: number, lot_url: url, event_at: "2026-12-" + initial + "Z",
      lot_number: number, arrival_schedule: {kind: "published_closing", lot_number: number, source_url: url,
        at: "2026-12-" + closed + "Z", final_close: true}};
    if (source === "ArtBid") Object.assign(card, {lot_number: "38", arrival_lot_number: number});
    assert.equal(CalendarArtists.formatLotArrival(card, zone), label);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), label);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, sale_url: sale_url + "/other"}), null);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, event_at: card.arrival_schedule.at}), null);
    return card;
  });
  assert.deepEqual(names(CalendarArtists.sorted(CalendarArtists.summarize(cards), "arrival_asc")),
    ["1763156", "1759282", "39", "ITMGV41683", "ITMGV41676"]);
});

test("December 29–30 extended closes retain seconds, listing identity and Pacific arrival order", () => {
  const zone = "America/Los_Angeles";
  const artbid = "https://artbid.pt/en/auction/5178/modern-contemporary-art";
  const sale = "https://www.bukowskis.com/en/auctions/online/F947/lots";
  const item = "https://www.bukowskis.com/en/auctions/F947/lots/";
  const cards = [
    ["EBTH", "https://www.ebth.com/sales/90298-literary-grand-tour-signed-first-editions-with-global-accoutrements",
      "ITMGV18937", "https://www.ebth.com/items/14693972-after-rembrandt-heliogravure-self-portrait-with-plumed-cap-c-1883",
      "31T02:31:00", "31T02:32:05", "6:32:05 PM"],
    ["EBTH", "https://www.ebth.com/sales/89791-fine-modern-art", "ITMGV41672",
      "https://www.ebth.com/items/14704008-joan-miro-color-lithograph-for-derriere-le-miroir-1965",
      "30T00:44:00", "30T00:44:32", "4:44:32 PM"],
    ["ArtBid", artbid, "21", "https://artbid.pt/en/lot/270941-jorge-martins-1940",
      "29T23:10:00", "29T23:13:00", "3:13 PM"],
    ["ArtBid", artbid, "58", "https://artbid.pt/en/lot/271178-vista-de-nuremberga",
      "29T23:28:30", "29T23:31:30", "3:31:30 PM"],
    ["Bukowskis", sale, "1761335", item + "1761335-roland-svensson-aktersalongen",
      "29T20:46:00", "29T20:55:00", "12:55 PM"],
    ["Bukowskis", sale, "1761350", item + "1761350-roland-svensson-four-colour-lithographs-dagar-i-skargarden",
      "29T20:48:00", "29T20:54:00", "12:54 PM"],
  ].map(([source, sale_url, number, url, initial, closed, label]) => {
    const card = {source, sale_url, artist: number, lot_url: url, event_at: "2026-12-" + initial + "Z",
      lot_number: number, arrival_schedule: {kind: "published_closing", lot_number: number, source_url: url,
        at: "2026-12-" + closed + "Z", final_close: true}};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), label);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), label);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, sale_url: sale_url + "/other"}), null);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, event_at: card.arrival_schedule.at}), null);
    return card;
  });
  assert.deepEqual(names(CalendarArtists.sorted(CalendarArtists.summarize(cards), "arrival_asc")),
    ["1761350", "1761335", "21", "58", "ITMGV41672", "ITMGV18937"]);
});

test("Dorotheum keeps December 30 extensions separate from January print clocks", () => {
  const zone = "America/Los_Angeles";
  const cards = [
    ["26", "10469686", "08", "10"], ["76", "10469836", "25", "27"], ["98", "10469902", "32", "38"],
  ].map(([lot_number, id, original, end]) => {
    const lot_url = "https://www.dorotheum.com/en/l/" + id;
    const card = {source: "Dorotheum", artist: lot_number, lot_number, lot_url,
      sale_url: "https://www.dorotheum.com/en/a/127669", event_at: "2026-12-30T16:" + original + "Z",
      arrival_schedule: {kind: "published_closing", final_close: true, lot_number, source_url: lot_url,
        at: "2026-12-30T16:" + end + "Z"}};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), "8:" + end + " AM");
    assert.equal(CalendarArtists.lotArrivalDetails({...card, sale_url: "https://www.dorotheum.com/en/a/128185"}), null);
    return card;
  });
  assert.deepEqual(names(CalendarArtists.sorted(CalendarArtists.summarize(cards.reverse()), "arrival_asc")),
    ["26", "76", "98"]);
});

test("December 30 Bukowskis extensions apply only to the verified clocks and catalogs", () => {
  const zone = "America/Los_Angeles";
  const base = "https://www.bukowskis.com/en/";
  const cards = [
    ["E1420", "1762393", "11:33", "11:36", "3:36 AM"],
    ["E1420", "1758670", "11:57", "12:03", "4:03 AM"],
    ["E1420", "1745626", "16:54", "17:15", "9:15 AM"],
    ["F925", "1750266", "19:14", "19:17", "11:17 AM"],
    ["", "1678718", "10:00", "10:03", "2:03 AM"],
  ].map(([sale, number, original, final, clock]) => {
    const sale_url = sale ? base + "auctions/online/" + sale + "/lots" : base + "lots";
    const lot_url = sale_url.replace("online/", "") + "/" + number + "-print";
    const card = {source: "Bukowskis", artist: number, lot_number: number, sale_url, lot_url,
      event_at: "2026-12-30T" + original + "Z", arrival_schedule: {kind: "published_closing",
        at: "2026-12-30T" + final + "Z", final_close: true, lot_number: number, source_url: lot_url}};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), clock);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), clock);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, sale_url: sale_url + "/other"}), null);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, event_at: card.arrival_schedule.at}), null);
    return card;
  });
  assert.deepEqual(names(CalendarArtists.sorted(CalendarArtists.summarize(cards), "arrival_asc")),
    ["1678718", "1762393", "1758670", "1745626", "1750266"]);
});

test("Landmark Encore uses Zao's extended close only for the correct sale and day", () => {
  const zone = "America/Los_Angeles";
  const url = "https://www.ebth.com/items/14688981-zao-wou-ki-wood-engraving-from-oeuvre-poetique-by-saint-john-perse-1965";
  const card = {source: "EBTH", lot_number: "ITMGV47543", lot_url: url, event_at: "2026-12-28T01:31:00Z",
    sale_url: "https://www.ebth.com/sales/90752-landmark-encore", artist: "Zao Wou-Ki",
    arrival_schedule: {kind: "published_closing", at: "2026-12-28T01:31:12Z", lot_number: "ITMGV47543",
      source_url: url, final_close: true}};
  assert.equal(CalendarArtists.formatLotArrival(card, zone), "5:31:12 PM");
  assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), "5:31:12 PM");
  assert.equal(CalendarArtists.lotArrivalDetails({...card, sale_url: "https://www.ebth.com/sales/90129-timeless-charm"}), null);
  assert.equal(CalendarArtists.lotArrivalDetails({...card, event_at: "2026-12-27T01:31:00Z"}), null);
});

test("December 26 Pacific EBTH final clocks stay with their sale and sort by actual close", () => {
  const zone = "America/Los_Angeles";
  const cards = [
    ["89789-modern-estate", "14697219", "ITMGV41068", "01:05:00", "01:07:59", "5:07:59 PM"],
    ["89853-earthy-elegance", "14701042", "ITMGV39428", "00:41:00", "01:05:03", "5:05:03 PM"],
    ["89935-curated-world-masterpieces", "14703979", "ITMGV41682", "00:34:00", "00:34:32", "4:34:32 PM"],
    ["89999-hobby-vault", "14691163", "ITMGT27005", "01:08:40", "01:27:28", "5:27:28 PM"],
    ["90129-timeless-charm", "14699571", "ITMGV78689", "02:22:20", "02:26:30", "6:26:30 PM"],
  ].map(([sale, id, number, original, closed, label]) => {
    const url = "https://www.ebth.com/items/" + id + "-print";
    const card = {source: "EBTH", lot_number: number, lot_url: url, artist: number,
      sale_url: "https://www.ebth.com/sales/" + sale, event_at: "2026-12-27T" + original + "Z",
      arrival_schedule: {kind: "published_closing", lot_number: number, source_url: url,
        at: "2026-12-27T" + closed + "Z", final_close: true}};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), label);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), label);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, sale_url: "https://www.ebth.com/sales/90128-stately-living"}), null);
    return card;
  });
  assert.deepEqual(names(CalendarArtists.sorted(CalendarArtists.summarize(cards), "arrival_asc")),
    [2, 1, 0, 3, 4].map(i => cards[i].artist));
});

test("Fuji Arts early purchases have no future lot or artist ETA", () => {
  for (const [number, clock] of [["1232228", "27T18:27"], ["1232709", "29T20:42"], ["1232981", "31T18:44"]]) {
    const card = {source: "Fuji Arts", artist: "Example", lot_number: number, event_at: "2026-12-" + clock + "Z",
      arrival_schedule: {kind: "unavailable", closed_early: true}};
    assert.equal(CalendarArtists.lotArrivalDetails(card), null);
    assert.equal(CalendarArtists.formatLotArrival(card, "America/Los_Angeles"), "Unavailable");
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], "America/Los_Angeles"), "Unavailable");
  }
});

test("ArtBid uses the final close once and sorts it after the original slot", () => {
  const zone = "America/Los_Angeles";
  const url = "https://artbid.pt/en/lot/270615-paulo-ossiao-1952";
  const card = {source: "ArtBid", artist: "Paulo Ossião", lot_number: "20", lot_url: url,
    sale_url: "https://artbid.pt/en/auction/5175/modern-contemporary-art", event_at: "2026-12-27T23:09:30Z",
    arrival_schedule: {kind: "published_closing", at: "2026-12-27T23:12:30Z", lot_number: "20",
      source_url: url, final_close: true}};
  assert.equal(CalendarArtists.formatLotArrival(card, zone), "3:12:30 PM");
  assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), "3:12:30 PM");
  assert.equal(CalendarArtists.lotArrivalDetails({...card, sale_url: "https://artbid.pt/en/auction/5185/books"}), null);
  assert.equal(CalendarArtists.lotArrivalDetails({...card, event_at: "2026-12-27T23:12:30Z"}), null);
  const other = {artist: "Other", lot_number: "1", event_at: "2026-12-27T23:10:00Z", numbering_baseline: 1};
  assert.deepEqual(CalendarArtists.sorted(CalendarArtists.summarize([card, other]), "arrival_asc")
    .map(group => group.name), ["Other", "Paulo Ossião"]);
});

test("Pacific timed closes retain seconds and ignore inventory number offsets", () => {
  const zone = "America/Los_Angeles";
  for (const [source, number, url, event, at, kind, expected] of [
    ["EBTH", "ITMGV76588", "https://www.ebth.com/items/14703645-after-caroline-gold",
      "2027-01-02T00:37:20Z", "2027-01-02T00:37:20Z", "published_closing", "4:37:20 PM"],
    ["EBTH", "ITMGV79002", "https://www.ebth.com/items/14693802-wayland-moore",
      "2027-01-02T00:50:20Z", "2027-01-02T00:50:20Z", "published_closing", "4:50:20 PM"],
    ["Bukowskis", "1764296", "https://www.bukowskis.com/en/lots/1764296-jim-davis-the-doctor-s-office",
      "2027-01-02T19:34Z", "2027-01-02T19:34Z", "published_closing", "11:34 AM"],
    ["Bukowskis", "1762796", "https://www.bukowskis.com/en/lots/1762796-beverloo-corneille",
      "2027-01-02T20:30Z", "2027-01-02T20:30Z", "published_closing", "12:30 PM"],
    ["Bukowskis", "1764637", "https://www.bukowskis.com/en/lots/1764637-maya-eizin-oijer-i-begynnelsen-kattunge-med-slutna-ogon-ii",
      "2027-01-02T16:00Z", "2027-01-02T16:00Z", "published_closing", "8:00 AM"],
    ["Bukowskis", "1739130", "https://www.bukowskis.com/en/lots/1739130-marc-chagall-daphnis-et-chloe",
      "2027-01-03T17:20Z", "2027-01-03T17:20Z", "published_closing", "9:20 AM"],
    ["Bukowskis", "1764947", "https://www.bukowskis.com/en/lots/1764947-tony-landberg-playboy-rosella-armani-missoni",
      "2027-01-03T20:48Z", "2027-01-03T20:48Z", "published_closing", "12:48 PM"],
    ["Bukowskis", "1760059", "https://www.bukowskis.com/en/lots/1760059-bengt-orup-composition-high-pressure-laminate-signed-in-the-print-1950s",
      "2027-01-02T17:04Z", "2027-01-02T17:04Z", "published_closing", "9:04 AM"],
    ["Bukowskis", "1765479", "https://www.bukowskis.com/en/lots/1765479-james-rosenquist-miles",
      "2027-01-04T14:24Z", "2027-01-04T14:24Z", "published_closing", "6:24 AM"],
    ["Bukowskis", "1739108", "https://www.bukowskis.com/en/lots/1739108-paul-klee-after-l-hiver",
      "2027-01-04T15:16Z", "2027-01-04T15:16Z", "published_closing", "7:16 AM"],
    ["Fuji Arts", "1233104", "https://www.fujiarts.com/clearance-japanese-prints/2999/hiroshige/1233104-drastic-price-reduction-moved-to-clearance-act-fast",
      "2027-01-01T18:05Z", "2027-01-01T18:05Z", "published_closing", "10:05 AM"],
    ["Fuji Arts", "1233193", "https://www.fujiarts.com/clearance-japanese-prints/2999/hiroshige/1233193-drastic-price-reduction-moved-to-clearance-act-fast",
      "2027-01-02T18:17Z", "2027-01-02T18:17Z", "published_closing", "10:17 AM"],
    ["ArtBid", "1", "https://artbid.pt/en/lot/271525-tres-seculos-no-mar-coleccao-completa-32-vols",
      "2027-01-04T23:00Z", "2027-01-04T23:00Z", "published_closing", "3:00 PM"],
    ["ArtBid", "8", "https://artbid.pt/en/lot/271526-mapas-historicos-brasileiros",
      "2027-01-04T23:03:30Z", "2027-01-04T23:03:30Z", "published_closing", "3:03:30 PM"],
    ["ArtBid", "6", "https://artbid.pt/en/lot/271811-jose-de-guimaraes",
      "2027-01-05T22:02:30Z", "2027-01-05T22:02:30Z", "published_closing", "2:02:30 PM"],
    ["Pristine Auction", "13735466", "https://www.pristineauction.com/a13735466-Nolan-Ryan-Signed-Custom-Framed-Neiman-Art-Print-with-Vintage-Pin-PSA",
      "2026-12-30T03:00Z", "2026-12-30T03:00Z", "scheduled_close", "7:00 PM"],
    ["Pristine Auction", "13701083", "https://www.pristineauction.com/a13701083-vintage-muhammad-ali",
      "2026-12-27T03:00Z", "2026-12-27T03:00Z", "scheduled_close", "7:00 PM"],
    ["Pristine Auction", "13302875", "https://www.pristineauction.com/a13302875-George-Rodrigue-Signed-Blue-Dog-975x12-Lithograph-PSA",
      "2026-12-31T03:00Z", "2026-12-31T03:00Z", "scheduled_close", "7:00 PM"],
    ["Pristine Auction", "13721403", "https://www.pristineauction.com/a13721403-ralph-macchio",
      "2027-01-02T03:00Z", "2027-01-02T03:00Z", "scheduled_close", "7:00 PM"],
    ["Pristine Auction", "13721144", "https://www.pristineauction.com/a13721144-tom-weiskopf",
      "2027-01-02T03:00Z", "2027-01-02T03:00Z", "scheduled_close", "7:00 PM"],
    ["Pristine Auction", "13302709", "https://www.pristineauction.com/a13302709-2-liberties",
      "2027-01-01T03:00Z", "2027-01-01T03:00Z", "scheduled_close", "7:00 PM"],
    ["EBTH", "ITMGV76761", "https://www.ebth.com/items/14707357-after-picasso-offset-lithograph-bouquet-of-peace",
      "2027-01-03T01:18Z", "2027-01-03T01:18:40Z", "published_closing", "5:18:40 PM"],
    ["EBTH", "ITMGV78021", "https://www.ebth.com/items/14701338-leroy-neiman",
      "2027-01-01T01:04Z", "2027-01-01T01:04:40Z", "published_closing", "5:04:40 PM"],
    ["EBTH", "ITMGV76981", "https://www.ebth.com/items/14704413-isaac-stern-signed-carnegie-hall-print-1999",
      "2027-01-01T00:31:40Z", "2027-01-01T00:31:40Z", "published_closing", "4:31:40 PM"],
    ["Bruun Rasmussen", "2652/4334", "https://bruun-rasmussen.dk/m/lots/C4F411164B1B",
      "2026-12-27T15:51:20Z", "2026-12-27T15:51:20Z", "published_closing", "7:51:20 AM"],
  ]) {
    const card = {source, lot_number: number, lot_url: url, event_at: event,
      arrival_schedule: {kind, at, lot_number: number, source_url: url}};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), expected);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), expected);
  }
});

test("January 12 catalog clocks start at lot 100 and show each house's pace window", () => {
  const zone = "America/Los_Angeles";
  for (const [start, url, number, expected] of [
    ["2027-01-12T18:00Z", "www.auctionzip.com/auction-catalog/lot_8FMMHD5BBT", "100", "10:00 AM"],
    ["2027-01-12T18:00Z", "www.auctionzip.com/auction-catalog/lot_8FMMHD5BBT", "266", "12:22 PM–12:46 PM"],
    ["2027-01-12T17:00Z", "www.liveauctioneers.com/catalog/443128_essential-design/", "309", "11:59 AM–12:29 PM"],
  ]) {
    const card = {artist: "Example", source: "Invaluable", event_at: start, lot_number: number, arrival_estimate: {
      kind: "catalog_estimate", session_start_at: start, lot_number: number, first_lot: "100",
      preceding_lots: Number(number) - 100, lots_per_hour: 65, min_lots_per_hour: 60, max_lots_per_hour: 70,
      source_url: "https://" + url, basis: "Catalog order",
    }};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), expected);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), expected);
  }
});

test("Historia 183 resets the estimate at each Berlin category opening", () => {
  const zone = "America/Los_Angeles";
  const cards = [];
  const catalogs = {23: "NIAEDHDF0X", 25: "40PDG7RQCW", 26: "W018FVTKUY", 27: "8A0KYDYQVV", 28: "GDSOJM0CW8"};
  for (const [day, first, number, position, expected] of [
    [23, "4000", "4000", 0, "1:00 AM"], [23, "4000", "4035", 35, "1:26 AM"],
    [25, "4800", "4800", 0, "1:00 AM"], [25, "4800", "5009", 209, "3:37 AM"],
    [26, "6000", "6000", 0, "3:30 AM"], [26, "6000", "6050", 50, "4:08 AM"],
    [27, "7000", "7000", 0, "1:00 AM"], [27, "7000", "7088", 88, "2:06 AM"],
    [27, "7200", "7200", 0, "2:30 AM"], [27, "7200", "7295", 95, "3:41 AM"],
    [28, "8000", "8000", 0, "1:00 AM"], [28, "8000", "8071", 71, "1:53 AM"],
  ]) {
    const date = "2027-01-" + day + "T";
    const listed = date + (day === 26 ? "11:30Z" : "09:00Z");
    const card = {artist: number, source: "Invaluable", auction_house: "Historia Auctionata",
      event_at: listed, lot_number: number, arrival_estimate: {
        kind: "catalog_estimate", session_start_at: first === "7200" ? date + "10:30Z" : listed,
        first_lot: first, lot_number: number, preceding_lots: position, lots_per_hour: 80,
        source_url: "https://www.auctionzip.com/auction-catalog/lot_" + catalogs[day], basis: "Full catalog order",
      }};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), expected);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), expected);
    cards.push(card);
  }
  const artists = CalendarArtists.summarize([...cards].reverse());
  assert.deepEqual(names(CalendarArtists.sorted(artists, "arrival_asc")), cards.map(card => card.artist));
});

test("Potomack displays the published close after 257A without another lot offset", () => {
  const zone = "America/Los_Angeles";
  const lot_url = "https://www.invaluable.com/auction-lot/arthur-rackham-undine-signed-vellum-bound-limited-edition-1909-357-c-a914c3c5aa";
  const card = {source: "Invaluable", artist: "Arthur Rackham", lot_number: "357", lot_url,
    event_at: "2027-01-26T20:53Z", arrival_schedule: {
      kind: "published_closing", at: "2027-01-26T20:54Z", lot_number: "357", source_url: lot_url,
    }};
  assert.equal(CalendarArtists.formatLotArrival(card, zone), "12:54 PM");
  assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), "12:54 PM");
});

test("Winter timed auctions and the May Gardner sale use their own Pacific deadlines", () => {
  const zone = "America/Los_Angeles";
  for (const [source, number, url, at, kind, label] of [
    ["Pristine Auction", "13739449", "https://www.pristineauction.com/a13739449-muhammad-ali",
      "2027-01-03T03:00Z", "scheduled_close", "7:00 PM"],
    ["Bukowskis", "1763150", "https://www.bukowskis.com/en/lots/1763150-diederik-van-apple-the-godfather-signed-and-numbered-verso",
      "2027-01-06T14:57Z", "published_closing", "6:57 AM"],
    ["ArtBid", "15", "https://artbid.pt/en/lot/272085-cartaz-50-anos-de-carreira-de-amalia-rodrigues",
      "2027-01-06T23:07Z", "published_closing", "3:07 PM"],
    ["EBTH", "ITMGV41702", "https://www.ebth.com/items/14706894-alexander-calder-color-lithograph-for-derriere-le-miroir-1973",
      "2027-01-07T00:33Z", "published_closing", "4:33 PM"],
    ["Drouot", "162", "https://drouot.com/en/l/36648681", "2027-01-16T13:17:30Z", "published_closing", "5:17:30 AM"],
    ["Drouot", "144", "https://drouot.com/en/l/36649957", "2027-01-11T19:42Z", "published_closing", "11:42 AM"],
    ["ArtBid", "1", "https://artbid.pt/en/lot/271967-manuel-cargaleiro-1927-2024",
      "2027-01-06T22:00Z", "published_closing", "2:00 PM"],
    ["ArtBid", "46", "https://artbid.pt/en/lot/272029-franz-herbelot-sec-xx",
      "2027-01-06T22:22:30Z", "published_closing", "2:22:30 PM"],
    ["Fuji Arts", "1233946", "https://www.fujiarts.com/edo-era-japanese-prints/hiroshige/1233946-hakone",
      "2027-01-06T20:34Z", "published_closing", "12:34 PM"],
    ["Bukowskis", "1742880", "https://www.bukowskis.com/en/auctions/E1456/lots/1742880-emile-gilioli-composition-ii",
      "2027-01-07T17:24Z", "published_closing", "9:24 AM"],
    ["Drouot", "736", "https://drouot.com/en/l/36645909", "2027-01-25T19:08Z", "published_closing", "11:08 AM"],
    ["ArtBid", "6", "https://artbid.pt/en/lot/271811-jose-de-guimaraes", "2027-01-05T22:02:30Z",
      "published_closing", "2:02:30 PM"],
    ["ArtBid", "65", "https://artbid.pt/en/lot/271918-mapa-antigo-da-peninsula-iberica",
      "2027-01-05T23:32Z", "published_closing", "3:32 PM"],
    ["ArtBid", "87", "https://artbid.pt/en/lot/271943-mapa-de-portugal",
      "2027-01-05T23:43Z", "published_closing", "3:43 PM"],
    ["Gardner Galleries", "4337", "https://www.gardnergalleries.com/auctions/237/lot/30257-jean-francois-raffaelli",
      "2027-05-24T16:00Z", "scheduled_close", "9:00 AM"],
  ]) {
    const card = {source, lot_url: url, lot_number: number, event_at: at, artist: number,
      arrival_schedule: {kind, at, lot_number: number, source_url: url}};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), label);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), label);
  }
});

test("Kaminski restarts at 501 on January 10 and uses the published pace range", () => {
  const zone = "America/Los_Angeles";
  const cards = [];
  for (const [catalog, day, first, number, position, label] of [
    ["B68EUL3YQ6", "09", "1", "1", 0, "8:00 AM"],
    ["B68EUL3YQ6", "09", "1", "216", 163, "9:38 AM–10:20 AM"],
    ["PBJQI96C4R", "10", "501", "501", 0, "8:00 AM"],
    ["PBJQI96C4R", "10", "501", "596", 90, "8:54 AM–9:17 AM"],
    ["PBJQI96C4R", "10", "501", "847", 340, "11:24 AM–12:51 PM"],
  ]) {
    const start = "2027-01-" + day + "T16:00Z";
    const pace = {lots_per_hour: 85, min_lots_per_hour: 70, max_lots_per_hour: 100};
    const card = {artist: catalog + number, source: "Invaluable", event_at: start, lot_number: number,
      arrival_estimate: {kind: "catalog_estimate", session_start_at: start, lot_number: number,
        first_lot: first, preceding_lots: position, ...pace, basis: "Full catalog order",
        source_url: "https://www.auctionzip.com/auction-catalog/lot_" + catalog}};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), label);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), label);
    cards.push(card);
  }
  assert.deepEqual(names(CalendarArtists.sorted(CalendarArtists.summarize([...cards].reverse()), "arrival_asc")),
    cards.map(card => card.artist));
});

test("Direct Auction's partial provider order cannot establish arrival for lot 234", () => {
  const card = {source: "Invaluable", event_at: "2027-01-09T17:00Z", lot_number: "234",
    arrival_estimate: {kind: "unavailable"}};
  assert.equal(CalendarArtists.lotArrivalDetails(card), null);
});

test("AuctionZip catalog revisions count inserted lots and skip removed numbers", () => {
  const zone = "America/Los_Angeles";
  for (const [catalog, event, lot, position, clock, first = "1"] of [
    ["OZTT5NCO4G", "2026-12-27T00:00Z", "1", 0, "4:00 PM"],
    ["OZTT5NCO4G", "2026-12-27T00:00Z", "142", 158, "6:38 PM"],
    ["OZTT5NCO4G", "2026-12-27T00:00Z", "323A", 362, "10:02 PM"],
    ["OZTT5NCO4G", "2026-12-27T00:00Z", "380A", 423, "11:03 PM"],
    ["OZTT5NCO4G", "2026-12-27T00:00Z", "384A", 426, "11:06 PM"],
    ["WJ0HWMYN4H", "2026-12-30T15:00Z", "1", 0, "7:00 AM"],
    ["WJ0HWMYN4H", "2026-12-30T15:00Z", "642", 637, "5:37 PM"],
    ["LL9RPOE8PO", "2026-12-30T20:00Z", "1", 0, "12:00 PM"],
    ["LL9RPOE8PO", "2026-12-30T20:00Z", "132", 131, "2:11 PM"],
    ["LL9RPOE8PO", "2026-12-30T20:00Z", "147A", 147, "2:27 PM"],
    ["9I2U2P1GZY", "2027-01-17T17:00Z", "198A", 204, "12:24 PM"],
    ["9I2U2P1GZY", "2027-01-17T17:00Z", "287", 293, "1:53 PM"],
    ["2XZXX3DMWN", "2027-01-09T16:00Z", "1", 0, "8:00 AM"],
    ["2XZXX3DMWN", "2027-01-09T16:00Z", "299", 298, "12:58 PM"],
    ["QWXGLQAM6A", "2027-01-10T18:00Z", "1", 0, "10:00 AM"],
    ["QWXGLQAM6A", "2027-01-10T18:00Z", "270", 267, "2:27 PM"],
    ["10O6P1DOKQ", "2027-01-10T16:00Z", "265", 284, "12:44 PM"],
    ["0QK12PIF5X", "2027-01-10T17:00Z", "101", 0, "9:00 AM", "101"],
    ["0QK12PIF5X", "2027-01-10T17:00Z", "344", 244, "1:04 PM", "101"],
    ["0QK12PIF5X", "2027-01-10T17:00Z", "417", 317, "2:17 PM", "101"],
    ["EIZ3ITD5K9", "2027-01-15T16:00Z", "1001", 0, "8:00 AM", "1001"],
    ["EIZ3ITD5K9", "2027-01-15T16:00Z", "1143", 142, "10:22 AM", "1001"],
    ["EIZ3ITD5K9", "2027-01-15T16:00Z", "1367", 366, "2:06 PM", "1001"],
    ["LO0Z7E3QQ5", "2027-01-16T16:00Z", "2001", 0, "8:00 AM", "2001"],
    ["LO0Z7E3QQ5", "2027-01-16T16:00Z", "2205", 204, "11:24 AM", "2001"],
  ]) {
    const card = {artist: lot, source: "Invaluable", event_at: event, lot_number: lot, arrival_estimate: {
      kind: "catalog_estimate", session_start_at: event, lot_number: lot, first_lot: first,
      preceding_lots: position, lots_per_hour: 60, basis: "Full catalog order",
      source_url: "https://www.auctionzip.com/auction-catalog/lot_" + catalog,
    }};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), clock);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), clock);
  }
});

test("Trillium starts at 7001 and Hannam's second session resets the offset", () => {
  const zone = "America/Los_Angeles";
  for (const [first, lot, position, start, source, expected] of [
    ["1", "290", 358, "2026-12-28T16:00Z", "www.auctionzip.com/auction-catalog/lot_6999ZHUEGE", "1:58 PM"],
    ["7201", "7201", 0, "2027-01-09T15:00Z", "www.auctionzip.com/auction-catalog/lot_B255IMPIIS", "7:00 AM"],
    ["7201", "7222", 21, "2027-01-09T15:00Z", "www.auctionzip.com/auction-catalog/lot_B255IMPIIS", "7:21 AM"],
    ["7001", "7001", 0, "2027-01-02T15:00Z", "www.auctionzip.com/auction-catalog/lot_E93O6GXXQQ", "7:00 AM"],
    ["7001", "7024", 23, "2027-01-02T15:00Z", "www.auctionzip.com/auction-catalog/lot_E93O6GXXQQ", "7:23 AM"],
    ["1", "677", 339, "2027-01-09T15:00Z", "www.liveauctioneers.com/catalog/442406_january-9-estate-auction/", "12:39 PM"],
    ["1", "1", 0, "2027-01-04T09:30Z", "drouot.com/en/v/190139", "1:30 AM"],
    ["1", "162", 161, "2027-01-04T09:30Z", "drouot.com/en/v/190139", "4:11 AM"],
    ["1", "950", 950, "2027-01-04T09:30Z", "drouot.com/en/v/190139", "5:20 PM"],
    ["1000", "1030", 30, "2027-01-05T09:30Z", "drouot.com/en/v/190142", "2:00 AM"],
  ]) {
    const card = {event_at: start, lot_number: lot, arrival_estimate: {
      kind: "catalog_estimate", session_start_at: start, lot_number: lot, first_lot: first,
      preceding_lots: position, lots_per_hour: 60, source_url: "https://" + source, basis: "Catalog order",
    }};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), expected);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), expected);
  }
});

test("Meeting Art resets each day and counts the 418A and 441A inserts", () => {
  const zone = "America/Los_Angeles";
  const cards = [];
  for (const [day, catalog, first, number, position, clock] of [
    [10, "190096", "101", "175", 74, "6:14 AM"],
    [16, "190098", "201", "266", 65, "6:05 AM"],
    [23, "190161", "401", "401", 0, "5:00 AM"],
    [23, "190161", "401", "467", 68, "6:08 AM"],
    [23, "190161", "401", "485", 86, "6:26 AM"],
  ]) {
    const start = "2027-01-" + day + "T13:00Z";
    const card = {artist: number, source: "Drouot", event_at: start, lot_number: number, arrival_estimate: {
      kind: "catalog_estimate", session_start_at: start, lot_number: number, first_lot: first,
      preceding_lots: position, lots_per_hour: 60, source_url: "https://drouot.com/en/v/" + catalog, basis: "Catalog order",
    }};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), clock);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), clock);
    cards.push(card);
  }
  assert.deepEqual(names(CalendarArtists.sorted(CalendarArtists.summarize([...cards].reverse()), "arrival_asc")),
    cards.map(card => card.artist));
});

test("direct and resumed sales use the verified session opening in Pacific time", () => {
  const zone = "America/Los_Angeles";
  const afternoon = "2027-01-13T13:00Z", morning = "2027-01-13T09:30Z";
  const doyle = "2027-01-13T15:00Z", hannams = "2027-01-08T09:30Z";
  const house = "https://www.easyliveauction.com/catalogue/30d3e9373825d7faf3989a782288fc37/"
    + "0af8d24542e81eb9357e7ef448a6646f/fine-antiques-oriental-works-of-art-auction/?currentPage=66";
  const cards = [];
  for (const [source, event, start, first, number, position, url, clock] of [
    ["Easy Live Auction", hannams, hannams, "6000", "6000", 0, house, "1:30 AM"],
    ["Easy Live Auction", hannams, hannams, "6000", "6229", 229, house, "5:19 AM"],
    ["Drouot", morning, morning, "1", "130", 129, "https://drouot.com/en/v/187686", "3:39 AM"],
    ["Drouot", morning, afternoon, "131", "131", 0, "https://drouot.com/en/v/187686", "5:00 AM"],
    ["Drouot", morning, afternoon, "131", "164", 33, "https://drouot.com/en/v/187686", "5:33 AM"],
    ["Doyle", doyle, doyle, "1", "142", 140, "https://doyle.com/auction/search/?au=9281", "9:20 AM"],
    ["Drouot", "2027-01-14T11:00Z", "2027-01-14T11:00Z", "1047", "1047", 0, "https://drouot.com/en/v/190439", "3:00 AM"],
    ["Drouot", "2027-01-14T11:00Z", "2027-01-14T11:00Z", "1047", "1267", 220, "https://drouot.com/en/v/190439", "6:40 AM"],
    ["Invaluable", "2027-01-28T23:00Z", "2027-01-28T23:00Z", "1000", "1000", 0,
      "https://www.auctionzip.com/auction-catalog/lot_NK6S29TI69", "3:00 PM"],
    ["Invaluable", "2027-01-28T23:00Z", "2027-01-28T23:00Z", "1000", "1332", 81,
      "https://www.auctionzip.com/auction-catalog/lot_NK6S29TI69", "4:21 PM"],
    ["Invaluable", "2027-01-28T23:00Z", "2027-01-28T23:00Z", "1000", "1396", 117,
      "https://www.auctionzip.com/auction-catalog/lot_NK6S29TI69", "4:57 PM"],
  ]) {
    const card = {artist: number, source, event_at: event, lot_number: number, arrival_estimate: {
      kind: "catalog_estimate", first_lot: first, lot_number: number, preceding_lots: position,
      session_start_at: start, lots_per_hour: 60, source_url: url, basis: "Full session order",
    }};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), clock);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), clock);
    cards.push(card);
  }
  assert.deepEqual(names(CalendarArtists.sorted(CalendarArtists.summarize([...cards].reverse()), "arrival_asc")),
    cards.map(card => card.artist));
  assert.equal(CalendarArtists.lotArrivalDetails({...cards[3], source: "Other"}), null);
});

test("Cuxhaven sorts December 30 calls without adding the printed number", () => {
  const zone = "America/Los_Angeles";
  const house = "Auktionshalle Cuxhaven";
  const url = "https://www.auktionshalle-cuxhaven.com/378-varia-versteigerung--search-1-block-145-browse.html";
  const cards = [["15501", "11:34", "3:34 AM"], ["15511", "11:38", "3:38 AM"]].map(([number, time, label]) => {
    const at = `2026-12-30T${time}:00Z`;
    const card = {source: house, auction_house: house, artist: number, lot_number: number, event_at: at,
      arrival_schedule: {kind: "house_call", lot_number: number, source_url: url, at}};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), label);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), label);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, event_at: at.replace("-30T", "-29T")}), null);
    return card;
  });
  assert.deepEqual(names(CalendarArtists.sorted(CalendarArtists.summarize([...cards].reverse()), "arrival_asc")),
    cards.map(card => card.artist));
});

test("published calls and individual item clocks keep their exact offsets", () => {
  for (const [source, house, number, event, at, kind, url, label] of [
    ["Drouot", "Auktionshalle Cuxhaven", "3009", "2026-12-29T11:10Z", "2026-12-29T14:33Z", "house_call",
      "https://www.auktionshalle-cuxhaven.com/378-varia-versteigerung--search-1-block-145-browse.html", "6:33 AM"],
    ["Drouot", "Setdart.com", "424", "2027-01-13T11:30Z", "2027-01-13T17:22Z", "house_call",
      "https://www.setdart.com/subasta/catalogo/objetos-singulares-para-coleccionistas-miercoles-13-de-enero/cm=2568/", "9:22 AM"],
    ["EBTH", "EBTH", "ITMGK59788", "2026-12-26T00:56Z", "2026-12-26T00:56:20Z", "published_closing",
      "https://www.ebth.com/items/14698814-alexander-calder", "4:56:20 PM"],
    ["Dorotheum", "Dorotheum", "15", "2027-01-05T13:00Z", "2027-01-05T13:05Z", "published_closing",
      "https://www.dorotheum.com/en/l/10453798", "5:05 AM"],
  ]) {
    const card = {source, auction_house: house, lot_number: number, event_at: event, lot_url: url,
      arrival_schedule: {kind, lot_number: number, source_url: url, at}};
    assert.equal(CalendarArtists.formatLotArrival(card, "America/Los_Angeles"), label);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, source: "Other"}), null);
  }
});

test("timed sales preserve item clocks and exact seconds regardless of lot number", () => {
  const zone = "America/Los_Angeles";
  const cards = [
    ["EBTH", "ITMGV78059", "2026-12-31T01:06:20Z", "www.ebth.com/items/14701959-robert-fabe", "5:06:20 PM"],
    ["Fuji Arts", "1232929", "2026-12-31T18:00Z", "www.fujiarts.com/prints/1232929-print", "10:00 AM"],
    ["Fuji Arts", "1233034", "2026-12-31T19:31Z", "www.fujiarts.com/prints/1233034-print", "11:31 AM"],
    ["Fuji Arts", "1233081", "2026-12-31T20:18Z", "www.fujiarts.com/prints/1233081-print", "12:18 PM"],
    ["Drouot", "205", "2027-01-03T20:42:30Z", "drouot.com/en/l/36609406", "12:42:30 PM"],
    ["Drouot", "1", "2027-01-06T13:00Z", "drouot.com/en/l/36633988", "5:00 AM"],
    ["Drouot", "447", "2027-01-06T16:44:30Z", "drouot.com/en/l/36634436", "8:44:30 AM"],
    ["Bruun Rasmussen", "2702/306", "2027-01-11T19:41:40Z", "bruun-rasmussen.dk/m/lots/743E51FBCED6", "11:41:40 AM"],
    ["Bruun Rasmussen", "2702/550", "2027-01-12T18:16:40Z", "bruun-rasmussen.dk/m/lots/274DC095BAB9", "10:16:40 AM"],
    ["Drouot", "1222", "2027-01-24T18:47:30Z", "drouot.com/en/l/36622448", "10:47:30 AM"],
  ].map(([source, lot_number, event_at, path, label]) => {
    const lot_url = "https://" + path;
    const card = {source, lot_number, event_at, lot_url, artist: source + " " + lot_number, arrival_schedule: {
      kind: "published_closing", lot_number, source_url: lot_url, at: event_at,
    }};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), label);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), label);
    return card;
  });
  assert.deepEqual(names(CalendarArtists.sorted(CalendarArtists.summarize([...cards].reverse()), "arrival_asc")),
    cards.map(card => card.artist));
});

test("Bossard Friday uses category openings for cards, artist summaries and sorting", () => {
  const start = "2027-01-15T09:00Z", zone = "America/Los_Angeles";
  const cards = [];
  for (const [number, first, last, clock, label] of [
    [1, 1, 270, "09:00", "1:00 AM"], [319, 271, 319, "11:00", "3:00 AM"],
    [345, 320, 390, "11:50", "3:50 AM"], [1376, 1282, 1426, "18:30", "10:30 AM"],
  ]) {
    const card = {artist: String(number), source: "Invaluable", auction_house: "Auktionshaus Bossard",
      lot_number: String(number), event_at: start, arrival_schedule: {
        kind: "published_timetable", at: "2027-01-15T" + clock + "Z", session_start_at: start,
        first_lot: first, last_lot: last,
        source_url: "https://www.auktionshaus-bossard.de/de/a120_120_auktion_kunst_antiquitaeten_varia/a/37",
      }};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), label);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), label);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, event_at: "2027-01-16T09:00Z"}), null);
    cards.unshift(card);
  }
  assert.deepEqual(names(CalendarArtists.sorted(CalendarArtists.summarize(cards), "arrival_asc")), ["1", "319", "345", "1376"]);
});

test("Franke timetable keeps each session and category clock separate", () => {
  const zone = "America/Los_Angeles";
  const block = (day, number, first, last, clock, direct = false) => {
    const start = "2027-01-" + day + "T09:00Z", at = "2027-01-" + day + "T" + clock + "Z";
    return {artist: String(number), auction_house: "Auktionshaus Franke", source: direct ? "Auktionshaus Franke" : "Drouot",
      lot_number: String(number), event_at: direct ? at : start, time: "1:00 AM", arrival_schedule: {
        kind: "published_timetable", session_start_at: start, at, first_lot: first, last_lot: last,
        source_url: "https://www.auktionshaus-franke.de/de/Zeitplan",
      }};
  };
  const opening = block(15, 838, 838, 845, "09:00");
  const direct = block(15, 1180, 1121, 1180, "10:40", true);
  const afternoon = {...block(15, 1304, 1295, 1314, "13:00"), event_at: "2027-01-15T13:00Z"};
  const next = block(16, 2470, 2444, 2489, "15:30");
  for (const [card, time] of [[opening, "1:00 AM"], [direct, "2:40 AM"], [afternoon, "5:00 AM"], [next, "7:30 AM"]]) {
    const [artist] = CalendarArtists.summarize([card]);
    assert.equal(artist.earliestTime, Date.parse(card.arrival_schedule.session_start_at));
    assert.equal(CalendarArtists.formatLotArrival(card, zone), time);
    assert.equal(CalendarArtists.formatArrival(artist, zone), time);
  }
  const artists = CalendarArtists.summarize([next, afternoon, direct, opening]);
  assert.deepEqual(names(CalendarArtists.sorted(artists, "arrival_asc")), ["838", "1180", "1304", "2470"]);
  for (const changed of [{lot_number: "1181"}, {auction_house: "Other"}, {event_at: next.event_at}]) {
    assert.equal(CalendarArtists.lotArrivalDetails({...direct, ...changed}), null);
  }
});

test("opening, inserts and a second auction use session positions on cards and artist summaries", () => {
  const start = "2027-01-13T16:00:00+00:00";
  const makeLot = (number, position, artist = "Printmaker") => ({
    artist, event_at: start, time: "8:00 AM", lot_number: number, source: "Invaluable",
    arrival_estimate: {kind: "catalog_estimate", lot_number: number, session_start_at: start,
      first_lot: "500", preceding_lots: position, lots_per_hour: 60, basis: "From lot 500.",
      source_url: "https://www.auctionzip.com/auction-catalog/lot_OQF8UP8P3C"},
  });
  const first = makeLot("500", 0), later = makeLot("538", 39), inserted = makeLot("537A", 38);
  for (const [lot, clock] of [[first, "8:00 AM"], [makeLot("501", 1), "8:01 AM"],
    [inserted, "8:38 AM"], [later, "8:39 AM"]]) {
    assert.equal(CalendarArtists.formatLotArrival(lot, "America/Los_Angeles"), clock);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([lot])[0], "America/Los_Angeles"), clock);
  }
  const other = makeLot("500", 0, "Second");
  other.event_at = other.arrival_estimate.session_start_at = "2027-01-14T16:00:00Z";
  const summaries = CalendarArtists.sorted(CalendarArtists.summarize([other, later, inserted]), "arrival_asc");
  assert.deepEqual(names(summaries), ["Printmaker", "Second"]);
  assert.equal(summaries[0].arrivalDisplayLotNumber, "537A");
  for (const changes of [{preceding_lots: -1}, {lot_number: "501"}, {first_lot: "538"},
    {session_start_at: other.event_at}, {source_url: "https://drouot.com.example.org/"}]) {
    assert.equal(CalendarArtists.lotArrivalDetails({...later, arrival_estimate: {...later.arrival_estimate, ...changes}}), null);
  }
});

test("timed listings use the published clock even with a stock code or a stale listing time", () => {
  const lot = {artist: "Printmaker", event_at: "2027-01-13T12:00:00Z", lot_number: "11", source: "Invaluable",
    lot_url: "https://www.invaluable.com/auction-lot/print-11-c-0123456789"};
  lot.arrival_schedule = {kind: "published_closing", lot_number: "11", at: "2027-01-13T12:04:10Z", source_url: lot.lot_url};
  assert.equal(CalendarArtists.formatLotArrival(lot, "America/Los_Angeles"), "4:04:10 AM");
  assert.equal(CalendarArtists.estimateLotArrival({...lot, lot_number: "12"}), null);
  const soft = {source: "Pristine Auction", event_at: "2026-12-25T03:00:00Z", lot_number: "13302278",
    lot_url: "https://www.pristineauction.com/a13302278-Monroe-POP-folio"};
  soft.arrival_schedule = {kind: "scheduled_close", at: soft.event_at, source_url: soft.lot_url, lot_number: soft.lot_number};
  assert.equal(CalendarArtists.formatLotArrival(soft, "America/Los_Angeles"), "7:00 PM");
  assert.equal(CalendarArtists.arrivalLabel("extended_bidding"), "Extended bidding starts");
  assert.equal(CalendarArtists.estimateLotArrival({...lot, arrival_schedule: {kind: "unavailable"}}), null);
});

test("December 15 summaries use the verified session and never add the printed lot number again", () => {
  const estimate = {kind: "catalog_estimate", session_start_at: "2026-12-15T18:00:00Z", minutes: 60,
    lot_number: "2061", basis: "Lot 61 of 416.", source_url: "https://www.johnmoran.com/auction/no359a/"};
  const lot = {lot_number: "2061", event_at: "2026-12-15T19:00:00Z", time: "10:00 AM",
    artist: "George Rodrigue", auction_house: "John Moran Auctioneers", arrival_estimate: estimate};
  const [artist] = CalendarArtists.summarize([lot]);
  assert.equal(artist.timeLabel, "10:00 AM");
  assert.equal(artist.earliestTime, Date.parse(estimate.session_start_at));
  assert.equal(artist.arrivalBasis, estimate.basis);
  assert.equal(CalendarArtists.formatArrival(artist, "America/Los_Angeles"), "11:00 AM");
  assert.equal(CalendarArtists.formatLotArrival(lot, "America/New_York"), "2:00 PM");
  for (const changes of [{minutes: -1}, {minutes: 0.5}, {lot_number: "2062"},
    {source_url: "https://www.johnmoran.com.example.org/"}, {session_start_at: "2026-12-14T18:00:00Z"}]) {
    assert.equal(CalendarArtists.lotArrivalDetails({...lot, arrival_estimate: {...estimate, ...changes}}), null);
  }
});

test("Kanerz accepts Drouot’s scheduled close only for the matching lot and time", () => {
  const url = "https://drouot.com/en/l/36436611-zao-wou-ki";
  const event = "2026-12-15T16:19:00Z";
  const lot = {source: "Drouot", auction_house: "Kanerz Art Luxembourg", lot_url: url, lot_number: "398",
    event_at: event, arrival_schedule: {kind: "published_closing", at: event, source_url: url}};
  assert.equal(CalendarArtists.formatLotArrival(lot, "America/Los_Angeles"), "8:19 AM");
  for (const change of [{lot_number: "397"}, {auction_house: "Another sale"}, {source: "Invaluable"},
    {event_at: "2026-12-15T16:19:30Z"}, {lot_url: url.replace("611", "612")}]) {
    assert.equal(CalendarArtists.lotArrivalDetails({...lot, ...change}), null);
  }
});

test("Invaluable uses the published lot closing only for the matching lot link, number and time", () => {
  const url = "https://www.invaluable.com/auction-lot/takashi-murakami-jigsaw-puzzle-108-bonno-997-c-5dad25890c";
  const event = "2026-11-23T04:10:00Z";
  const schedule = {kind: "published_closing", at: event, source_url: url};
  const lot = {lot_number: "997", lot_url: url, event_at: event, arrival_schedule: schedule};
  assert.equal(CalendarArtists.formatLotArrival(lot, "America/Los_Angeles"), "8:10 PM");
  const closing = "2026-11-23T04:10:45Z";
  const precise = {...lot, event_at: closing, arrival_schedule: {...schedule, at: closing}};
  assert.equal(CalendarArtists.formatLotArrival(precise, "America/Los_Angeles"), "8:10:45 PM");
  assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([precise])[0], "America/Los_Angeles"), "8:10:45 PM");
  assert.equal(CalendarArtists.formatLotArrival({...precise, lot_number: "1", arrival_schedule: undefined},
    "America/Los_Angeles"), "8:11 PM");
  assert.equal(CalendarArtists.arrivalLabel(CalendarArtists.lotArrivalDetails(lot).kind), "Lot closes");
  assert.equal(CalendarArtists.lotArrivalDetails({...lot, lot_number: "1"}), null);
  assert.equal(CalendarArtists.lotArrivalDetails({...lot, event_at: "2026-11-22T20:00:00Z"}), null);
  assert.equal(CalendarArtists.lotArrivalDetails({...lot, lot_url: url.replace("5dad25890c", "0123456789")}), null);
  for (const source_url of [
    "https://www.invaluable.com/catalog/y4fscaz8rx", url.replace("https:", "http:"),
    url.replace(".com/", ".com.example.test/"), url.replace(".com/", ".com@other.example/"),
    url.replace("/auction-lot/", "/other/"), url.replace("-c-5dad25890c", "-c-invalid"),
  ]) {
    assert.equal(CalendarArtists.lotArrivalDetails({...lot, lot_url: source_url,
      arrival_schedule: {...schedule, source_url}}), null);
  }
});

test("Ketterer closing metadata uses exact source time and preserves shared source data", () => {
  const url = "https://onlinesale.kettererkunst.com/item.php?id=126000766";
  const lot = {artist: "Nagel, Peter", lot_number: "149", lot_url: url, event_at: "2026-11-15T15:14:00Z",
    arrival_schedule: {kind: "published_closing", at: "2026-11-15T15:14:00Z", source_url: url}};
  const before = JSON.stringify(lot);
  assert.equal(CalendarArtists.estimateLotArrival(lot), Date.parse(lot.event_at));
  assert.equal(CalendarArtists.formatLotArrival(lot, "America/Los_Angeles"), "7:14 AM");
  assert.equal(CalendarArtists.arrivalLabel(CalendarArtists.lotArrivalDetails(lot).kind), "Lot closes");
  for (const source_url of [url + "&other=1", url + "#other", url.replace(".com", ".com.evil.test"),
    url.replace("https:", "http:"), url.replace("/item.php", "/browse.php")]) {
    assert.equal(CalendarArtists.lotArrivalDetails({...lot, lot_url: source_url,
      arrival_schedule: {...lot.arrival_schedule, source_url}}), null);
  }
  assert.equal(JSON.stringify(lot), before);
});

test("published individual closings preserve the exact source instant across numbering gaps", () => {
  const url = "https://www.sothebys.com/en/buy/auction/2026/modern-contemporary-discoveries-de2640/untitled?locale=en";
  const lots = [["56", "54"], ["37", "36"], ["3", "03"]].map(([number, minute]) => ({
    artist: "Monk, Jonathan", auction_house: "Sotheby's", lot_number: number, lot_url: url,
    event_at: `2026-11-12T13:${minute}:00Z`, time: `5:${minute} AM`,
    arrival_schedule: {kind: "published_closing", at: `2026-11-12T13:${minute}:00Z`, source_url: url},
  }));
  const before = JSON.stringify(lots);
  for (const lot of lots) {
    assert.equal(CalendarArtists.estimateLotArrival(lot), Date.parse(lot.event_at));
    assert.equal(CalendarArtists.formatLotArrival(lot, "America/Los_Angeles"), lot.time);
    assert.equal(CalendarArtists.lotArrivalDetails(lot).kind, "published_closing");
  }
  const [artist] = CalendarArtists.summarize(lots);
  assert.equal(artist.arrivalLotNumber, 3);
  assert.equal(CalendarArtists.formatArrival(artist, "America/New_York"), "8:03 AM");
  assert.equal(CalendarArtists.arrivalLabel(artist.arrivalKind), "Lot closes");
  assert.equal(JSON.stringify(lots), before);
});

test("unverified or inconsistent published closing metadata cannot create a guessed estimate", () => {
  const url = "https://www.sothebys.com/en/buy/auction/2026/modern-contemporary-discoveries-de2640/untitled";
  const lot = {event_at: "2026-11-12T13:36:00Z", lot_number: "37", lot_url: url};
  const schedule = {kind: "published_closing", at: lot.event_at, source_url: url};
  for (const changes of [{at: "2026-11-12T13:37:00Z"}, {at: null},
    {source_url: url.replace("de2640", "de2641")}, {source_url: url.replace("sothebys.com", "sothebys.com.evil.test")}]) {
    assert.equal(CalendarArtists.lotArrivalDetails({...lot, arrival_schedule: {...schedule, ...changes}}), null);
  }
  assert.equal(CalendarArtists.lotArrivalDetails({...lot, is_all_day: true, arrival_schedule: schedule}), null);
  assert.equal(CalendarArtists.estimateLotArrival(lot), Date.parse("2026-11-12T14:13:00Z"));
});

test("artist bookmarks resolve exact current labels or one retained source credit", () => {
  const lots = [
    {artist: "Ensor, James", artist_source: "James Ensor"},
    {artist: "Ensor, James", artist_source: "JAMES ENSOR"},
    {artist: "After Ensor, James", artist_source: "After James Ensor"},
    {artist: "Fini, Leonor", artist_source: "Leonor Fini"},
    {artist: "García Ortega, José", artist_source: "José García Ortega"},
  ];
  const before = JSON.stringify(lots);
  assert.equal(CalendarArtists.resolveArtistKey(lots, "ensor, james"), "ensor, james");
  assert.equal(CalendarArtists.resolveArtistKey(lots, " JAMES\tENSOR "), "ensor, james");
  assert.equal(CalendarArtists.resolveArtistKey(lots, "after james ensor"), "after ensor, james");
  assert.equal(CalendarArtists.resolveArtistKey(lots, "leonor fini"), "fini, leonor");
  assert.equal(CalendarArtists.resolveArtistKey(lots, "Jose\u0301 Garci\u0301a Ortega"), "garcía ortega, josé");
  assert.equal(CalendarArtists.resolveArtistKey(lots, "james"), null);
  assert.equal(CalendarArtists.resolveArtistKey(lots, "leonor fini jr."), null);
  assert.equal(CalendarArtists.resolveArtistKey(lots, ""), null);
  assert.equal(JSON.stringify(lots), before);
});

test("ambiguous source credits cannot select an arbitrary displayed artist", () => {
  const lots = [
    {artist: "First artist", artist_source: "Shared source"},
    {artist: "Second artist", artist_source: "Shared source"},
    {artist: "Shared source", artist_source: "Different source"},
  ];
  assert.equal(CalendarArtists.resolveArtistKey(lots.slice(0, 2), "shared source"), null);
  assert.equal(CalendarArtists.resolveArtistKey(lots, "shared source"), "shared source", "an exact current label takes precedence");
  assert.equal(CalendarArtists.resolveArtistKey([], "shared source"), null);
});

test("an empty day has no artists and every sort returns a separate empty array", () => {
  const artists = CalendarArtists.summarize([]);
  assert.deepEqual(artists, []);
  for (const order of ["artist_asc", "artist_desc", "count_desc", "count_asc", "time_asc"]) {
    const result = CalendarArtists.sorted(artists, order);
    assert.deepEqual(result, []);
    assert.notEqual(result, artists);
  }
});

test("counts include the full day across houses, tray selections, ended lots, and pagination", () => {
  const lots = Array.from({length: 69}, (_, index) => ({
    id: index,
    artist: index < 35 ? "Albers, Josef" : index < 58 ? "Banksy" : "Miró, Joan",
    auction_house: index % 2 ? "House B" : "House A",
    email_tray_selected: index % 3 === 0,
    ended: index % 4 === 0,
  }));
  const artists = CalendarArtists.summarize(lots);
  assert.deepEqual(Object.fromEntries(artists.map(({name, count}) => [name, count])), {
    "Albers, Josef": 35,
    Banksy: 23,
    "Miró, Joan": 11,
  });
  assert.equal(artists.reduce((total, artist) => total + artist.count, 0), lots.length);
});

test("display names group case, whitespace and Unicode composition without losing accents or punctuation", () => {
  const artists = CalendarArtists.summarize([
    {artist: "  Miró,\tJoan  ", artist_sort_key: "miro, joan"},
    {artist: "MIRÓ, JOAN", artist_sort_key: "miro, joan"},
    {artist: "Miro\u0301, Joan", artist_sort_key: "miro, joan"},
    {artist: "Miro, Joan", artist_sort_key: "miro, joan"},
    {artist: "Miró Joan", artist_sort_key: "miro, joan"},
  ]);
  assert.equal(artists.length, 3);
  assert.deepEqual(artists.map(({name, count}) => ({name, count})), [
    {name: "Miró, Joan", count: 3},
    {name: "Miro, Joan", count: 1},
    {name: "Miró Joan", count: 1},
  ]);
  assert.equal(artists[0].sortKey, "miro, joan");
});

test("attribution remains distinct even when artist surname sort keys match", () => {
  const artists = CalendarArtists.summarize([
    {artist: "Picasso, Pablo", artist_sort_key: "picasso, pablo"},
    {artist: "After Picasso, Pablo", artist_sort_key: "picasso, pablo"},
    {artist: "Picasso, Pablo (attributed to)", artist_sort_key: "picasso, pablo"},
    {artist: "after picasso, pablo", artist_sort_key: "picasso, pablo"},
  ]);
  assert.deepEqual(artists.map(({name, count}) => ({name, count})), [
    {name: "Picasso, Pablo", count: 1},
    {name: "After Picasso, Pablo", count: 2},
    {name: "Picasso, Pablo (attributed to)", count: 1},
  ]);
});

test("missing names have a readable fallback and do not merge with named artists", () => {
  const artists = CalendarArtists.summarize([
    {}, {artist: null}, {artist: ""}, {artist: " \t "}, {artist: "Banksy"},
  ]);
  assert.deepEqual(artists.map(({name, count}) => ({name, count})), [
    {name: "Artist unknown", count: 4}, {name: "Banksy", count: 1},
  ]);
});

test("the earliest known instant compares timezone offsets and uses its saved local time label", () => {
  const artists = CalendarArtists.summarize([
    {artist: "Banksy", event_at: "2026-10-22T12:00:00-07:00", time: "12:00 PM"},
    {artist: "Banksy", event_at: null, time: "Time TBA"},
    {artist: "Banksy", event_at: "2026-10-22T14:00:00+02:00", time: "5:00 AM"},
    {artist: "Banksy", event_at: "2026-10-22T12:00:00Z", time: "5:00 AM"},
  ]);
  assert.equal(artists[0].count, 4);
  assert.equal(artists[0].earliestTime, Date.parse("2026-10-22T12:00:00Z"));
  assert.equal(artists[0].timeLabel, "5:00 AM");
});

test("real midnight and ended lots retain known times while missing or invalid times remain TBA", () => {
  const artists = CalendarArtists.summarize([
    {artist: "No time", event_at: null, time: "Time TBA"},
    {artist: "No time", event_at: "invalid", time: "Time TBA"},
    {artist: "No time", event_at: "", time: "Time TBA"},
    {artist: "No time"},
    {artist: "Midnight", event_at: "2026-10-22T00:00:00-07:00", time: "12:00 AM", ended: true},
    {artist: "Midnight", event_at: "2026-10-22T12:00:00-07:00", time: "12:00 PM"},
  ]);
  const unknown = artists.find(({name}) => name === "No time");
  const midnight = artists.find(({name}) => name === "Midnight");
  assert.equal(unknown.earliestTime, null);
  assert.equal(unknown.timeLabel, "Time TBA");
  assert.equal(midnight.earliestTime, Date.parse("2026-10-22T07:00:00Z"));
  assert.equal(midnight.timeLabel, "12:00 AM");
  assert.deepEqual(names(CalendarArtists.sorted(artists, "time_asc")), ["Midnight", "No time"]);
});

test("all artist sorts use surname keys, numeric counts, chronological times, and surname tie breaks", () => {
  const artists = [
    {name: "Joan Miró", sortKey: "miro, joan", count: 2, earliestTime: null, timeLabel: "Time TBA"},
    {name: "Albrecht Dürer", sortKey: "durer, albrecht", count: 4, earliestTime: 300, timeLabel: "Later"},
    {name: "Banksy", sortKey: "banksy", count: 4, earliestTime: 100, timeLabel: "Earlier"},
    {name: "Josef Albers", sortKey: "albers, josef", count: 12, earliestTime: 100, timeLabel: "Earlier"},
  ];
  assert.deepEqual(names(CalendarArtists.sorted(artists, "artist_asc")),
    ["Josef Albers", "Banksy", "Albrecht Dürer", "Joan Miró"]);
  assert.deepEqual(names(CalendarArtists.sorted(artists, "artist_desc")),
    ["Joan Miró", "Albrecht Dürer", "Banksy", "Josef Albers"]);
  assert.deepEqual(names(CalendarArtists.sorted(artists, "count_desc")),
    ["Josef Albers", "Banksy", "Albrecht Dürer", "Joan Miró"]);
  assert.deepEqual(names(CalendarArtists.sorted(artists, "count_asc")),
    ["Joan Miró", "Banksy", "Albrecht Dürer", "Josef Albers"]);
  assert.deepEqual(names(CalendarArtists.sorted(artists, "time_asc")),
    ["Josef Albers", "Banksy", "Albrecht Dürer", "Joan Miró"]);
});

test("sorting respects accent-insensitive surnames and mononyms without rewriting displayed names", () => {
  const artists = CalendarArtists.summarize([
    {artist: "Éluard, Paul", artist_sort_key: "eluard, paul"},
    {artist: "Banksy", artist_sort_key: "banksy"},
    {artist: "Dürer, Albrecht", artist_sort_key: "durer, albrecht"},
    {artist: "Albers, Josef", artist_sort_key: "albers, josef"},
  ]);
  assert.deepEqual(names(CalendarArtists.sorted(artists, "artist_asc")),
    ["Albers, Josef", "Banksy", "Dürer, Albrecht", "Éluard, Paul"]);
});

test("summarizing and sorting preserve source lot data, ordering, and research identities", () => {
  const lots = Object.freeze([
    Object.freeze({id: 8, artist: "Banksy", event_at: null, time: "Time TBA", lot_url: "https://example.test/8"}),
    Object.freeze({id: 2, artist: "Albers, Josef", artist_sort_key: "albers, josef", event_at: "2026-10-22T12:00:00Z", time: "5:00 AM"}),
    Object.freeze({id: 7, artist: "Banksy", artist_source: "BANKSY", email_tray_selected: true, ended: true}),
  ]);
  const originalLots = JSON.stringify(lots);
  const artists = CalendarArtists.summarize(lots);
  const originalArtists = JSON.stringify(artists);
  artists.forEach(Object.freeze);
  Object.freeze(artists);
  for (const order of ["artist_asc", "artist_desc", "count_desc", "count_asc", "time_asc"]) {
    const sorted = CalendarArtists.sorted(artists, order);
    assert.notEqual(sorted, artists);
    assert.equal(JSON.stringify(artists), originalArtists);
  }
  assert.equal(JSON.stringify(lots), originalLots);
  assert.deepEqual(lots.map(({id}) => id), [8, 2, 7]);
});

test("the browser build exposes the same summary API without CommonJS", () => {
  const source = fs.readFileSync(path.join(__dirname, "static/secondstateapp/calendar_artists.js"), "utf8");
  const context = vm.createContext({window: {}});
  vm.runInContext(source, context);
  assert.equal(typeof context.window.CalendarArtists.summarize, "function");
  assert.equal(typeof context.window.CalendarArtists.sorted, "function");
  assert.equal(typeof context.window.CalendarArtists.estimateLotArrival, "function");
  assert.equal(typeof context.window.CalendarArtists.formatLotArrival, "function");
  const result = context.window.CalendarArtists.summarize([{artist: "Banksy"}]);
  assert.equal(result[0].name, "Banksy");
  assert.equal(result[0].count, 1);
});

test("lot 100 arrives an estimated 100 minutes after the artist's first auction", () => {
  const [artist] = CalendarArtists.summarize([
    {artist: "Chagall, Marc", event_at: "2026-10-24T08:00:00-04:00", time: "8:00 AM",
      lot_number: "100", auction_house: "First House"},
  ]);
  assert.equal(artist.arrivalTime, Date.parse("2026-10-24T09:40:00-04:00"));
  assert.equal(artist.arrivalLotNumber, 100);
  assert.equal(artist.arrivalHouse, "First House");
  assert.equal(CalendarArtists.formatArrival(artist, "America/New_York"), "9:40 AM");
});

test("arrival uses the first auction even when a later auction's lot would arrive sooner", () => {
  const [artist] = CalendarArtists.summarize([
    {artist: "Chagall, Marc", event_at: "2026-10-24T08:00:00-04:00", lot_number: "300", auction_house: "First House"},
    {artist: "Chagall, Marc", event_at: "2026-10-24T09:00:00-04:00", lot_number: "1", auction_house: "Later House"},
  ]);
  assert.equal(artist.earliestTime, Date.parse("2026-10-24T08:00:00-04:00"));
  assert.equal(artist.arrivalTime, Date.parse("2026-10-24T13:00:00-04:00"));
  assert.equal(artist.arrivalLotNumber, 300);
  assert.equal(artist.arrivalHouse, "First House");
});

test("an earlier auction discovered later resets the previously selected lot", () => {
  const [artist] = CalendarArtists.summarize([
    {artist: "Chagall, Marc", event_at: "2026-10-24T09:00:00-04:00", lot_number: "1", auction_house: "Later House"},
    {artist: "Chagall, Marc", event_at: "2026-10-24T08:00:00-04:00", lot_number: "100", auction_house: "First House"},
    {artist: "Chagall, Marc", event_at: "2026-10-24T08:00:00-04:00", lot_number: "200", auction_house: "First House"},
  ]);
  assert.equal(artist.arrivalTime, Date.parse("2026-10-24T09:40:00-04:00"));
  assert.equal(artist.arrivalLotNumber, 100);
  assert.equal(artist.arrivalHouse, "First House");
});

test("simultaneous auction times choose the lowest lot numerically and retain its house", () => {
  const [artist] = CalendarArtists.summarize([
    {artist: "Banksy", event_at: "2026-10-24T12:00:00Z", lot_number: "100", auction_house: "Hundred House"},
    {artist: "Banksy", event_at: "2026-10-24T08:00:00-04:00", lot_number: " 009 ", auction_house: "Nine House"},
    {artist: "Banksy", event_at: "2026-10-24T14:00:00+02:00", lot_number: "20", auction_house: "Twenty House"},
  ]);
  assert.equal(artist.arrivalTime, Date.parse("2026-10-24T12:09:00Z"));
  assert.equal(artist.arrivalLotNumber, 9);
  assert.equal(artist.arrivalHouse, "Nine House");
});

test("an unusable earliest-sale lot number never falls forward to a later auction", () => {
  for (const earliestFirst of [true, false]) {
    const lots = [
      {artist: "Banksy", event_at: "2026-10-24T08:00:00-04:00", lot_number: "100/1", auction_house: "First House"},
      {artist: "Banksy", event_at: "2026-10-24T09:00:00-04:00", lot_number: "10", auction_house: "Later House"},
    ];
    if (!earliestFirst) lots.reverse();
    const [artist] = CalendarArtists.summarize(lots);
    assert.equal(artist.earliestTime, Date.parse("2026-10-24T08:00:00-04:00"));
    assert.equal(artist.arrivalTime, null);
    assert.equal(artist.arrivalLotNumber, null);
    assert.equal(CalendarArtists.formatArrival(artist, "America/New_York"), "Unavailable");
  }
});

test("missing and ambiguous lot numbers cannot produce arrival estimates", () => {
  const invalidNumbers = [undefined, null, "", " ", "0", "000", "-1", "+1", "1.5", "100/1",
    "100-101", "Lot 100", "1,000", "1e2", "Infinity", "9007199254740992", "144000000000"];
  for (const lotNumber of invalidNumbers) {
    const [artist] = CalendarArtists.summarize([
      {artist: "Banksy", event_at: "2026-10-24T08:00:00-04:00", lot_number: lotNumber},
    ]);
    assert.equal(artist.arrivalTime, null, `Unexpected estimate for ${String(lotNumber)}`);
    assert.equal(artist.arrivalLotNumber, null, `Unexpected selected number for ${String(lotNumber)}`);
  }
});

test("unknown times do not block the first known auction or create estimates themselves", () => {
  const artists = CalendarArtists.summarize([
    {artist: "Banksy", event_at: null, time: "Time TBA", lot_number: "1"},
    {artist: "Banksy", event_at: "2026-10-24T08:00:00-04:00", lot_number: "100"},
    {artist: "Banksy", event_at: "invalid", time: "Time TBA", lot_number: "2"},
    {artist: "Unknown time", event_at: null, time: "Time TBA", lot_number: "10"},
  ]);
  assert.equal(artists[0].count, 3);
  assert.equal(artists[0].arrivalTime, Date.parse("2026-10-24T09:40:00-04:00"));
  assert.equal(artists[1].earliestTime, null);
  assert.equal(artists[1].arrivalTime, null);
  assert.equal(CalendarArtists.formatArrival(artists[1], "America/New_York"), "Unavailable");
});

test("arrival sorting is chronological with unavailable estimates last and surname ties", () => {
  const artists = CalendarArtists.summarize([
    {artist: "Miró, Joan", artist_sort_key: "miro, joan", event_at: "2026-10-24T08:00:00-04:00", lot_number: "100/1"},
    {artist: "Dürer, Albrecht", artist_sort_key: "durer, albrecht", event_at: "2026-10-24T08:00:00-04:00", lot_number: "100"},
    {artist: "Banksy", artist_sort_key: "banksy", event_at: "2026-10-24T09:00:00-04:00", lot_number: "20"},
    {artist: "Albers, Josef", artist_sort_key: "albers, josef", event_at: "2026-10-24T08:00:00-04:00", lot_number: "80"},
    {artist: "Unknown time", artist_sort_key: "unknown time", event_at: null, lot_number: "1"},
  ]);
  assert.deepEqual(names(CalendarArtists.sorted(artists, "arrival_asc")), [
    "Albers, Josef", "Banksy", "Dürer, Albrecht", "Miró, Joan", "Unknown time",
  ]);
  assert.deepEqual(CalendarArtists.sorted([], "arrival_asc"), []);
});

test("arrival formatting uses the Calendar timezone and detects its own midnight boundary", () => {
  const [sameLocalDate] = CalendarArtists.summarize([
    {artist: "Banksy", event_at: "2026-10-24T23:30:00Z", lot_number: "100"},
  ]);
  // UTC passes midnight, but Los Angeles stays on October 24.
  assert.equal(CalendarArtists.formatArrival(sameLocalDate, "America/Los_Angeles"), "6:10 PM");
  const [nextLocalDate] = CalendarArtists.summarize([
    {artist: "Banksy", event_at: "2026-10-25T06:30:00Z", lot_number: "70"},
  ]);
  // UTC stays on October 25, but Los Angeles passes midnight.
  assert.equal(CalendarArtists.formatArrival(nextLocalDate, "America/Los_Angeles"), "Oct 25, 12:40 AM");
  assert.equal(CalendarArtists.formatArrival(nextLocalDate, "America/New_York"), "3:40 AM");
});

test("arrival calculations add elapsed minutes correctly through both daylight-saving transitions", () => {
  const [spring] = CalendarArtists.summarize([
    {artist: "Banksy", event_at: "2026-03-08T01:30:00-05:00", lot_number: "60"},
  ]);
  assert.equal(spring.arrivalTime, Date.parse("2026-03-08T07:30:00Z"));
  assert.equal(CalendarArtists.formatArrival(spring, "America/New_York"), "3:30 AM");
  const [fall] = CalendarArtists.summarize([
    {artist: "Banksy", event_at: "2026-11-01T01:30:00-04:00", lot_number: "60"},
  ]);
  assert.equal(fall.arrivalTime, Date.parse("2026-11-01T06:30:00Z"));
  assert.equal(CalendarArtists.formatArrival(fall, "America/New_York"), "1:30 AM");
});

test("arrival summaries and formatting preserve source records and artist summary order", () => {
  const lots = Object.freeze([
    Object.freeze({id: 80, artist: "Banksy", event_at: "2026-10-24T08:00:00-04:00", lot_number: "100",
      auction_house: "First House", lot_url: "https://example.test/80", artprice_url: "https://example.test/research/80"}),
    Object.freeze({id: 90, artist: "Albers, Josef", event_at: "2026-10-24T09:00:00-04:00", lot_number: "10",
      auction_house: "Later House", email_tray_selected: true}),
  ]);
  const originalLots = JSON.stringify(lots);
  const artists = CalendarArtists.summarize(lots);
  artists.forEach(Object.freeze);
  Object.freeze(artists);
  const originalArtists = JSON.stringify(artists);
  const sorted = CalendarArtists.sorted(artists, "arrival_asc");
  sorted.forEach((artist) => CalendarArtists.formatArrival(artist, "America/New_York"));
  assert.notEqual(sorted, artists);
  assert.deepEqual(names(sorted), ["Albers, Josef", "Banksy"]);
  assert.equal(JSON.stringify(lots), originalLots);
  assert.equal(JSON.stringify(artists), originalArtists);
});

test("per-lot arrival uses each lot's own listed time and numeric or suffixed lot number", () => {
  const base = {event_at: "2026-11-04T13:00:00Z"};
  assert.equal(CalendarArtists.estimateLotArrival({...base, lot_number: "39"}), Date.parse("2026-11-04T13:39:00Z"));
  assert.equal(CalendarArtists.formatLotArrival({...base, lot_number: "39"}, "America/Los_Angeles"), "5:39 AM");
  for (const lot_number of ["191A", "191a", "00191B", " 191AB ", 191]) {
    assert.equal(CalendarArtists.estimateLotArrival({...base, lot_number}), Date.parse("2026-11-04T16:11:00Z"));
  }
  assert.equal(CalendarArtists.estimateLotArrival({event_at: "2026-11-04T17:00:00+02:00", lot_number: "39"}), Date.parse("2026-11-04T15:39:00Z"));
});

test("verified display-number correction preserves the source-number arrival estimate", () => {
  const lot = Object.freeze({artist: "Léger, Fernand", auction_house: "Quai des Enchères",
    event_at: "2026-11-20T13:30:00Z", lot_number: "97-1", arrival_lot_number: "97"});
  const details = CalendarArtists.lotArrivalDetails(lot);
  assert.equal(details.minutes, 97);
  assert.equal(details.time, Date.parse("2026-11-20T15:07:00Z"));
  assert.equal(CalendarArtists.formatLotArrival(lot, "America/Los_Angeles"), "7:07 AM");
  const [artist] = CalendarArtists.summarize([lot]);
  assert.equal(artist.arrivalMinutes, 97);
  assert.equal(artist.arrivalLotNumber, 97);
  assert.equal(artist.arrivalDisplayLotNumber, "97-1");
  assert.equal(lot.lot_number, "97-1");
  for (const arrival_lot_number of [undefined, null, "97-1", "97-98"]) {
    assert.equal(CalendarArtists.estimateLotArrival({...lot, arrival_lot_number}), null);
  }
});

test("per-lot arrival requires a known explicit-zone time and never invents all-day timing", () => {
  for (const event_at of [undefined, null, "", " ", "invalid", "2026-11-04", "2026-11-04T13:00:00", "2026-11-04 13:00:00Z", "2026-11-04T25:00:00Z", "2026-02-30T13:00:00Z", "2026-02-29T13:00:00Z"]) {
    const lot = {event_at, lot_number: "39"};
    assert.equal(CalendarArtists.estimateLotArrival(lot), null, String(event_at));
    assert.equal(CalendarArtists.formatLotArrival(lot, "America/Los_Angeles"), "Unavailable");
  }
  assert.equal(CalendarArtists.estimateLotArrival({event_at: "2026-11-04T00:00:00Z", is_all_day: true, lot_number: "39"}), null);
  assert.equal(CalendarArtists.estimateLotArrival(null), null);
  assert.equal(CalendarArtists.formatLotArrival(undefined, "America/Los_Angeles"), "Unavailable");
  assert.equal(CalendarArtists.estimateLotArrival({event_at: "2026-11-04T00:00:00Z", lot_number: "1"}), Date.parse("2026-11-04T00:01:00Z"));
});

test("per-lot arrival rejects ambiguous numbers and out-of-range dates", () => {
  for (const lot_number of [undefined, null, "", "0", "-1", "+1", "1.5", "100-101", "100/1", "Lot 100", "1,000", "1e2", "Infinity", "9007199254740992", "144000000000"]) {
    assert.equal(CalendarArtists.estimateLotArrival({event_at: "2026-11-04T13:00:00Z", lot_number}), null, String(lot_number));
  }
});

test("per-lot arrival shows its local rollover date, including large lot numbers", () => {
  const lot = {event_at: "2026-11-05T07:30:00Z", lot_number: "70"};
  assert.equal(CalendarArtists.formatLotArrival(lot, "America/Los_Angeles"), "Nov 5, 12:40 AM");
  assert.equal(CalendarArtists.formatLotArrival(lot, "America/New_York"), "3:40 AM");
  const large = {event_at: "2026-11-04T08:00:00Z", lot_number: "8063"};
  assert.equal(CalendarArtists.estimateLotArrival(large), Date.parse("2026-11-09T22:23:00Z"));
  assert.equal(CalendarArtists.formatLotArrival(large, "America/Los_Angeles"), "Nov 9, 2:23 PM");
});

test("per-lot arrival preserves source data and calculates elapsed minutes through DST", () => {
  const lot = Object.freeze({id: 19, event_at: "2026-11-01T01:30:00-04:00", lot_number: "60A", is_all_day: false,
    saved_bid_board: Object.freeze({qualifying_bid: "30"}), email_tray_selected: true, won_by_us: true});
  const before = JSON.stringify(lot);
  assert.equal(CalendarArtists.estimateLotArrival(lot), Date.parse("2026-11-01T06:30:00Z"));
  assert.equal(CalendarArtists.formatLotArrival(lot, "America/New_York"), "1:30 AM");
  assert.equal(JSON.stringify(lot), before);
});

test("Clars December Gallery arrivals start at 7000 and stay on December 18 Pacific", () => {
  const base = {auction_house: "Clars Auctions", event_at: "2026-12-18T17:30:00Z",
    time: "9:30 AM", numbering_baseline: 7000};
  const zone = "America/Los_Angeles";
  for (const [lot_number, expected] of [
    ["7000", "9:30 AM"], ["7232A", "1:22 PM"], ["7241", "1:31 PM"], ["7242", "1:32 PM"], ["7257", "1:47 PM"],
  ]) {
    assert.equal(CalendarArtists.formatLotArrival({...base, lot_number}, zone), expected);
  }
  const [artist] = CalendarArtists.summarize(["7242", "7241"].map(lot_number =>
    ({...base, lot_number, artist: "Friedeberg, Pedro"})));
  assert.equal(CalendarArtists.formatArrival(artist, zone), "1:31 PM");
  assert.equal(artist.timeLabel, "9:30 AM");
});

test("DuMouchelles Ting prints count from lot 1000 in both arrival labels and artist summaries", () => {
  const base = {artist: "Ting, Walasse", auction_house: "DuMouchelles", event_at: "2026-11-13T16:00:00Z",
    time: "8:00 AM", numbering_baseline: 1000, email_tray_selected: true, won_by_us: true};
  const lots = [["1172", "18:52", "10:52 AM", "1:52 PM"], ["1173", "18:53", "10:53 AM", "1:53 PM"]]
    .map(([lot_number, at, pacific, eastern]) => {
      const lot = Object.freeze({...base, lot_number});
      const before = JSON.stringify(lot);
      assert.equal(CalendarArtists.estimateLotArrival(lot), Date.parse(`2026-11-13T${at}:00Z`));
      assert.equal(CalendarArtists.formatLotArrival(lot, "America/Los_Angeles"), pacific);
      assert.equal(CalendarArtists.formatLotArrival(lot, "America/New_York"), eastern);
      assert.equal(CalendarArtists.lotArrivalDetails(lot).minutes, Number(lot_number) - 1000);
      assert.equal(JSON.stringify(lot), before);
      return lot;
    });
  assert.equal(CalendarArtists.estimateLotArrival({...base, lot_number: "1000"}), Date.parse(base.event_at));
  for (const input of [lots, [...lots].reverse()]) {
    const [artist] = CalendarArtists.summarize(input);
    assert.equal(artist.arrivalLotNumber, 1172);
    assert.equal(artist.arrivalMinutes, 172);
    assert.equal(artist.timeLabel, "8:00 AM");
    assert.equal(CalendarArtists.formatArrival(artist, "America/New_York"), "1:52 PM");
  }
  assert.equal(CalendarArtists.formatLotArrival({...lots[0], numbering_baseline: undefined}, "America/New_York"),
    "Nov 14, 6:32 AM", "reproduce the previous number-from-zero estimate");
});

test("explicit numbering baselines subtract the sale offset without guessing from watched lots", () => {
  const lot = Object.freeze({artist: "Example", event_at: "2026-11-06T08:00:00Z", lot_number: "3325", numbering_baseline: 3000});
  const expected = Date.parse("2026-11-06T13:25:00Z");
  assert.equal(CalendarArtists.estimateLotArrival(lot), expected);
  const [artist] = CalendarArtists.summarize([lot]);
  assert.equal(artist.arrivalTime, expected);
  assert.equal(artist.arrivalMinutes, 325);
  assert.equal(CalendarArtists.estimateLotArrival({...lot, lot_number: "3325A"}), expected);
  assert.equal(CalendarArtists.estimateLotArrival({...lot, lot_number: "3000"}), Date.parse(lot.event_at));
  for (const numbering_baseline of [-1, 3326, 1.5, "3000", Infinity]) {
    assert.equal(CalendarArtists.estimateLotArrival({...lot, numbering_baseline}), null);
  }
  const withoutBaseline = {...lot};
  delete withoutBaseline.numbering_baseline;
  assert.equal(CalendarArtists.estimateLotArrival(withoutBaseline), Date.parse(lot.event_at) + 3325 * 60000);
  assert.equal(CalendarArtists.summarize([{...lot, lot_number: "3340"}])[0].arrivalMinutes, 340);
});

const houseTimetable = (at = "2026-11-06T13:30:00Z", first = 3446, last = 3467) => ({
  kind: "published_timetable", at, session_start_at: "2026-11-06T13:00:00Z",
  first_lot: first, last_lot: last, source_url: "https://www.dobiaschofsky.com/g246.html",
});

const heritagePace = () => ({session_start_at: "2026-11-11T17:00:00Z", first_lot: 79001, last_lot: 79230,
  lots_per_hour: 54, source_url: "https://fineart.ha.com/c/auction-home.zx?saleNo=8256"});

const historiaPace = (start = "14:00", first = 8000, last = 8377) => ({
  kind: "published_pace", session_start_at: `2026-11-11T${start}:00Z`,
  first_lot: first, last_lot: last, lots_per_hour: 80,
  source_url: "https://historia.de/en/auction/182-auction/",
});

test("Historia screenshot lots use the afternoon session and published pace on November 11", () => {
  const base = Object.freeze({artist: "Rizzi, James", auction_house: "Historia Auctionata",
    event_at: "2026-11-11T09:00:00Z", time: "1:00 AM", arrival_estimate: Object.freeze(historiaPace()),
    email_tray_selected: true, research_queue_selected: true, won_by_us: true,
    saved_bid_board: Object.freeze({qualifying_bid: "300.00"})});
  for (const [lot_number, at, pacific, eastern] of [
    ["8016", "14:12:00", "6:12 AM", "9:12 AM"],
    ["8063", "14:47:15", "6:47 AM", "9:47 AM"],
    ["8103", "15:17:15", "7:17 AM", "10:17 AM"],
    ["8198", "16:28:30", "8:28 AM", "11:28 AM"],
  ]) {
    const lot = Object.freeze({...base, lot_number});
    const before = JSON.stringify(lot);
    assert.equal(CalendarArtists.estimateLotArrival(lot), Date.parse(`2026-11-11T${at}Z`));
    assert.equal(CalendarArtists.formatLotArrival(lot, "America/Los_Angeles"), pacific);
    assert.equal(CalendarArtists.formatLotArrival(lot, "America/New_York"), eastern);
    const [artist] = CalendarArtists.summarize([lot]);
    assert.equal(artist.arrivalTime, CalendarArtists.estimateLotArrival(lot));
    assert.equal(artist.arrivalStartTime, Date.parse("2026-11-11T14:00:00Z"));
    assert.equal(artist.arrivalKind, "published_pace");
    assert.equal(artist.arrivalLotsPerHour, 80);
    assert.equal(artist.arrivalFirstLot, 8000);
    assert.equal(artist.timeLabel, "1:00 AM");
    assert.equal(CalendarArtists.arrivalLabel(artist.arrivalKind), "Est. lot arrival");
    assert.equal(JSON.stringify(lot), before);
  }
  assert.equal(CalendarArtists.formatLotArrival({...base, lot_number: "8016", arrival_estimate: undefined},
    "America/Los_Angeles"), "Nov 16, 2:36 PM", "reproduce the reported old estimate");
});

test("Historia estimates reset at each session and retain the earliest session in artist summaries", () => {
  const base = {artist: "Example", event_at: "2026-11-11T09:00:00Z", time: "1:00 AM"};
  for (const [start, first, last, end] of [["09:00", 7350, 7686, "13:12:00"],
    ["14:00", 8000, 8377, "18:42:45"]]) {
    const arrival_estimate = historiaPace(start, first, last);
    assert.equal(CalendarArtists.estimateLotArrival({...base, lot_number: String(first), arrival_estimate}),
      Date.parse(`2026-11-11T${start}:00Z`));
    assert.equal(CalendarArtists.estimateLotArrival({...base, lot_number: `${last}A`, arrival_estimate}),
      Date.parse(`2026-11-11T${end}Z`));
    for (const lot_number of [String(first - 1), String(last + 1), "7900", `${first}/1`]) {
      assert.equal(CalendarArtists.estimateLotArrival({...base, lot_number, arrival_estimate}), null);
    }
  }
  const lots = [
    {...base, lot_number: "8016", arrival_estimate: historiaPace()},
    {...base, lot_number: "7431", arrival_estimate: historiaPace("09:00", 7350, 7686)},
    {...base, lot_number: "7368", arrival_estimate: historiaPace("09:00", 7350, 7686)},
  ];
  for (const input of [lots, [...lots].reverse()]) {
    const [artist] = CalendarArtists.summarize(input);
    assert.equal(artist.arrivalLotNumber, 7368);
    assert.equal(artist.arrivalTime, Date.parse("2026-11-11T09:13:30Z"));
    assert.equal(artist.arrivalStartTime, Date.parse("2026-11-11T09:00:00Z"));
    assert.equal(artist.arrivalKind, "published_pace");
  }
});

test("Historia published pace requires its exact source and rejects invalid session metadata", () => {
  const lot = {event_at: "2026-11-11T09:00:00Z", lot_number: "8016", arrival_estimate: historiaPace()};
  for (const changes of [
    {source_url: "https://historia.de/en/auction/183-auction/"},
    {source_url: "https://historia.de.evil.test/en/auction/182-auction/"},
    {source_url: "http://historia.de/en/auction/182-auction/"},
    {kind: "session_estimate"}, {kind: "unknown"}, {lots_per_hour: 60}, {lots_per_hour: "80"},
    {lots_per_hour: 0}, {first_lot: "8000"}, {last_lot: 7999}, {session_start_at: "2026-11-11"},
  ]) {
    assert.equal(CalendarArtists.estimateLotArrival({...lot, arrival_estimate: {...historiaPace(), ...changes}}), null);
  }
  assert.equal(CalendarArtists.estimateLotArrival({...lot, is_all_day: true}), null);
});

const zwaanSession = (start = "18:00", first = 6800, last = 7015) => ({
  kind: "session_estimate", session_start_at: `2026-11-12T${start}:00Z`,
  first_lot: first, last_lot: last, lots_per_hour: 60,
  source_url: "https://veilinggebouw.dezwaan.nl/wp-content/uploads/Orde-der-veiling-V117-2.pdf",
});

test("Clars 4180 uses catalog order and the Friday pace range in cards, artist summaries and sorting", () => {
  const estimate = {kind: "published_pace_range", session_start_at: "2026-11-20T17:30:00Z",
    first_lot: 4000, last_lot: 4673, preceding_lots: 187, min_lots_per_hour: 80, max_lots_per_hour: 120,
    source_url: "https://clars.com/resources/first-time-bidders/"};
  const lot = {artist: "John Sloan", lot_number: "4180", event_at: estimate.session_start_at, arrival_estimate: estimate};
  assert.equal(CalendarArtists.formatLotArrival(lot, "America/Los_Angeles"), "11:04 AM–11:50 AM");
  assert.equal(CalendarArtists.formatLotArrival(lot, "America/New_York"), "2:04 PM–2:50 PM");
  assert.equal(CalendarArtists.estimateLotArrival(lot), Date.parse("2026-11-20T19:22:12Z"));
  assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([lot])[0], "America/Los_Angeles"), "11:04 AM–11:50 AM");
  const first = {...lot, lot_number: "4000", arrival_estimate: {...estimate, preceding_lots: 0}};
  assert.equal(CalendarArtists.formatLotArrival(first, "America/Los_Angeles"), "9:30 AM");
  assert.equal(CalendarArtists.estimateLotArrival({...lot, arrival_estimate: {...estimate, preceding_lots: -1}}), null);
});

const milleaPace = (number) => ({
  kind: "published_pace_range", session_start_at: "2026-12-11T15:00:00+00:00",
  first_lot: 3001, last_lot: 3306, preceding_lots: number - 3001,
  min_lots_per_hour: 60, max_lots_per_hour: 70, source_url: "https://www.milleabros.com/faq/",
});

test("Millea SELECT estimates rounded arrival ranges from the first numbered lot", () => {
  const lots = [
    [3001, "7:00 AM", "10:00 AM"],
    [3213, "10:02 AM–10:32 AM", "1:02 PM–1:32 PM"],
    [3215, "10:03 AM–10:34 AM", "1:03 PM–1:34 PM"],
    [3306, "11:21 AM–12:05 PM", "2:21 PM–3:05 PM"],
  ].map(([number, pacific, eastern]) => {
    const estimate = milleaPace(number);
    const lot = {artist: `Artist ${number}`, auction_house: "Millea Bros Ltd", lot_number: String(number),
      event_at: estimate.session_start_at, time: "7:00 AM", arrival_estimate: estimate};
    const details = CalendarArtists.lotArrivalDetails(lot);
    assert.equal(details.startTime, Date.parse(estimate.session_start_at));
    assert.equal(details.paceLabel, "60–70 lots per hour");
    assert.equal(details.sourceUrl, estimate.source_url);
    assert.equal(CalendarArtists.formatLotArrival(lot, "America/Los_Angeles"), pacific);
    assert.equal(CalendarArtists.formatLotArrival(lot, "America/New_York"), eastern);
    const [artist] = CalendarArtists.summarize([lot]);
    assert.equal(CalendarArtists.formatArrival(artist, "America/Los_Angeles"), pacific);
    assert.equal(artist.timeLabel, "7:00 AM");
    return lot;
  });
  assert.deepEqual(CalendarArtists.sorted(CalendarArtists.summarize([...lots].reverse()), "arrival_asc")
    .map(artist => artist.arrivalLotNumber), [3001, 3213, 3215, 3306]);
});

test("Millea's published pace only accepts the verified SELECT session and numbered lot offset", () => {
  const estimate = milleaPace(3213);
  const lot = {event_at: estimate.session_start_at, lot_number: "3213"};
  for (const changes of [
    {source_url: "https://www.milleabros.com.example/faq/"}, {session_start_at: "2026-12-10T15:00:00Z"},
    {first_lot: 3000}, {last_lot: 3307}, {preceding_lots: 211}, {preceding_lots: "212"},
    {min_lots_per_hour: 80, max_lots_per_hour: 120},
  ]) {
    assert.equal(CalendarArtists.estimateLotArrival({...lot, arrival_estimate: {...estimate, ...changes}}), null);
  }
  for (const lot_number of ["3000", "3307", "3213A", "03213"]) {
    assert.equal(CalendarArtists.estimateLotArrival({...lot, lot_number, arrival_estimate: estimate}), null);
  }
});

test("Zuniga 6816 arrives November 12 using the 6800 evening session instead of November 16", () => {
  const lot = Object.freeze({artist: "Zúñiga, Francisco", auction_house: "Veilinggebouw de Zwaan",
    event_at: "2026-11-12T09:00:00Z", time: "1:00 AM", lot_number: "6816",
    arrival_estimate: Object.freeze(zwaanSession()), email_tray_selected: true, won_by_us: true,
    saved_bid_board: Object.freeze({qualifying_bid: "1344.00"})});
  const before = JSON.stringify(lot);
  assert.equal(CalendarArtists.estimateLotArrival(lot), Date.parse("2026-11-12T18:16:00Z"));
  assert.equal(CalendarArtists.formatLotArrival(lot, "America/Los_Angeles"), "10:16 AM");
  assert.equal(CalendarArtists.formatLotArrival(lot, "America/New_York"), "1:16 PM");
  const [artist] = CalendarArtists.summarize([lot]);
  assert.equal(artist.arrivalTime, Date.parse("2026-11-12T18:16:00Z"));
  assert.equal(artist.arrivalStartTime, Date.parse("2026-11-12T18:00:00Z"));
  assert.equal(artist.arrivalMinutes, 16);
  assert.equal(artist.arrivalKind, "session_estimate");
  assert.equal(artist.timeLabel, "1:00 AM");
  assert.equal(CalendarArtists.formatArrival(artist, "America/Los_Angeles"), "10:16 AM");
  assert.equal(CalendarArtists.formatLotArrival({...lot, arrival_estimate: undefined}, "America/Los_Angeles"), "Nov 16, 6:36 PM");
  assert.equal(JSON.stringify(lot), before);
});

test("Zwaan session boundaries reset the estimate and artist summaries prefer the earliest session", () => {
  const base = {artist: "Example", event_at: "2026-11-12T09:00:00Z", time: "1:00 AM"};
  for (const [start, first, last, lastAt] of [["09:00", 6000, 6233, "12:53"],
    ["13:00", 6400, 6586, "16:06"], ["18:00", 6800, 7015, "21:35"]]) {
    const estimate = zwaanSession(start, first, last);
    assert.equal(CalendarArtists.estimateLotArrival({...base, lot_number: String(first), arrival_estimate: estimate}), Date.parse(`2026-11-12T${start}:00Z`));
    assert.equal(CalendarArtists.estimateLotArrival({...base, lot_number: `${last}A`, arrival_estimate: estimate}), Date.parse(`2026-11-12T${lastAt}:00Z`));
  }
  const lots = [
    {...base, lot_number: "6816", arrival_estimate: zwaanSession()},
    {...base, lot_number: "6405", arrival_estimate: zwaanSession("13:00", 6400, 6586)},
    {...base, lot_number: "6094", arrival_estimate: zwaanSession("09:00", 6000, 6233)},
    {...base, lot_number: "6013", arrival_estimate: zwaanSession("09:00", 6000, 6233)},
  ];
  for (const input of [lots, [...lots].reverse()]) {
    const [artist] = CalendarArtists.summarize(input);
    assert.equal(artist.arrivalLotNumber, 6013);
    assert.equal(artist.arrivalTime, Date.parse("2026-11-12T09:13:00Z"));
    assert.equal(artist.arrivalKind, "session_estimate");
  }
});

test("session estimates retain an explicit default pace and reject invalid or untrusted metadata", () => {
  const lot = {event_at: "2026-11-12T09:00:00Z", lot_number: "6816", arrival_estimate: zwaanSession()};
  for (const changes of [{kind: "published_pace"}, {kind: "unknown"}, {lots_per_hour: 120},
    {lots_per_hour: "60"}, {lots_per_hour: 0}, {session_start_at: "2026-11-12"},
    {first_lot: "6800"}, {last_lot: 6799}, {source_url: "https://example.test/timetable.pdf"},
    {source_url: "https://veilinggebouw.dezwaan.nl.evil.test/wp-content/uploads/Orde-der-veiling-V117-2.pdf"}]) {
    assert.equal(CalendarArtists.estimateLotArrival({...lot, arrival_estimate: {...zwaanSession(), ...changes}}), null);
  }
  for (const lot_number of ["6799", "7016", "6816/1"]) {
    assert.equal(CalendarArtists.estimateLotArrival({...lot, lot_number}), null);
  }
});

test("Heritage estimates start with the first lot at live start, not the proxy cutoff", () => {
  const base = Object.freeze({artist: "Mucha, Alphonse", event_at: "2026-11-11T16:50:00Z", time: "8:50 AM",
    arrival_estimate: Object.freeze(heritagePace()), email_tray_selected: true, won_by_us: true});
  for (const [lot_number, expected] of [["79001", "9:00 AM"], ["79055", "10:00 AM"],
    ["79087", "10:35 AM"], ["79088A", "10:36 AM"], ["79095", "10:44 AM"], ["79230", "1:14 PM"]]) {
    const lot = Object.freeze({...base, lot_number});
    const before = JSON.stringify(lot);
    assert.equal(CalendarArtists.formatLotArrival(lot, "America/Los_Angeles"), expected);
    const [artist] = CalendarArtists.summarize([lot]);
    assert.equal(artist.arrivalTime, CalendarArtists.estimateLotArrival(lot));
    assert.equal(artist.arrivalStartTime, Date.parse("2026-11-11T17:00:00Z"));
    assert.equal(artist.arrivalKind, "published_pace");
    assert.equal(artist.arrivalLotsPerHour, 54);
    assert.equal(artist.timeLabel, "8:50 AM");
    assert.equal(JSON.stringify(lot), before);
  }
  const [artist] = CalendarArtists.summarize([{...base, lot_number: "79095"}, {...base, lot_number: "79088"}]);
  assert.equal(artist.arrivalLotNumber, 79088);
  assert.equal(CalendarArtists.formatArrival(artist, "America/New_York"), "1:36 PM");
});

test("invalid published pace metadata does not invent an arrival", () => {
  const lot = {event_at: "2026-11-11T16:50:00Z", lot_number: "79087", arrival_estimate: heritagePace()};
  for (const changes of [{session_start_at: "2026-11-11"}, {first_lot: "79001"}, {first_lot: 0},
    {last_lot: 79000}, {lots_per_hour: 0}, {lots_per_hour: -54}, {lots_per_hour: "54"},
    {lots_per_hour: Infinity}, {source_url: "https://example.test/?saleNo=8256"}]) {
    assert.equal(CalendarArtists.estimateLotArrival({...lot, arrival_estimate: {...heritagePace(), ...changes}}), null);
  }
  for (const lot_number of ["79000", "79231", "79087/1"]) {
    assert.equal(CalendarArtists.estimateLotArrival({...lot, lot_number}), null);
  }
  assert.equal(CalendarArtists.estimateLotArrival({...lot, is_all_day: true}), null);
  assert.equal(CalendarArtists.estimateLotArrival({...lot, arrival_estimate: undefined}),
    Date.parse(lot.event_at) + 79087 * 60000, "other sales keep their existing fallback");
});

test("artist summaries share per-lot suffix handling for timetable and fallback arrivals", () => {
  for (const lot of [
    {artist: "Miró", event_at: "2026-11-06T08:00:00Z", lot_number: "3466A", arrival_schedule: houseTimetable()},
    {artist: "Example", event_at: "2026-11-06T08:00:00Z", lot_number: "3325A", numbering_baseline: 3000},
    {artist: "Example", event_at: "2026-11-06T08:00:00Z", lot_number: "100A"},
  ]) {
    const before = JSON.stringify(lot);
    const [artist] = CalendarArtists.summarize([lot]);
    assert.equal(artist.arrivalTime, CalendarArtists.estimateLotArrival(lot));
    assert.equal(CalendarArtists.formatArrival(artist, "America/Los_Angeles"), CalendarArtists.formatLotArrival(lot, "America/Los_Angeles"));
    assert.equal(artist.arrivalLotNumber, Number.parseInt(lot.lot_number, 10));
    assert.equal(JSON.stringify(lot), before);
  }
});

test("published timetable overrides provider day-start differences without changing records", () => {
  const schedule = Object.freeze(houseTimetable());
  for (const event_at of ["2026-11-06T08:00:00Z", "2026-11-06T13:00:00Z"]) {
    const lot = Object.freeze({event_at, lot_number: "3466", arrival_schedule: schedule, won_by_us: true, email_tray_selected: true});
    const before = JSON.stringify(lot);
    assert.equal(CalendarArtists.estimateLotArrival(lot), Date.parse("2026-11-06T13:30:00Z"));
    assert.equal(CalendarArtists.formatLotArrival(lot, "America/Los_Angeles"), "5:30 AM");
    assert.equal(CalendarArtists.formatLotArrival(lot, "America/New_York"), "8:30 AM");
    assert.equal(CalendarArtists.lotArrivalDetails(lot).kind, "published_timetable");
    assert.equal(JSON.stringify(lot), before);
  }
});

test("artist summaries compare the same verified session and select the earliest block", () => {
  const lots = [
    {artist: "Miró", event_at: "2026-11-06T08:00:00Z", time: "12:00 AM", lot_number: "3468", arrival_schedule: houseTimetable("2026-11-06T13:45:00Z", 3468, 3490)},
    {artist: "Miró", event_at: "2026-11-06T13:00:00Z", time: "5:00 AM", lot_number: "3466", arrival_schedule: houseTimetable()},
    {artist: "Miró", event_at: "2026-11-06T08:00:00Z", time: "12:00 AM", lot_number: "3463", arrival_schedule: houseTimetable()},
  ];
  for (const input of [lots, [...lots].reverse()]) {
    const [artist] = CalendarArtists.summarize(input);
    assert.equal(artist.earliestTime, Date.parse("2026-11-06T08:00:00Z"));
    assert.equal(artist.timeLabel, "12:00 AM");
    assert.equal(artist.arrivalStartTime, Date.parse("2026-11-06T13:00:00Z"));
    assert.equal(artist.arrivalTime, Date.parse("2026-11-06T13:30:00Z"));
    assert.equal(artist.arrivalLotNumber, 3463);
    assert.equal(artist.arrivalKind, "published_timetable");
    assert.equal(artist.arrivalSourceUrl, "https://www.dobiaschofsky.com/g246.html");
  }
});

test("unknown dates and invalid timetable ranges never invent a house time", () => {
  const lot = {event_at: "2026-11-06T08:00:00Z", lot_number: "3466", arrival_schedule: houseTimetable()};
  for (const changes of [{event_at: null}, {is_all_day: true}, {lot_number: "3499"}, {lot_number: "3466/1"}]) {
    assert.equal(CalendarArtists.estimateLotArrival({...lot, ...changes}), null);
  }
  for (const changes of [{at: "2026-11-06"}, {session_start_at: "2026-11-06T15:00:00Z"}, {source_url: "https://example.test"}, {first_lot: "3446"}]) {
    assert.equal(CalendarArtists.estimateLotArrival({...lot, arrival_schedule: {...lot.arrival_schedule, ...changes}}), null);
  }
  assert.equal(CalendarArtists.estimateLotArrival({...lot, lot_number: "3466A"}), Date.parse("2026-11-06T13:30:00Z"));
});

test("Mainichi sessions use the printed order and house pace in Pacific time", () => {
  const zone = "America/Los_Angeles";
  for (const [catalog, start, number, position, expected] of [
    ["5145", "2027-01-14T04:00Z", "0001", 0, "8:00 PM"],
    ["5145", "2027-01-14T04:00Z", "0369", 363, "10:25 PM–11:38 PM"],
    ["872", "2027-01-15T01:00Z", "0001", 0, "5:00 PM"],
    ["872", "2027-01-15T01:00Z", "0025", 23, "5:09 PM–5:14 PM"],
  ]) {
    const url = "https://www.my-auction.co.jp/en/schedule/work_init/" + catalog;
    const card = {source: "Mainichi Auction", auction_house: "Mainichi Auction", sale_url: url,
      event_at: start, lot_number: number, arrival_estimate: {
        kind: "catalog_estimate", session_start_at: start, lot_number: number, first_lot: "0001",
        preceding_lots: position, lots_per_hour: 125, min_lots_per_hour: 100, max_lots_per_hour: 150,
        source_url: url, basis: "Full catalog order",
      }};
    assert.equal(CalendarArtists.formatLotArrival(card, zone), expected);
    assert.equal(CalendarArtists.formatArrival(CalendarArtists.summarize([card])[0], zone), expected);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, sale_url: url + "0"}), null);
    assert.equal(CalendarArtists.lotArrivalDetails({...card, event_at: "2027-01-15T01:30Z"}), null);
  }
});
