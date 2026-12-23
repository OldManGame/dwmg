import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from added import attach_added_dates, collect_catalog_dates

TODAY = "2027-01-05"


def game(game_id, title, repos, **extra):
    return {"id": game_id, "title": title, "platform": "pc", "repos": repos, **extra}


class AddedTest(unittest.TestCase):
    def dates(self, live, current):
        attach_added_dates(current, live, {}, TODAY, str.lower)
        return {version["title"]: version["added"] for version in current}

    def test_known_games_keep_their_date_and_new_ones_get_today(self):
        live = [game("1", "Doom", ["a/doom"], added="2026-12-20")]
        current = [game("1", "Doom", ["a/doom"]), game("2", "Quake", ["b/quake"])]
        self.assertEqual(self.dates(live, current), {"Doom": "2026-12-20", "Quake": TODAY})

    def test_new_id_or_new_title_keeps_the_date(self):
        live = [game("1", "Doom", ["a/doom"], added="2026-12-20"), game("2", "Quak", ["b/quake"], added="2026-12-21")]
        current = [game("9", "Doom", ["c/doom"]), game("2", "Quake", ["b/quake"])]
        self.assertEqual(self.dates(live, current), {"Doom": "2026-12-20", "Quake": "2026-12-21"})

    def test_new_id_and_title_together_follow_the_repo(self):
        live = [game("1", "Sonic", ["a/sonic"], added="2026-12-20")]
        self.assertEqual(self.dates(live, [game("2", "Sonic 2006", ["a/sonic"])]), {"Sonic 2006": "2026-12-20"})

    def test_a_game_split_from_one_that_stays_is_new(self):
        live = [game("1", "New Vegas", ["a/fallout"], added="2026-12-20")]
        current = [game("1", "New Vegas", ["a/fallout"]), game("2", "Fallout 3", ["a/fallout"])]
        self.assertEqual(self.dates(live, current), {"New Vegas": "2026-12-20", "Fallout 3": TODAY})

    def test_title_counts_before_id(self):
        live = [game("1", "Doom", ["a/doom"], added="2026-12-20"), game("2", "Quake", ["b/quake"], added="2026-12-28")]
        self.assertEqual(self.dates(live, [game("1", "Quake", ["b/quake"])]), {"Quake": "2026-12-28"})

    def test_earliest_catalog_date_wins(self):
        feeds = {"recompa_ports": [{"added_at": "2026-11-22T13:40:15Z", "forks": [{"repo": "A/Doom"}]}],
                 "quiver_apps": [{"projectId": "p", "addedAt": 1794861960512}], "quiver_projects": {"p": {"repository": "a/doom"}}}
        self.assertEqual(collect_catalog_dates(feeds), {"a/doom": "2026-11-16"})


if __name__ == "__main__":
    unittest.main()
