import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import urllib.parse
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))  # -I leaves the script folder off the path
import app_data
from added import attach_added_dates, collect_catalog_dates, read_live_games
from compat import attach_compat
from dual_screen import all_options, load_curated
from releases import check_releases

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).parent
SNAPSHOT_DIR = ROOT.parent / "_cache" / "catalog-snapshots-2026-12-16"


def load_json(directory, filename):
    return json.loads((directory / filename).read_text(encoding="utf-8"))


def load_feeds(data_dir):
    has_dual_screen = (data_dir / "dual-screen.json").exists()  # the 2026-12-16 snapshot predates it
    return {
        "dual_screen": load_json(data_dir, "dual-screen.json") if has_dual_screen else {"options": [], "screens": {}, "listed": {}},
        "recompa_ports": load_json(data_dir, "recompa.json")["ports"],
        "quiver_apps": load_json(data_dir, "quiver.json"),
        "quiver_projects": {project["id"]: project for project in load_json(data_dir, "qprojects.json")},
        "buddy_games": load_json(data_dir, "buddy.json")["games"],
        "recomp_launcher": load_json(data_dir, "rl-pc-catalog.json"),
        "gaft_projects": load_json(data_dir, "gaft.json"),
        "obtainium_rows": load_json(data_dir, "obtainium-pack.json"),
    }


def release_asset_name(release):
    return ((release or {}).get("asset") or {}).get("name", "").lower()


def android_claims(feeds):
    """Map lowercase owner/repo -> set of Android evidence signals."""
    claims = defaultdict(set)

    for port in feeds["recompa_ports"]:
        for fork in port["forks"]:
            releases = [fork.get("release")] + fork.get("history", [])
            if any(release_asset_name(release).endswith(".apk") for release in releases):
                claims[fork["repo"].lower()].add("recompa_apk")

    for app in feeds["quiver_apps"]:
        project = feeds["quiver_projects"].get(app["projectId"])
        if not project or project.get("provider") != "github" or "android" not in app["supportedOS"]:
            continue
        repo = project["repository"].lower()
        claims[repo].add("quiver_os")
        if (app.get("verified") or {}).get("version"):
            claims[repo].add("quiver_verified_release")

    for game in feeds["buddy_games"]:
        if game["host"] == "github" and "Android" in (game.get("platforms") or []):
            claims[game["repo"].lower()].add("buddy_platform")

    for app in feeds["recomp_launcher"]["apps"]:
        systems = [system.lower() for system in app.get("systems") or []]
        if app.get("repo") and "android" in systems:
            claims[app["repo"].lower()].add("rl_systems")

    for project in feeds["gaft_projects"]:
        match = re.match(r"https?://github\.com/([^/]+/[^/#?]+)", project.get("project") or "")
        if match:
            claims[match.group(1).removesuffix(".git").lower()].add("gaft")

    for row in feeds["obtainium_rows"]:
        claims[row[1].lower()].add("obtainium")

    return claims


def assign_tiers(claims):
    tiers = {}
    for repo, signals in claims.items():
        confirmed = bool(signals & {"recompa_apk", "github_apk"}) or {"quiver_os", "quiver_verified_release"} <= signals
        curated = bool(signals & {"gaft", "obtainium", "dual_screen_list"})
        tiers[repo] = "A" if confirmed else "B" if curated else "C"
    return tiers

PLATFORM_MAP = [
    ("switch 2", "switch2"), ("switch2", "switch2"), ("switch", "switch"),
    ("xbox360", "x360"), ("xbox 360", "x360"), ("x360", "x360"), ("og xbox", "xbox"), ("xbox", "xbox"),
    ("playstation portable", "psp"), ("psp", "psp"), ("vita", "vita"),
    ("playstation 2", "ps2"), ("ps2", "ps2"), ("playstation 3", "ps3"), ("ps3", "ps3"),
    ("playstation 4", "ps4"), ("ps4", "ps4"), ("ps5", "ps5"), ("playstation", "ps1"), ("ps1", "ps1"),
    ("nintendo 64", "n64"), ("n64", "n64"), ("snes", "snes"), ("nes", "nes"),
    ("game boy advance", "gba"), ("gba", "gba"), ("game boy color", "gbc"), ("gbc", "gbc"),
    ("game boy", "gb"), ("gb", "gb"), ("nintendo ds", "nds"), ("nds", "nds"), ("ds", "nds"), ("3ds", "3ds"),
    ("gamecube", "gc"), ("gcn", "gc"), ("gc", "gc"), ("wii u", "wiiu"), ("wiiu", "wiiu"), ("wii", "wii"),
    ("mega drive", "genesis"), ("genesis", "genesis"), ("gen", "genesis"), ("32x", "genesis"), ("s32x", "genesis"),
    ("saturn", "saturn"), ("dreamcast", "dc"), ("dc", "dc"), ("master system", "sms"), ("sms", "sms"),
    ("game gear", "gg"), ("gg", "gg"), ("arcade", "arcade"), ("amiga", "amiga"), ("ami", "amiga"),
    ("ms-dos", "dos"), ("dos", "dos"), ("pc", "pc"), ("mac", "pc"),
    ("android", "mobile"), ("ios", "mobile"), ("j2me", "mobile"), ("java phone", "mobile"), ("ipod", "mobile"), ("mobile", "mobile"),
]
ROMAN_NUMERALS = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10"}
TITLE_ALIASES = {
    "gta": "grand theft auto", "nfs": "need for speed", "cod": "call of duty", "re": "resident evil",
    "ff": "final fantasy", "dkc": "donkey kong country", "mgs": "metal gear solid",
}
TITLE_NOISE_WORDS = (
    r"\b(recomp|recompiled|recompilation|port|ports|android|native|remake|decomp|decompilation"
    r"|dual screen|dualscreen|duo|thor|the|for|ds)\b"
)
GENERIC_PLATFORMS = {"pc", "dos"}


PLATFORM_CODES = {canonical for _key, canonical in PLATFORM_MAP} | {"other"}


def normalize_platform(raw_platform):
    platform_text = (raw_platform or "").lower().strip()
    if not platform_text:
        return "other"
    for key, canonical in PLATFORM_MAP:
        if platform_text == key:
            return canonical
    for key, canonical in PLATFORM_MAP:
        if key in platform_text and len(key) > 3:
            return canonical
    return "other"


def normalize_title(raw_title):
    text = unicodedata.normalize("NFKD", raw_title or "").encode("ascii", "ignore").decode().lower().replace("&", " and ")
    text = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", text)
    text = re.sub(TITLE_NOISE_WORDS, " ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    words = [TITLE_ALIASES.get(word, word) for word in text.split()]
    words = [ROMAN_NUMERALS.get(word, word) for word in words]
    return re.sub(r"\bmega man\b", "megaman", " ".join(words))


def quiver_origin_platform(consoles):
    """Quiver lists "mobile" for the Android target even when the game came from a console or PC, so it only counts as a platform claim when nothing else is listed to trust."""
    platforms = [normalize_platform(console) for console in consoles]
    origins = [platform for platform in platforms if platform not in ("mobile", "other")]
    return origins[0] if origins else "other"


def collect_title_claims(feeds, scope):
    """Return (repo -> [(source, title, platform)], strong linking groups: key -> [repos])."""
    title_claims = defaultdict(list)
    strong_groups = defaultdict(list)

    for port in feeds["recompa_ports"]:
        repos = [fork["repo"].lower() for fork in port["forks"] if fork["repo"].lower() in scope]
        platform = normalize_platform(port["original_platform"])
        for repo in repos:
            title_claims[repo].append(("recompa", port["game"] or port["name"], platform))
        if len(repos) > 1:
            strong_groups["recompa:" + port["id"]] = repos

    for app in feeds["quiver_apps"]:
        project = feeds["quiver_projects"].get(app["projectId"])
        if not project or project.get("provider") != "github" or project["repository"].lower() not in scope:
            continue
        repo = project["repository"].lower()
        consoles = app.get("consoles") or [(app.get("basedOn") or {}).get("console")]
        platform = quiver_origin_platform(consoles)
        for game in app.get("games") or [{"id": None, "title": app["name"]}]:
            title_claims[repo].append(("quiver", game["title"], platform))
            if game.get("id"):
                strong_groups["quiver:" + game["id"] + ":" + platform].append(repo)

    launcher_apps = feeds["recomp_launcher"]["apps"]
    repo_by_app_id = {app["id"]: app["repo"].lower() for app in launcher_apps if app.get("repo")}
    for app in launcher_apps:
        repo = (app.get("repo") or "").lower()
        if repo in scope:
            title_claims[repo].append(("rl", app.get("game") or app["name"], normalize_platform(app.get("origin"))))
    for title in feeds["recomp_launcher"]["titles"]:
        repos = [repo_by_app_id[app_id] for app_id in title.get("pc", []) if repo_by_app_id.get(app_id) in scope]
        if len(repos) > 1:
            strong_groups["rl:" + title["id"]] = repos

    for game in feeds["buddy_games"]:
        repo = (game.get("repo") or "").lower()
        if game["host"] == "github" and repo in scope:
            title_claims[repo].append(("buddy", game["title"], normalize_platform(game.get("console"))))

    return title_claims, strong_groups


def apply_dual_screen_list(claims, title_claims, curated, options):
    """Add hand-listed ports, and drop tools and companions that only GAFT lists: they are not games themselves."""
    for port in curated["ports"]:
        claims[port["repo"]].add("dual_screen_list")
        title_claims[port["repo"]].append(("dual-screen", port["title"], port["platform"]))
    not_games = set(curated["tools"]) | {option["repo"] for option in options}
    for repo in not_games:
        if claims.get(repo, set()) <= {"gaft"}:
            claims.pop(repo, None)
            title_claims.pop(repo, None)


def find_new_dual_screen(feeds, claims, title_claims, curated):
    """Repos in GAFT or Dual-Screen-Games that nothing else identifies, reviewed or not, as review items."""
    items = {}
    for project in feeds["gaft_projects"]:
        match = re.match(r"https?://github\.com/([^/]+/[^/#?]+)", project.get("project") or "")
        repo = match.group(1).removesuffix(".git").lower() if match else None
        if repo and claims.get(repo, set()) <= {"gaft"} and not title_claims.get(repo):
            items[repo] = {"repo": repo, "app": project.get("title") or "", "title": "", "text": project.get("description") or "",
                           "source": "GAFT: " + (project.get("category") or "?")}
    for repo, entry in feeds["dual_screen"].get("listed", {}).items():
        if repo not in claims and repo not in items:
            items[repo] = {"repo": repo, **entry, "source": "Dual-Screen-Games: " + ("game" if entry["title"] else "companion app")}
    return [item for repo, item in sorted(items.items()) if repo not in curated["listed"]]


def drop_renamed(new_items, records, curated, options, repo_ids):
    """A list may still use a repo's old name: skip those whose current name is already covered."""
    def current_name(repo):
        return repo_ids.get(repo, {}).get("full_name", repo).lower()

    fetched = {option["repo"] for option in options if option["repo"] not in curated["decisions"]}
    covered = {current_name(repo) for repo in curated["listed"] | fetched}
    covered |= {record["name"].lower() for repo, record in records.items() if repo not in curated["decisions"]}
    return [{**item, "dead": bool(repo_ids.get(item["repo"], {}).get("dead"))} for item in new_items if current_name(item["repo"]) not in covered]


def option_version_id(title, platform):
    return "g-" + normalize_title(title).replace(" ", "-") + "-" + platform


def option_keys(option):
    """(title, platform) keys to try, best first. Pixel Navigator gives a family ("The Legend of Zelda") and one system for GB and GBC."""
    system = option["platform"].replace("_", " ")
    platforms = ["gbc", "gb"] if system == "game boy" else [option["platform"] if option["platform"] in PLATFORM_CODES else normalize_platform(system)]
    titles = [option["title"]]
    if option.get("family"):
        titles += [option["family"] + ": " + option["title"], option["family"] + " " + option["title"]]
    return [(normalize_title(title), platform) for title in titles for platform in platforms]


def only_pixel_navigator(version):
    options = version.get("options", [])
    return not version["repos"] and bool(options) and all(option.get("app") == "Pixel Navigator" for option in options)


def mark_rom_hacks(game_versions, curated):
    """Hand-listed hacks, those a source calls hacks, plus Pixel Navigator games that no other source lists and IGDB does not know as a regular game."""
    matches = json.loads(IGDB_MATCHES_PATH.read_text(encoding="utf-8")) if IGDB_MATCHES_PATH.exists() else {}
    hacks = {normalize_title(title) for title in curated["rom_hacks"]}
    official = {normalize_title(title) for title in curated["official"]}
    guessed, known_hacks, assumed_official = [], [], []
    for version in game_versions:
        options = version.get("options", [])
        listed_as_hack = version.pop("listedAsHack", False)
        if version["repos"] or any(option["kind"] == "port" for option in options):
            continue
        title = normalize_title(version["title"])
        known = title in official or matches.get(version["id"], {}).get("status") == "auto"
        line = f"{version['title']} ({version['platform']})"
        if title in hacks or (listed_as_hack and title not in official):
            version["romHack"] = True
            known_hacks.append(line)
        elif only_pixel_navigator(version):
            if not known:
                version["romHack"] = True
            (assumed_official if known else guessed).append(line)
    sections = [("CHECK: guessed to be ROM hacks", guessed), ("CHECK: guessed to be official games", assumed_official), ("Known ROM hacks, no need to check", known_hacks)]
    blocks = [f"== {heading} ({len(lines)}) ==\n" + "\n".join(sorted(lines)) for heading, lines in sections]
    ROM_HACKS_PATH.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
    print("rom hacks:", len(guessed) + len(known_hacks), "| to check:", len(guessed), "guessed hacks,", len(assumed_official), "guessed official | listed in", ROM_HACKS_PATH.relative_to(ROOT).as_posix())


def attach_options(game_versions, options):
    """List each option under the matching game-version, creating the game-version when no port covers it."""
    versions_by_key = {}
    for version in sorted(game_versions, key=lambda version: -len(version["repos"])):
        versions_by_key.setdefault((normalize_title(version["title"]), version["platform"]), version)
    created = 0
    for option in options:
        keys = option_keys(option)
        key = next((candidate for candidate in keys if candidate in versions_by_key), keys[0])
        if key not in versions_by_key:
            versions_by_key[key] = {"title": option["title"], "platform": key[1], "repos": [], "id": option_version_id(*key)}
            game_versions.append(versions_by_key[key])
            created += 1
        if option.get("hack"):
            versions_by_key[key]["listedAsHack"] = True
        listed = versions_by_key[key].setdefault("options", [])
        if any(other["repo"] == option["repo"] for other in listed):
            continue
        listed.append({field: value for field, value in option.items() if value and field not in ("title", "platform", "title_id", "family", "hack")})
    print("dual-screen options:", sum(len(version.get("options", [])) for version in game_versions), "| game-versions created for them:", created)


SECOND_SCREEN_WORDS = re.compile(r"(second|bottom|lower|both|two|dual)[- ](display|panel|screens?)|companion", re.I)


def collect_second_screens(feeds):
    """Lowercase repo -> what its second screen shows, or "" when a source only flags it."""
    screens = {}
    for port in feeds["recompa_ports"]:
        for fork in port["forks"]:
            if fork.get("dual_screen"):
                screens[fork["repo"].lower()] = ""
    for project in feeds["gaft_projects"]:
        match = re.match(r"https?://github\.com/([^/]+/[^/#?]+)", project.get("project") or "")
        description = project.get("description") or ""
        if match and SECOND_SCREEN_WORDS.search(description):
            screens[match.group(1).removesuffix(".git").lower()] = description
    screens.update(feeds["dual_screen"]["screens"])
    for repo, entry in feeds["dual_screen"].get("listed", {}).items():
        if not screens.get(repo):
            screens[repo] = entry["text"]
    return screens


def attach_second_screens(records, game_versions, screens, repo_ids):
    for repo, text in screens.items():
        name = repo_ids.get(repo, {}).get("full_name", repo).lower()
        for record in records.values():
            if record["name"].lower() == name:
                record["secondScreen"] = text
    for version in game_versions:
        for option in version.get("options", []):
            info = repo_ids.get(option["repo"], {})
            if not option.get("screen") and screens.get(option["repo"]):
                option["screen"] = screens[option["repo"]]
            option["repo"] = info.get("full_name", option["repo"])
            if info.get("dead"):
                option["dead"] = True


class UnionFind:
    def __init__(self):
        self.parent = {}

    def find(self, item):
        self.parent.setdefault(item, item)
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def union(self, first, second):
        self.parent[self.find(first)] = self.find(second)


def cluster_repos(scope, title_claims, strong_groups):
    union_find = UnionFind()
    for repos in strong_groups.values():
        for repo in repos[1:]:
            union_find.union(repos[0], repo)

    repos_by_title_platform = defaultdict(list)
    for repo, claims_of_repo in title_claims.items():
        for _source, title, platform in claims_of_repo:
            normalized = normalize_title(title)
            if normalized:
                repos_by_title_platform[(normalized, platform)].append(repo)
    for repos in repos_by_title_platform.values():
        for repo in repos[1:]:
            union_find.union(repos[0], repo)

    clusters = defaultdict(list)
    for repo in sorted(scope):
        clusters[union_find.find(repo)].append(repo)
    return sorted(clusters.values())


def consensus_title_platform(claims_of_repo):
    counts = Counter((normalize_title(title), platform) for _source, title, platform in claims_of_repo if normalize_title(title))
    return counts.most_common(1)[0][0] if counts else None


def titles_overlap(first, second):
    first_words, second_words = set(first.split()), set(second.split())
    return bool(first_words) and bool(second_words) and (first_words <= second_words or second_words <= first_words)


def titles_conflict(titles):
    return any(not titles_overlap(titles[i], titles[j]) for i in range(len(titles)) for j in range(i + 1, len(titles)))


def find_conflict_clusters(clusters, title_claims):
    conflicts = []
    for repos in clusters:
        keys = {consensus_title_platform(title_claims[repo]) for repo in repos} - {None}
        platforms = {platform for _title, platform in keys} - {"other"}
        if platforms <= GENERIC_PLATFORMS:
            platforms = set()
        titles = sorted({title for title, _platform in keys})
        if len(platforms) > 1 or titles_conflict(titles):
            conflicts.append(repos)
    return conflicts


def find_title_disagreements(scope, title_claims):
    disagreeing = []
    for repo in scope:
        titles = sorted({normalize_title(title) for _source, title, _platform in title_claims[repo]} - {""})
        if len(titles) > 1 and titles_conflict(titles):
            disagreeing.append(repo)
    return disagreeing


def find_umbrella_candidates(clusters, title_claims):
    platforms_by_title = defaultdict(set)
    for repos in clusters:
        keys = Counter(consensus_title_platform(title_claims[repo]) for repo in repos if consensus_title_platform(title_claims[repo]))
        if keys:
            title, platform = keys.most_common(1)[0][0]
            platforms_by_title[title].add(platform)
    return {title: platforms for title, platforms in platforms_by_title.items() if len(platforms) > 1}

REPO_ID_CACHE = ROOT / "data" / "repo_ids.json"
GRAPHQL_BATCH_SIZE = 100


def load_repo_id_cache():
    if REPO_ID_CACHE.exists():
        return json.loads(REPO_ID_CACHE.read_text(encoding="utf-8"))
    return {}


def find_gh():
    on_path = shutil.which("gh")
    if on_path:
        return on_path
    winget_packages = Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "WinGet" / "Packages"
    return str(next(winget_packages.glob("GitHub.cli*/bin/gh.exe")))


def fetch_repo_id_batch(repos):
    fields = "databaseId nameWithOwner isFork description repositoryTopics(first: 20) { nodes { topic { name } } } parent { nameWithOwner }"
    lookups = []
    for index, repo in enumerate(repos):
        owner, name = repo.split("/", 1)
        lookups.append(f"r{index}: repository(owner: {json.dumps(owner)}, name: {json.dumps(name)}) {{ {fields} }}")
    query = "query { " + " ".join(lookups) + " }"
    result = subprocess.run([find_gh(), "api", "graphql", "-f", "query=" + query], capture_output=True, text=True, encoding="utf-8")
    data = json.loads(result.stdout)["data"]
    resolved = {}
    for index, repo in enumerate(repos):
        info = data.get(f"r{index}")
        if info is None:
            resolved[repo] = {"dead": True}
            continue
        parent = (info.get("parent") or {}).get("nameWithOwner")
        topics = [node["topic"]["name"] for node in info["repositoryTopics"]["nodes"]]
        resolved[repo] = {"id": info["databaseId"], "full_name": info["nameWithOwner"], "fork_of": parent,
                          "description": info.get("description") or "", "topics": topics}
    return resolved


def resolve_repo_ids(scope, offline):
    cache = load_repo_id_cache()
    missing = sorted(repo for repo in scope if repo not in cache or (not cache[repo].get("dead") and "topics" not in cache[repo]))
    if offline:
        print("repo ids: cache has", len(scope) - len(missing), "of", len(scope), "(offline: not fetching)")
        return cache
    for start in range(0, len(missing), GRAPHQL_BATCH_SIZE):
        cache.update(fetch_repo_id_batch(missing[start:start + GRAPHQL_BATCH_SIZE]))
    REPO_ID_CACHE.parent.mkdir(parents=True, exist_ok=True)
    REPO_ID_CACHE.write_text(json.dumps(cache, indent=0), encoding="utf-8")
    dead = [repo for repo in scope if cache[repo].get("dead")]
    print("repo ids: fetched", len(missing), "| dead:", len(dead))
    return cache


def find_rename_duplicates(scope, repo_ids):
    repos_by_id = defaultdict(list)
    for repo in scope:
        if "id" in repo_ids.get(repo, {}):
            repos_by_id[repo_ids[repo]["id"]].append(repo)
    return [repos for repos in repos_by_id.values() if len(repos) > 1]


OVERRIDES_PATH = ROOT / "overrides.json"
QUEUE_PATH = ROOT / "queue.md"
QUEUE_NOTES_PATH = ROOT / "queue_notes.json"
WEB_DATA_PATH = ROOT / "web" / "data.js"
OBTAINIUM_SETTINGS = {
    "includePrereleases": False, "fallbackToOlderReleases": True, "filterReleaseTitlesByRegEx": "",
    "filterReleaseNotesByRegEx": "", "verifyLatestTag": False, "sortMethodChoice": "date",
    "useLatestAssetDateAsReleaseDate": False, "releaseTitleAsVersion": False, "github-creds": "",
    "GHReqPrefix": "", "trackOnly": False, "versionExtractionRegEx": "", "matchGroupToUse": "",
    "versionDetection": True, "releaseDateAsVersion": False, "useVersionCodeAsOSVersion": False,
    "apkFilterRegEx": "", "invertAPKFilter": False, "autoApkFilterByArch": True, "appName": "",
    "appAuthor": "", "shizukuPretendToBeGooglePlay": False, "allowInsecure": False,
    "exemptFromBackgroundUpdates": False, "skipUpdateNotifications": False, "about": "",
    "refreshBeforeDownload": False, "includeZips": False, "zippedApkFilterRegEx": "",
}


def collect_link_sources(feeds, scope):
    """Per repo: ids and slugs needed to build link-outs."""
    sources = defaultdict(dict)
    for port in feeds["recompa_ports"]:
        for fork in port["forks"]:
            repo = fork["repo"].lower()
            if repo in scope:
                sources[repo]["recompa_port"] = port["id"]
                if fork.get("package"):
                    sources[repo]["package"] = fork["package"]
    for app in feeds["quiver_apps"]:
        project = feeds["quiver_projects"].get(app["projectId"])
        if project and project.get("provider") == "github" and project["repository"].lower() in scope:
            repo = project["repository"].lower()
            sources[repo].setdefault("quiver_app", app["slug"])
    for app in feeds["recomp_launcher"]["apps"]:
        repo = (app.get("repo") or "").lower()
        if repo in scope and "android" in [system.lower() for system in app.get("systems") or []]:
            sources[repo]["rl_app"] = app["id"]
    for project in feeds["gaft_projects"]:
        match = re.match(r"https?://github\.com/([^/]+/[^/#?]+)", project.get("project") or "")
        if match and match.group(1).removesuffix(".git").lower() in scope:
            sources[match.group(1).removesuffix(".git").lower()]["gaft"] = project["slug"]
    return sources


def attach_packages(records, feeds, repo_ids):
    """Android package ids per repo with their known signer hashes, for the app's installed-games matching."""
    record_by_name = {record["name"].lower(): record for record in records.values()}

    def add(repo, package, signer=None):
        name = repo_ids.get(repo.lower(), {}).get("full_name", repo).lower()
        if package and name in record_by_name:
            signers = record_by_name[name].setdefault("packages", {}).setdefault(package, [])
            if signer and signer not in signers:
                signers.append(signer)

    for port in feeds["recompa_ports"]:
        for fork in port["forks"]:
            for line in [fork] + (fork.get("former_lines") or []):
                add(fork["repo"], line.get("package"), line.get("signer_sha256"))
            for signer in fork.get("signers") or []:
                if signer["decision"] == "accept":
                    add(fork["repo"], signer.get("package"), signer["sha256"])
    for app in feeds["recomp_launcher"]["apps"]:
        if app.get("repo"):
            add(app["repo"], app.get("android_package"))


def obtainium_link(package, full_name, title):
    owner = full_name.split("/")[0]
    entry = {
        "id": package, "url": "https://github.com/" + full_name, "author": owner, "name": title,
        "otherAssetUrls": None, "apkUrls": None, "preferredApkIndex": 0,
        "additionalSettings": json.dumps(OBTAINIUM_SETTINGS, separators=(",", ":")),
        "categories": ["Decomps/Recomps"], "overrideSource": "GitHub", "allowIdChange": True,
    }
    encoded = urllib.parse.quote(json.dumps(entry, separators=(",", ":")), safe="")
    return "https://apps.obtainium.page/redirect?r=obtainium://app/" + encoded


def build_links(full_name, link_sources, title):
    links = {"GitHub": "https://github.com/" + full_name}
    if "recompa_port" in link_sources:
        links["Recompa"] = "https://recompa.app/port/" + link_sources["recompa_port"] + "/"
    if "quiver_app" in link_sources:
        links["Quiver"] = "https://quiverlauncher.com/apps/" + link_sources["quiver_app"]
    if "rl_app" in link_sources:
        links["Recomp Launcher"] = "https://recomplauncher.com/game/" + link_sources["rl_app"]
    if "gaft" in link_sources:
        links["GAFT"] = "https://andreyvelsk.github.io/GAFT/project/" + link_sources["gaft"] + "/"
    if "package" in link_sources:
        links["Obtainium"] = obtainium_link(link_sources["package"], full_name, title)
    return links


def load_overrides():
    return json.loads(OVERRIDES_PATH.read_text(encoding="utf-8"))


def override_repo_ids(override):
    return override.get("repos") or [override["repo"]]


def locate_repos(repo_id, repos_by_id):
    return repos_by_id.get(repo_id, [])


def apply_split_and_merge(clusters, overrides, repos_by_id):
    for override in overrides:
        if override["type"] != "split":
            continue
        leaving = set(locate_repos(override["repo"], repos_by_id))
        clusters = [[repo for repo in cluster if repo not in leaving] for cluster in clusters] + [sorted(leaving)]
        clusters = [cluster for cluster in clusters if cluster]
    union_find = UnionFind()
    for cluster in clusters:
        for repo in cluster[1:]:
            union_find.union(cluster[0], repo)
    for override in overrides:
        if override["type"] != "merge":
            continue
        members = [repo for repo_id in override["repos"] for repo in locate_repos(repo_id, repos_by_id)]
        for repo in members[1:]:
            union_find.union(members[0], repo)
    hidden = {repo for override in overrides if override["type"] == "hide" for repo in locate_repos(override["repo"], repos_by_id)}
    merged = defaultdict(list)
    for cluster in clusters:
        for repo in cluster:
            if repo not in hidden:
                merged[union_find.find(repo)].append(repo)
    return sorted(sorted(members) for members in merged.values())


def find_orphaned_overrides(overrides, repos_by_id):
    return [override for override in overrides if any(not locate_repos(repo_id, repos_by_id) for repo_id in override_repo_ids(override))]


def display_title(cluster, title_claims):
    normalized_counts = Counter()
    raw_titles = defaultdict(Counter)
    for repo in cluster:
        for _source, title, _platform in title_claims[repo]:
            normalized = normalize_title(title)
            if normalized:
                normalized_counts[normalized] += 1
                raw_titles[normalized][title] += 1
    if not normalized_counts:
        return cluster[0].split("/")[1]
    best_normalized = sorted(normalized_counts.items(), key=lambda item: (-item[1], item[0]))[0][0]
    return sorted(raw_titles[best_normalized].items(), key=lambda item: (-item[1], item[0]))[0][0]


def display_platform(cluster, title_claims):
    counts = Counter(platform for repo in cluster for _source, _title, platform in title_claims[repo] if platform != "other")
    if not counts:
        return "other"
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[0][0]

README_CACHE = ROOT / "data" / "cache" / "readmes.json"
README_HEAD_CHARS = 1500
# Ordered most specific first: each match is blanked out so "xbox 360" does not also count as "xbox".
PLATFORM_KEYWORDS = [
    ("switch2", r"switch ?2"), ("switch", r"nintendo switch"), ("wiiu", r"wii ?u"), ("wii", r"\bwii\b"),
    ("3ds", r"\b3ds\b"), ("nds", r"nintendo ds|\bnds\b|\bdsi\b"),
    ("gba", r"game ?boy advance|\bgba\b"), ("gbc", r"game ?boy colou?r|\bgbc\b"), ("gb", r"game ?boy"),
    ("gc", r"game ?cube|\bgcn\b"), ("n64", r"nintendo 64|\bn64\b"),
    ("snes", r"\bsnes\b|super nintendo|super nes|super famicom"), ("nes", r"\bnes\b|famicom|nintendo entertainment system"),
    ("x360", r"xbox ?360|x360"), ("xbox", r"original xbox|\bxbox\b|\bxbe\b"),
    ("ps5", r"playstation ?5|\bps5\b"), ("ps4", r"playstation ?4|\bps4\b"), ("ps3", r"playstation ?3|\bps3\b"),
    ("ps2", r"playstation ?2|\bps2\b"), ("psp", r"playstation portable|\bpsp\b"), ("vita", r"ps ?vita|playstation vita|\bvita\b"),
    ("ps1", r"playstation ?1|\bps1\b|\bpsx\b|playstation"),
    ("genesis", r"genesis|mega ?drive"), ("saturn", r"\bsaturn\b"), ("dc", r"dreamcast"),
    ("sms", r"master system"), ("gg", r"game gear"), ("arcade", r"\barcade\b"),
]
GUESS_MIN_SCORE = 3
GUESS_LEAD_FACTOR = 2


CONTROLLER_SUFFIX = r"(?:\s*\d+)?\s*(?:wireless |wired |usb |bluetooth |pro )?(?:game ?pads?|controllers?|joysticks?)\b"
HEADING_PATTERN = re.compile(r"^#{1,6}\s+(.*)$")
TARGET_WORDS = re.compile(r"platform|target", re.I)


def strip_target_tables(readme):
    """Blank out markdown tables under a Platform/Target heading or with a Platform/Target header row."""
    kept_lines = []
    heading = ""
    table_lines = []

    def flush_table():
        header = table_lines[0] if table_lines else ""
        if table_lines and not (TARGET_WORDS.search(header) or TARGET_WORDS.search(heading)):
            kept_lines.extend(table_lines)
        table_lines.clear()

    for line in readme.splitlines():
        if line.strip().startswith("|"):
            table_lines.append(line)
            continue
        flush_table()
        heading_match = HEADING_PATTERN.match(line.strip())
        if heading_match:
            heading = heading_match.group(1)
        kept_lines.append(line)
    flush_table()
    return "\n".join(kept_lines)


def count_platform_mentions(text):
    counts = Counter()
    remaining = text.lower()
    for _platform, pattern in PLATFORM_KEYWORDS:
        remaining = re.sub("(?:" + pattern + ")" + CONTROLLER_SUFFIX, " ", remaining)
    for platform, pattern in PLATFORM_KEYWORDS:
        counts[platform] += len(re.findall(pattern, remaining))
        remaining = re.sub(pattern, " ", remaining)
    return counts


def guess_platform(repo_info, readme):
    readme = strip_target_tables(readme)
    scores = Counter()
    short_text = repo_info.get("description", "") + " " + " ".join(repo_info.get("topics", []))
    for platform, count in count_platform_mentions(short_text).items():
        scores[platform] += 3 * count
    for platform, count in count_platform_mentions(readme[:README_HEAD_CHARS]).items():
        scores[platform] += 2 * count
    for platform, count in count_platform_mentions(readme[README_HEAD_CHARS:]).items():
        scores[platform] += count
    ranked = sorted((item for item in scores.items() if item[1] > 0), key=lambda item: -item[1])
    if not ranked or ranked[0][1] < GUESS_MIN_SCORE:
        return None
    if len(ranked) > 1 and ranked[0][1] < GUESS_LEAD_FACTOR * ranked[1][1]:
        return None
    return ranked[0][0]


def guess_all_platforms(scope, repo_ids):
    readmes = json.loads(README_CACHE.read_text(encoding="utf-8")) if README_CACHE.exists() else {}
    guesses = {}
    for repo in scope:
        guess = guess_platform(repo_ids.get(repo, {}), readmes.get(repo, ""))
        if guess:
            guesses[repo] = guess
    return guesses


def report_guess_accuracy(scope, title_claims, guesses):
    """Compare guesses with platforms already known from the feeds; return console mismatches and generic-platform false guesses."""
    known = {}
    for repo in scope:
        consensus = consensus_title_platform(title_claims[repo])
        if consensus and consensus[1] != "other":
            known[repo] = consensus[1]
    console_repos = [repo for repo, platform in known.items() if platform not in GENERIC_PLATFORMS | {"mobile"}]
    generic_repos = [repo for repo in known if repo not in console_repos]
    guessed_consoles = [repo for repo in console_repos if repo in guesses]
    agreed = [repo for repo in guessed_consoles if guesses[repo] == known[repo]]
    false_guesses = [repo for repo in generic_repos if repo in guesses]
    print(f"platform guess, console-origin repos: {len(console_repos)}, guessed {len(guessed_consoles)}, "
          f"right {len(agreed)} ({100 * len(agreed) / max(len(guessed_consoles), 1):.1f}%)")
    print(f"platform guess, pc/mobile/dos repos wrongly given a console: {len(false_guesses)} of {len(generic_repos)} "
          f"({100 * len(false_guesses) / max(len(generic_repos), 1):.1f}%)")
    mismatches = [(repo, known[repo], guesses[repo]) for repo in guessed_consoles if guesses[repo] != known[repo]]
    return mismatches + [(repo, known[repo], guesses[repo]) for repo in false_guesses]


def build_game_versions(clusters, title_claims, overrides, repos_by_id, guesses):
    set_overrides = [override for override in overrides if override["type"] == "set"]
    game_versions = []
    for cluster in clusters:
        title = display_title(cluster, title_claims)
        platform = display_platform(cluster, title_claims)
        guessed = False
        if platform == "other":
            guess_counts = Counter(guesses[repo] for repo in cluster if repo in guesses)
            if guess_counts:
                platform = sorted(guess_counts.items(), key=lambda item: (-item[1], item[0]))[0][0]
                guessed = True
        for override in set_overrides:
            if set(locate_repos(override["repo"], repos_by_id)) & set(cluster):
                title = override.get("title", title)
                platform = override.get("platform", platform)
                guessed = guessed and "platform" not in override
        version = {"title": title, "platform": platform, "repos": cluster}
        if guessed:
            version["guessed"] = True
        game_versions.append(version)
    return game_versions


def apply_multi_game_repos(game_versions, overrides, repos_by_id):
    """List a repo that plays several games under each of them. Returns repo -> its number of games and, when given, the app's name."""
    multi_game = {}
    for override in overrides:
        members = locate_repos(override["repo"], repos_by_id) if override["type"] == "games" else []
        if not members:
            continue
        for version in game_versions:
            version["repos"] = [repo for repo in version["repos"] if repo not in members]
        game_versions[:] = [version for version in game_versions if version["repos"]]
        versions_by_key = {(normalize_title(version["title"]), version["platform"]): version for version in game_versions}
        for game in override["games"]:
            title, platform = (game, override["platform"]) if isinstance(game, str) else (game["title"], game["platform"])
            key = (normalize_title(title), platform)
            if key not in versions_by_key:
                versions_by_key[key] = {"title": title, "platform": platform, "repos": []}
                game_versions.append(versions_by_key[key])
            versions_by_key[key]["repos"] = sorted(versions_by_key[key]["repos"] + members)
        details = {"games": len(override["games"]), **({"app": override["app"]} if "app" in override else {})}
        multi_game.update({repo: details for repo in members})
    return multi_game


def build_umbrellas(game_versions, overrides, repos_by_id):
    """Return (umbrellas, automatic suggestions as (title, repos))."""
    index_by_repo = {repo: index for index, version in enumerate(game_versions) for repo in version["repos"]}
    by_title = defaultdict(set)
    for index, version in enumerate(game_versions):
        by_title[normalize_title(version["title"])].add(index)
    umbrellas = {}
    for title, indexes in by_title.items():
        platforms = {game_versions[index]["platform"] for index in indexes}
        if title and len(indexes) > 1 and len(platforms) > 1:
            umbrellas[title] = {"title": game_versions[sorted(indexes)[0]]["title"], "versions": sorted(indexes), "manual": False}
    suggestions = [(umbrella["title"], [repo for index in umbrella["versions"] for repo in game_versions[index]["repos"]])
                   for umbrella in umbrellas.values() if sum(bool(game_versions[index]["repos"]) for index in umbrella["versions"]) > 1]
    for override in overrides:
        if override["type"] != "umbrella":
            continue
        indexes = sorted({index_by_repo[repo] for repo_id in override["repos"] for repo in locate_repos(repo_id, repos_by_id)})
        for key, umbrella in list(umbrellas.items()):
            umbrella["versions"] = [index for index in umbrella["versions"] if index not in indexes]
            if len(umbrella["versions"]) < 2:
                del umbrellas[key]
        umbrellas["manual:" + override["title"]] = {"title": override["title"], "versions": indexes, "manual": True}
    return [umbrellas[key] for key in sorted(umbrellas)], suggestions


def build_queue(conflicts, disagreements, untitled, umbrella_suggestions, repo_ids, overrides):
    touched_ids = {repo_id for override in overrides for repo_id in override_repo_ids(override)}
    items = [("conflict", "title/platform conflict inside one cluster", repos) for repos in conflicts]
    items += [("title", "sources disagree on the title", [repo]) for repo in sorted(disagreements)]
    items += [("untitled", "no source gives a title", [repo]) for repo in sorted(untitled)]
    items += [("umbrella", "same title on several platforms: " + title, repos) for title, repos in umbrella_suggestions]
    open_items = [item for item in items if not any(repo_ids.get(repo, {}).get("id") in touched_ids for repo in item[2])]
    notes = json.loads(QUEUE_NOTES_PATH.read_text(encoding="utf-8"))
    return [("question", note["question"], note["repos"]) for note in notes] + open_items


def write_queue(queue):
    lines = [f"# DWMG review queue ({len(queue)} items)", "",
             "Resolve an item by adding any override that names one of its repos (ids are in data/repo_ids.json), or a `dismiss`. Items marked [dual-screen] are decided in the review tool's Dual-screen tab instead.", ""]
    for kind, reason, repos in queue:
        lines.append(f"- [{kind}] {reason}: " + ", ".join(repos))
    QUEUE_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def collapse_aliases(game_versions, repo_ids):
    """Show each GitHub repo once: rewrite version repos to the current name; return canonical -> all names it was known by."""
    aliases = {}
    for version in game_versions:
        names_by_id = defaultdict(list)
        for repo in version["repos"]:
            names_by_id[repo_ids.get(repo, {}).get("id", repo)].append(repo)
        canonical_repos = []
        for names in names_by_id.values():
            current_name = repo_ids.get(names[0], {}).get("full_name", names[0]).lower()
            canonical = current_name if current_name in names else names[0]
            aliases[canonical] = names
            canonical_repos.append(canonical)
        version["repos"] = sorted(canonical_repos)
    return aliases


def build_repo_records(repo_ids, tiers, claims, game_versions, link_sources, multi_game):
    aliases = collapse_aliases(game_versions, repo_ids)
    records = {}
    for version in game_versions:
        for repo in version["repos"]:
            names = aliases[repo]
            info = repo_ids.get(repo, {})
            full_name = info.get("full_name", repo)
            merged_sources = {}
            for name in names:
                for key, value in link_sources.get(name, {}).items():
                    merged_sources.setdefault(key, value)
            record = {
                "name": full_name,
                "tier": min(tiers[name] for name in names),
                "signals": sorted({signal for name in names for signal in claims[name]}),
                "links": build_links(full_name, merged_sources, full_name.split("/")[1] if repo in multi_game else version["title"]),
            }
            if repo in multi_game:
                record.update(multi_game[repo])
            if info.get("description", "").strip():
                record["description"] = info["description"].strip()
            if info.get("dead"):
                record["dead"] = True
                record["links"].pop("Obtainium", None)
            records[repo] = record
    return records, aliases

REVIEW_PATH = ROOT / "data" / "review.json"
DUAL_SCREEN_QUEUE_PATH = ROOT / "data" / "dual_screen_queue.json"
ROM_HACKS_PATH = ROOT / "data" / "rom_hacks.txt"
ALL_VERSIONS_PATH = ROOT / "data" / "all_versions.json"
README_EXCERPT_CHARS = 700
MARKDOWN_NOISE = re.compile(r"!\[[^\]]*\]\([^)]*\)|<[^>]+>|\[!\[.*?\)\]\([^)]*\)")


def readme_excerpt(readme):
    cleaned = re.sub(r"\s+", " ", MARKDOWN_NOISE.sub(" ", readme)).strip()
    return cleaned[:README_EXCERPT_CHARS]


def write_review_items(game_versions, repo_ids, tiers, claims, guesses):
    """Review items are game-versions whose platform is unknown or guessed; all_versions.json holds every game-version for editing any listing."""
    readmes = json.loads(README_CACHE.read_text(encoding="utf-8")) if README_CACHE.exists() else {}
    items, all_items = [], []
    for version in game_versions:
        if not version["repos"]:
            continue
        repos = []
        for repo in version["repos"]:
            info = repo_ids.get(repo, {})
            repos.append({
                "id": info.get("id"), "name": info.get("full_name", repo), "tier": tiers[repo],
                "signals": sorted(claims[repo]), "description": info.get("description", ""),
                "topics": info.get("topics", []), "readme": readme_excerpt(readmes.get(repo, "")),
                "guess": guesses.get(repo),
            })
        item = {"title": version["title"], "platform": version["platform"], "guessed": bool(version.get("guessed")), "repos": repos}
        all_items.append(item)
        if version["platform"] == "other" or version.get("guessed"):
            items.append(item)
    items.sort(key=lambda item: (not item["guessed"], item["title"].lower()))
    REVIEW_PATH.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    all_items.sort(key=lambda item: item["title"].lower())
    ALL_VERSIONS_PATH.write_text(json.dumps(all_items, ensure_ascii=False), encoding="utf-8")
    print("review items:", len(items), "(guessed", sum(item["guessed"] for item in items), ")")


ART_SOURCE_ORDER = ("igdb", "quiver", "steamgriddb")
IGDB_RETINA_SIZE = "t_cover_big_2x"
IGDB_STANDARD_SIZE = "t_cover_big"
STEAMGRIDDB_FULL_PATH = "/grid/"
STEAMGRIDDB_THUMB_PATH = "/thumb/"


def collect_art(feeds):
    """Cover URLs per lowercase repo name, by source."""
    art_by_repo = defaultdict(dict)
    for port in feeds["recompa_ports"]:
        art = port.get("art") or {}
        for fork in port.get("forks", []):
            repo = fork["repo"].lower()
            if art.get("igdb_cover"):
                art_by_repo[repo]["igdb"] = art["igdb_cover"].replace(IGDB_RETINA_SIZE, IGDB_STANDARD_SIZE)
            if art.get("cover"):
                art_by_repo[repo]["steamgriddb"] = art["cover"]
    for app in feeds["quiver_apps"]:
        repo = feeds["quiver_projects"].get(app.get("projectId"), {}).get("repository", "").lower()
        capsule = (app.get("libraryArt") or {}).get("capsule")
        if repo and capsule:
            art_by_repo[repo]["quiver"] = capsule
    return art_by_repo


def smaller_image(url):
    if "cdn2.steamgriddb.com" in url:
        return url.replace(STEAMGRIDDB_FULL_PATH, STEAMGRIDDB_THUMB_PATH)
    return url


def pick_art(repos, art_by_repo):
    for source in ART_SOURCE_ORDER:
        for repo in sorted(repos):
            if source in art_by_repo.get(repo, {}):
                return smaller_image(art_by_repo[repo][source])
    return None


def attach_art(game_versions, art_by_repo, multi_game):
    for version in game_versions:
        art = pick_art([repo for repo in version["repos"] if repo not in multi_game], art_by_repo)
        if art:
            version["art"] = art
    print("art coverage:", sum("art" in version for version in game_versions), "of", len(game_versions), "game-versions")


def version_key(version, repo_ids):
    numeric_ids = [repo_ids[repo]["id"] for repo in version["repos"] if "id" in repo_ids.get(repo, {})]
    return str(min(numeric_ids)) if numeric_ids else min(version["repos"])


def assign_ids(game_versions, umbrellas, repo_ids, multi_game):
    """Stable hash ids: lowest GitHub repo id (repo name when every repo is dead), title and platform when only multi-game repos list the game; umbrellas get a 'u' prefix."""
    for version in game_versions:
        own_repos = [repo for repo in version["repos"] if repo not in multi_game]
        if own_repos:
            version["id"] = version_key({"repos": own_repos}, repo_ids)
        elif version["repos"]:
            version["id"] = option_version_id(version["title"], version["platform"])
    for umbrella in umbrellas:
        keys = [game_versions[index]["id"] for index in umbrella["versions"]]
        numeric_keys = [int(key) for key in keys if key.isdigit()]
        umbrella["id"] = "u" + (str(min(numeric_keys)) if numeric_keys else min(keys))
    all_ids = [version["id"] for version in game_versions] + [umbrella["id"] for umbrella in umbrellas]
    assert len(all_ids) == len(set(all_ids)), "duplicate ids"
    print("ids unique:", len(all_ids))


IGDB_MATCHES_PATH = ROOT / "data" / "igdb_matches.json"
IGDB_COVER_URL = "https://images.igdb.com/igdb/image/upload/t_cover_big/{}.jpg"


def apply_igdb_matches(game_versions):
    """Covers found by igdb_lookup.py (keyed by version id) replace non-IGDB art; hand decisions and corrections replace any art, and a "no art" decision drops an IGDB cover."""
    if not IGDB_MATCHES_PATH.exists():
        return
    matches = json.loads(IGDB_MATCHES_PATH.read_text(encoding="utf-8"))
    applied = 0
    for version in game_versions:
        match = matches.get(version["id"])
        has_igdb_art = "images.igdb.com" in version.get("art", "")
        if match and not match["image_id"]:
            if has_igdb_art:
                del version["art"]
        elif match and (match["status"] in ("decided", "corrected") or not has_igdb_art):
            version["art"] = IGDB_COVER_URL.format(match["image_id"])
            applied += 1
    print("igdb lookup covers applied:", applied, "| art coverage now:", sum("art" in version for version in game_versions), "of", len(game_versions))


SITE_DATA_PATH = ROOT / "site" / "data.js"
SITE_APP_DIR = ROOT / "site" / "app"
MIN_SHARE_OF_LIVE_GAMES = 0.9  # fewer games than this and the public build stops: installed apps would download the loss
IGDB_COVER_PATTERN = re.compile(r"^https://images\.igdb\.com/igdb/image/upload/t_cover_big(?:_2x)?/([A-Za-z0-9_-]+)\.(?:jpg|webp|png)$")


def make_public_art(game_versions):
    """Public site: only IGDB covers (served from the site's own art/ folder, see mirror_art.py); every other art source becomes a text tile."""
    kept = 0
    for version in game_versions:
        match = IGDB_COVER_PATTERN.match(version.get("art", ""))
        if match:
            version["art"] = "art/" + match.group(1) + ".jpg"
            kept += 1
        else:
            version.pop("art", None)
    print("public art: IGDB covers kept", kept, "of", len(game_versions), "game-versions; others dropped")


def app_art_versions(game_versions):
    """The downloaded app keeps IGDB covers as direct links; it gets no other art."""
    return [{key: value for key, value in version.items() if key != "art" or IGDB_COVER_PATTERN.match(value)} for version in game_versions]


def write_web_data(umbrellas, game_versions, records, compat, path=WEB_DATA_PATH):
    payload = {"umbrellas": umbrellas, "gameVersions": game_versions, "repos": records, **compat}
    text = "window.DWMG = " + json.dumps(payload, sort_keys=True, separators=(",", ":")) + ";\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(path.relative_to(ROOT).as_posix() + ":", f"{path.stat().st_size:,} bytes")


def write_site(umbrellas, game_versions, records, compat, feeds, repo_ids, entry):
    """The public page's data, then the app's copy, which also has package ids."""
    app_versions = app_art_versions(game_versions)
    make_public_art(game_versions)
    write_web_data(umbrellas, game_versions, records, compat, SITE_DATA_PATH)
    attach_packages(records, feeds, repo_ids)
    write_web_data(umbrellas, app_versions, records, compat, SITE_APP_DIR / "data.js")
    app_data.publish(ROOT / "web", SITE_APP_DIR, entry)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true", help="read the 2026-12-16 snapshot and the cached repo ids")
    parser.add_argument("--public", action="store_true", help="write site/ for hosting: the page's data (IGDB covers only) and the app's download")
    args = parser.parse_args()
    data_dir = SNAPSHOT_DIR if args.offline else sorted((ROOT / "data" / "raw").iterdir())[-1]
    print("data:", data_dir)

    feeds = load_feeds(data_dir)
    claims = android_claims(feeds)
    curated = load_curated()
    options = all_options(feeds["dual_screen"], curated)
    title_claims, _groups = collect_title_claims(feeds, set(claims))
    new_dual_screen = find_new_dual_screen(feeds, claims, title_claims, curated)
    for item in new_dual_screen:
        claims.pop(item["repo"], None)  # held back until reviewed: its only name is the repo's
        title_claims.pop(item["repo"], None)
    apply_dual_screen_list(claims, title_claims, curated, options)
    releases = check_releases(set(claims) | {option["repo"].lower() for option in options if not option.get("site")}, find_gh(), args.offline)
    for repo, signals in claims.items():
        if releases.get(repo, {}).get("apk"):
            signals.add("github_apk")
    tiers = assign_tiers(claims)
    scope = set(claims)
    print("android repos:", len(scope), "tiers:", {tier: list(tiers.values()).count(tier) for tier in "ABC"})

    _claims, strong_groups = collect_title_claims(feeds, scope)
    for repo in scope:
        title_claims.setdefault(repo, [])
    clusters_before_dedup = cluster_repos(scope, title_claims, strong_groups)
    print("game-versions before rename dedup:", len(clusters_before_dedup), "multi-repo:", sum(len(repos) > 1 for repos in clusters_before_dedup))

    repo_ids = resolve_repo_ids(scope | {option["repo"] for option in options if not option.get("site")} | {item["repo"] for item in new_dual_screen}, args.offline)
    for repo in releases:
        if repo in repo_ids:
            repo_ids[repo] = {**repo_ids[repo], "dead": "dead" in releases[repo]}
    rename_groups = find_rename_duplicates(scope, repo_ids)
    clusters = cluster_repos(scope, title_claims, {**strong_groups, **{f"same-id:{index}": repos for index, repos in enumerate(rename_groups)}})
    print("game-versions after rename dedup:", len(clusters), "| rename duplicate groups:", len(rename_groups))

    repos_by_id = defaultdict(list)
    for repo in sorted(scope):
        if "id" in repo_ids.get(repo, {}):
            repos_by_id[repo_ids[repo]["id"]].append(repo)
    overrides = load_overrides()
    orphaned = find_orphaned_overrides(overrides, repos_by_id)
    for override in orphaned:
        print("ORPHANED OVERRIDE (no repo with that id in scope):", override)

    final_clusters = apply_split_and_merge(clusters, overrides, repos_by_id)
    guesses = guess_all_platforms(scope, repo_ids)
    mismatches = report_guess_accuracy(scope, title_claims, guesses)
    for repo, known_platform, guessed_platform in mismatches[:15]:
        print("  guess mismatch:", repo, "known", known_platform, "guessed", guessed_platform)
    game_versions = build_game_versions(final_clusters, title_claims, overrides, repos_by_id, guesses)
    multi_game = apply_multi_game_repos(game_versions, overrides, repos_by_id)
    attach_options(game_versions, options)
    umbrellas, umbrella_suggestions = build_umbrellas(game_versions, overrides, repos_by_id)

    conflicts = find_conflict_clusters(clusters_before_dedup, title_claims)
    disagreements = find_title_disagreements(scope, title_claims)
    untitled = [repo for repo in scope if not any(normalize_title(title) for _s, title, _p in title_claims[repo])]
    queue = build_queue(conflicts, disagreements, untitled, umbrella_suggestions, repo_ids, overrides)
    records, repo_names = build_repo_records(repo_ids, tiers, claims, game_versions, collect_link_sources(feeds, scope), multi_game)
    new_dual_screen = drop_renamed(new_dual_screen, records, curated, options, repo_ids)
    DUAL_SCREEN_QUEUE_PATH.write_text(json.dumps(new_dual_screen, ensure_ascii=False), encoding="utf-8")
    undecided = [item for item in new_dual_screen if item["repo"] not in curated["decisions"]]
    print("dual-screen review:", len(undecided), "undecided of", len(new_dual_screen))
    queue += [("dual-screen", "new in " + item["source"], [item["repo"]]) for item in undecided]
    write_queue(queue)
    print("queue items:", len(queue), "| conflicts", len(conflicts), "title disagreements", len(disagreements), "untitled", len(untitled),
          "| umbrellas:", len(umbrellas), "auto suggestions:", len(umbrella_suggestions))

    art_by_repo = collect_art(feeds)
    attach_art(game_versions, art_by_repo, multi_game)
    attach_second_screens(records, game_versions, collect_second_screens(feeds), repo_ids)
    assign_ids(game_versions, umbrellas, repo_ids, multi_game)
    live_games = read_live_games(args.offline)
    if args.public and len(game_versions) < len(live_games) * MIN_SHARE_OF_LIVE_GAMES:
        sys.exit(f"stopped: {len(game_versions)} games, the live site has {len(live_games)}")
    attach_added_dates(game_versions, live_games, collect_catalog_dates(feeds), date.today().isoformat(), normalize_title)
    apply_igdb_matches(game_versions)
    mark_rom_hacks(game_versions, curated)
    compat = attach_compat(records, game_versions, feeds["recompa_ports"], releases, repo_names)
    if args.public:
        write_site(umbrellas, game_versions, records, compat, feeds, repo_ids, None if args.offline else app_data.app_entry())
        return
    attach_packages(records, feeds, repo_ids)
    without_package = sum(not any("packages" in records[repo] for repo in version["repos"]) for version in game_versions if version["repos"])
    print("game-versions with a port but without a package id:", without_package, "of", sum(bool(version["repos"]) for version in game_versions))
    write_web_data(umbrellas, game_versions, records, compat)
    write_review_items(game_versions, repo_ids, tiers, claims, guesses)
    print("final game-versions:", len(game_versions))


if __name__ == "__main__":
    main()
