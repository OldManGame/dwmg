# DWMG (Dude, Where's My Game?) v1 prototype

Static index of Android recomp/decomp/port repos from Recompa, Quiver, Decomp Buddy, Recomp Launcher, GAFT and the Obtainium pack, grouped umbrella > game-version > repo, with link-outs. Python stdlib + `gh`; run with `python -I` from this folder.

## Run
1. `python -I fetch.py`: downloads feeds to `data/raw/<date>/` (Quiver project detail cached in `data/cache/`).
2. `python -I build.py`: builds `web/data.js` and `queue.md` from the latest `data/raw/` folder, resolving new repo ids through `gh` (batched GraphQL, cached in `data/repo_ids.json`).
   `python -I build.py --offline` uses the 2026-12-16 snapshot in `_cache/catalog-snapshots-2026-12-16/` and the cached ids, with no network.
3. Open `web/index.html` from disk (data loads via `data.js`, so no server is needed). To view on the Thor, send the `web/` folder with LocalSend.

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

## Review tool (hand-sorting `other` and guessed platforms)
`python -I review.py`, then open http://127.0.0.1:8765 (local only). Lists every game-version with platform `other` or a guess, with description, topics and a README excerpt per repo. Buttons: accept the guess, PC, Mobile, any platform, Hide repo, Undo. Each click writes a `set` or `hide` override to `overrides.json` (the file is rewritten with 1-space indentation). Click Rebuild (or run `build.py`) to apply; decided items then drop out of the list. Stop it with Ctrl+C.

## Page and box art
`web/index.html`: sticky header (search, platform filter, "Include unverified" for tier C, count), a cover grid of umbrellas and standalone game-versions, and a detail panel opened by the card link (`#<id>`; side panel on desktop, full width on phones) with versions, repos, badges and link-outs. Ids are the lowest GitHub repo id in the game-version (umbrellas: `u` + lowest id; repo name if every repo is dead), so they survive rebuilds.

Art per game-version is chosen by `build.py` (IGDB cover, then Quiver capsule, then SteamGridDB, first repo that has one; 1123 of 1306 on 2026-12-16 live data, 1118 of 1304 offline) and stored as `art`. Images are hotlinked: IGDB `t_cover_big`, SteamGridDB `/thumb/` (undocumented but works; the grid file is about 3x larger), Quiver capsules as given. A missing or failing image becomes a text tile. All image URLs go through `artUrl()` in `web/app.js`, so a mirror can replace the source later. Sampled sizes: IGDB 264x352, SteamGridDB and Quiver 600x900 (cards use 2:3, `object-fit: cover`).

Before any public hosting:
- Mirroring is later work (resized WebP on GitHub Pages), IGDB covers first. The assumption rests on IGDB docs FAQ #3 ("store and serve the data"); IGDB has not been contacted, and the Twitch Developer Agreement (Schedule 1 C) also says redistribution is prohibited. Optional: email partner@igdb.com. Commercial use needs that email plus an IGDB attribution.
- SteamGridDB and Quiver art terms are unconfirmed: read SteamGridDB's terms in a browser and ask Quiver (Discord/GitHub). Until then keep those hotlinked or tile-only.
- Add an "art belongs to its owners" notice with a takedown contact.
- A handful of art URLs are Google thumbnail links (`encrypted-tbn0.gstatic.com`); drop those before going public.

## IGDB lookup (`igdb_lookup.py`)
Finds IGDB covers for game-versions that have none. Needs `TWITCH_CLIENT_ID` and `TWITCH_CLIENT_SECRET` in the environment (a Twitch developer app; never commit them). Run `python -I igdb_lookup.py` after `build.py`: it searches IGDB by title (4 requests/s limit, answers cached in `data/cache/igdb_lookup.json`), accepts a match only when exactly one covered game has the same normalized name, writes accepted covers to `data/igdb_matches.json` (keyed by version id) and every looked-up version with its candidates to `data/igdb_queue.json`. Review it in the review tool's **Art** tab (`python -I review.py`): pick a candidate, paste any IGDB id or igdb.com/games URL (fetched directly, so it need not be among the search results), or mark "No IGDB art"; decisions save to `igdb_decisions.json` (`"<version id>": <igdb id or slug>`, `null` = none). **Apply** runs `igdb_lookup.py` then `build.py` (needs the Twitch env vars in the shell that started `review.py`). `build.py` then applies the matches; rerun it after the lookup. First run 2026-12-17: 189 auto, 63 to review, 179 no candidate; art coverage 1123 -> 1188 of 1306, IGDB covers 875 -> 1064. Same non-commercial and mirroring caveats as above.

## Output
- `queue.md`: every unresolved review item (conflicting clusters, title disagreements, untitled repos, automatic umbrella suggestions).
- `web/data.js`: deterministic (no timestamps), so an unchanged re-run gives an identical file.

Matching rules, data model and decisions: `../projects/ref-catalog-aggregator.md`.

## Installed games (prototype)
The page has an **Installed** tab and "installed via <tool>" badges on cards and in the detail panel. Each installed game-version has one record `{id, via}` (`via` = the tool that installed it, `null` if by hand). The Android app is meant to provide `window.DWMG_INSTALLED` before `app.js` loads; for now `web/installed.js` holds hardcoded sample records (delete it once the app supplies real ones). The tab only appears when that list exists. Matching real installs to game-versions (package id from the feed vs the installed package; installer from Android's install source) is not built.

## Controller navigation
`web/nav.js`. The d-pad arrives as arrow keys: they move focus to the nearest control in that direction (grid, header, detail panel; the panel traps focus while open and focus returns to the card on close). Face and shoulder buttons use the Gamepad API (standard mapping, indexes in `GAMEPAD_BUTTONS` at the top of the file, so a swapped A/B is a one-line change): A activate, B back/close, X toggle "Include unverified", Y focus search, L1/R1 switch Search/Installed. Keyboard equivalents for PC testing: arrows, Enter, Esc/Backspace, `u`, `/`, `[` and `]`. A 250 ms debounce stops A being counted twice if the WebView also sends Enter. The yellow focus ring only shows after key/gamepad input, not for touch or mouse.

Tested on 2026-12-17 (headless Edge, injected key events and a fake gamepad): grid moves, header, panel open/close with focus return, tabs, search, X/Y/A/B. Not tested: a real controller, the Thor's WebView. On-device checklist: (1) d-pad moves focus and scrolls the grid; (2) A opens a card and presses its buttons; (3) B closes the panel; (4) L1/R1 switch tabs (needs the Installed tab, i.e. `window.DWMG_INSTALLED`); (5) if A/B are swapped, change `GAMEPAD_BUTTONS`; (6) if nothing but the d-pad works, the WebView is not exposing the Gamepad API (it needs a secure context, e.g. WebViewAssetLoader or file://).

## Hosting (GitHub Pages) and Publish
The public site is built by `.github/workflows/refresh.yml` (daily at 05:23 UTC, or run it by hand from the Actions tab or `gh workflow run refresh.yml`). The run does `fetch.py`, `build.py`, `fetch_readmes.py`, `igdb_lookup.py`, `build.py --public`, `mirror_art.py`, then deploys the `site/` folder as a Pages artifact. Nothing generated is committed to git. Needs two repository secrets, `TWITCH_CLIENT_ID` and `TWITCH_CLIENT_SECRET` (for `igdb_lookup.py`); the built-in token covers the GitHub lookups.

- **Public build:** `build.py --public` keeps only IGDB covers and rewrites them to `art/<image id>.jpg`; every other art source becomes a text tile. `mirror_art.py` downloads those covers (about 1,030 files, 23 MB) into `site/art/`. The installed-games sample (`web/installed.js`) is left out of the site.
- **Review results:** the review tool writes `overrides.json` and `igdb_decisions.json`; those two files are the only hand-made inputs. The **Publish** button commits them, runs `git pull --rebase --autostash` and `git push`, then starts the workflow, so a fix is live a few minutes later.
- **Caches:** `data/cache/`, `data/repo_ids.json` and `site/art` are kept between runs with `actions/cache`; the committed `data/repo_ids.json` only seeds the first run.
- **Scheduled runs stop** after 60 days without repository activity; any Publish push counts as activity.

## Art and data notice
Cover art comes from IGDB.com and belongs to its respective owners; it is mirrored on the assumption in IGDB's FAQ that storing and serving its data is allowed (IGDB has not been contacted). Titles and links come from the Recompa, Quiver, Decomp Buddy, Recomp Launcher, GAFT and Obtainium-pack feeds. For takedown requests or corrections, open an issue on this repository.
