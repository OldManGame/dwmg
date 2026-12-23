import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from build import apply_multi_game_repos, assign_ids
from compat import collect_reports, compact_reports, device_key, load_projects
from releases import read_reply


def release(tag, *names, draft=False):
    return {"tagName": tag, "publishedAt": "2026-12-18T12:00:00Z", "isDraft": draft, "releaseAssets": {"nodes": [{"name": name} for name in names]}}


def report(device, great, playable, broken, last_at, tag=None):
    return {"device": device, "great": great, "playable": playable, "broken": broken, "last_at": last_at, **({"last_tag": tag} if tag else {})}


class ReleaseTest(unittest.TestCase):
    def test_newest_apk_missing_repo_and_failed_lookup(self):
        reply = {"data": {"r0": {"releases": {"nodes": [release("v3", "game.zip"), release("v2", "Game.APK")]}}, "r1": None, "r2": None, "r3": {"releases": {"nodes": []}}},
                 "errors": [{"type": "NOT_FOUND", "path": ["r1"]}, {"type": "SERVICE_UNAVAILABLE", "path": ["r2"]}]}
        found = read_reply(["a/a", "b/b", "c/c", "d/d"], reply)
        self.assertEqual(found, {"a/a": {"apk": {"tag": "v2", "date": "2026-12-18"}}, "b/b": {"dead": True}, "d/d": {}})


class MultiGameTest(unittest.TestCase):
    def test_repo_joins_existing_card_and_creates_missing_ones(self):
        versions = [{"title": "Dragon Age: Origins", "platform": "x360", "repos": ["a/duo"]}, {"title": "Dragon Age: Origins", "platform": "x360", "repos": ["b/multi"]}]
        override = {"type": "games", "repo": 1, "platform": "x360", "app": "Multi", "games": ["Dragon Age: Origins", "Mass Effect"]}
        multi_game = apply_multi_game_repos(versions, [override], {1: ["b/multi"]})
        self.assertEqual([(version["title"], version["repos"]) for version in versions], [("Dragon Age: Origins", ["a/duo", "b/multi"]), ("Mass Effect", ["b/multi"])])
        self.assertEqual(multi_game, {"b/multi": {"games": 2, "app": "Multi"}})
        assign_ids(versions, [], {"a/duo": {"id": 5}, "b/multi": {"id": 1}}, multi_game)
        self.assertEqual([version["id"] for version in versions], ["5", "g-mass-effect-x360"])

    def test_a_game_can_name_its_own_platform(self):
        versions = [{"title": "Sonic Classics", "platform": "pc", "repos": ["a/classics"]}, {"title": "Sonic 3 & Knuckles", "platform": "genesis", "repos": ["b/air"]}]
        override = {"type": "games", "repo": 1, "platform": "pc", "games": ["Sonic CD", {"title": "Sonic 3 & Knuckles", "platform": "genesis"}]}
        apply_multi_game_repos(versions, [override], {1: ["a/classics"]})
        self.assertEqual([(version["title"], version["platform"], version["repos"]) for version in versions],
                         [("Sonic 3 & Knuckles", "genesis", ["a/classics", "b/air"]), ("Sonic CD", "pc", ["a/classics"])])


class ReportTest(unittest.TestCase):
    def test_spellings_merge_and_latest_report_wins(self):
        ports = [{"forks": [{"repo": "A/B", "reports": [report("AYN Thor", 2, 1, 0, "2026-11-01T00:00:00Z", "v1"), report("AYN Thor Max", 0, 0, 1, "2026-12-01T00:00:00Z", "v2"),
                                                        report("Moorechip Retroid Pocket 6", 4, 0, 0, "2026-11-01T00:00:00Z")]}]}]
        labels, picker, reports = collect_reports(ports)
        self.assertEqual((labels["aynthor"], labels["retroidpocket6"], picker), ("AYN Thor", "Retroid Pocket 6", []))
        summary = compact_reports(reports["a/b"], {"aynthor": 0, "retroidpocket6": 1}, "v2")
        self.assertEqual(summary, {"all": [7, 1], "by": {"0": [3, 1, "2026-12-01", 1], "1": [4, 0, "2026-11-01"]}})

    def test_project_repos_are_lowercase(self):
        self.assertTrue(all(repo == repo.lower() for repo in load_projects()))
        self.assertEqual(device_key("AYN Odin2 Portal"), "aynodin2portal")


if __name__ == "__main__":
    unittest.main()
