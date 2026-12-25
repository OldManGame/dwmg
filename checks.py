"""Checks the matches and cards after igdb_lookup.py and writes data/match_checks.json.

`--issue` then brings the "Match review" GitHub issue up to date from that file (needs gh and GH_TOKEN in the workflow).
Counts only are printed: workflow logs are public.
"""
import json
import re
import subprocess
import sys
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))  # python -I leaves the script folder off the path
import igdb_lookup  # noqa: E402
from build import collect_title_claims, find_gh, load_feeds, load_overrides, normalize_title, only_pixel_navigator, titles_overlap  # noqa: E402

ROOT = igdb_lookup.ROOT
CHECKS_PATH = ROOT / "data" / "match_checks.json"
SAME_SPELLING = 0.85
ISSUE_TITLE = "Match review"
ISSUE_AUTHOR = "github-actions[bot]"  # anyone can open an issue with our title; gh finds nothing for "app/github-actions"
ITEMS_MARKER = re.compile(r"<!-- items: (\[.*?\]) -->")
SECTION_LIMIT = 75
BODY_LIMIT = 65000
CANDIDATE_FIELDS = ("id", "name", "slug", "year", "image_id", "platforms")


def sequel_numbers(title):
    """Standalone numbers that tell games apart: not the 64 of "n64", a year, or the "1" some add to a first game."""
    return [word for word in title.split() if word.isdigit() and word != "1" and not re.fullmatch(r"(19|20)\d\d", word)]


def same_title(card_title, source_title):
    """One title within the other, or a near-identical spelling; a different sequel number is never the same game."""
    card, source = normalize_title(card_title), normalize_title(source_title)
    if sequel_numbers(card) != sequel_numbers(source):
        return False
    return titles_overlap(card, source) or SequenceMatcher(None, card.replace(" ", ""), source.replace(" ", "")).ratio() >= SAME_SPELLING


def card_repo_ids(version, repo_ids):
    ids = {repo_ids.get(repo.lower(), {}).get("id"): repo for repo in version["repos"]}
    ids.pop(None, None)
    return ids


def find_duplicates(versions, linked, repo_ids, dismissed):
    """The same IGDB game and system on two cards. Each card stands for itself with its lowest repo id, so a new fork does not reopen a dismissal."""
    groups = defaultdict(list)
    for version in versions:
        if version["id"] in linked and card_repo_ids(version, repo_ids):
            groups[(linked[version["id"]]["id"], version["platform"])].append(version)
    duplicates = []
    for (game_id, platform), cards in sorted(groups.items()):
        anchors = sorted(min(card_repo_ids(card, repo_ids)) for card in cards)
        if len(cards) > 1 and frozenset(anchors) not in dismissed:
            duplicates.append({
                "game": linked[cards[0]["id"]]["name"], "platform": platform, "repos": anchors,
                "cards": [{"id": card["id"], "title": card["title"], "repos": card["repos"]} for card in cards],
            })
    return duplicates


def find_mixed(versions, linked, claims_by_id, repo_ids, records, dismissed):
    """Cards with a repo that every source gives another game's title."""
    mixed = []
    for version in versions:
        game = linked.get(version["id"])
        known_names = {igdb_lookup.comparable(name) for name in [game["name"], *game.get("alt", [])]} if game else set()
        others = {}
        for repo_id, repo in card_repo_ids(version, repo_ids).items():
            titles = sorted(claims_by_id.get(repo_id, set()))
            if not titles or records.get(repo, {}).get("games"):
                continue
            if not any(same_title(version["title"], title) or igdb_lookup.comparable(title) in known_names for title in titles):
                others[repo_id] = {"repo": repo, "titles": titles[:3]}
        if others and frozenset(others) not in dismissed:
            mixed.append({"id": version["id"], "title": version["title"], "platform": version["platform"],
                          "repos": sorted(others), "others": [others[repo_id] for repo_id in sorted(others)]})
    return mixed


def slim(game):
    return {field: game[field] for field in CANDIDATE_FIELDS} if game else None


def build_checks(web_data, queue, matches, claims_by_id, repo_ids, overrides):
    versions = [version for version in web_data["gameVersions"] if not version.get("romHack") and not only_pixel_navigator(version)]
    by_id = {version["id"]: version for version in versions}
    items = {item["id"]: item for item in queue if item["id"] in by_id}
    linked = {}
    for version_id, item in items.items():
        game = next((candidate for candidate in item["candidates"] if candidate["id"] == item["linked"]), None)
        if game:
            linked[version_id] = game

    def about(version_id, extra):
        item = items[version_id]
        return {"id": version_id, "title": item["title"], "platform": item["platform"], "repos": item["repos"], "current": item["current"],
                "linked": slim(linked.get(version_id)), "candidates": [slim(candidate) for candidate in item["candidates"]], **extra}

    questions = [about(version_id, {"reason": item["question"]}) for version_id, item in items.items() if item["question"]]
    corrections = [about(version_id, {"was": match.get("replaced_name")}) for version_id, match in matches.items()
                   if match.get("status") == "corrected" and version_id in items]
    dismissed = {frozenset(override["repos"]) for override in overrides if override["type"] == "dismiss" and "repos" in override}
    by_title = lambda item: (item["title"].lower(), item["id"])
    return {
        "corrections": sorted(corrections, key=by_title),
        "questions": sorted(questions, key=by_title),
        "duplicates": find_duplicates(versions, linked, repo_ids, dismissed),
        "mixed": find_mixed(versions, linked, claims_by_id, repo_ids, web_data["repos"], dismissed),
    }


def collect_claimed_titles(repo_ids):
    """Repo id -> the titles the catalogs give it, under any name it has had."""
    data_dir = sorted((ROOT / "data" / "raw").iterdir())[-1]
    claims, _groups = collect_title_claims(load_feeds(data_dir), set(repo_ids))
    claims_by_id = defaultdict(set)
    for repo, claims_of_repo in claims.items():
        if "id" in repo_ids[repo]:
            claims_by_id[repo_ids[repo]["id"]] |= {title for _source, title, _platform in claims_of_repo if normalize_title(title)}
    return claims_by_id


def item_keys(checks):
    keys = [f"question:{item['id']}" for item in checks["questions"]]
    keys += [f"correction:{item['id']}:{item['linked']['id']}" for item in checks["corrections"]]
    for kind in ("duplicates", "mixed"):
        keys += [kind + ":" + "-".join(map(str, item["repos"])) for item in checks[kind]]
    return keys


def plain(text):
    """Feed and IGDB titles are untrusted: no mentions, no issue links, no markup."""
    return re.sub(r"([\\`*_\[\]<>#|~])", r"\\\1", str(text)).replace("@", "@\u200b")


def game_link(game):
    if not game:
        return "no link"
    year = f" ({game['year']})" if game["year"] else ""
    return f"[{plain(game['name'])}{year}](https://www.igdb.com/games/{game['slug']})"


def card_name(item):
    return f"**{plain(item['title'])}** ({item['platform']})"


def section(heading, lines):
    if not lines:
        return []
    more = [f"- and {len(lines) - SECTION_LIMIT} more"] if len(lines) > SECTION_LIMIT else []
    return ["", f"## {heading} ({len(lines)})", *lines[:SECTION_LIMIT], *more]


def needs_owner(checks):
    return bool(checks["questions"] or checks["duplicates"] or checks["mixed"])


def issue_body(checks):
    lines = [f"<!-- items: {json.dumps(item_keys(checks))} -->",
             "Updated by the daily build. Answer in the review tool's **Checks** tab (`python -I review.py`)." if needs_owner(checks) else "Nothing needs a decision."]
    lines += section("Which game is this?", [f"- {card_name(item)}: {item['reason']}. Now {game_link(item['linked'])}" for item in checks["questions"]])
    lines += section("Possible duplicate cards", [
        f"- {plain(item['game'])} ({item['platform']}): " + " and ".join(f"{plain(card['title'])} (`{'`, `'.join(card['repos'][:3])}`)" for card in item["cards"])
        for item in checks["duplicates"]])
    lines += section("Possibly mixed cards", [
        f"- {card_name(item)}: " + "; ".join(f"`{other['repo']}` is called {plain(', '.join(other['titles']))}" for other in item["others"])
        for item in checks["mixed"]])
    lines += section("Corrected automatically", [f"- {card_name(item)}: {plain(item['was'] or 'another game')} -> {game_link(item['linked'])}" for item in checks["corrections"]])
    return "\n".join(lines)[:BODY_LIMIT]


def new_keys(checks, old_body):
    found = ITEMS_MARKER.search(old_body or "")
    known = set(json.loads(found.group(1))) if found else set()
    return [key for key in item_keys(checks) if key not in known]


def run_gh(arguments, text=None):
    return subprocess.run([find_gh(), *arguments], input=text, capture_output=True, text=True, encoding="utf-8", check=True, cwd=ROOT).stdout


def sync_issue(checks, gh=run_gh):
    """One issue: rewritten every run, a comment only for new items, open only while something needs a decision."""
    listed = gh(["issue", "list", "--state", "all", "--author", ISSUE_AUTHOR, "--limit", "100", "--json", "number,title,state,body"])
    issue = next((found for found in json.loads(listed) if found["title"] == ISSUE_TITLE), None)
    new = new_keys(checks, issue["body"] if issue else "")
    body = issue_body(checks)
    if not issue:
        if not item_keys(checks):
            return
        url = gh(["issue", "create", "--title", ISSUE_TITLE, "--body-file", "-"], body).strip()
        if not needs_owner(checks):
            gh(["issue", "close", url])
        return
    number = str(issue["number"])
    gh(["issue", "edit", number, "--body-file", "-"], body)
    if needs_owner(checks) and issue["state"] == "CLOSED":
        gh(["issue", "reopen", number])
    if new:
        gh(["issue", "comment", number, "--body-file", "-"], f"{len(new)} new item(s), see the list above.")
    if not needs_owner(checks) and issue["state"] == "OPEN":
        gh(["issue", "close", number])


def main():
    if "--issue" in sys.argv:
        sync_issue(json.loads(CHECKS_PATH.read_text(encoding="utf-8")))
        print("issue up to date")
        return
    web_data = igdb_lookup.load_web_data()
    repo_ids = json.loads((ROOT / "data" / "repo_ids.json").read_text(encoding="utf-8"))
    queue = json.loads(igdb_lookup.QUEUE_PATH.read_text(encoding="utf-8"))
    matches = json.loads(igdb_lookup.MATCHES_PATH.read_text(encoding="utf-8"))
    checks = build_checks(web_data, queue, matches, collect_claimed_titles(repo_ids), repo_ids, load_overrides())
    CHECKS_PATH.write_text(json.dumps(checks, ensure_ascii=False, indent=1), encoding="utf-8")
    print("match checks:", {kind: len(items) for kind, items in checks.items()})


if __name__ == "__main__":
    main()
