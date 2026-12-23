"""Builds web/descriptions.js: a short IGDB description per game (card), shown on the game page when the setting is on.

Needs TWITCH_CLIENT_ID / TWITCH_CLIENT_SECRET. Run after igdb_meta.py, which links our games to IGDB games.
"""
import gzip
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))  # python -I leaves the script folder off the path
import igdb_lookup  # noqa: E402

META_PATH = igdb_lookup.ROOT / "web" / "igdb_meta.js"
OUTPUT_PATH = igdb_lookup.ROOT / "web" / "descriptions.js"
FIELDS = "name,slug,summary,first_release_date,game_type,version_parent,parent_game,alternative_names.name"
CHUNK = 200
MAX_LENGTH = 240
MIN_LENGTH = 60
DERIVED_TYPES = {9, 10, 11}  # remaster, expanded game, port: their own summary is often just "PSP port of ..."
ROMAN = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10", "xi": "11", "xii": "12", "xiii": "13"}
SENTENCE_END = re.compile(r"(?<=[.!?])[\"')”’]*\s+(?=[\"'(“‘]*[A-Z0-9])")
ABBREVIATION = re.compile(r"(?:\b(?:Mr|Mrs|Ms|Dr|St|Jr|Sr|vs|No|Vol|Bros|Inc|Ltd|Co|Lt|Sgt|Capt|Prof|Gen)|\b[A-Z])\.$")


def comparable(name):
    name = igdb_lookup.PARENTHESES.sub("", name).replace("&", " and ").replace("'", "").replace("’", "")
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return "".join(ROMAN.get(word, word) for word in re.findall(r"[a-z0-9]+", folded) if word != "the")


def sentences(text):
    parts, start = [], 0
    for gap in SENTENCE_END.finditer(text):
        if ABBREVIATION.search(text[start:gap.start()]):
            continue
        parts.append(text[start:gap.end()].strip())
        start = gap.end()
    return parts + [text[start:].strip()]


def shorten(summary):
    """Whole sentences up to MAX_LENGTH; cut at a word when that leaves next to nothing."""
    text = re.sub(r"\s+", " ", summary).strip()
    if len(text) <= MAX_LENGTH:
        return text
    kept = ""
    for sentence in sentences(text):
        longer = (kept + " " + sentence).strip()
        if len(longer) > MAX_LENGTH:
            break
        kept = longer
    if len(kept) >= MIN_LENGTH:
        return kept
    return text[:MAX_LENGTH - 1].rsplit(" ", 1)[0].rstrip(" ,;:-–—") + "…"


def is_same_game(version, game, decisions):
    """A link made by hand is trusted; any other has to carry our title, so a wrong match never describes the wrong game."""
    names = [game["name"], *(alternative["name"] for alternative in game.get("alternative_names", []))]
    return version["id"] in decisions or comparable(version["title"]) in {comparable(name) for name in names}


def original_of(game, games):
    if game.get("game_type") not in DERIVED_TYPES and not game.get("version_parent"):
        return game
    parent = games.get(game.get("version_parent") or game.get("parent_game"))
    return parent if parent and parent.get("summary") else game


def choose_game(versions, linked, games, decisions):
    """One game for the whole card: the earliest main game, or the earliest of what there is."""
    originals = []
    for version in versions:
        game = games.get(linked.get(version["id"]))
        if game and not version.get("romHack") and is_same_game(version, game, decisions):
            original = original_of(game, games)
            if original.get("summary"):
                originals.append(original)
    return min(originals, key=lambda game: (game.get("game_type", 0) != 0, game.get("first_release_date", float("inf"))), default=None)


def cards(web_data):
    in_umbrella = set()
    for umbrella in web_data["umbrellas"]:
        in_umbrella.update(umbrella["versions"])
        yield umbrella["id"], [web_data["gameVersions"][index] for index in umbrella["versions"]]
    for index, version in enumerate(web_data["gameVersions"]):
        if index not in in_umbrella:
            yield version["id"], [version]


def fetch_games(auth, ids):
    games = {}
    ids = sorted(ids)
    for start in range(0, len(ids), CHUNK):
        time.sleep(igdb_lookup.SECONDS_BETWEEN_REQUESTS)
        group = ",".join(map(str, ids[start:start + CHUNK]))
        for game in igdb_lookup.igdb_request(auth[0], auth[1], f"fields {FIELDS}; where id = ({group}); limit 500;"):
            games[game["id"]] = game
    return games


def main():
    text = META_PATH.read_text(encoding="utf-8")
    linked = json.loads(text[text.index("{"):text.rindex("}") + 1])["ours"]
    decisions = igdb_lookup.load_json(igdb_lookup.DECISIONS_PATH, {})
    web_data = igdb_lookup.load_web_data()
    auth = igdb_lookup.get_token()
    games = fetch_games(auth, set(linked.values()))
    parents = {game.get("version_parent") or game.get("parent_game") for game in games.values()} - {None}
    games.update(fetch_games(auth, parents - set(games)))

    descriptions, card_count = {}, 0
    for card_id, versions in cards(web_data):
        card_count += 1
        game = choose_game(versions, linked, games, decisions)
        if game:
            descriptions[card_id] = [shorten(game["summary"]), game["slug"]]
    output = "window.DWMG_DESCRIPTIONS = " + json.dumps(descriptions, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + ";\n"
    OUTPUT_PATH.write_text(output, encoding="utf-8")
    print(f"wrote {OUTPUT_PATH.name}: {len(descriptions)} of {card_count} games, {len(output.encode()) / 1e3:.0f} KB raw, {len(gzip.compress(output.encode())) / 1e3:.0f} KB gzipped")


if __name__ == "__main__":
    main()
