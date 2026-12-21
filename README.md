# DWMG (Dude, Where's My Game?) v1 prototype

Static index of Android recomp/decomp/port repos from Recompa, Quiver, Decomp Buddy, Recomp Launcher, GAFT and the Obtainium pack, grouped umbrella > game-version > repo, with link-outs. Python stdlib + `gh`; run with `python -I` from this folder.

## Run
1. `python -I fetch.py`: downloads feeds to `data/raw/<date>/` (Quiver project detail cached in `data/cache/`).
2. `python -I build.py`: builds `web/data.js`, `queue.md` and the review files from the latest `data/raw/` folder, resolving new repo ids through `gh` (batched GraphQL, cached in `data/repo_ids.json`).
   `python -I build.py --offline` uses the 2026-12-16 snapshot in `_cache/catalog-snapshots-2026-12-16/` and the cached ids, with no network.
3. Optional, then rerun `build.py`: `python -I fetch_readmes.py` (README cache for the platform guess) and `python -I igdb_lookup.py` (IGDB covers, needs Twitch env vars; see below).
4. Open `web/index.html` from disk (data loads via `data.js`, so no server is needed). To view on the Thor, send the `web/` folder with LocalSend.
5. Hosting only: `python -I build.py --public` writes `site/data.js` (IGDB covers only) and `python -I mirror_art.py` fills `site/art/`; the GitHub Action does both (see Hosting).

## Overrides (`overrides.json`, a JSON list)
Anchored to GitHub numeric repo ids (look them up in `data/repo_ids.json`), never to titles or cluster ids. Applied after automatic matching; `build.py` prints any override whose id is not in scope.
- `{"type":"merge","repos":[id,id]}`: put the game-versions containing these repos together.
- `{"type":"split","repo":id}`: take the repo out of its game-version.
- `{"type":"set","repo":id,"title":"...","platform":"..."}`: set title and/or platform of the game-version containing the repo.
- `{"type":"umbrella","title":"...","repos":[id,...]}`: group the game-versions containing these repos (replaces automatic umbrellas for them).
- `{"type":"dismiss","repo":id}`: accept a queue item as is.
- `{"type":"hide","repo":id}`: leave the repo (all its names) out entirely, e.g. a repackaged app that is not a port.
A queue item disappears when any override names a repo in it.

## Platform guess
Game-versions whose platform is `other` get a guess from each repo's description, topics and README (`python -I fetch_readmes.py` caches READMEs; `build.py` fetches descriptions/topics via `gh`). Keyword match, no LLM; needs a clear winner. Shown as "(guessed)" on the page. `build.py` prints an accuracy check against repos whose platform is already known. Override with a `set` platform.

Quiver's "mobile" means the Android target, not the original platform (it tags Final Fantasy VII, GTA III, Red Alert 3 and so on), so `quiver_origin_platform` ignores it and uses another listed platform, or `other` if there is none. Recompa and Recomp Launcher "mobile"/android/ios/j2me claims still count. 2026-12-17: mobile game-versions 115 -> 61.

## Review tool (`review.py`)
`python -I review.py`, then open http://127.0.0.1:8765 (local only; stop with Ctrl+C). The page reloads on refresh, but the server code does not: restart it after code changes. Three tabs:
- **Platforms:** every game-version with platform `other` or a guess (`data/review.json`), with description, topics and a README excerpt per repo. Buttons: accept the guess, PC, Mobile, any platform, Hide repo, Undo. Filters: undecided only, guessed only.
- **All games:** every game-version (`data/all_versions.json`), searchable, first 100 matches, same buttons, for correcting listings that look decided.
- **Art:** the IGDB queue (`data/igdb_queue.json`); see "IGDB lookup" below.

Platform clicks write `set` or `hide` overrides to `overrides.json` (rewritten with 1-space indentation). **Rebuild** (runs `build.py`) and **Apply** on the Art tab (runs `igdb_lookup.py`, then `build.py`) only update the local files. **Publish** commits `overrides.json` and `igdb_decisions.json`, pulls, pushes and starts the site rebuild (see Hosting); it asks for confirmation and needs `git` and `gh`.

## Page and box art
`web/index.html`: sticky header (search, platform filter, "Include unverified" for tier C, count), a cover grid of umbrellas and standalone game-versions, and a detail panel opened by the card link (`#<id>`; side panel on desktop, full width on phones) with versions, repos, badges and link-outs. Ids are the lowest GitHub repo id in the game-version (umbrellas: `u` + lowest id; repo name if every repo is dead), so they survive rebuilds.

Art per game-version is chosen by `build.py` (IGDB cover, then Quiver capsule, then SteamGridDB, first repo that has one) and stored as `art`; with the IGDB lookup applied, 1188 of 1306 game-versions had art locally on 2026-12-17. In the local build images are hotlinked: IGDB `t_cover_big`, SteamGridDB `/thumb/` (undocumented but works; the grid file is about 3x larger), Quiver capsules as given. A missing or failing image becomes a text tile. All image URLs go through `artUrl()` in `web/app.js`. Sampled sizes: IGDB 264x352, SteamGridDB and Quiver 600x900 (cards use 2:3, `object-fit: cover`).

The public build (`--public`, see Hosting) keeps only IGDB covers, served from the site's own `art/` folder: 1,088 of 1,331 game-versions on the first live run (2026-12-17), 1,056 distinct covers. Everything else is a text tile.

Public art status:
- Done: IGDB covers are mirrored on the assumption in IGDB docs FAQ #3 ("store and serve the data"); the page footer carries an "art belongs to its owners" notice and the takedown contact is the repo's GitHub Issues. Still open: IGDB has not been contacted; the Twitch Developer Agreement (Schedule 1 C) also says redistribution is prohibited. Optional: email partner@igdb.com. Commercial use needs that email plus an IGDB attribution.
- SteamGridDB and Quiver art stay out of the public build because their terms are unconfirmed. To add them back: read SteamGridDB's terms in a browser and ask Quiver (Discord/GitHub).
- Built 2026-12-17 (built and installed on the Thor, debug APK updated 18:54; the Art panel has not been exercised yet and no real key has been tried): the Android app (`../dwmg-app`) has an opt-in **Art** panel (header button, app only; the page checks `window.DWMGApp`). In app mode the page shows only IGDB art or locally fetched art (it never requests SteamGridDB, Quiver or Google URLs). **Fetch missing art** (229 entries on 2026-12-17) downloads, once, to `files/art/<version id>.jpg`: the 88 whose catalog art is already a SteamGridDB file are downloaded directly (no key), the rest by `ArtFetcher.java` title search (exact normalized-name single match) plus a `/grids/game/{id}` call (600x900, static, `thumb`) with the user's own free API key (stored privately on the device, never in the APK). Sequential at 250 ms spacing, backs off on 429, stops on 401/403; unmatched titles go to `art/unmatched.json`. API paths were checked against the official `node-steamgriddb` SDK source; still unconfirmed: filter values (`nsfw`/`humor`/`epilepsy` sent as `false`), rate limits, and SteamGridDB's terms (JS-rendered, unread). Read the terms or email the maintainers before shipping the app. Web build unaffected. Follow-up: a manual match-override UI.
- The 6 Google thumbnail art URLs (`encrypted-tbn0.gstatic.com`) still appear in the local build; the public build drops them with all other non-IGDB art.

## IGDB lookup (`igdb_lookup.py`)
Finds IGDB covers for game-versions that have none. Needs `TWITCH_CLIENT_ID` and `TWITCH_CLIENT_SECRET` in the environment (a Twitch developer app; never commit them). Run `python -I igdb_lookup.py` after `build.py`: it searches IGDB by title (4 requests/s limit, answers cached in `data/cache/igdb_lookup.json`), accepts a match only when exactly one covered game has the same normalized name, writes accepted covers to `data/igdb_matches.json` (keyed by version id) and every looked-up version with its candidates to `data/igdb_queue.json`. Review it in the review tool's **Art** tab (`python -I review.py`): pick a candidate, paste any IGDB id or igdb.com/games URL (fetched directly, so it need not be among the search results), or mark "No IGDB art"; decisions save to `igdb_decisions.json` (`"<version id>": <igdb id or slug>`, `null` = none). **Apply** runs `igdb_lookup.py` then `build.py` (needs the Twitch env vars in the shell that started `review.py`). `build.py` then applies the matches; rerun it after the lookup. First run 2026-12-17: 189 auto, 63 to review, 179 no candidate; art coverage 1123 -> 1188 of 1306, IGDB covers 875 -> 1064. Same non-commercial and mirroring caveats as above.

Cover checks (2026-12-21): status `check` items come first in the Art tab. They already have an IGDB cover, but another platform of the same game shows the same one, or it is listed in `WRONG_COVERS`. The cover in use is marked "current cover"; use it to accept it, or pick another. A decision now replaces any existing cover, Recompa's included, and "No IGDB art" drops an IGDB cover. Undecided items keep their cover.

## Output
- `queue.md`: every unresolved review item (conflicting clusters, title disagreements, untitled repos, automatic umbrella suggestions).
- `web/data.js`: the page's data; deterministic (no timestamps), so an unchanged re-run gives an identical file.
- `data/review.json`, `data/all_versions.json`: review tool inputs (Platforms and All games tabs).
- `data/igdb_matches.json`, `data/igdb_queue.json`: IGDB lookup results (accepted covers; every candidate list for the Art tab).
- `site/` (`data.js`, `art/`, page files): the public build, assembled by `--public`, `mirror_art.py` and the workflow.

Matching rules, data model and decisions: `../projects/ref-catalog-aggregator.md`.

## Installed games (2026-12-21)
App only: the page has an **Installed** tab, a start-screen shelf and "installed via <tool>" badges. On launch and on every resume, `InstalledPackages.java` (JS bridge `DWMGPackages.list()`) returns the non-system apps as `{id, installer, signers}`; `web/installed.js` matches them to game-versions and the page re-renders only if the list changed. Records are `{id, via, repo}`, one per matched package. The list stays in the WebView and is never sent anywhere. Without the bridge (PC, public site) the tab stays hidden.
- **Data:** `build.py` adds `packages` (`{package id: [signer sha256]}`) to repo records in the local/app build only, from Recompa (`forks[].package`, `former_lines[]`, accepted `signers[]`) and the Recomp Launcher catalog (`android_package`, no signers). The app only knows the ids bundled in its APK.
- **Rule:** package id first, then signer. A signer match names the fork, also for ids shared by several games (`com.halo.decomp`, `org.libsdl.app`). Without one, the game is marked but no repo is named, unless the id has a single repo with no known signer; ids shared by several games are dropped.
- **Not matched:** 273 of 1,305 game-versions have no package id (all Quiver-only ones included); there is no name guessing.
- **Visibility:** `<queries>` for launcher activities rather than `QUERY_ALL_PACKAGES`: it covers every game with an icon, with no sensitive permission. An app without a normal launcher icon is not seen.
- **Tool names:** installer ids for Recompa, Obtainium, Decomp Buddy and DroidDeck are mapped; others (Quiver, Recomp Launcher, by hand) show plain "installed" until their ids are added to `INSTALLER_NAMES`.
- **Checks:** `node --test test/*.test.js`; `node test/device.js` runs the matcher on a connected device's real apps (read-only adb). Thor, 2026-12-21: 27 of 84 packages matched, 26 game-versions, 26 with the exact repo (Sacred Stones has a signer the catalog does not know). Not yet run inside the installed app.

## Dual-screen (2026-12-21)
Game first: a dual-screen emulator or companion app is never a result itself; it is listed as a repo under each game it supports, with what its second screen shows.
- **Display:** off by default. The "Include dual-screen" checkbox (remembered in localStorage `dwmg.dualScreen`) adds the options, the games that have only options, and the dual-screen tag and text on ports. While off, a line with a **Show** button gives the number of matching hidden games (search) or hidden options (game page).
- **Data:** a game-version has `options` (`repo`, `app`, `kind` = emulator / companion / port, `screen`, `note`, `url`), separate from `repos`, so installed matching never treats Eden Duo as a game. Games with no port get a game-version with empty `repos` and id `g-<title>-<platform>`. Ports get `secondScreen` text on the repo record ("" = only flagged).
- **Fetched daily** (`dual_screen.py`, called by `fetch.py`): Eden Duo, GBA Duo, GBA DS, DSnes, PPSSPP Duo, PadPort, EmuLnk (themes only, not overlays). A list that parses to nothing stops the run, so the live site keeps its last good version.
- **Port notes:** codm2000/Dual-Screen-Games, then GAFT descriptions, then Recompa's `dual_screen` flag.
- **By hand** (`dual_screen.json`): `options` for projects without a parseable list (RetroDS, Eden DS, RetroDX, RE2DS, WiiDS, single-game companions), `ports` (titles for repos GAFT lists without one), `titles` (source title -> our titles), `tools` (GAFT entries that are not games, dropped from the index unless another catalog lists them).
- **Left out:** PixelNavigator (its repo denies AI tools; add its games by hand if wanted) and PokeDaisy (GitHub repo is 404).
- **Tests:** `python -I test/dual_screen_test.py`.

## Card tags (2026-12-18)
Tag order (2026-12-21): installed platforms first, then the rest, each oldest first by console launch (`PLATFORM_ORDER` in `web/platforms.js`; pc, mobile and other go last). A card shows the cover of its first platform (the next one with a cover if that has none); in the detail view every platform section, in the same order, has its own cover on the left, or a text tile. Cards show every source platform as a tag while there are two or fewer; with more, the installed ones (or the first) plus "N other". The "N versions" tag was removed (the platform tags already show them). Ocarina of Time 3D is in the Ocarina of Time umbrella through an `umbrella` override in `overrides.json` (uncommitted until Publish).

## Controller navigation
`web/nav.js`. The d-pad arrives as arrow keys: they move focus to the nearest control in that direction (grid, header, detail panel; the panel traps focus while open and focus returns to the card on close). Face and shoulder buttons use the Gamepad API (standard mapping, indexes in `GAMEPAD_BUTTONS` at the top of the file, so a swapped A/B is a one-line change): A activate, B back/close, X toggle "Include unverified", Y focus search, L1/R1 switch Search/Installed. Keyboard equivalents for PC testing: arrows, Enter, Esc/Backspace, `u`, `/`, `[` and `]`. A 250 ms debounce stops A being counted twice if the WebView also sends Enter. The yellow focus ring only shows after key/gamepad input, not for touch or mouse.

Tested on 2026-12-17 (headless Edge, injected key events and a fake gamepad): grid moves, header, panel open/close with focus return, tabs, search, X/Y/A/B. Not tested: a real controller, the Thor's WebView. On-device checklist: (1) d-pad moves focus and scrolls the grid; (2) A opens a card and presses its buttons; (3) B closes the panel; (4) L1/R1 switch tabs (the Installed tab only exists in the app); (5) if A/B are swapped, change `GAMEPAD_BUTTONS`; (6) if nothing but the d-pad works, the WebView is not exposing the Gamepad API (it needs a secure context, e.g. WebViewAssetLoader or file://).

## Search box and detail pop-up (2026-12-17)
- Search box: d-pad/arrow keys now always leave it. It only keeps the arrows for caret movement after you type, click or tap it, press Enter/A on it, or use Y (focus search); Enter, A, B or Esc then leaves it. The page no longer autofocuses it, and starts with focus on the first game card.
- Detail view: a centered pop-up with a dimmed backdrop instead of the right-hand flyout (cover beside the text on landscape screens, `min(720px, 94vw)`); a click outside closes it. Escape/B closes it.
- App (`dwmg-app`): the WebView takes focus when the page loads, because Android otherwise hands the first d-pad press to the search box; Back closes the pop-up first, then exits (`dispatchKeyEvent`, manifest `enableOnBackInvokedCallback=false`).
- Checked on the Thor by adb key events (all passing): first press lands on a card, arrows leave the search box, the pop-up opens centered, Esc and Android Back close it, and focus returns to the card you opened. Test tip: plain `adb shell input keyevent BACK` goes to the Thor's focused display (often the bottom screen); use `adb shell input -d 0 keyevent BACK` for the top screen. Real B/d-pad hardware presses are still untested.

## Prototype v2 ideas (search-first; noted 2026-12-18, nothing built)
Main use case: someone thinks of a game or franchise and searches for ways to play it, so search and the UI around it come before browsing. Possibilities for v2:
- **Answer on the result card:** how to play it at a glance (APK available, source, build-from-source), the source tool, last update, verified/unverified, Thor report counts and a dual-screen badge. Sort by playability (released APK, then documented build, then in progress). Thor reports and dual-screen need importing from Recompa (dual-screen indexing was already a v2 item).
- **Filter chips instead of the platform dropdown:** Has APK, Verified only, Thor-tested, Dual-screen, plus original platform and approach. Faster with a d-pad, live result count.
- **Decided for now (2026-12-18): better matching only, no franchise UI.** Franchise would be an attribute of a game (title words first, IGDB collection/franchise later), not a new level above umbrella, which stays "one game across original platforms". **Future feature to consider: visible franchise grouping in the UI** (e.g. a "Zelda" header over its games). Idea to size first: carry IGDB metadata (name, franchise, platforms, genres, year; no covers) for all our games plus top IGDB games, so searches for unlisted games can map to a franchise and suggest alternatives.
- **Decision (2026-12-18): bundle IGDB metadata like the covers** (public site and app; revisit if the IGDB terms question goes badly): metadata for all our games, plus the top ~10,000-20,000 IGDB main games by popularity, plus every game in a franchise that contains one of ours. Estimated 1-3 MB gzipped (unmeasured). No covers for the extra titles.
- **To discuss later (noted 2026-12-18):** the sort order of platform tags on cards and in the detail view and artwork for each source platform: both done 2026-12-21, see "Card tags".
- Not yet chosen, from the same discussion: forgiving ranked matching (normalization, aliases, typo tolerance, franchise first), a "nothing found" screen with nearest alternatives, and a search-first start screen with recent searches.

## Search (2026-12-18)
`web/search.js` (ranked matching, DOM-free) and `web/platforms.js` (our 32 platform codes -> words people type). Query = AND of tokens; each token scores against title words (exact 70, prefix 60), auto abbreviations (alias 65: initials of the whole title and of the part after a colon, stopwords kept, so "oot", "botw", "sm64", "ffvii"/"ff7", "gta 3"), repo names (30) and fuzzy title words (20; edit distance 1 for 5+ letters, 2 for 8+). Whole-title match 100, title-prefix 80. Platform words in the query ("n64 zelda", "playstation") filter by platform. Roman numerals = digits, accents/punctuation/"the" ignored. Results sorted by score, then verified, then title. `WEAK_BELOW = 55` is the line step 3 will use for "weak results". Franchise/IGDB aliases plug in through `buildIndex(entries, data, extraAliases)` and `record.franchiseWords` (not populated yet).
Tests: `node test/search.test.js` (fixture, runs in the GitHub workflow before the build) and `node test/smoke.js "oot" "sm64" ...` (real `web/data.js`). The `test/` folder is outside `web/` so it stays out of the APK.
Known limits: a query that only matches one version's repo name shows all versions of that game; "ocarna" (typo) scores 22, i.e. weak.

## IGDB metadata (`igdb_meta.py`, 2026-12-18)
`python -I igdb_meta.py [--top N]` (needs the Twitch env vars) writes `web/igdb_meta.js` (`window.DWMG_IGDB`, gitignored): name, release year, rating count, up to 6 ASCII alternative names, franchise/collection names, genres, platforms and similar-game ids for (a) our games, found by mapping each IGDB cover image id to its game through the `covers` endpoint (1,062 of 1,064 covers mapped; the 190-entry `igdb_matches.json` alone would not have reached most), (b) the top N (default 15,000) main games by rating count, (c) every game sharing a collection or franchise with one of ours. No covers for extra titles. First full run 2026-12-18: 22,565 games, 3.77 MB raw, 1.34 MB gzipped (about 45 requests). Raw responses are cached in `data/cache/igdb_meta.json`. `igdb_lookup.py`'s `igdb_request` gained an `endpoint` argument for this.
Use: `DWMGSearch.extrasFromMeta` feeds IGDB names (as aliases) and franchise words into matching, e.g. "elder scrolls" now finds all four of our Elder Scrolls games. The file is optional: if it is missing the page still works with title-based matching. The workflow runs `igdb_meta.py` after `igdb_lookup.py` and copies the file to the site; the APK gets it through `stage_assets.sh`. Same IGDB terms caveat as the covers (see "Public art status"). Step 3 (suggestions for unlisted games like Skyrim) will use the same file.

## Suggestions for unlisted or weak results (`web/suggest.js`, 2026-12-18)
Shown under the results when the query matches nothing or the best score is below `DWMGSearch.WEAK_BELOW` (55: only franchise, repo or fuzzy hits). The query is resolved to an IGDB game (name or alternative name, highest rating wins); sections, each capped at 6 and skipping games already listed: **More from <franchise>** (our games sharing a collection/franchise), **Similar games** (IGDB `similar_games` that we list), **Other <platform> ports** (our games on the resolved game's original console platforms, tier A first, then popularity; PC, mobile and other are skipped). Without an IGDB match it shows **Did you mean** (nearest titles by edit distance). Intro line "No port found for <name> (year, platforms)" and an "Not listed? Open an issue" link (issues/new with the query in the title). Needs `igdb_meta.js`; without it only "Did you mean" works.
Known weak spots: IGDB "platforms" are all release platforms, so later ports (e.g. Portal 2 on Switch) count as origins; "Similar games" is whatever IGDB lists (Portal 2 -> Crash of the Titans).
Also in this step: adjacent-letter swaps count as one edit in fuzzy matching ("manai" -> "Mania"), and an exact alias match no longer overrides a better title match ("skyrim" ranks the real Skyrim above "skyrimwebmonitor").
Tests: `node --test test/*.test.js` (23, fixture-based; the workflow runs this).

## Start screen (2026-12-18)
With an empty query (Search view) a non-sticky `#hero` section sits under the header and scrolls away: **Recent** searches (localStorage `dwmg.recent`, max 8, saved on Enter or when a card is opened with a query typed, "clear" link), **Series** chips (top 8 IGDB franchises by number of our games, needs `igdb_meta.js`, names that contain an already chosen franchise's words are skipped, so "Super Mario" is dropped for "Mario"), **Platform** chips (top 8 of our platform codes except `other`; they set the platform dropdown and toggle), and an **Installed** shelf (up to 6 cards) in the app when something matched. Then the browse grid. The search box stays in the sticky header (one search box, not a second big one). Chips come before the installed shelf so the first screen stays search-first. A platform-only query now scores 60 so it no longer triggers the suggestions section. Nav: `#hero button` and `#hero .card` are in the focusable selector. Checked in headless Edge only (not yet on the Thor).

## Hosting (GitHub Pages) and Publish
The public site is built by `.github/workflows/refresh.yml` (daily at 05:23 UTC, or run it by hand from the Actions tab or `gh workflow run refresh.yml`). The run does `fetch.py`, `build.py`, `fetch_readmes.py`, `igdb_lookup.py`, `build.py --public`, `mirror_art.py`, then deploys the `site/` folder as a Pages artifact. Nothing generated is committed to git. Needs two repository secrets, `TWITCH_CLIENT_ID` and `TWITCH_CLIENT_SECRET` (for `igdb_lookup.py`); the built-in token covers the GitHub lookups.

- **Public build:** `build.py --public` keeps only IGDB covers and rewrites them to `art/<image id>.jpg`; every other art source becomes a text tile. `mirror_art.py` downloads those covers (about 1,030 files, 23 MB) into `site/art/`. The installed-games matcher (`web/installed.js`) and package ids are left out of the site.
- **Review results:** the review tool writes `overrides.json` and `igdb_decisions.json`; those two files are the only hand-made inputs. The **Publish** button commits them, runs `git pull --rebase --autostash` and `git push`, then starts the workflow, so a fix is live a few minutes later.
- **Caches:** `data/cache/`, `data/repo_ids.json` and `site/art` are kept between runs with `actions/cache`; the committed `data/repo_ids.json` only seeds the first run.
- **Scheduled runs stop** after 60 days without repository activity; any Publish push counts as activity.

## Art and data notice
Cover art comes from IGDB.com and belongs to its respective owners; it is mirrored on the assumption in IGDB's FAQ that storing and serving its data is allowed (IGDB has not been contacted). Titles and links come from the Recompa, Quiver, Decomp Buddy, Recomp Launcher, GAFT and Obtainium-pack feeds. For takedown requests or corrections, open an issue on this repository.
