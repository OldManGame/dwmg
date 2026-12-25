import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).parent
WEB_DATA_PATH = ROOT / "web" / "data.js"
CACHE_PATH = ROOT / "data" / "cache" / "igdb_matcher.json"
MATCHES_PATH = ROOT / "data" / "igdb_matches.json"
DECISIONS_PATH = ROOT / "igdb_decisions.json"
QUEUE_PATH = ROOT / "data" / "igdb_queue.json"

SECONDS_BETWEEN_REQUESTS = 0.3
CANDIDATE_LIMIT = 30
NAME_ONLY_POOL = 10  # the name-only fallback stays as strict about "exactly one" as when this was the whole search
SHOWN_CANDIDATES = 6
QUERY_BATCH = 40
ID_BATCH = 200
REASK_DAYS = 7
WRONG_COVERS = {"1277354501"}  # Pokémon Emerald: Recompa supplies a ROM hack's cover
IGDB_IMAGE = re.compile(r"images\.igdb\.com/.*/([A-Za-z0-9_-]+)\.\w+$")
QUEUE_ORDER = ["check", "review", "none", "corrected", "auto", "decided", "kept"]
ALLOWED_GAME_TYPES = {0, 8, 9, 10, 11}  # main game, remake, remaster, expanded game, port
SEARCH_FIELDS = "name,slug,game_type,first_release_date,version_parent,platforms.name,platforms.abbreviation,cover.image_id,alternative_names.name"
PARENTHESES = re.compile(r"\s*[\(\[][^)\]]*[\)\]]")
ROMAN = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10", "xi": "11", "xii": "12", "xiii": "13"}
SYSTEMS = {  # our platform code -> IGDB platform abbreviations; a code not listed here accepts any
    "pc": {"PC", "DOS", "Mac", "Linux"}, "dos": {"DOS", "PC"}, "switch": {"Switch"}, "switch2": {"Switch 2"}, "x360": {"X360"}, "xbox": {"XBOX"},
    "psp": {"PSP"}, "vita": {"Vita"}, "ps1": {"PS1"}, "ps2": {"PS2"}, "ps3": {"PS3"}, "ps4": {"PS4"}, "ps5": {"PS5"}, "n64": {"N64"},
    "snes": {"SNES", "SFAM"}, "nes": {"NES", "Famicom", "FDS"}, "gba": {"GBA"}, "gbc": {"GBC"}, "gb": {"Game Boy"}, "nds": {"NDS", "DSi"},
    "3ds": {"3DS", "New 3DS"}, "gc": {"NGC"}, "wii": {"Wii"}, "wiiu": {"WiiU"}, "genesis": {"Genesis/MegaDrive", "Sega32", "segacd"},
    "saturn": {"Saturn"}, "dc": {"DC"}, "sms": {"SMS"}, "gg": {"Game Gear"}, "arcade": {"Arcade"}, "amiga": {"Amiga"},
    "mobile": {"Android", "iOS", "Mobile", "Legacy Cellphone"},
}
SEVERAL_FIT = "several games of this name on this system"
OTHER_NAME = "the linked game has another name"


def load_web_data():
    text = WEB_DATA_PATH.read_text(encoding="utf-8")
    return json.loads(text[text.index("{"):text.rindex("}") + 1])


def search_query(title):
    cleaned = PARENTHESES.sub("", title).replace("-", " ").replace("_", " ")
    return re.sub(r"\s+", " ", cleaned).strip()


def normalize_name(name):
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    folded = re.sub(r"^the\s+", "", folded)
    return re.sub(r"[^a-z0-9]", "", folded)


def comparable(name):
    name = PARENTHESES.sub("", name).replace("&", " and ").replace("'", "").replace("’", "")
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return "".join(ROMAN.get(word, word) for word in re.findall(r"[a-z0-9]+", folded) if word != "the")


def has_name(title, game):
    return comparable(title) in {comparable(name) for name in [game["name"], *game["alt"]]}


def on_system(platform, game):
    wanted = SYSTEMS.get(platform)
    return not wanted or bool(wanted & set(game["systems"]))


def get_token():
    client_id = os.environ["TWITCH_CLIENT_ID"]
    client_secret = os.environ["TWITCH_CLIENT_SECRET"]
    query = urllib.parse.urlencode({"client_id": client_id, "client_secret": client_secret, "grant_type": "client_credentials"})
    request = urllib.request.Request("https://id.twitch.tv/oauth2/token?" + query, method="POST")
    return client_id, json.load(urllib.request.urlopen(request, timeout=30))["access_token"]


def igdb_request(client_id, token, body, endpoint="games"):
    request = urllib.request.Request(
        "https://api.igdb.com/v4/" + endpoint, data=body.encode(), method="POST",
        headers={"Client-ID": client_id, "Authorization": "Bearer " + token, "Accept": "application/json"})
    for attempt in range(4):
        try:
            return json.load(urllib.request.urlopen(request, timeout=30))
        except urllib.error.HTTPError as error:
            if error.code != 429:
                raise
            time.sleep(2 * (attempt + 1))
    raise RuntimeError("rate limited: " + body)


def ask(auth, body, endpoint="games"):
    time.sleep(SECONDS_BETWEEN_REQUESTS)
    return igdb_request(auth[0], auth[1], body, endpoint)


def search_batch(auth, queries):
    """Query -> search results, plus exact-name games the search left out (one request for the whole batch)."""
    escaped = {query: query.replace('"', "") for query in queries}
    found = {query: ask(auth, f'search "{escaped[query]}"; fields {SEARCH_FIELDS}; limit {CANDIDATE_LIMIT};') for query in queries}
    condition = " | ".join(f'name ~ "{name}"' for name in escaped.values())
    named = ask(auth, f"fields {SEARCH_FIELDS}; where {condition}; limit 500;")
    for query, games in found.items():
        seen = {game["id"] for game in games}
        games += [game for game in named if game["id"] not in seen and comparable(game.get("name", "")) == comparable(query)]
    return {query: [slim_candidate(game) for game in games] for query, games in found.items()}


def fetch_cover_games(auth, images):
    """Image id -> the games that show it as their cover."""
    covers = []
    for start in range(0, len(images), ID_BATCH):
        quoted = ",".join(f'"{image}"' for image in images[start:start + ID_BATCH])
        covers += ask(auth, f"fields game,image_id; where image_id = ({quoted}); limit 500;", "covers")
    ids = sorted({cover["game"] for cover in covers if "game" in cover})
    games = {}
    for start in range(0, len(ids), ID_BATCH):
        group = ",".join(map(str, ids[start:start + ID_BATCH]))
        for game in ask(auth, f"fields {SEARCH_FIELDS}; where id = ({group}); limit 500;"):
            games[game["id"]] = slim_candidate(game)
    return {image: [games[cover["game"]] for cover in covers if cover["image_id"] == image and cover.get("game") in games] for image in images}


def fetch_decided(client_id, token, decision):
    """A decision is an IGDB game id (int) or slug (str); fetched directly so it need not be among the search results."""
    condition = f"id = {decision}" if isinstance(decision, int) else 'slug = "{}"'.format(decision.replace('"', ""))
    return igdb_request(client_id, token, f"fields {SEARCH_FIELDS}; where {condition}; limit 1;")


def decision_cache_key(decision):
    return "decision:" + str(decision)


def find_decided(decision, candidates, cache):
    field = "id" if isinstance(decision, int) else "slug"
    pool = candidates + cache.get(decision_cache_key(decision), [])
    return next((candidate for candidate in pool if candidate[field] == decision), None)


def slim_candidate(game):
    year = time.gmtime(game["first_release_date"]).tm_year if game.get("first_release_date") else None
    return {
        "id": game["id"], "name": game.get("name", ""), "slug": game.get("slug", ""), "year": year,
        "game_type": game.get("game_type"), "is_edition": bool(game.get("version_parent")),
        "image_id": (game.get("cover") or {}).get("image_id"),
        "platforms": [platform["name"] for platform in game.get("platforms", [])][:5],
        "systems": [platform.get("abbreviation", "") for platform in game.get("platforms", [])],
        "alt": [alternative["name"] for alternative in game.get("alternative_names", [])],
    }


def choose_match(title, candidates):
    """Return (status, chosen candidate or None, candidates to show). Auto only for one clear exact-name match."""
    wanted = normalize_name(search_query(title))
    with_cover = [candidate for candidate in candidates if candidate["image_id"]]
    covered = [candidate for candidate in with_cover if candidate["game_type"] in ALLOWED_GAME_TYPES]
    exact = [candidate for candidate in covered if normalize_name(candidate["name"]) == wanted]
    if len(exact) > 1:
        exact = [candidate for candidate in exact if candidate["game_type"] == 0 and not candidate["is_edition"]]
    if len(exact) == 1:
        return "auto", exact[0], with_cover[:SHOWN_CANDIDATES]
    return ("review" if covered else "none"), None, with_cover[:SHOWN_CANDIDATES]


def is_main(game):
    return game["game_type"] == 0 and not game["is_edition"]


def clear_matches(title, platform, candidates):
    """Covered games with our name (or an alternative one) on our system, narrowed to main games when there are several."""
    fitting = [game for game in candidates if game["image_id"] and game["game_type"] in ALLOWED_GAME_TYPES
               and has_name(title, game) and on_system(platform, game)]
    main_games = [game for game in fitting if is_main(game)]
    return main_games if len(fitting) > 1 and main_games else fitting


def match_version(title, platform, image_id, linked_games, candidates):
    """Return (status, game or None, question or None) for a version nobody decided by hand.

    image_id is the IGDB cover the feeds give the version and linked_games the games showing it.
    Status is "kept" (leave the link alone), "auto" (fill a missing one), "corrected" (replace a wrong one) or None.
    """
    fitting = clear_matches(title, platform, candidates)
    several = SEVERAL_FIT if len(fitting) > 1 else None
    good = [game for game in linked_games if has_name(title, game) and on_system(platform, game)]
    if good:
        # doubtful only with two main games actually called this: a port and its original, or an alternative name, are not enough
        namesakes = {game["id"] for game in [good[0], *fitting] if is_main(game) and comparable(game["name"]) == comparable(title)}
        return "kept", good[0], SEVERAL_FIT if len(namesakes) > 1 else None
    if len(fitting) == 1:
        if not image_id:
            return "auto", fitting[0], None
        return ("kept" if fitting[0]["image_id"] == image_id else "corrected"), fitting[0], None
    if not image_id:
        _status, named, _shown = choose_match(title, candidates[:NAME_ONLY_POOL])
        return ("auto" if named else None), named, several
    renamed = linked_games and not any(has_name(title, game) for game in linked_games)
    return "kept", linked_games[0] if linked_games else None, several or (OTHER_NAME if renamed else None)


def decide_version(version, decisions, image_id, linked_games, candidates, cache):
    """Return (status or None, game or None, question or None, problem or None). A hand decision always wins."""
    if version["id"] in decisions:
        decision = decisions[version["id"]]
        chosen = find_decided(decision, candidates, cache) if decision is not None else None
        if decision is not None and not chosen:
            return "none", None, None, f"decision {decision} not found on IGDB"
        if chosen and not chosen["image_id"]:
            return "none", None, None, f"IGDB game {decision} has no cover"
        return ("decided" if chosen else "none"), chosen, None, None
    status, chosen, question = match_version(version["title"], version["platform"], image_id, linked_games, candidates)
    if not version.get("romHack"):
        return status, chosen, question, None
    if status == "corrected":
        return "kept", linked_games[0] if linked_games else None, None, None
    return status, chosen, None, None


def feed_image(version, previous):
    """The version's cover as the feeds give it: a local build already shows the cover an earlier run put there."""
    image_id = current_image(version)
    if previous and previous.get("image_id") == image_id:
        return previous.get("replaced")
    return image_id


def is_stale(entry):
    return (date.today() - date.fromisoformat(entry["asked"])).days >= REASK_DAYS


def load_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def current_image(version):
    match = IGDB_IMAGE.search(version.get("art", ""))
    return match.group(1) if match else None


def versions_to_check(web_data):
    """Ids whose IGDB cover needs a human look: another platform of the same game shows the same cover, or it is known to be wrong."""
    flagged = set(WRONG_COVERS)
    for umbrella in web_data["umbrellas"]:
        versions = [web_data["gameVersions"][index] for index in umbrella["versions"]]
        images = [current_image(version) for version in versions]
        flagged |= {version["id"] for version, image in zip(versions, images) if image and images.count(image) > 1}
    return flagged


def versions_needing_lookup(web_data, previous_matches, decisions, to_check):
    """Every version except a ROM hack that already has IGDB art, unless it was matched before, decided by hand or needs a check."""
    kept = set(previous_matches) | set(decisions) | to_check
    return [version for version in web_data["gameVersions"]
            if not current_image(version) or not version.get("romHack") or version["id"] in kept]


def cover_cache_key(image_id):
    return "cover:" + image_id


def main():
    web_data = load_web_data()
    cache = load_json(CACHE_PATH, {})
    decisions = load_json(DECISIONS_PATH, {})
    previous_matches = load_json(MATCHES_PATH, {})
    to_check = versions_to_check(web_data)
    versions = versions_needing_lookup(web_data, previous_matches, decisions, to_check)
    feed_images = {version["id"]: feed_image(version, previous_matches.get(version["id"])) for version in versions}
    auth = None

    def connect():
        nonlocal auth
        auth = auth or get_token()
        return auth

    def save_cache():
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")

    pending_covers = sorted({image_id for image_id in feed_images.values() if image_id and cover_cache_key(image_id) not in cache})
    if pending_covers:
        for image_id, games in fetch_cover_games(connect(), pending_covers).items():
            cache[cover_cache_key(image_id)] = games
        save_cache()
        print("fetched games behind current covers:", len(pending_covers))

    pending = set()
    for version in versions:
        query = search_query(version["title"])
        if not query:
            continue
        if query not in cache:
            pending.add(query)
        elif not feed_images[version["id"]] and version["id"] not in decisions and is_stale(cache[query]):
            if not match_version(version["title"], version["platform"], None, [], cache[query]["games"])[1]:
                pending.add(query)
    pending = sorted(pending)
    print("versions to look up:", len(versions), "| queries to fetch:", len(pending), flush=True)
    for start in range(0, len(pending), QUERY_BATCH):
        for query, games in search_batch(connect(), pending[start:start + QUERY_BATCH]).items():
            cache[query] = {"asked": date.today().isoformat(), "games": games}
        save_cache()
        print("  fetched", min(start + QUERY_BATCH, len(pending)), "of", len(pending), flush=True)

    def candidates_for(version):
        return cache.get(search_query(version["title"]), {}).get("games", [])

    pending_decisions = sorted({decisions[version["id"]] for version in versions
                                if decisions.get(version["id"]) is not None
                                and not find_decided(decisions[version["id"]], candidates_for(version), cache)
                                and decision_cache_key(decisions[version["id"]]) not in cache}, key=str)
    if pending_decisions:
        for decision in pending_decisions:
            cache[decision_cache_key(decision)] = [slim_candidate(game) for game in fetch_decided(*connect(), decision)]
            time.sleep(SECONDS_BETWEEN_REQUESTS)
        save_cache()
        print("fetched decided games:", len(pending_decisions))

    matches, queue = {}, []
    counts = dict.fromkeys(QUEUE_ORDER, 0)
    repos_by_version = {version["id"]: version["repos"] for version in web_data["gameVersions"]}
    for version in versions:
        candidates = candidates_for(version)
        image_id = feed_images[version["id"]]
        linked_games = cache.get(cover_cache_key(image_id), []) if image_id else []
        name_status, _named, shown = choose_match(version["title"], candidates)
        status, chosen, question, problem = decide_version(version, decisions, image_id, linked_games, candidates, cache)
        replaced_name = linked_games[0]["name"] if status == "corrected" and linked_games else None
        if version["id"] in decisions:
            if chosen and chosen not in shown:
                shown = [chosen] + shown
        else:
            fitting = clear_matches(version["title"], version["platform"], candidates)
            likely = linked_games + [game for game in fitting if game not in linked_games]
            shown = (likely + [game for game in shown if game not in likely])[:max(SHOWN_CANDIDATES, len(likely))]
            status = status or ("none" if name_status == "none" else "review")
        if status in ("auto", "decided", "corrected"):
            matches[version["id"]] = {"title": version["title"], "igdb_id": chosen["id"], "name": chosen["name"],
                                      "image_id": chosen["image_id"], "status": status}
            if status == "corrected":
                matches[version["id"]].update(replaced=image_id, replaced_name=replaced_name)
        elif version["id"] in decisions and decisions[version["id"]] is None:
            matches[version["id"]] = {"title": version["title"], "image_id": None, "status": "decided"}
        fits_ours = chosen and has_name(version["title"], chosen) and on_system(version["platform"], chosen)
        doubtful_cover = not fits_ours or version["id"] in WRONG_COVERS
        if version["id"] in to_check and version["id"] not in decisions and status != "corrected" and doubtful_cover:
            status = "check"
        counts[status] += 1
        queue.append({"id": version["id"], "title": version["title"], "platform": version["platform"], "repos": repos_by_version[version["id"]],
                      "status": status, "chosen": chosen["id"] if chosen and status != "check" else None, "linked": chosen["id"] if chosen else None,
                      "question": question, "problem": problem, "current": current_image(version), "candidates": shown})
    MATCHES_PATH.write_text(json.dumps(matches, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    queue.sort(key=lambda item: (QUEUE_ORDER.index(item["status"]), item["title"].lower()))
    QUEUE_PATH.write_text(json.dumps(queue, ensure_ascii=False), encoding="utf-8")
    print("matches:", counts, "| questions:", sum(bool(item["question"]) for item in queue), "| wrote", MATCHES_PATH.name, "and", QUEUE_PATH.name)


if __name__ == "__main__":
    main()
