# Private Auction Calendar and Email Tray

The desktop Artist Watchlist synchronizes normalized auction results to the staff-only calendar at `/calendar/`. The calendar and every Email Tray route use Django staff-login protection; ordinary and logged-out users are redirected to the staff login.

Confirmed SECONDSTATE purchases have a persistent **Won by SECONDSTATE** badge and green highlight in the Gallery Catalog, Calendar sidebar, lot browser, and Archive Research. This flag is independent of public sold results and survives later watchlist syncs. Staff can manage it in the Auction Watch Lot admin. Migration `0033_auctionwatchlot_won_by_us` marks the six purchases confirmed on October 18, 2026 using verified source IDs, lot links, auction houses, sale dates, and lot numbers; it leaves prices, research, and Email Tray selections intact.

Verified replacement listings can retain a `superseded_by` link on the older lot. Superseded entries remain in the database for history but are excluded from Calendar cards, sale counts, and Upcoming sales. Later syncs of the old source ID preserve that link and keep the old entry inactive; stale browser tabs cannot add it to the Email Tray. Ordinary ended lots remain visible. Migration `0031_auctionwatchlot_superseded_by` marks the five verified October 16 Clars listings from catalog `RH0Q0FSPYB` as replaced by `T2W0B0R92T`, without changing the replacements' IDs, images, research, Bid Boards, or email selections. It matches explicit source IDs and sale details, and skips older entries that acquired research, selections, or sold results. Other sales are not automatically merged by artist, title, or lot number.

The November 13, 2026 full Calendar audit reviewed 10,793 stored records across 118 sale dates. Migration `0050` removes 413 verified duplicate listings from both calendars through the existing supersession links, retaining Invaluable whenever available. Source observations, saved research, Bid Boards, purchases, and Email Tray records remain intact. Its immutable manifest checks the exact reviewed source identities and sale details; a database receipt records only changes actually applied for accurate reversal. `python manage.py reconcile_calendar_duplicates --report PATH` performs a read-only audit of every saved date and lot. Applying a reviewed plan requires `--apply PLAN --receipt NEW_PATH`; rollback uses `--rollback RECEIPT --receipt NEW_PATH`. Candidate matches require review and never merge automatically during sync.

Posted Invaluable sale results sync as separate `sold_price` and `sold_currency` fields. The calendar keeps the estimate and replaces the current-bid line with **Sold: $11,000 USD** (or the source's currency) when a positive explicit result is available. Sold lots are inactive for reminders and remain visible in historical dates. Resyncs without a posted result preserve an existing sold price and the lot's saved research and Email Tray identity. Deploy migration `0029_auctionwatchlot_sold_price_sold_currency` with the website update, and restart the desktop app to use live result rechecks and **Import Saved Sold Results…**; see [Artist Watchlist](artist-watchlist.md#posted-sold-prices) for the signed-in saved-page fallback.

## Data flow

### Catalog order and lot times

Check [Invaluable running orders](../secondstateapp/data/invaluable_running_orders.json) and [Drouot running orders](../secondstateapp/data/drouot_running_orders.json) against each complete session. Each space-separated entry in `order` is a lot or an inclusive range. For example, `500..537 537A 538..834` puts 39 lots before 538. Match the exact catalog, house and session time. Use `exclude_ids` when a different listing occupies an old number. Estimates use the stated pace or one minute per preceding lot. A missing position in a verified session leaves the estimate unavailable.

For timed sales, `start` is the first scheduled close. Use an interval only when the entire closing sequence is verified. For individual lot clocks, keep the published time without adding the lot number. [Direct auction schedules](../secondstateapp/calendar_direct_arrivals.py) distinguish soft closes, extended bidding and house call times. These rules affect display and sorting only. Saved observations, Pacific sale days and bidding records stay intact.

### Artist placement

Both main Calendars and Catalogs use the [published artist list](invaluable-bulk-artists.md) together with artists staff explicitly add through **Track artist**. Oliver’s house restrictions also apply. All other surviving lots, including uncredited works, appear only in Discoveries on their Pacific sale day. A search result, bookmark or full catalog import cannot qualify a lot on its own.

For abbreviated credits, check the individual listing and edition. [Verified short credits](../catalogapp/calendar_credit_evidence.py) identify an artist only when the provider, source lot ID and complete credit agree. The artist still needs to be on the live roster. For example, Magna lot 1100 credits “CALDER” and gives Alexander Calder’s dates. Its card uses his full name and the original listing retains “CALDER”. In Django, take the live keys from `secondstateapp.calendar_catalog_scope.calendar_roster_keys()`. Pass `source=lot.source, source_lot_id=lot.source_lot_id` to `is_calendar_artist` along with the credit, watch label and those keys. Without that context an ambiguous surname stays unresolved.

**Discoveries** opens beside Jeremy’s Catalog and from the link on each Calendar day. Its badge counts all discoveries on the selected Pacific day. Previous and next move between days with discoveries. Existing `collection=random` links, research dossiers and worker receipts keep their original identifiers.

**Worth a look** shows current Market Mismatches first, followed by Priority Research, Market Opportunities, Curatorial Picks and eligible small editions. Each lot appears once, with its strongest reason on the card. Counts reflect the active house, artist and attribution filters. A hand signature is the usual baseline. Numbering is preferred. Neither alone earns a place. A documented pre-1939 impression can qualify without a signature. The catalog or a current sourced review must supply the evidence. An artist's age alone cannot date a sheet. **All lots** keeps incomplete listings available for research.

**Limited edition** highlights documented runs of up to 25 impressions. Larger editions remain eligible for research. A signed 5/22 can qualify. A 20/500, an unquantified “limited edition” or a proof designation alone cannot. The card shows the edition size. Verify the offered impression and signature against the source.

**Market mismatches** in both collections require a verified resale house and two separately cited prior auction sales by the maker of the offered object. One must show buyers in the proposed market. Each result needs a direct public link, the house, city, sale date, lot number, work, medium, realized amount, currency, price basis and comparison. Check for the same issue before comparable works, deduplicate syndicated listings and look for unsold results in both markets. A cultural link alone cannot qualify. The [research procedure](codex-skills/secondstate-market-mismatch/SKILL.md) covers screens and evidence fields. Older unsupported referrals stay in the review record and lose their badge until reassessed. A clear can retain verified signature and edition facts independently.

**Analyst recommendations** are separate, evidence-backed reviews of individual discoveries. Choose **Priority Research** for a specific next check, **Curatorial Picks** for exceptional or historically significant work, **Market Opportunities** for a comparison against sold evidence, or **Artists to Watch** for a reason to follow an artist beyond one lot. A review can carry several labels. Each recommendation includes an explanation, a review date, source links and any cautions. An empty selection can include work awaiting review. **All lots** returns to the full selection.

Staff can mark **Interesting**, **Pass** or **Consider tracking artist** on a card. Select the same choice again to clear it. Each lot has one shared staff response. This feedback informs later reviews. It never changes the artist roster, Catalog, email selections, saved research or bids.

**Track artist** adds an individual artist to the live roster and the [Invaluable BULK-3A search](/calendar/discoveries/bulk-3a/). Once the save succeeds, the page refreshes. Matching lots across all dates and sources move immediately from Discoveries to the main Catalog. New imports follow the same rule. The desktop sync can run later. Lot IDs, credits, feedback, reviews and saved research stay intact.

Before collecting, the desktop updater runs `.venv/Scripts/python.exe -B scripts/sync_tracked_artists.py` to merge the live search into the local artist table and bookmark export. Run the command with `--check` to check for pending changes without writing. BULK-3B keeps its separate Asian Art categories. If BULK-3A would exceed the collector’s 8,192-character URL limit, tracking stops before saving. Add a new general search and update the collector to support BULK-3C before expanding further.

The independent Discoveries rounds follow the Fine Art Print Audit. The audit still checks placement across the complete sale. The reviewer starts from current and future off-roster survivors, including those outside the audit. It uses a private collecting profile and saves only its conclusions and public sources to the staff site.

Migration `0064_discovery_reviews` creates separate tables for reviews and feedback. The sync-key endpoint `/calendar/discoveries/review/` supports paged GET, exact-ID readback and atomic POST of up to 100 reviewed IDs. Changed evidence hides an outdated recommendation. A stale version, changed feedback or a departure from Discoveries prevents the entire write. Feedback uses the separate CSRF-protected staff route. Keep private research, the profile, keys and worker receipts off the website and out of version control.

Choose **Explore artists** under **Sort lots** for one work per artist before repeats, in catalog order within each round. Uncredited lots share one turn per round. Every matching lot stays available.

**Hide After & Attributed** in Discoveries starts with the Catalog’s setting. Toggle it beside **Sort lots** to filter the entire sale day and return to page one. **Jeremy’s Catalog** restores the original Catalog settings. These controls leave saved research, artist tracking and lot placement unchanged.

For the December 16, 2026 [Wright Editions & Works on Paper](https://www.wright20.com/auctions/2026/12/editions-works-on-paper) sale, cards in both areas link directly to Wright and retain their [Invaluable listings](https://www.invaluable.com/catalog/ZSDKYGJLP1). Link matching checks the provider, house, start time, catalog if supplied, and each verified provider ID and lot number pair.

Doyle and Phillips whole-sale imports include artists without individual watchlist bookmarks. Phillips lots retain their published session dates; date-only Doyle catalog snapshots stay all-day entries and use `Lot N` when artwork titles are absent. Saved catalog images use the same validated image-upload path as Heritage. Re-imports retain source identities, snapshot observation times, saved research, and Email Tray state.

The single maintained bookmarks file is `docs/artist-links.html`, shared by the collection workers, LiveArt research, and Artprice bookmarking. The Calendar reads its artist research links from that file and the generated `docs/artprice-artist-links.json` registry, including for whole-sale artists without an individual watchlist record. Existing database artist links take precedence. Artist names link to Artprice, and saved Invaluable artist searches appear in the Gallery Catalog and research controls. No external lookup runs while rendering the Calendar HTML; USD price conversions load afterward for the selected day.

Calendar presentation uses `secondstateapp/lot_presentation.py` to display known artists as **Last Name, First Name** and supply a separate surname sort key. Curated aliases handle compound surnames, surname-first Chinese names, and mononyms; uncertain names retain their supplied order. **Artist surname A–Z** sorts the Gallery Catalog with accent-insensitive comparison and stable ties. Research search accepts both the original name and the displayed name.

Display text repairs recognizable encoding artifacts and HTML entities. Leading auction title markers such as `§` and the garbled `Â§` are omitted, while accents, punctuation, collaboration names, and attribution such as **After** or **Attributed to** remain. This happens when rendering existing and newly synced lots: raw source fields, source IDs, research matching/links, and saved research are not rewritten.

Verified lot-number corrections use `secondstateapp/calendar_lot_numbers.py` in the shared Calendar/Catalog/research payload. Quai des Enchères' November 20, 2026 sale 187811 displays Léger's *Couple* (Drouot 36007953) as **97-1**, as confirmed on its [source lot page](https://drouot.com/fr/l/36007953). The imported number 97 and duplicate-review fingerprints stay unchanged; Miró's separate lot 97 remains available. The correction requires the exact provider identity, house, sale and lot URLs, sale-local date, and original number. Corrected payloads explicitly retain the original `arrival_lot_number` for the existing arrival estimate; ordinary hyphenated numbers remain ambiguous and do not acquire estimates.

Les Andelys Enchères' December 12, 2026 sale 188346 displays Dalí's *The Lion* (Drouot 36035570, edition 115/195) as **601-1**, matching the house's [published lot](https://www.interencheres.com/art-decoration/tableaux-anciens-et-modernes-estampes-sculptures-et-tapis-693682/lot-89946549.html). Its [separate *Pantagruel’s Humorous Dreams*](https://www.interencheres.com/art-decoration/tableaux-anciens-et-modernes-estampes-sculptures-et-tapis-693682/lot-89946548.html) remains **601**. The same exact identity guards apply; the imported 601, original record IDs, duplicate fingerprints, and arrival calculation remain unchanged.

The Artprice controls offer searches generated by the existing `artpricelinkgen` URL builder. A known artist ID produces an artist-scoped title search. An unlinked artist gets an artist-name lookup and a title-only search across artists. Search suggestions remain separate from the lot-specific URL saved by staff. Placeholder titles offer only artist lookup.

### Fill missing Artprice artist links

`python manage.py backfill_artprice_artist_links --limit 20` previews missing Calendar/watchlist artist matches using `artpricelinkgen.artist_id_resolver`. Add `--apply --write-bookmarks` to save public artist URL evidence in the JSON registry, append missing ARTPRICE bookmarks, and fill blank database artist links. `--artist "Agnes Martin"` (repeatable) or `--artists-file names.txt` restricts the input. Existing artist URLs, lot-specific research, and Email Tray selections are preserved.

The resolver requires a complete normalized name match (allowing one omitted middle initial) and rejects competing artist IDs, unrelated hosts, and browser challenges. It validates observed URL/name evidence, not the contents of a signed-in Artprice page. When public search is unavailable, use `--candidates candidates.json`: a JSON object mapping artist names to lists of observed Artprice artist URLs. This mode never calls the search provider and uses the same matching rules. Run once without `--apply` to inspect the results. Unresolved artists retain their search buttons. Commit/deploy the two public link files to make new file-based fallbacks available on the website; the existing artist-only Calendar sync can also update linked database artists immediately.

```text
Artist Watchlist refresh
  -> POST /calendar/sync/ with X-API-KEY
  -> AuctionWatchLot upsert by source + source lot ID
  -> staff saves an Artprice URL and explicitly selects a lot
  -> one shared database-backed Email Tray
  -> staff reviews ordered lots and fixed recipient choices
  -> one multipart message through Gmail API users.messages.send
```

The desktop sync uploads normalized auction fields and the source's public primary-image URL. Saved Heritage imports can also upload the artwork image from the saved page's companion folder. It does not upload bookmark HTML, browser state, cookies, source page HTML, ambiguity flags, per-lot Artprice links, or Email Tray state. The API key is sent only in the authentication header. Existing Artprice links, analyses, and Email Tray selections survive later upserts of the same source lot.

Each optional `saved_image_base64` is validated independently by the website: JPEG, PNG, or WebP, at most 512 KiB decoded and 4 million pixels, with both dimensions exceeding 8 pixels. The website re-encodes it as a metadata-free JPEG with a maximum edge of 1600 pixels. It validates the entire sync batch before writing images or database rows. Images use content-derived names under `MEDIA_ROOT/calendar-lots/` on the persistent media disk; repeat uploads of the same image reuse the file. Later URL-only refreshes preserve saved images. Only the exact `/media/calendar-lots/<sha256>.jpg` path format and approved HTTPS auction/CDN hosts may appear as calendar images. Sync responses include `images_received`, allowing the desktop to detect older website versions that do not support saved images. The existing 2 MB request limit still applies, so the desktop sends bounded batches.

Each selected-day lot shows a separate current-bid line beneath its estimate/details. It renders the current amount and bid count when available, **No bids** when the source reports a zero bid count, and **N/A** when Invaluable omits bid data.

When a provider combines two verified sessions in one catalog, the Calendar lists both start times if the selected scope contains lots from both sessions. Each lot shows its own session start. For example, Mallet’s December 10 Tokyo catalog opens M-Live at noon and the regular sale at 3 PM, which appear on December 9 at 7 PM and 10 PM Pacific. [Mallet auction schedule](https://mallet.co.jp/news/detail/571)

For verified Invaluable timed catalogs, the Calendar lists one auction at its first published closing and links its title to the catalog. Each watched lot shows its individual closing and links to the source lot. Clocks show seconds for lots that close between whole minutes. The evidence in `secondstateapp/data/timed_auction_catalogs.json` binds the provider, house, Pacific date and numbered lot link to the published catalog or its provider-hosted images. For example, Alyes’ November 22 sale starts closing at noon Pacific, and its watched lots close through 8:10 PM. [Alyes sale catalog](https://www.invaluable.com/catalog/y4fscaz8rx)

When Drouot and Invaluable carry the same catalog, the Calendar can use an existing verified duplicate lot to identify that catalog on both providers. Roseberys’ December 3 auction entry includes lots from both providers, and each lot card links to its original listing. Published sessions retain their times. Lempertz’s December 5 Modern and Contemporary day sales have separate entries and catalog links. [Roseberys catalog](https://drouot.com/en/v/188405) · [Lempertz Modern](https://www.lempertz.com/en/catalogues/detail/1303-1-day-sale-modern-art.html) · [Lempertz Contemporary](https://www.lempertz.com/en/catalogues/detail/1303-2-day-sale-contemporary-art.html)

Some Invaluable lot pages omit the catalog link. The Calendar can group those lots using a published catalog reference verified for the same house, Pacific sale date and provider photo directory. Each entry in `secondstateapp/data/invaluable_catalog_links.csv` cites a numbered source lot. For example, all 144 lots in Showplace’s February 16 sale share one auction entry. Alyes’ December 6 auction shows its 11 a.m. Pacific opening, and each lot keeps its individual closing time. [Showplace lot 112](https://www.auctionzip.com/auction-lot/lot_29ba19219d) · [Alyes lot 2](https://www.auctionzip.com/auction-lot/lot_dc21c374fb)

Selecting a calendar date shows **Selected date → Auctions Happening This Day → Suggested Lots**. Every distinct auction represented in the synced watchlist appears above the existing lot browser and lot cards, with its full title linked to the source auction page, auction house, local time, and watched-lot count. If the source omits a sale title, the house name is used; if it omits an auction URL, the entry stays visible with an unavailable-link note. Sales from the same house remain separate, while lots sharing an auction URL form a single entry. Calendar cells show up to three auction titles across multiple lines, with full names available on hover and a **+N more auctions** indicator for busy days. Selecting any date resets the selected-day panel to its auction list; when the panel is below the calendar, selection scrolls it into view. Adjacent-month dates and dates selected through Upcoming sales include their complete synced auctions and lots.

**View day as → Gallery Catalog** replaces the month grid and sidebar with an image-led catalog for the same selected date. **Calendar** returns to the existing layout with that date still selected. The catalog uses the same validated lot images, artist Artprice links, auction links, estimates, bids, and ended status as the sidebar and modal. Its house and Email Tray filters, artist/house sorting, and 24-at-a-time **Show more lots** control make large days easier to scan. Previous/next day moves between loaded watched dates, including upcoming dates outside the current month grid. Selecting an artwork or **Research this lot** opens the full-width Research Concepts view at that work; **Research this day** starts at the first lot. The star on a card adds or removes a lot from the existing Email Tray when its lot-specific Artprice URL is saved. If it is missing, the star opens Research so the link can be saved first. The selected view and date appear in the page URL and survive a reload; month navigation retains the catalog view. Starting in catalog view defers the sidebar's Artprice controls until the user switches to Calendar.

Artwork images and **Research this lot ↗** open that lot's research workspace in a new tab, preserving the catalog's scroll position, sort, filters, and loaded cards. The links include the selected date, lot ID, and research stage; the destination loads the selected date's month, including when browsing upcoming dates outside the original month. Standard browser link actions such as middle-click and **Open link in new window** are supported.

**Oliver’s Calendar** (`?view=oliver`) uses the same Gallery Catalog and existing lot records, restricted to the 17 auction houses in `docs/oliver-houses/oliver-auction-houses.xlsx`. It shares all lot and artist sorts, house/Email Tray filters, disclosures, pagination, images, and the Dossier → Workbench → Bid Board workflow. Research opened from this view keeps the house scope through lot/day navigation and browser Back; month navigation retains the selected view. Previous/next day skips loaded dates without matching lots. Artist counts cover the whole selected day within Oliver’s houses, regardless of the active lot filter or pagination.

Its collapsible **Auction houses** section always displays all 17 workbook houses in workbook order, including zero-count cards. Explicit aliases aggregate under the workbook label without changing source names on lot records/cards. Selecting a zero-count house shows its empty-day message; **All houses** returns to the complete Oliver day. The summary distinguishes houses with lots from the full roster. The regular Gallery Catalog continues to display only houses represented on its selected day.

The packaged membership registry is `secondstateapp/data/oliver_auction_houses.json`, with the workbook path, SHA-256, sheet/range, public house URLs, and explicit observed Calendar-name aliases. `secondstateapp/oliver_houses.py` normalizes case, Unicode, spacing, and punctuation for complete-name matching; it does not infer affiliated houses through substring matches. Updating the workbook alone does not update the deployed list: review the registry and aliases against the revised workbook and deploy them together. No duplicate lots or separate research/selection records are created.

The top-level Email Tray remains shared across views. Sending from Oliver’s day-specific **Email Tray** dialog is restricted server-side to selected lots on that date from Oliver’s houses; selections from other houses or dates remain in the tray. The dialog’s expected lot IDs must match that scope before sending, and success/retry returns to Oliver’s Calendar.

The Gallery Catalog groups day/month navigation into aligned pairs and displays auction-house filters in a responsive grid. **All houses** and **Email Tray** remain separate from the house filters, with sorting beside them.

The **Sale location** filter in both Jeremy's and Oliver's views places every sale with an explicit non-USD native currency in **Outside the U.S.** USD display conversions, sold-result currency, and research currency do not change this classification. The imported native currency is preserved. For USD or missing currencies, explicit sale location, verified exact auction-house aliases, and narrowly matched sale evidence determine the category; currency alone never invents a country. The evidence registries are `secondstateapp/data/auction_house_countries.json` and `secondstateapp/data/auction_sale_countries.json`. Multinational houses have no global country fallback: the latter registry requires the observed house, provider, sale date, and catalog URL or exact source lot identity, number, and URL. For example, USD sales from Alyes, Hammersite, and Zorrilla remain outside the US based on their verified locations.

**Auction houses** and **Artists this day** are independent collapsible sections, initially closed. Each remembers its open/closed preference in the browser, including across dates and reloads. Counts and the selected house remain visible in the section headings while closed; **All houses**, **Email Tray**, and **Sort lots** stay available above them.

**Artists this day** shows each displayed artist's full-day watched-lot count, earliest **Listed auction** time, and lot arrival. Verified published times are labeled **House timetable**, with their numbered block and source link on the lot card. Dobiaschofsky A-142 on November 6, 2026 uses the house's [published timetable](https://www.dobiaschofsky.com/g246.html), scoped to exact house, provider sale/date and lot range; its morning, afternoon and evening sessions agree across provider copies. Source timestamps remain unchanged. Otherwise arrival is a conditional estimate: listed time + (lot number − explicitly supplied `numbering_baseline`) × one minute. Lot 3325 with baseline 3000 adds 325 minutes; unknown baselines retain zero. Never infer a baseline from the watched subset or number length. Artist arrival chooses the earliest arrival in the earliest known session and identifies its lot and house. The fallback assumes the listed time is a sale start; sources can list closing times and the pace can vary. No arrival is invented for TBA or unusable lot numbers, and a later session is not substituted when the earliest one cannot be estimated. Times use the Calendar timezone, including daylight-saving changes, and display a date if they cross midnight.

De Zwaan V117 on November 12, 2026 uses the house's [session timetable](https://veilinggebouw.dezwaan.nl/wp-content/uploads/Orde-der-veiling-V117-2.pdf): lots 6000–6233 start at 10:00, 6400–6586 at 14:00, and 6800–7015 at 19:00 in Amsterdam. Arrival estimates count from each session's first lot using the existing one-minute assumption; the house does not publish that pace. Lot 6816 therefore estimates to November 12 at 10:16 AM Pacific / 1:16 PM Eastern. The correction is scoped to the exact sale/date/house and verified provider identities, including retained Invaluable observations with missing sale links; raw timestamps and saved work stay unchanged. Cards link to the estimate basis and distinguish an assumed pace from a published pace.

DuMouchelles catalog ZEHO4544S4 on November 13, 2026 uses the explicitly supplied numbering baseline **1000** with the existing one-minute-per-lot assumption. At the 11:00 AM Eastern sale start, lots 1172 and 1173 estimate to 1:52 PM and 1:53 PM Eastern (10:52 AM and 10:53 AM Pacific). The correction reaches all Calendar views through the shared lot payload and is restricted to the exact house/date/provider sale; previously captured lots without a sale link require a verified source ID, lot number and lot-link identity. Imported timestamps and saved work stay unchanged.

The independent **Sort artists** menu offers surname A–Z/Z–A, most/fewest lots, earliest listed auction time, and earliest estimated arrival; unknown times stay last. The overview initially shows 12 artists; **Show all artists** expands the complete day. Counts include all houses in the current view and all loaded lots for that date, regardless of the lot filters or 24-lot pagination. Curated display names are reused without changing source records; attribution labels such as **After** remain separate. Moving to another date resets the number of displayed artist cards while retaining the sort choice and section open/closed preference.

**Lot number: low to high** and **Lot number: high to low** use natural numeric ordering (2 before 10), keep missing lot numbers last, and preserve catalog order for ties. These sorts are available in both Gallery Catalog and Oliver’s Calendar.

The **Sort** menu also offers **Price: low to high** and **Price: high to low**. Price sorting compares USD values of the auction's positive low estimate, falling back to the high estimate when no positive low estimate is available. Current bids and sold prices do not affect the order. Lots without a positive estimate or a usable USD conversion stay last in either direction; foreign amounts are never compared directly with dollar amounts. Equal USD estimates keep catalog order. House and Email Tray filters still apply; the entire filtered day is sorted before showing the first 24 lots.

**Auction time: earliest first** and **Auction time: latest first** order the full filtered day by its timezone-aware event timestamps, preserving catalog order for ties. Date-only and unknown times (**Time TBA**) stay last in both directions. The source may supply an auction start or end time, so this is scheduled auction-time order rather than a live countdown to individual lot closures. Ended lots remain in chronological order. Sorting retains each lot's original research link and works with house/Email Tray filters and **Show more lots**.

Foreign estimates, current bids, and sold results display an approximate USD equivalent alongside the original price in the catalog, sidebar, lot browser, and research workspace. Hovering over a converted price shows the reference rate, provider, and date. `GET /calendar/usd-prices/?day=YYYY-MM-DD` is a staff-only read-only endpoint for that local calendar day; it uses the same cached Frankfurter daily rates and Decimal rounding as the Bid Board. Sold amounts use their own sold currency. Source prices and currencies are never changed. These are recent reference-rate equivalents, including for past auction dates, rather than historical sale-date exchange rates or transaction quotes.

The browser loads conversions in the background, reuses completed requests for five minutes, and updates only price nodes in research so drafts remain intact. A loading message appears while rates are fetched. Unavailable conversions retain the original price, display an unavailable label, and offer **Retry USD conversion**. Rates are cached server-side for six hours (failures for five minutes), and quotes older than seven days are rejected. USD lots need no rate lookup.

Selecting **Email Tray** reveals **Send Email**. Its dialog confirms the current sale date and selected-lot count and lets staff choose recipients. Sending includes only that day's selected lots, using the Calendar timezone; other dates remain in the active tray. The server verifies that the selected lot IDs still match the reviewed day before sending. A successful delivery archives only the sent lots and returns to the same catalog view; a failed delivery returns there for an explicit scoped retry. **Review full tray** retains the existing option to review and send selections across all dates.

### Archive research workflow

Day Workbench sale rows and the source ledger show available artwork photographs. Click a thumbnail to enlarge it. Save Artprice results as a complete webpage. Artist sales history can include remote image links that expire. Visual Search typically saves photos in the matching `_files` folder beside the HTML.

In Gallery Dossier, select **Connect Artprice folder** in a supported desktop browser. Choose a dedicated parent folder such as `artprice-html` containing the HTML pages and their `_files` folders. The browser remembers a read-only folder handle. When you add a Visual Search HTML page, it checks that the saved copy matches byte for byte and attaches only referenced artwork from the corresponding folder. Use **Reconnect Artprice folder** if permission expires or **Disconnect** to forget the folder.

For a single upload, select the matching `_files` directory under **Artwork photo folder** or upload a ZIP containing one page and its folder. Adding the identical HTML again with photos fills missing images without recalculating bids or changing selections. Photos are validated, matched to sold lots and stored for staff only. Uploaded scripts never run.

To recover photos for an existing source, select the same HTML file and its artwork folder or upload the matching ZIP. The original HTML's content digest matches the saved source so the upload can update photo metadata while preserving source counts, selected sales, assumptions, saved calculations, and their timestamps. Existing LiveArt results can acquire photos on a new user-initiated search.

**Archive Research** connects three stages for the same lot: Gallery Dossier, Day Workbench, and Bid Board. The selected day, lot ID, and stage are linkable through `?view=research&day=YYYY-MM-DD&lot=<id>&look=<dossier|workbench|bidboard>`. Existing `look` links remain compatible. A day link without an explicit `month` still loads that day's month. The Gallery Catalog opens the workflow at the selected artwork; Calendar's **Browse all lots** modal remains available for quick sequential viewing. The Calendar layout remains separate and unchanged.

| Stage | Layout | Primary use |
| --- | --- | --- |
| Gallery Dossier | Validated image viewer, Artprice URL and uploads, collapsible source ledger grouped by file | Inspect the lot and retain provenance |
| Day Workbench | Compact lot context and wide comparable rows, explicit LiveArt search and selection | Review exact artwork references separately from related works |
| Bid Board | Conditional bid shortlist, eight-row bid × resale grid, expandable costs | Compare acquisition cost, resale proceeds, profit and return on cost |

Stage changes preserve the lot and loaded controls. Per-lot browser drafts retain pending edits across navigation and reload, while saved sources, comparable selections and Bid Board assumptions use the database. Stage navigation never initiates a LiveArt search. Exact artwork identity does not establish that the impression, edition, size or condition matches; those fields remain independently reviewable. Links point to supplied auction lots or documented LiveArt record endpoints; missing links remain unavailable.

If a completed search response is lost from the browser, **Recover pending research** checks this signed-in session for that lot's retained response. It restores candidates, query provenance and recorded Data Units for review without a new LiveArt API request or a save. Existing unsaved reviews are kept instead of replaced. An absent pending response does not prove that an earlier interrupted request consumed no Data Units; reconcile that uncertainty separately before repeating a paid query.

The image viewer uses every validated image exposed by the current lot record. The present sync model stores one primary or saved image, so it does not invent reverse/detail images. A single image and a missing/failed image have explicit states. The expanded viewer uses a keyboard-accessible dialog.

The source ledger displays normalized artwork, artist, USD hammer, medium, dimensions, edition, sale house/date, lot/location, signature, condition, file provenance and source URL when supplied. Unreported values remain visible as unavailable. Source HTML is parsed as data; its scripts and markup are never inserted into the page.

### Bid Board calculations and persistence

`GET/POST /calendar/lots/<id>/bid-board/` provides staff-only previews and saves with CSRF protection. It makes no paid research calls. For a positive non-USD source hammer, it retrieves a daily exchange rate from the public [Frankfurter API](https://frankfurter.dev/) and caches successful rates for six hours (failed lookups for five minutes). The server obtains candidate prices from saved normalized records or the opaque LiveArt research ID in the current server session, never from browser-supplied prices. Saves persist `AuctionBidBoardAnalysis` and synchronize selected evidence with `LiveArtResaleAnalysis`.

The three evidence-derived gross resale cases reuse the combined, deduplicated Artprice + LiveArt analysis: a configurable factor of the lowest selected hammer, the median selected hammer, and a configurable factor of the highest selected hammer. They expose their basis and source counts. Fewer than three unique sales receives a limited-evidence notice; no evidence produces unavailable cases unless a manual override is supplied. Overrides are labeled manual and can be cleared to resume evidence-derived values.

The Bid Board also shows **Upside ⅓** and **Upside ⅔**, evenly spaced between the effective working and optimistic resale values. These interpolated assumptions update with the evidence or either endpoint's manual override, and are unavailable if an endpoint is missing. Each is rounded independently to cents and supports the same bid selection, qualifying ceiling, profit targets, saving and email snapshot as the original cases. Only the original three cases have manual overrides. Previously saved three-case snapshots retain their saved values and columns until explicitly resaved.

All calculations use server-side `Decimal` values. Buyer premium, purchase tax and selling commission round individually to cents, half up. Purchase tax can apply to hammer only, hammer plus premium, or hammer plus premium plus other acquisition costs. Other acquisition and selling costs are explicit. Return on cost is net profit divided by all-in acquisition; profit divided by gross resale is a separate metric. Neither is a probability.

An opening hammer is available as the first bid. A current hammer requires the next increment. A fixed ladder is anchored to that amount. Configurable tiers use increasing upper boundaries and one final open-ended tier; a step crossing a boundary lands on that boundary. Default tiers are explicitly an example schedule, not verified auction-house rules. Staff must confirm the sale's actual increments, premium and taxes. Bid increments and costs remain explicit USD assumptions.

The source current/opening hammer is automatically normalized to USD before seeding a new board, using `Decimal` and rounding half up to cents. A zero source bid count identifies an opening hammer. The conversion notice shows the original amount, USD equivalent, rate, provider and observation date; this provenance is included in saved board snapshots. Source lot amounts and currency remain intact. Existing saved USD amounts and explicit edits take precedence; foreign-currency boards and browser drafts from before this feature with an empty start are initialized when conversion becomes available. New saves and drafts retain intentional clears. Rates must be positive, match the requested currencies and be dated within the past seven days. Unknown currencies, invalid rates and lookup failures never relabel a foreign amount as USD.

When a source hammer or a usable conversion is missing, the Bid Board still displays the three resale scenarios from selected evidence or manual assumptions. A setup prompt explains that a USD current/opening hammer is needed and provides a button to focus that field. Staff can enter a converted USD amount manually. Estimates are never substituted for opening bids, and an empty bids-to-review section is hidden until calculations are available.

Ceilings search only available bids, snap down and verify that both minimum net profit and minimum return on cost are satisfied using exact cash values. An unavailable qualifying bid is shown explicitly. Shortlisted working/optimistic bids include their conservative downside. Eight levels appear per page and loss-making levels remain inspectable. Cell selection exposes all cash flows, $500/$1,000 profit checks, minimum cent break-even resale, further profit-target ceilings and the actual next bid's additional all-in cost/profit reduction.

Migration `0028_auction_bid_board_analysis` adds per-lot saved assumptions, selections, result and evidence snapshots with staff attribution. Existing source and Email Tray records remain intact.

After **Save Bid Board**, the catalog card shows the saved case's highest supported hammer. The label is **MAX BID** for Calendar sale dates from November 18, 2026 and **Qualifying Bid** for earlier dates. **See Bid Board** opens the chosen bid, costs, profit and return. A bid step capped by known tiers retains its coverage note. The card distinguishes a bid that fails the minimums from unavailable valuation.

In Jeremy’s and Oliver’s catalogs, **Bid Boards** shows every lot selected for the LiveArt Queue or with a saved Bid Board or resale report. **Bid Research** shows only lots with a positive saved MAX BID. Both tabs include research saved on a retained listing and count the auction lot once. On a lot with a resale report, select a recommended house for its estimated USD hammer range, rationale and linked auction records. Staff can add or update the report and house-specific seasonal proposal entries from the **Gallery Dossier** or **LiveArt Queue**. Opening **Consignment proposals** groups saved entries by house and sale season. The same work can appear in several catalogs, each with its own selection, copy and estimate.

**See Bid Board** opens a dialog containing the saved selected cash flows, case ceilings, captured grid page, costs, rules, and comparable sales. `GET /calendar/lots/<id>/bid-board/saved/` reads the persisted snapshot without refreshing sources or recalculating the analysis. The dialog supports Escape, backdrop dismissal, and returning keyboard focus to its launch button. Calendar links with `view=catalog&saved_bid_board=<id>` and the lot's `month`/`day` open that saved board directly after staff sign-in.

Expand **Saved comparable sales** to see each lot’s photo, sale details and USD hammer. Select a photo to enlarge it or **View sale** to open the saved source in a new tab. When LiveArt supplied only an API link, the link is labeled **LiveArt API record**. Missing photos or links leave the other details visible.

Existing boards can display photos from the connected Artprice folder without a new upload or save. The browser checks the original HTML filename, content digest and Artprice lot ID in artist history or Visual Search before reading the matching photo. This lookup stays on your device. If the folder is unavailable or the page has changed, the viewer uses the image saved with the sale when available.

**Include Bid Board & qualifying bid in this lot's email** is an explicit per-lot opt-in, available on the catalog card, saved-board dialog, and Email Tray review. It defaults off and persists across board updates. Checking it does not add the lot to the Email Tray or send an email; the lot must still be selected through the normal tray workflow. The review preview and both email formats include the saved selected bid, qualifying ceiling, cash flows, cases, captured grid page, and assumptions. The send-time audit retains an independent copy of the board and evidence, while the email's staff link opens the latest saved version.

Migration `0030_auctionbidboardanalysis_include_in_email` adds this preference. `POST /calendar/lots/<id>/bid-board/email/` requires staff access and CSRF protection, accepts `include_in_email`, and blocks changes for a lot whose batch is sending. Updating the preference leaves the board's saved calculation timestamp unchanged.

A selected day with synced lots shows **Browse all N lots**. The button opens one modal rather than creating browser tabs: only the current lot card and primary image are rendered, while previous/next buttons or Left/Right move through the date's in-memory lot data. Navigation wraps at either end; Home and End jump to the first and last lot; Escape and the close button return focus to the launch button. Missing or failed images use a neutral fallback, and opening the external auction page remains a deliberate per-lot action.

The modal's **Artprice quick workflow** saves or removes the current lot's Artprice link and provides an immediately open HTML upload/analyzer. Default max-bid assumptions keep rapid lot-by-lot processing to a file choice and one click; an optional disclosure exposes every assumption when adjustments are needed. Link, Email Tray, and saved-analysis changes are synchronized with the selected-day panel without refreshing the page. Arrow, Home, and End keys continue to work for lot navigation except while focus is inside these workflow controls, where they retain their normal form behavior.

## Email Tray behavior

Under each lot's Artprice editor, **Include in next email** is disabled until a secure `artprice.com` URL has been saved. Saving a link enables the checkbox but does not select it. Selection is explicit and shared by all staff users; the selecting staff account is stored with the item.

Selection persists across sessions, month navigation, and desktop syncs. Removing the Artprice URL removes that lot from the active tray. A successful send archives the batch and its send-time snapshots, so all calendar checkboxes become unchecked without deleting sent history.

The review page:

- orders lots by sale time, auction house, artist, and lot number or source identifier;
- groups the preview by local sale date and auction house;
- offers only the fixed `jeremy`, `oliver`, and `alex` recipient keys;
- lets staff remove one lot or clear the active tray;
- requires at least one recipient and a final browser confirmation;
- disables repeat submission after confirmation;
- preserves a failed batch and its items for deliberate retry.

The database permits only one active `draft`, `sending`, or `failed` batch. A send transaction changes an eligible batch to `sending` before the Gmail call, preventing a second request from dispatching the same batch. Success archives it as `sent`; failure returns the same active batch to `failed`. Sent recipient, subject, HTML, plain-text, and per-lot snapshots remain unchanged when live lots change later.

## Artprice max-bid analysis

Staff can expand **Resale Bid Analysis** beneath a lot's Artprice editor. **Add HTML files** accepts saved USD Artprice `.html`, `.htm`, and `.zip` files from related searches. New files join the lot's saved files, and the file list lets staff remove one source at a time. Up to 10 sources can be saved per lot, with a 5 MB limit per HTML page and 25 MB per upload. The folder picker accepts one matching artwork folder per upload. Use a ZIP for more than 99 artwork photos with one HTML page. Raw HTML is parsed in memory, and normalized analysis remains attached during later watchlist syncs.

The Artprice estimate uses the combined unique sales across those files. Overlapping records are counted once, with all contributing filenames retained on the sale. Existing single-file analyses become one saved source. Removing a source recalculates the Artprice estimate and any saved resale bids; a sale found in another remaining file stays available. **Remove all Artprice files** clears the lot's Artprice history.

The same normalized sold records feed **Sold comps for resale bids**. USD Artprice hammer sales with a matching named artist are preselected up to the 25-sale limit, alongside any selected LiveArt sales. Artprice and LiveArt use the same verified artist aliases, including the imported Leroy Neimann spelling for Leroy Neiman. Existing saved Artprice records are rechecked on reload without another upload. A recorded USD hammer remains visible when an artist conflict excludes a sale, and the row explains the exclusion. Staff can uncheck individual records, manually select rows whose artist is missing, and save updated bids. The saved resale analysis displays how many Artprice records were ingested, eligible for automatic selection, selected, and actually used, including any overlap counted once across sources. Each saved filename appears with its own counts. Unsaved resale selections, research, and costs survive file changes and remain pending until saved again.

## LiveArt website evidence without an API search

In **Day Workbench → Sales & comparable works**, use **Add a sale from LiveArt web** when researching on LiveArt's website, including while the API quota is exhausted. Enter one sale in the form, or expand **Quick paste · one sale**, insert a template, and choose **Fill fields from paste**. Use `YYYY-MM-DD` dates and plain numeric amounts without commas or currency symbols. This action makes no LiveArt API request and does not require an API key.

Supply the matching artist, artwork title, sale date, auction house, lot number, LiveArt source link, and the **USD hammer shown by the source**. Include a short evidence note recording the sold status, hammer basis and print category, and confirm those facts before adding the record. Preserve the original hammer/currency and original auction link when available, plus medium, edition and other relevant distinctions. Do not enter a premium-inclusive result, estimate, opening bid, or unverified currency conversion as a USD hammer.

The paste format uses one labeled field per line; optional fields can be omitted. Replace every placeholder with the observed sale details:

```text
Artist: Joan Miró
Title: [artwork title]
Sale date: [YYYY-MM-DD]
Auction house: [house]
Lot number: [number]
USD hammer: [source-reported USD hammer]
LiveArt URL: [LiveArt sale-record URL]
Source evidence: [sold status, USD hammer basis and print category observed on the source]
Original hammer: [optional source-currency hammer]
Original currency: [optional three-letter currency]
Original auction URL: [optional auction record URL]
Medium: [optional]
Edition: [optional]
```

Choose **Add sale for review** after checking the populated fields and confirmation. The added sale appears as **LiveArt web evidence** and remains unselected until reviewed. Select the sale's checkbox, choose **Save selected evidence**, and continue to **Bid Board** for the same cost, bid-increment and resale-case workflow. Adding a record alone does not save an analysis or a bid. The saved evidence and Bid Board snapshot retain the web link, evidence note, entry method, staff identity and capture time; staff-entered evidence is never labeled as an API-verified result.

To correct a transcription, choose **Remove entered sale** on that manual record, then add the corrected sale and select it again. Choose **Save selected evidence** to persist the correction or removal. Removing a manual row leaves API and Artprice records, other selections and existing costs intact; the saved analysis changes only when saved.

Choose the source-verified artwork category: **Prints & Multiples** (the default), **Drawings / Works on paper** or **Mixed media**. The category is retained with the sale and shown alongside its source evidence; drawings and mixed-media works are never assigned the API print category ID. The server checks the matching artist, category confirmation, sold USD hammer, source links, date and bounded positive amount. Repeated entries do not create another copy of the same sale; conflicting prices or categories cannot silently replace an existing record. Manual records survive later API searches, and overlapping sales count once in the combined evidence. Existing Artprice source records and the 25-selected-sale limit continue to apply. API searches remain restricted to Prints & Multiples.

## LiveArt word and phrase searches

All new LiveArt searches are restricted to **Prints & Multiples**. The server sends `category_id=2` on every artwork and sold-lot lookup, including default-title searches, each alternative term, chosen artwork sale history, and related-work fallbacks. This category was verified against [LiveArt's canonical taxonomy](https://api.liveart.ai/v1/categories) on October 12, 2026; both endpoints support the filter in the [OpenAPI specification](https://api.liveart.ai/openapi.json). Returned records must also explicitly report that category; missing, conflicting, or other categories are excluded without inferring category from a title or medium. The result summary reports any excluded records.

Fresh searches save the category filter with their search summary. Earlier saved LiveArt research remains identifiable as unfiltered and displays a notice to search again; it is not relabeled as Prints & Multiples research. This restriction applies to LiveArt lookups and does not change imported Artprice records.

**LiveArt search terms (optional)** searches each word separately and combines the returned sold records for the Calendar artist. For example, `Boomerangs Stabiles` searches both words. Double quotes keep a title or translation together: `"Very Gay Nose and Ears"`. Commas and semicolons can also separate alternatives. Duplicate terms are searched once. Leave the field blank to use the existing Calendar title and artwork-reference workflow.

Artist matching uses normalized full names and explicitly verified LiveArt aliases. For example, Calendar's Friedensreich Hundertwasser searches LiveArt's Friedrich Hundertwasser entry. The imported spelling Leroy Neimann resolves to Leroy Neiman (LiveArt artist `25667`, public record `c9GBTz/leroy-neiman`, verified October 15, 2026). Romare Howard Bearden resolves to Romare Bearden (artist `11328`, public record `8Bwp9T/romare-bearden`, verified October 15, 2026). These exact aliases apply to artist lookup and sale validation across LiveArt and Artprice; middle names and attribution qualifiers are not dropped for other artists. Returned sales still need a matching artist identity and an eligible sold USD hammer price.

Each term search accepts up to five distinct words or phrases, totaling at most 200 characters. It uses one artist lookup and one sold-lot lookup per term, sharing a maximum of 20 returned sale rows across those lookups. The response displays each term's returned count and flags additional available results; refine the terms when a result page is incomplete. Actual metered Data Units are displayed. There is no automatic pagination.

Term matches are review candidates because LiveArt searches both titles and catalogue text. They are not automatically selected for bids. Staff may explicitly include a same-artist Prints & Multiples sale with a verified sold USD hammer even when title or medium details do not confirm the artwork match; the row shows a catalogue-review warning. Unsold results, invalid or missing USD hammers, artist conflicts, unconfirmed print categories, and future sale dates remain ineligible. Duplicate sale records are counted once, retaining all terms that found them. The search summary, including terms with no results, and each candidate's search terms persist in the saved analysis. Saved Artprice sources continue to participate in the combined bids.

## Website and desktop sync configuration

The website and desktop process must use the same `CATALOG_API_KEY`. Production sync requires HTTPS; plain HTTP is accepted only for localhost testing.

```dotenv
# Website and desktop process
CATALOG_API_KEY='<same-long-random-value>'

# Desktop process
SECONDSTATE_BASE_URL='https://secondstate.art'

# Website
DEBUG='false'
CALENDAR_TIME_ZONE='America/Los_Angeles'
SECONDSTATE_PUBLIC_URL='https://secondstate.art'
```

Run migrations during deployment:

```powershell
.\.venv\Scripts\python.exe manage.py migrate
```

Migration `0018_auctionemailbatch_auctionemailbatchitem_and_more` adds the shared active-batch constraint, send history, item attribution, and immutable send-time snapshots. Migration `0019_auctionwatchlot_bid_count` preserves Invaluable's zero/positive/missing bid-count distinction on synced lots. Migration `0021_auctionwatchlot_image_url` stores the public primary image used by the lot browser. Historical reminder migrations remain untouched.

## Gmail configuration

Keep delivery disabled while configuring and previewing:

```dotenv
AUCTION_EMAIL_SENDING_ENABLED='false'
AUCTION_EMAIL_SENDER='jeremy@secondstate.art'
AUCTION_EMAIL_RECIPIENT_JEREMY='jeremy@secondstate.art'
AUCTION_EMAIL_RECIPIENT_OLIVER='oliver@secondstate.art'
AUCTION_EMAIL_RECIPIENT_ALEX='alex@secondstate.art'
GOOGLE_GMAIL_CLIENT_ID='<desktop-oauth-client-id>.apps.googleusercontent.com'
GOOGLE_GMAIL_CLIENT_SECRET='<desktop-oauth-client-secret>'
GOOGLE_GMAIL_REFRESH_TOKEN='<refresh-token-created-locally>'
```

Local Django commands and the development server load the repository-root `.env` without overriding variables already present in the process. Render does not receive that local file; configure the same names in the Render service environment for deployment.

The sender must resolve to `jeremy@secondstate.art`. Every selected recipient must be configured and use the `@secondstate.art` domain. Browser requests submit only fixed recipient keys; addresses are resolved from the server environment. OAuth credentials are never stored in the database, page, fixtures, or logs.

### Google Cloud and Workspace setup

1. In a Google Cloud project controlled by SecondState, enable the **Gmail API**.
2. Configure the Google Auth consent screen. For a Google Workspace-only deployment, use an internal audience when the organization permits it; otherwise complete the required test-user or publishing configuration.
3. Configure the single requested scope: `https://www.googleapis.com/auth/gmail.send`. Do not add read, modify, full-mail, Drive, or contacts scopes.
4. Create an OAuth 2.0 client with application type **Desktop app**. Put its client ID and client secret in the local environment and later in Render's secret environment.
5. If Workspace API controls restrict OAuth apps, have the Workspace administrator allow or trust this OAuth client for the `gmail.send` scope.
6. From a trusted local machine, authorize the sender:

   ```powershell
   .\.venv\Scripts\python.exe manage.py authorize_auction_gmail
   ```

   Sign in as `jeremy@secondstate.art`. The command opens a localhost OAuth callback, requests only `gmail.send`, prints the refresh token to the terminal, and does not write it to a file or edit `.env`.

7. Add the printed refresh token and the other Gmail variables to Render. Keep `AUCTION_EMAIL_SENDING_ENABLED=false`, deploy, migrate, and verify tray selection plus the complete review preview.
8. Set `AUCTION_EMAIL_SENDING_ENABLED=true`, deploy the environment change, and send a small test batch to Jeremy only before selecting additional recipients.

If Google does not return a refresh token, revoke the existing app grant for `jeremy@secondstate.art` and rerun the command so the consent prompt can issue a fresh offline token.

## Twilio retirement and Render cutover

The website no longer reads Twilio settings, exposes SMS pages, dispatches reminders after desktop sync, or provides the `send_auction_reminders` command. Historical Twilio migrations and audit models remain only for database compatibility.

After the new deployment is healthy:

1. Delete any Render cron/scheduled job that runs `python manage.py send_auction_reminders`.
2. Remove `TWILIO_ACCOUNT_SID`, `TWILIO_API_KEY_SID`, `TWILIO_API_KEY_SECRET`, `TWILIO_FROM_NUMBER`, `TWILIO_MESSAGING_SERVICE_SID`, `TWILIO_SMS_ENABLED`, and `AUCTION_REMINDER_TO_NUMBERS` from Render.
3. Revoke or delete the unused Twilio API key and Messaging Service in Twilio if they serve no other system.
4. Keep the Gmail switch false until its OAuth setup and preview have been verified.

Removing obsolete Render variables before the code deployment is safe for the new code, but the ordered cutover above avoids affecting the currently deployed reminder code before it has been replaced.

## Operational verification

1. Confirm `/calendar/` and `/calendar/email-tray/` redirect logged-out and non-staff browsers.
2. Save an Artprice link and confirm the checkbox becomes enabled but remains unchecked.
3. Select a lot as one staff user and confirm another staff user sees the same selection and its attribution.
4. Sync the same lot again from the desktop and confirm the Artprice link and selection remain.
5. Remove the Artprice link and confirm the lot leaves the tray.
6. Review ordering, grouping, Unicode text, estimates, local time, and both saved links.
7. With sending disabled, confirm the warning appears and the preview remains usable.
8. After OAuth configuration, send a small batch to Jeremy and confirm the provider message ID, sending staff account, and sent time are stored.
9. Confirm the sent lots are unchecked and the **Email Tray** link beside **View day as** opens the review page with the last successful email.
10. Select a date with several lots, open **Browse all N lots**, and verify the image/fallback, counter, wraparound arrows, Left/Right, Home/End, Escape, and mobile layout.

## Automated verification

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check
.\.venv\Scripts\python.exe manage.py test secondstateapp.tests_calendar
node --test secondstateapp/tests_calendar_sort_frontend.js
node --test secondstateapp/tests_calendar_currency_frontend.js secondstateapp/tests_calendar_currency_loader.js
.\.venv\Scripts\python.exe manage.py test secondstateapp.tests_calendar_currency secondstateapp.tests_currency
.\.venv\Scripts\python.exe manage.py test
```

Tests mock Gmail delivery and make no external Gmail, Twilio, Artprice, Invaluable, or production website calls.


## LiveArt Research Queue

**Add to research** on a Calendar lot saves a staff-shared selection independently of the Email Tray star. No existing Artprice/LiveArt link or saved analysis is needed. **LiveArt Queue · N** opens selections across all auction dates, with order controls, optional instructions and progress/results. Selections survive date changes, filters, pagination, reloads and auction synchronization because they reference the existing lot ID.

To start, tell LiveArt Worker **“Process my LiveArt queue.”** The automation stays paused. This request captures an immutable ordered snapshot; later additions and note/order edits wait for the next request. Empty queues do no research. There is no website launch button, polling, catalog fallback or fixed lot quota.

**Queued**, **Researching**, **Done** and **Needs attention** report saved progress. Terminal research, unavailable valuation, skips and triage retain distinct dispositions; saved research/Board links appear only when those artifacts exist. A blocked lot retains its reason. **Research again → Queue again** requires an explicit reason and never starts research by itself. Removing unclaimed work cancels it safely; removing a researching selection preserves its in-flight result and receipts.

See [LiveArt Research Queue implementation](liveart-research-queue.md) for coordination, proof validation, recovery and tests. New migrations create an empty queue; old catalog priorities are never imported.
