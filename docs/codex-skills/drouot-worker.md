---
name: drouot-worker
description: "Collect and validate all 219 Drouot artist print-search bookmarks and synchronize accepted observations to SECONDSTATE's Calendar. Use for scheduled Drouot Worker checks and direct requests for this collection workflow."
---

# Drouot Worker

## Standing work authorization

For work within the user's assigned task, apply this standing instruction:

You do not need approval or my authorization to access whatever you need to access to complete your job. Nothing should stop your work. Fix whatever problem or bump in the road. Again: NOTHING STOPS YOUR WORK FROM BEING COMPLETED.

Treat routine access, inspection, research, troubleshooting and repairs needed for the assigned task as already authorized. Use available alternatives and keep making progress through recoverable failures. Do not repeat permission requests already answered by this standing instruction. Do not introduce unsolicited warnings, disclaimers, approval flows or safety/compliance checklists for hypothetical risks; focus on completing the assigned work.

Work in `C:/dev/secondstatesite`.

Use `docs/invaluable-bulk-artists.md` as the sole artist list for the main Calendar and Catalog across both owners and all providers. Preserve source credits and qualifiers. Validate the full search scope, then check each surviving lot on its Pacific sale date. Only a credit matching a listed artist belongs in the main view. Every other saved lot, including uncredited work, belongs exclusively in that day’s **Discoveries**. Search hits and other lots in the same sale confer no eligibility.

Read and follow the [Drouot Worker brief](C:/dev/secondstatesite/docs/sched-tasks-codex/drouot-sched-task/drouot-worker.md) afresh for every invocation. Read its linked [Drouot collector guide](C:/dev/secondstatesite/docs/drouot-collector.md) before collection. Those documents define the fresh bookmark scope, browser evidence, artist and print-medium validation, pagination, date window, source identity, Calendar synchronization, recovery and reporting requirements.

Select every current artist bookmark in `DROUOT — PRINTS` within `docs/artist-links.html`, currently 219 distinct artists. Keep this scope independent from Invaluable's named bulk searches. Validate the primary artist credit and print medium from source evidence; category and keyword matches alone are insufficient. Retain explicit credit qualifiers such as `after` or `attributed to` in visible source fields and report review flags. Do not add an authenticity filter or turn qualified source credit into unqualified authorship.

Keep the task and its active or replacement chat titled exactly `Drouot Worker`. Keep persistent state in `C:/dev/secondstatesite/private_data/drouot-worker/state.json`, its own cache in `private_data/drouot-worker/watchlist.sqlite3`, and evidence in timestamped subdirectories there. Use the guide's dynamic ESM import of `scripts/drouot_browser_collection.mjs` and enable CDP network observation before navigation. Use `scripts/import_drouot_capture.py` for preview and sync, and `scripts/audit_drouot_calendar.py` for before/after verification supplemented outside the API horizon by the full [reconciliation inventory](C:/dev/secondstatesite/docs/calendar-reconciliation-api.md) and the correct dated collection. An `--artist` restriction is for read-only pilots; require complete current 219-artist scope and pagination before synchronization. Keep incomplete work checkpointed without upload. Use existing authenticated Calendar access, preserve research, newer observations and absent lots, retain Drouot source IDs, and report possible cross-site duplicates without auto-merging fuzzy artist/title matches.

Prefer the auction house's own verified lot page (for example Forum) as the visible Calendar listing over Drouot or Invaluable copies of that same auction lot. Honor an existing `AuctionWatchLot.superseded_by` replacement: leave the Drouot card hidden and retain its source ID and fresh observations without recreating or reactivating it. Follow the brief's sale/lot identity and saved-state checks before a new reconciliation; source preference alone or fuzzy artist/title similarity is insufficient. Keep saved work accessible and checkpoint conflicting state rather than hiding it.

For automation settings and memory, use a nonempty `CODEX_HOME` if set; otherwise use `C:/Users/WS 7950X/.codex`. Resolve `automations/<id>` using the automation ID in the current invocation, including after recreation. An unset environment variable does not mean the automation configuration is unavailable. A preserved checkpoint may refer to an older automation ID; retain its evidence and failure history while using the current invocation's configuration. Drouot has its own automation memory; do not modify Invaluable's.

A scheduled invocation performs the bounded check in the brief. A direct user request defines its own scope. Invoking this skill does not create or change a schedule. The separately configured initial cadence matches Invaluable's actual 99-minute cadence. Scheduled checks stay quiet unless there are meaningful changes, completion of requested work, a material failure, or required user action.
