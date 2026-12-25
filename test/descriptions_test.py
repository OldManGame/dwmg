import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from igdb_descriptions import choose_game, comparable, shorten
from igdb_meta import link_games


def game(game_id, name, summary="A game about things.", **extra):
    return {"id": game_id, "name": name, "slug": name.lower(), "summary": summary, "game_type": 0, **extra}


def version(version_id, title, **extra):
    return {"id": version_id, "title": title, **extra}


class ShortenTest(unittest.TestCase):
    def test_short_text_is_kept_whole(self):
        self.assertEqual(shorten("A fifth main\ninstallment.  Really."), "A fifth main installment. Really.")

    def test_whole_sentences_up_to_the_limit(self):
        first, second = "First sentence about the game, which is long enough to stand alone.", "Second " + "word " * 50 + "end."
        self.assertEqual(shorten(first + " " + second), first)

    def test_a_tiny_first_sentence_or_an_abbreviation_does_not_end_it(self):
        tiny = shorten("Tomba! " + "Swing through the trees " * 20 + "today.")
        self.assertTrue(tiny.startswith("Tomba! Swing") and tiny.endswith("…") and len(tiny) <= 240)
        bros = shorten("New Super Mario Bros. U is a platformer for up to five players at once on one screen. " + "It has many worlds " * 20 + "too.")
        self.assertEqual(bros, "New Super Mario Bros. U is a platformer for up to five players at once on one screen.")


class ChooseTest(unittest.TestCase):
    def test_wrong_name_is_left_out_unless_linked_by_hand(self):
        games = {1: game(1, "Resident Evil 6")}
        card = [version("a", "Resident Evil HD Remaster")]
        self.assertIsNone(choose_game(card, {"a": 1}, games, {}))
        self.assertEqual(choose_game(card, {"a": 1}, games, {"a": 1})["id"], 1)

    def test_numerals_and_alternative_names_count_as_the_same_name(self):
        self.assertEqual(comparable("The Legend of Zelda II"), comparable("Legend of Zelda 2"))
        games = {1: game(1, "Probotector", alternative_names=[{"name": "Contra"}])}
        self.assertEqual(choose_game([version("a", "Contra")], {"a": 1}, games, {})["id"], 1)

    def test_a_port_uses_the_original(self):
        games = {1: game(1, "FIFA Street 2", "PSP port of FIFA Street 2.", game_type=11, parent_game=2), 2: game(2, "FIFA Street 2", "Street football.")}
        self.assertEqual(choose_game([version("a", "FIFA Street 2")], {"a": 1}, games, {})["summary"], "Street football.")

    def test_a_card_prefers_the_earliest_main_game(self):
        games = {1: game(1, "Doom", first_release_date=1463000000), 2: game(2, "Doom", first_release_date=755000000)}
        self.assertEqual(choose_game([version("a", "Doom"), version("b", "Doom")], {"a": 1, "b": 2}, games, {})["id"], 2)

    def test_a_card_prefers_the_main_game_and_skips_rom_hacks(self):
        games = {1: game(1, "Star Fox", game_type=8), 2: game(2, "Star Fox")}
        card = [version("a", "Star Fox"), version("b", "Star Fox")]
        self.assertEqual(choose_game(card, {"a": 1, "b": 2}, games, {})["id"], 2)
        self.assertIsNone(choose_game([version("a", "Star Fox", romHack=True)], {"a": 1}, games, {}))


class LinkTest(unittest.TestCase):
    def test_lookup_matches_fill_gaps_and_hand_decisions_win(self):
        art = {"art": "https://images.igdb.com/igdb/image/upload/t_cover_big/abc.jpg"}
        versions = [version("cover", "A", **art), version("gap", "B"), version("decided", "C", **art), version("none", "D", **art)]
        matches = {"cover": {"igdb_id": 9, "image_id": "x", "status": "auto"}, "gap": {"igdb_id": 2, "image_id": "y", "status": "auto"},
                   "decided": {"igdb_id": 3, "image_id": "z", "status": "decided"}, "none": {"image_id": None, "status": "decided"}}
        self.assertEqual(link_games(versions, {"cover": 1, "decided": 8, "none": 7}, matches), {"cover": 1, "gap": 2, "decided": 3})
        corrected = {"cover": {"igdb_id": 4, "image_id": "w", "status": "corrected"}}
        self.assertEqual(link_games(versions[:1], {"cover": 1}, corrected), {"cover": 4})


if __name__ == "__main__":
    unittest.main()
