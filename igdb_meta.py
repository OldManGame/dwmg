"""Builds web/igdb_meta.js: IGDB metadata (no covers) for our games, the most popular IGDB games, and franchise siblings.

Needs TWITCH_CLIENT_ID / TWITCH_CLIENT_SECRET. Usage: python -I igdb_meta.py [--top N]
"""
import argparse
import gzip
import json
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))  # python -I leaves the script folder off the path
import igdb_lookup  # noqa: E402

ROOT = igdb_lookup.ROOT
CACHE_PATH = ROOT / "data" / "cache" / "igdb_meta.json"
OUTPUT_PATH = ROOT / "web" / "igdb_meta.js"
GAME_TYPES = "(0,8,9,10,11)"
FIELDS = ("name,first_release_date,total_rating_count,similar_games,alternative_names.name,"
          "collections.name,franchises.name,genres.name,platforms.abbreviation")
PAGE = 500
CHUNK = 200
MAX_ALT_NAMES = 6
IMAGE_ID = re.compile(r"/t_[a-z_0-9]+/([a-z0-9]+)\.jpg")


def request(auth, body, endpoint="games"):
    time.sleep(igdb_lookup.SECONDS_BETWEEN_REQUESTS)
    return igdb_lookup.igdb_request(auth[0], auth[1], body, endpoint)


def chunks(items, size):
    items = list(items)
    return [items[start:start + size] for start in range(0, len(items), size)]


def release_year(timestamp):
    if timestamp is None:
        return 0
    try:
        return (datetime(1970, 1, 1) + timedelta(seconds=timestamp)).year
    except (OverflowError, ValueError):
        return 0


def slim(game):
    names = [alt["name"] for alt in game.get("alternative_names", []) if re.search(r"[A-Za-z0-9]", alt["name"]) and alt["name"].isascii()]
    year = release_year(game.get("first_release_date"))
    franchises = {item["name"] for key in ("collections", "franchises") for item in game.get(key, [])}
    return {
        "id": game["id"], "name": game.get("name", ""), "year": year, "rating": game.get("total_rating_count", 0),
        "alt": sorted(set(names))[:MAX_ALT_NAMES], "franchise": sorted(franchises),
        "genres": sorted(item["name"] for item in game.get("genres", [])),
        "platforms": sorted({item["abbreviation"] for item in game.get("platforms", []) if item.get("abbreviation")}),
        "similar": game.get("similar_games", []),
        "collection_ids": [item["id"] for item in game.get("collections", [])],
        "franchise_ids": [item["id"] for item in game.get("franchises", [])],
    }


def our_cover_ids(web_data):
    wanted = {}
    for version in web_data["gameVersions"]:
        match = IMAGE_ID.search(version.get("art", "")) if "images.igdb.com" in version.get("art", "") else None
        if match:
            wanted[version["id"]] = match.group(1)
    return wanted


def games_for_covers(auth, image_by_version):
    game_by_image = {}
    for group in chunks(sorted(set(image_by_version.values())), PAGE):
        quoted = ",".join('"' + image + '"' for image in group)
        for cover in request(auth, f"fields game,image_id; where image_id = ({quoted}); limit {PAGE};", "covers"):
            game_by_image[cover["image_id"]] = cover["game"]
    return {version: game_by_image[image] for version, image in image_by_version.items() if image in game_by_image}


def link_games(versions, game_by_cover, matches):
    """Version id -> IGDB game. The lookup's match counts when there was no IGDB cover to go by, or when it replaces one (by hand or corrected)."""
    linked = {}
    for version in versions:
        match = matches.get(version["id"], {})
        if match.get("status") in ("decided", "corrected") or version["id"] not in game_by_cover:
            game_id = match.get("igdb_id")
        else:
            game_id = game_by_cover[version["id"]]
        if game_id:
            linked[version["id"]] = game_id
    return linked


def fetch_by_ids(auth, ids, store):
    for group in chunks(sorted(set(ids) - set(store)), CHUNK):
        for game in request(auth, f"fields {FIELDS}; where id = ({','.join(map(str, group))}); limit {PAGE};"):
            store[game["id"]] = slim(game)


def fetch_top(auth, count, store):
    for offset in range(0, count, PAGE):
        page = request(auth, f"fields {FIELDS}; where total_rating_count != null & game_type = {GAME_TYPES}; sort total_rating_count desc; limit {PAGE}; offset {offset};")
        for game in page:
            store.setdefault(game["id"], slim(game))
        if len(page) < PAGE:
            break


def fetch_siblings(auth, store, ours):
    collection_ids = sorted({cid for game_id in ours for cid in store[game_id]["collection_ids"]})
    franchise_ids = sorted({fid for game_id in ours for fid in store[game_id]["franchise_ids"]})
    for key, ids in (("collections", collection_ids), ("franchises", franchise_ids)):
        for group in chunks(ids, 100):
            for offset in range(0, 5000, PAGE):
                page = request(auth, f"fields {FIELDS}; where {key} = ({','.join(map(str, group))}) & game_type = {GAME_TYPES}; limit {PAGE}; offset {offset};")
                for game in page:
                    store.setdefault(game["id"], slim(game))
                if len(page) < PAGE:
                    break


def write_output(store, ours_by_version):
    table, position = [], {}

    def string_id(text):
        if text not in position:
            position[text] = len(table)
            table.append(text)
        return position[text]

    games = []
    for game in sorted(store.values(), key=lambda item: (-item["rating"], item["id"])):
        games.append([game["id"], string_id(game["name"]), game["year"], game["rating"],
                      [string_id(name) for name in game["alt"]], [string_id(name) for name in game["franchise"]],
                      [string_id(name) for name in game["genres"]], [string_id(name) for name in game["platforms"]], game["similar"]])
    payload = {"v": 1, "strings": table, "games": games, "ours": dict(sorted(ours_by_version.items()))}
    text = "window.DWMG_IGDB = " + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n"
    OUTPUT_PATH.write_text(text, encoding="utf-8")
    print(f"wrote {OUTPUT_PATH.name}: {len(games)} games, {len(ours_by_version)} of ours linked, {len(text) / 1e6:.2f} MB raw, {len(gzip.compress(text.encode())) / 1e6:.2f} MB gzipped")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--top", type=int, default=15000, help="most popular IGDB main games to include")
    args = parser.parse_args()
    auth = igdb_lookup.get_token()
    web_data = igdb_lookup.load_web_data()
    store = {}
    if CACHE_PATH.exists():
        store = {int(key): value for key, value in json.loads(CACHE_PATH.read_text(encoding="utf-8")).items()}

    image_by_version = our_cover_ids(web_data)
    matches = igdb_lookup.load_json(igdb_lookup.MATCHES_PATH, {})
    ours_by_version = link_games(web_data["gameVersions"], games_for_covers(auth, image_by_version), matches)
    print(f"our games with an IGDB cover: {len(image_by_version)}; linked to a game id: {len(ours_by_version)}")
    fetch_by_ids(auth, ours_by_version.values(), store)
    fetch_top(auth, args.top, store)
    ours = {game_id for game_id in ours_by_version.values() if game_id in store}
    fetch_siblings(auth, store, ours)

    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(store, ensure_ascii=False), encoding="utf-8")
    write_output(store, {version: game for version, game in ours_by_version.items() if game in store})


if __name__ == "__main__":
    main()
