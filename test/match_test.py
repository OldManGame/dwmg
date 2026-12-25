import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import build
from igdb_lookup import OTHER_NAME, SEVERAL_FIT, SYSTEMS, decide_version, feed_image, match_version, versions_needing_lookup


def game(game_id, name, *systems, year=2000, game_type=0, alt=()):
    return {"id": game_id, "name": name, "slug": f"game-{game_id}", "year": year, "game_type": game_type, "is_edition": False,
            "image_id": f"image{game_id}", "platforms": list(systems), "systems": list(systems), "alt": list(alt)}


def match(title, platform, linked, candidates):
    status, chosen, question = match_version(title, platform, linked["image_id"] if linked else None, [linked] if linked else [], candidates)
    return status, chosen["id"] if chosen else None, question


DOOM, DOOM_2016 = game(1, "Doom", "DOS", "PS1", year=1993), game(2, "Doom", "PC", "PS4", year=2016)


class MatchTest(unittest.TestCase):
    def test_wrong_system_is_corrected(self):
        self.assertEqual(match("Doom", "ps1", DOOM_2016, [DOOM_2016, DOOM]), ("corrected", 1, None))

    def test_wrong_name_is_corrected(self):
        horizon, reimagined = game(3, "Forza Horizon", "X360"), game(4, "Forza Horizon 1: ReImagined", "PC")
        self.assertEqual(match("Forza Horizon", "x360", reimagined, [reimagined, horizon]), ("corrected", 3, None))

    def test_missing_link_is_filled_by_name_or_alternative_name_on_our_system(self):
        probotector = game(5, "Probotector", "NES", alt=("Contra",))
        self.assertEqual(match("Contra", "nes", None, [game(6, "Contra", "Arcade"), probotector]), ("auto", 5, None))

    def test_a_fitting_link_is_kept_and_same_name_games_are_asked_about(self):
        self.assertEqual(match("Doom", "ps1", DOOM, [DOOM, DOOM_2016]), ("kept", 1, None))
        raider, reboot = game(7, "Tomb Raider", "PC", year=1996), game(8, "Tomb Raider", "PC", year=2013)
        self.assertEqual(match("Tomb Raider", "pc", raider, [raider, reboot]), ("kept", 7, SEVERAL_FIT))

    def test_only_a_game_of_the_same_name_makes_a_fitting_link_doubtful(self):
        celeste, classic = game(15, "Celeste", "PC"), game(16, "Celeste Classic", "PC", alt=("Celeste",))
        self.assertEqual(match("Celeste", "pc", celeste, [celeste, classic]), ("kept", 15, None))

    def test_a_port_and_its_original_are_not_a_same_name_pair(self):
        port, original = game(17, "Sonic CD", "PC", game_type=11), game(18, "Sonic CD", "PC")
        self.assertEqual(match("Sonic CD", "pc", port, [port, original]), ("kept", 17, None))

    def test_a_linked_game_the_search_missed_still_counts_as_a_namesake(self):
        linked, other = game(19, "Mind Maze", "PC"), game(20, "MindMaze", "PC")
        self.assertEqual(match("MindMaze", "pc", linked, [other]), ("kept", 19, SEVERAL_FIT))

    def test_without_a_clear_match_the_link_stays(self):
        other = game(9, "Sonic the Hedgehog", "X360")
        self.assertEqual(match("Sonic 2006", "x360", other, [other]), ("kept", 9, OTHER_NAME))
        self.assertEqual(match("Rune", "ps2", game(10, "Rune", "PC"), []), ("kept", 10, None))
        first, second = game(11, "Prey", "PC"), game(12, "Prey", "PC", year=2017)
        self.assertEqual(match("Prey", "pc", game(13, "Prey", "X360"), [first, second]), ("kept", 13, SEVERAL_FIT))

    def test_a_missing_link_still_matches_by_name_alone(self):
        only = game(14, "Simpsons", "Arcade")
        self.assertEqual(match("Simpsons", "other", None, [only]), ("auto", 14, None))
        self.assertEqual(match("Simpsons", "gba", None, [only]), ("auto", 14, None))
        self.assertEqual(match("Simpsons", "gba", None, []), (None, None, None))

    def test_the_six_misses_keep_their_hand_decisions(self):
        misses = [("Tetris", "gb"), ("Wolfenstein 3D", "snes"), ("Prince of Persia", "dos"), ("Rune", "pc"),
                  ("The Simpsons", "arcade"), ("Final Fantasy VII", "ps1")]
        for title, platform in misses:
            system = next(iter(SYSTEMS[platform]))
            clear, by_hand = game(1, title, system), game(2, "Another name", "Arcade")
            version = {"id": "a", "title": title, "platform": platform}
            self.assertEqual(decide_version(version, {}, None, [], [clear, by_hand], {})[1], clear)
            self.assertEqual(decide_version(version, {"a": 2}, None, [], [clear, by_hand], {})[:3], ("decided", by_hand, None))
            self.assertEqual(decide_version(version, {"a": None}, None, [], [clear], {})[:2], ("none", None))

    def test_a_rom_hack_is_never_corrected_or_asked_about(self):
        hack = {"id": "a", "title": "Doom", "platform": "ps1", "romHack": True}
        self.assertEqual(decide_version(hack, {}, "image2", [DOOM_2016], [DOOM, DOOM_2016], {})[:3], ("kept", DOOM_2016, None))
        self.assertIsNone(decide_version({**hack, "platform": "pc"}, {}, "image2", [DOOM_2016], [DOOM, DOOM_2016], {})[2])


class RerunTest(unittest.TestCase):
    def version(self, image_id, **extra):
        return {"id": "a", "art": f"https://images.igdb.com/igdb/image/upload/t_cover_big/{image_id}.jpg", **extra}

    def test_a_rerun_after_a_build_starts_from_the_feed_cover_again(self):
        self.assertEqual(feed_image(self.version("new"), {"status": "corrected", "image_id": "new", "replaced": "old"}), "old")
        self.assertIsNone(feed_image(self.version("new"), {"status": "auto", "image_id": "new"}))
        self.assertEqual(feed_image(self.version("feed"), None), "feed")
        self.assertEqual(feed_image(self.version("feed"), {"status": "corrected", "image_id": "new", "replaced": "feed"}), "feed")

    def test_only_a_rom_hack_with_art_is_skipped(self):
        web = {"gameVersions": [self.version("x", romHack=True), {"id": "hack", "romHack": True}, {**self.version("y"), "id": "port"}]}
        self.assertEqual([version["id"] for version in versions_needing_lookup(web, {}, {}, set())], ["hack", "port"])


class ApplyTest(unittest.TestCase):
    def test_a_correction_replaces_igdb_art_and_auto_does_not(self):
        art = "https://images.igdb.com/igdb/image/upload/t_cover_big/old.jpg"
        versions = [{"id": "c", "art": art}, {"id": "a", "art": art}]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "matches.json"
            path.write_text(json.dumps({"c": {"image_id": "new", "status": "corrected"}, "a": {"image_id": "new", "status": "auto"}}))
            original, build.IGDB_MATCHES_PATH = build.IGDB_MATCHES_PATH, path
            try:
                build.apply_igdb_matches(versions)
            finally:
                build.IGDB_MATCHES_PATH = original
        self.assertEqual([version["art"].rsplit("/", 1)[1] for version in versions], ["new.jpg", "old.jpg"])


if __name__ == "__main__":
    unittest.main()
