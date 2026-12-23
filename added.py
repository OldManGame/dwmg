"""When each game was added to DWMG. The live site is the record: a build carries its dates forward and stamps games it does not list."""
import json
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

LIVE_DATA_URL = "https://oldmangame.github.io/dwmg/data.js"
CACHE_PATH = Path(__file__).parent / "data" / "cache" / "live_games.json"
LAUNCH_DATE = "2026-12-17"  # for games listed before dates were recorded (2026-12-23)


def read_live_games(offline=False):
    """The live site's games. A failed download stops the build: without the record every game would look new."""
    if offline and CACHE_PATH.exists():
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    with urllib.request.urlopen(LIVE_DATA_URL, timeout=60) as reply:
        text = reply.read().decode("utf-8")
    versions = json.loads(text[text.index("{"):text.rindex("}") + 1])["gameVersions"]
    games = [{"id": version["id"], "title": version["title"], "platform": version["platform"], "repos": version["repos"],
              "added": version.get("added", LAUNCH_DATE)} for version in versions]
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(games), encoding="utf-8")
    return games


def collect_catalog_dates(feeds):
    """Repo -> the day Recompa or Quiver first listed it. Only orders games that share a DWMG date."""
    dates = {}

    def add(repo, day):
        dates[repo.lower()] = min(day, dates.get(repo.lower(), day))

    for port in feeds["recompa_ports"]:
        for fork in port["forks"]:
            if port.get("added_at"):
                add(fork["repo"], port["added_at"][:10])
    for app in feeds["quiver_apps"]:
        project = feeds["quiver_projects"].get(app["projectId"])
        if project and project.get("repository") and app.get("addedAt"):
            add(project["repository"], datetime.fromtimestamp(app["addedAt"] / 1000, timezone.utc).date().isoformat())
    return dates


def attach_added_dates(game_versions, live_games, catalog_dates, today, normalize_title):
    """A game keeps its date through a new id or title. A live game gone under both was renamed: its date goes to the games that took over its repos."""
    def key(game):
        return normalize_title(game["title"]), game["platform"]

    current_ids = {version["id"] for version in game_versions}
    current_keys = {key(version) for version in game_versions}
    by_id = {game["id"]: game["added"] for game in live_games}
    by_key, by_repo = {}, {}
    for game in live_games:
        by_key[key(game)] = min(game["added"], by_key.get(key(game), game["added"]))
        if game["id"] not in current_ids and key(game) not in current_keys:
            for repo in game["repos"]:
                by_repo[repo] = min(game["added"], by_repo.get(repo, game["added"]))
    for version in game_versions:
        inherited = [by_repo[repo] for repo in version["repos"] if repo in by_repo]
        version["added"] = by_key.get(key(version)) or by_id.get(version["id"]) or min(inherited, default=today)
        listed = [catalog_dates[repo] for repo in version["repos"] if repo in catalog_dates]
        if listed:
            version["catalogDate"] = min(listed)
    print("added dates:", sum(version["added"] == today for version in game_versions), "of", len(game_versions), "games are new today")
