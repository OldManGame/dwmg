import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).parent
WEB_DATA_PATH = ROOT / "web" / "data.js"
CACHE_PATH = ROOT / "data" / "cache" / "igdb_lookup.json"
MATCHES_PATH = ROOT / "data" / "igdb_matches.json"
DECISIONS_PATH = ROOT / "igdb_decisions.json"
QUEUE_PATH = ROOT / "data" / "igdb_queue.json"

SECONDS_BETWEEN_REQUESTS = 0.3
CANDIDATE_LIMIT = 10
SHOWN_CANDIDATES = 6
WRONG_COVERS = {"1277354501"}  # Pokémon Emerald: Recompa supplies a ROM hack's cover
IGDB_IMAGE = re.compile(r"images\.igdb\.com/.*/([A-Za-z0-9_-]+)\.\w+$")
QUEUE_ORDER = ["check", "review", "none", "auto", "decided"]
ALLOWED_GAME_TYPES = {0, 8, 9, 10, 11}  # main game, remake, remaster, expanded game, port
SEARCH_FIELDS = "name,slug,game_type,first_release_date,version_parent,platforms.name,cover.image_id"
PARENTHESES = re.compile(r"\s*[\(\[][^)\]]*[\)\]]")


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


def search_igdb(client_id, token, query):
    escaped = query.replace('"', "")
    return igdb_request(client_id, token, f'search "{escaped}"; fields {SEARCH_FIELDS}; limit {CANDIDATE_LIMIT};')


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
    """Versions with no IGDB art, plus those already matched (so reruns keep them), decided by hand, or needing a check."""
    kept = set(previous_matches) | set(decisions) | to_check
    return [version for version in web_data["gameVersions"] if not current_image(version) or version["id"] in kept]


def cover_cache_key(image_id):
    return "cover:" + image_id


def main():
    web_data = load_web_data()
    cache = load_json(CACHE_PATH, {})
    decisions = load_json(DECISIONS_PATH, {})
    to_check = versions_to_check(web_data)
    versions = versions_needing_lookup(web_data, load_json(MATCHES_PATH, {}), decisions, to_check)
    queries = sorted({search_query(version["title"]) for version in versions if search_query(version["title"])})
    pending = [query for query in queries if query not in cache]
    print("versions to look up:", len(versions), "| distinct queries:", len(queries), "| to fetch:", len(pending))

    def save_cache():
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")

    if pending:
        client_id, token = get_token()
        for number, query in enumerate(pending, 1):
            cache[query] = [slim_candidate(game) for game in search_igdb(client_id, token, query)]
            time.sleep(SECONDS_BETWEEN_REQUESTS)
            if number % 50 == 0:
                save_cache()
                print("  fetched", number, "of", len(pending))
        save_cache()

    pending_decisions = sorted({decisions[version["id"]] for version in versions
                                if decisions.get(version["id"]) is not None
                                and not find_decided(decisions[version["id"]], cache.get(search_query(version["title"]), []), cache)
                                and decision_cache_key(decisions[version["id"]]) not in cache}, key=str)
    if pending_decisions:
        client_id, token = get_token()
        for decision in pending_decisions:
            cache[decision_cache_key(decision)] = [slim_candidate(game) for game in fetch_decided(client_id, token, decision)]
            time.sleep(SECONDS_BETWEEN_REQUESTS)
        save_cache()
        print("fetched decided games:", len(pending_decisions))

    pending_covers = sorted({current_image(version) for version in versions if version["id"] in to_check and current_image(version)
                             and cover_cache_key(current_image(version)) not in cache})
    if pending_covers:
        client_id, token = get_token()
        for image_id in pending_covers:
            found = igdb_request(client_id, token, f'fields {SEARCH_FIELDS}; where cover.image_id = "{image_id}"; limit 1;')
            cache[cover_cache_key(image_id)] = [slim_candidate(game) for game in found]
            time.sleep(SECONDS_BETWEEN_REQUESTS)
        save_cache()
        print("fetched games behind current covers:", len(pending_covers))

    matches, queue = {}, []
    counts = {"check": 0, "auto": 0, "decided": 0, "review": 0, "none": 0}
    repos_by_version = {version["id"]: version["repos"] for version in web_data["gameVersions"]}
    for version in versions:
        candidates = cache.get(search_query(version["title"]), [])
        status, chosen, shown = choose_match(version["title"], candidates)
        problem = None
        image_id = current_image(version)
        needs_check = version["id"] in to_check and version["id"] not in decisions
        if needs_check:
            current = cache.get(cover_cache_key(image_id), []) if image_id else []
            shown = current + [candidate for candidate in shown if candidate not in current]
        if version["id"] in decisions:
            decision = decisions[version["id"]]
            chosen = find_decided(decision, candidates, cache) if decision is not None else None
            status = "decided" if chosen else "none"
            if decision is not None and not chosen:
                problem = f"decision {decision} not found on IGDB"
            elif chosen and not chosen["image_id"]:
                problem, chosen, status = f"IGDB game {decision} has no cover", None, "none"
            if chosen and chosen not in shown:
                shown = [chosen] + shown
        if status in ("auto", "decided"):
            matches[version["id"]] = {"title": version["title"], "igdb_id": chosen["id"], "name": chosen["name"],
                                      "image_id": chosen["image_id"], "status": status}
        elif version["id"] in decisions and decisions[version["id"]] is None:
            matches[version["id"]] = {"title": version["title"], "image_id": None, "status": "decided"}
        if needs_check:
            status = "check"
        counts[status] += 1
        queue.append({"id": version["id"], "title": version["title"], "platform": version["platform"], "repos": repos_by_version[version["id"]],
                      "status": status, "chosen": chosen["id"] if chosen else None, "problem": problem, "current": image_id, "candidates": shown})
    MATCHES_PATH.write_text(json.dumps(matches, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    queue.sort(key=lambda item: (QUEUE_ORDER.index(item["status"]), item["title"].lower()))
    QUEUE_PATH.write_text(json.dumps(queue, ensure_ascii=False), encoding="utf-8")
    print("matches:", counts, "| wrote", MATCHES_PATH.name, "and", QUEUE_PATH.name)


if __name__ == "__main__":
    main()
