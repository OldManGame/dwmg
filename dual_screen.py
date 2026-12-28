"""Per-game lists of dual-screen emulators and multi-game native ports, plus second-screen notes for ports (see README "Dual-screen")."""
import json
import re
from pathlib import Path

CURATED_PATH = Path(__file__).parent / "dual_screen.json"
DECISIONS_PATH = Path(__file__).parent / "dual_screen_decisions.json"
RAW_URL = "https://raw.githubusercontent.com/"
CONSOLE_PLATFORMS = {"GCN": "gc", "WII": "wii", "Genesis": "genesis"}
CONTROL_BULLET = re.compile(r"\bsticks?\b|Dedicated buttons|with one button|\*\*[LR][12]\*\*|original small play window")


def load_curated():
    """The hand list with the review tool's decisions merged in; "listed" holds the repos the hand list alone covers."""
    curated = json.loads(CURATED_PATH.read_text(encoding="utf-8"))
    curated["listed"] = set(curated["tools"]) | {entry["repo"] for entry in curated["ports"] + curated["options"]}
    curated["decisions"] = json.loads(DECISIONS_PATH.read_text(encoding="utf-8")) if DECISIONS_PATH.exists() else {}
    return merge_decisions(curated)


def merge_decisions(curated):
    for repo, decision in curated["decisions"].items():
        if decision["kind"] == "tool":
            curated["tools"].append(repo)
            continue
        games = [(title, platform) for platform, titles in decision["games"].items() for title in titles]
        if decision["kind"] == "port" and len(games) == 1:
            curated["ports"].append({"repo": repo, "title": games[0][0], "platform": games[0][1]})
        else:
            curated["options"] += [{"repo": repo, "kind": decision["kind"], "platform": platform, "games": dict.fromkeys(titles, "")}
                                   for platform, titles in decision["games"].items()]
    return curated


def table_rows(markdown):
    rows = []
    for line in markdown.splitlines():
        if line.startswith("| "):
            rows.append([cell.strip() for cell in line.strip().strip("|").split(" | ")])
    return rows


def plain(markdown):
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", markdown)
    return re.sub(r"[*`]", "", text).strip()


def without_parentheses(title):
    return re.sub(r"\s*\([^)]*\)", "", title).strip()


def option(repo, app, title, platform, screen, url, note=""):
    return {"repo": repo, "app": app, "kind": "emulator", "title": title, "platform": platform, "screen": screen, "url": url, "note": note}


def parse_eden_duo(readme):
    options = []
    pattern = r"^\| \d+ \| \[([^\]]+)\]\(#([^)]+)\)[^|]*\| `([0-9A-F]+)` \| ([^|]*)\|"
    for title, anchor, title_id, game_version in re.findall(pattern, readme, re.M):
        section = readme.split("\n## " + title + "\n", 1)[-1].split("\n## ", 1)[0] if "\n## " + title + "\n" in readme else ""
        features = [feature.rstrip(".:") for feature in re.findall(r"^- \*\*(.+?)\*\*", section, re.M)]
        url = "https://github.com/igawa6/eden-duo-companions#" + anchor
        found = option("igawa6/eden-duo", "Eden Duo", title, "switch", ", ".join(features), url, "Needs game version " + game_version.strip())
        options.append({**found, "title_id": title_id})
    return options


def parse_gba_duo(readme):
    options = []
    pattern = r"^\| \[`([^`]+)`\]\([^)]+\) \| ([^|]+) \| ([^|]+) \| ([^|]+) \|"
    for pack, title, codes, pages in re.findall(pattern, readme, re.M):
        platform = "gbc" if "CGB-" in codes else "gba"
        url = "https://github.com/khumam/gba-duo-companions/tree/HEAD/" + pack
        options.append(option("khumam/gba-duo", "GBA Duo", without_parentheses(title), platform, plain(pages), url))
    return options


def parse_gba_ds(wiki_page):
    url = "https://github.com/kyannon/gba-ds/wiki/Supported-games"
    return [option("kyannon/gba-ds", "GBA DS", without_parentheses(row[0]), "gba", plain(row[2]), url)
            for row in table_rows(wiki_page) if len(row) > 2 and re.search(r"`\w{4}`", row[1])]


def parse_dsnes(readme):
    table = readme.split("| Game | Bottom screen |", 1)[1].split("\n\n", 1)[0]
    return [option("zhelon/dsnes", "DSnes", plain(row[0]), "snes", plain(row[1]), "https://github.com/zhelon/DSnes#readme") for row in table_rows(table)]


def parse_ppsspp_duo(readme):
    url = "https://github.com/mkaflowski/PPSSPP-Duo#games-with-a-dual-screen-mod"
    return [option("mkaflowski/ppsspp-duo", "PPSSPP Duo", plain(row[0]), "psp", plain(row[2]), url, "Tested with " + plain(row[3]))
            for row in table_rows(readme) if row[0].startswith("**") and len(row) > 3]


def parse_padport(readme):
    url = "https://github.com/mkaflowski/PadPort#two-screens"
    table = readme.split("| Game | RPG Maker | On the second screen |", 1)[1].split("\n\n", 1)[0]
    return [option("mkaflowski/padport", "PadPort", plain(row[0]), "pc", plain(row[2]), url) for row in table_rows(table)]


def parse_md_companion(document):
    """Extras are bullets, mixed with Tweaks and ROM-version lines. The first bullet about a panel rather than the buttons is shown."""
    url = "https://github.com/MDCompanion/md-companion/blob/HEAD/docs/SUPPORTED-GAMES.md"
    options = []
    for section in document.split("\n## ")[1:]:
        note = "Preliminary" if section.startswith(("Preliminary", "New in")) else ""
        for row in table_rows(section):
            if len(row) < 3 or not row[1].startswith("•") or "No second-screen" in row[1]:
                continue
            bullets = [part.lstrip("• ") for part in row[1].split("<br>") if part.startswith("•") and "**Tweaks:**" not in part]
            if not bullets:
                continue
            panels = [bullet for bullet in bullets if not CONTROL_BULLET.search(bullet)]
            screen = plain((panels or bullets)[0])
            title = plain(row[0]).replace("’", "'")
            options.append(option("mdcompanion/md-companion", "MD Companion", title, "genesis", screen, url, note))
    return options


def parse_emulnk(index_text):
    """Overlay themes draw on top of the game, so only full second-screen themes count."""
    options = []
    for game in json.loads(index_text)["games"]:
        platform = CONSOLE_PLATFORMS.get(game["console"], game["console"].lower())
        theme = next((theme for theme in game["themes"] if theme["type"] != "overlay"), None)
        if theme:
            options.append(option("emulnk/emulnk", "EmuLnk", game["name"], platform, theme["description"], "https://github.com/EmuLnk/emulnk-repo"))
    return options


def native_port(repo, app, title, platform, url, note, companion=None):
    """companion: what its second screen shows, or None when the game has no companion ("single")."""
    return {**option(repo, app, title, platform, companion or "", url, note), "kind": "port", "single": companion is None}


def parse_peanuts(readme, eden_options):
    """Peanuts Native runs the Eden Duo companions, so their descriptions are shared by title id."""
    screens = {found["title_id"]: found["screen"] for found in eden_options}
    url = "https://github.com/igawa6/peanuts-native#supported-games"
    rows = re.findall(r"^\| ([^|]+) \| `([0-9A-F]{16})` \| ([^|]*) \| (Yes|No) \|", readme, re.M)
    return [native_port("igawa6/peanuts-native", "Peanuts Native", plain(title), "switch", url, "Needs game version " + game_version.strip(),
                        screens.get(title_id, "") if companion == "Yes" else None)
            for title, title_id, game_version, companion in rows]


def parse_banana(readme):
    """Switch 2 title ids start with 04. "Nintendo Switch 2 Edition" is dropped so the game joins its other platforms."""
    url = "https://github.com/Kaoz625/BananaNative#games"
    rows = re.findall(r"^\| \[([^\]]+)\]\(dm/games/([0-9A-F]{16})/[^)]*\) \| ([^|]*) \| (\w+)", readme, re.M)
    return [native_port("kaoz625/banananative", "Banana Native", re.sub(r" [-–] Nintendo Switch 2 Edition$", "", title),
                        "switch2" if title_id.startswith("04") else "switch", url,
                        ("" if status == "Supported" else status + ". ") + "Needs game version " + game_version.strip())
            for title, title_id, game_version, status in rows]


def joined_table(markdown, header_start):
    """Rows of the table whose header starts with header_start; a row broken over several lines is joined again."""
    lines = []
    for line in markdown[markdown.index(header_start):].splitlines():
        if not line.strip():
            break
        if line.startswith("|"):
            lines.append(line)
        else:
            lines[-1] += " " + line
    return [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in lines]


def parse_pixel_navigator(document):
    """The list does not mark ROM hacks and files Game Boy Color games under game_boy; build.py settles both."""
    url = "https://github.com/ChimeraGaming/PixelNavigator/blob/HEAD/Documentation/GameSupport/SupportedGames.md"
    header, _divider, *rows = joined_table(document, "| Game ID |")
    options = []
    for row in rows:
        fields = dict(zip(header, row))
        if fields["Tracking route"] != "LIVE":
            continue
        title = re.sub(r" GB[AC]?$", "", plain(fields["Game"]))
        found = option("chimeragaming/pixelnavigator", "Pixel Navigator", title, fields["System"], "Live map with your position", url,
                       "Made for game version " + plain(fields["Declared version"]))
        options.append({**found, "kind": "companion", "family": plain(fields["Family"])})
    return options


def parse_pocket_native(compatibility, repo="whovian64/pocket-native", app="Pocket Native", path="whovian64/pocket-native"):
    """3DS ports showing the console's own two screens, so no companion. Most statuses are testers' reports from other handhelds."""
    url = "https://github.com/" + path + "/blob/HEAD/docs/compatibility.md#games"
    _header, _divider, *rows = joined_table(compatibility.split("\n## Games", 1)[1], "| Game |")
    return [native_port(repo, app, plain(row[0]), "3ds", url, "Reported: " + plain(row[1]).lower()) for row in rows if plain(row[1]) != "Broken"]


def parse_apricot(compatibility):
    return parse_pocket_native(compatibility, "micheleyin/apricot-native", "Apricot Native", "MicheleYin/apricot-native")


POKEDAISY_SYSTEMS = {"GB": "gb", "GBC": "gbc", "DS": "nds", "3DS": "3ds"}


def parse_pokedaisy(readme):
    """Rows without a system are GBA. Official games are the ones named in dual_screen.json "titles"; the rest are ROM hacks."""
    site = "https://gitlab.com/pokedaisy/pokedaisy"
    header, _divider, *rows = joined_table(readme, "| Game | Version | Party")
    options = []
    for row in rows:
        system = re.search(r"\((GBC?|3?DS)\b[^)]*\)$", row[0])
        title = without_parentheses(plain(row[0]))
        if "," in title:  # patched or randomized copies of games already listed
            continue
        if "mon" not in title.lower().split("/")[0]:
            title = "Pokémon " + title
        pages = [name for name, mark in zip(header[2:], row[2:]) if mark in ("✅", "◐")]
        found = option("pokedaisy/pokedaisy", "PokeDaisy", title, POKEDAISY_SYSTEMS[system.group(1)] if system else "gba", ", ".join(pages),
                       site + "#supported-games", "Needs game version " + plain(row[1]))
        options.append({**found, "site": site, "hack": True})
    return options


def parse_games_list(readme):
    """codm2000/Dual-Screen-Games: repo -> what its second screen shows. Eden Duo rows come from its own list."""
    games = readme.split("## Companion Apps", 1)[0]
    rows = re.findall(r"^\| \[[^\]]+\]\(https://github\.com/([^/)]+/[^/)#?]+)[^)]*\) \| [^|]+\| ([^|]+)\|", games, re.M)
    return {repo.lower(): plain(text) for repo, text in rows if repo.lower() != "igawa6/eden-duo-companions"}


def parse_listed(readme):
    """Every GitHub project in codm2000/Dual-Screen-Games, games and companion apps, for spotting new ones."""
    listed = {}
    for row in table_rows(readme):
        link = re.match(r"\[([^\]]+)\]\(https://github\.com/([^/)]+/[^/)#?]+)", row[0])
        if link and link.group(2).lower() != "igawa6/eden-duo-companions":
            listed[link.group(2).lower()] = {"app": link.group(1).replace("🤖", "").strip(), "title": plain(row[1]) if len(row) > 2 else "", "text": plain(row[-1])}
    return listed


SOURCES = [
    ("Eden Duo", "igawa6/eden-duo-companions/HEAD/README.md", parse_eden_duo),
    ("GBA Duo", "khumam/gba-duo-companions/HEAD/README.md", parse_gba_duo),
    ("GBA DS", "wiki/kyannon/gba-ds/Supported-games.md", parse_gba_ds),
    ("DSnes", "zhelon/DSnes/HEAD/README.md", parse_dsnes),
    ("PPSSPP Duo", "mkaflowski/PPSSPP-Duo/HEAD/README.md", parse_ppsspp_duo),
    ("PadPort", "mkaflowski/PadPort/HEAD/README.md", parse_padport),
    ("EmuLnk", "EmuLnk/emulnk-repo/HEAD/index.json", parse_emulnk),
    ("MD Companion", "MDCompanion/md-companion/HEAD/docs/SUPPORTED-GAMES.md", parse_md_companion),
    ("PokeDaisy", "https://gitlab.com/pokedaisy/pokedaisy/-/raw/HEAD/README.md", parse_pokedaisy),
    ("Pocket Native", "whovian64/pocket-native/HEAD/docs/compatibility.md", parse_pocket_native),
    ("Apricot Native", "MicheleYin/apricot-native/HEAD/docs/compatibility.md", parse_apricot),
    ("Pixel Navigator", "ChimeraGaming/PixelNavigator/HEAD/Documentation/GameSupport/SupportedGames.md", parse_pixel_navigator),
    ("Banana Native", "Kaoz625/BananaNative/HEAD/README.md", parse_banana),
]
PEANUTS_PATH = "igawa6/peanuts-native/HEAD/peanuts-docs/players/supported-games.md"
GAMES_LIST_PATH = "codm2000/Dual-Screen-Games/HEAD/README.md"


def fetch_dual_screen(fetch_text):
    options = []
    for name, path, parse in SOURCES:
        found = parse(fetch_text(path if path.startswith("https://") else RAW_URL + path))
        assert found, "no games parsed for " + name + ": its list format changed"
        print(f"dual-screen {name}: {len(found)} games")
        options += found
    peanuts = parse_peanuts(fetch_text(RAW_URL + PEANUTS_PATH), [found for found in options if found["app"] == "Eden Duo"])
    assert peanuts, "no games parsed for Peanuts Native: its list format changed"
    print(f"dual-screen Peanuts Native: {len(peanuts)} games")
    options += peanuts
    games_list = fetch_text(RAW_URL + GAMES_LIST_PATH)
    screens = parse_games_list(games_list)
    assert screens, "no games parsed for the Dual-Screen-Games list"
    return {"options": options, "screens": screens, "listed": parse_listed(games_list)}


def all_options(feed, curated):
    """Fetched and hand-listed options, one per game title."""
    listed = []
    for entry in curated["options"]:
        for title, screen in entry["games"].items():
            listed.append({"repo": entry["repo"], "app": entry.get("app", ""), "kind": entry["kind"], "title": title, "platform": entry["platform"],
                           "screen": screen, "url": "", "note": entry.get("note", ""), "site": entry.get("site", ""), "patreon": entry.get("patreon", ""),
                           "single": entry.get("single", False)})
    for fetched in feed["options"]:
        for title in curated["titles"].get(fetched["title"], [fetched["title"]]):
            listed.append({**fetched, "title": title, "hack": fetched.get("hack", False) and fetched["title"] not in curated["titles"]})
    return listed
