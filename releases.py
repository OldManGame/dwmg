"""Daily GitHub check of every indexed repo: does it still exist, and which recent release has an Android APK."""
import json
import subprocess
from datetime import date
from pathlib import Path

CACHE_PATH = Path(__file__).parent / "data" / "cache" / "releases.json"
BATCH_SIZE = 40
RELEASES_CHECKED = 5
ATTEMPTS = 3
FIELDS = (f"releases(first: {RELEASES_CHECKED}, orderBy: {{field: CREATED_AT, direction: DESC}}) "
          "{ nodes { tagName publishedAt isDraft releaseAssets(first: 100) { nodes { name } } } }")


def newest_apk(releases):
    for release in releases:
        names = [asset["name"].lower() for asset in release["releaseAssets"]["nodes"]]
        if not release["isDraft"] and any(name.endswith(".apk") for name in names):
            return {"tag": release["tagName"], "date": release["publishedAt"][:10]}
    return None


def read_reply(repos, reply):
    """Repo -> {"apk": ..} or {"dead": True}. A repo GitHub failed to answer for is left out, so its last known state is kept."""
    missing = {error["path"][0] for error in reply.get("errors", []) if error.get("type") == "NOT_FOUND"}
    found = {}
    for index, repo in enumerate(repos):
        info = (reply.get("data") or {}).get(f"r{index}")
        if info:
            apk = newest_apk(info["releases"]["nodes"])
            found[repo] = {"apk": apk} if apk else {}
        elif f"r{index}" in missing:
            found[repo] = {"dead": True}
    return found


def fetch_batch(gh, repos):
    lookups = []
    for index, repo in enumerate(repos):
        owner, name = repo.split("/", 1)
        lookups.append(f"r{index}: repository(owner: {json.dumps(owner)}, name: {json.dumps(name)}) {{ {FIELDS} }}")
    query = "query { " + " ".join(lookups) + " }"
    for _ in range(ATTEMPTS):
        result = subprocess.run([gh, "api", "graphql", "-f", "query=" + query], capture_output=True, text=True, encoding="utf-8")
        try:
            found = read_reply(repos, json.loads(result.stdout))
        except json.JSONDecodeError:
            continue
        if found:
            return found
    return {}


def check_releases(repos, gh, offline=False):
    cache = json.loads(CACHE_PATH.read_text(encoding="utf-8")) if CACHE_PATH.exists() else {"repos": {}}
    known = cache["repos"]
    today = date.today().isoformat()
    due = [] if offline else sorted(repo for repo in repos if known.get(repo, {}).get("checked") != today)
    answered = 0
    for start in range(0, len(due), BATCH_SIZE):
        found = fetch_batch(gh, due[start:start + BATCH_SIZE])
        answered += len(found)
        known.update({repo: {**state, "checked": today} for repo, state in found.items()})
    if due:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps(cache), encoding="utf-8")
    states = [known.get(repo, {}) for repo in repos]
    print(f"releases: checked {len(due)}, unanswered {len(due) - answered} | with an APK: {sum('apk' in state for state in states)} | missing repos: {sum('dead' in state for state in states)}")
    return known
