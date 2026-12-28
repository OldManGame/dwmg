import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from build import apply_dual_screen_list, attach_options, find_new_dual_screen, option_keys
from dual_screen import all_options, merge_decisions, parse_listed, parse_banana, parse_eden_duo, parse_emulnk, parse_gba_ds, parse_gba_duo, parse_md_companion, parse_peanuts, parse_pixel_navigator, parse_pocket_native, parse_pokedaisy


class ParserTest(unittest.TestCase):
    def test_eden_duo_row_with_note_and_features(self):
        readme = ("| 4 | [Mario Kart 8 Deluxe](#mario-kart-8-deluxe) (also with CTGP-DX) | `0100152000022000` | 4.0.1, 3.0.3 | x | |\n"
                  "\n## Mario Kart 8 Deluxe\n\n- **Track map** with racers.\n- **Items:** two slots.\n\n## Other\n\n- **Not this**\n")
        [found] = parse_eden_duo(readme)
        self.assertEqual((found["title"], found["platform"], found["screen"]), ("Mario Kart 8 Deluxe", "switch", "Track map, Items"))
        self.assertEqual(found["note"], "Needs game version 4.0.1, 3.0.3")

    def test_gba_duo_platform_from_game_code(self):
        row = "| [`a`](a) | Oracle of Ages | `CGB-AZ8E` | Items, Map | 1.0 | |\n| [`b`](b) | Metroid Fusion (menu) | `AMTE` | Map | 1.0 | |"
        self.assertEqual([(found["title"], found["platform"]) for found in parse_gba_duo(row)], [("Oracle of Ages", "gbc"), ("Metroid Fusion", "gba")])

    def test_gba_ds_skips_header_and_regional_names(self):
        table = "| Game | Codes | Second screen | Hacks |\n|---|---|---|---|\n| Golden Sun (Ougon no Taiyou in Japan) | `AGSE` | the map | |"
        self.assertEqual([found["title"] for found in parse_gba_ds(table)], ["Golden Sun"])

    def test_md_companion_panel_text_and_preliminary_note(self):
        document = ("# Supported Games\n\n## Enhanced\n\n| Game | Extras | Widescreen |\n| --- | --- | :---: |\n"
                    "| Buster’s Treasure | • Use the right stick to fire.<br>• **Map** the level.<br>• **Tweaks:** lives.<br>US version only. | Yes |\n"
                    "| Greendog | • Spot water. No second-screen pages. | Yes |\n| Tweaked | • **Tweaks:** lives. | Yes |\n\n## New in 0.71\n\n| Game | Extras | Widescreen |\n| --- | --- | :---: |\n"
                    "| Vectorman | • Tap the map. | Yes |\n")
        self.assertEqual([(found["title"], found["platform"], found["screen"], found["note"]) for found in parse_md_companion(document)], [
            ("Buster's Treasure", "genesis", "Map the level.", ""), ("Vectorman", "genesis", "Tap the map.", "Preliminary")])

    def test_emulnk_ignores_overlay_only_games(self):
        index = ('{"games":[{"name":"MH4U","console":"3DS","themes":[{"type":"overlay","description":"x"}]},'
                 '{"name":"Wind Waker","console":"GCN","themes":[{"type":"theme","description":"minimap"}]}]}')
        self.assertEqual([(found["title"], found["platform"]) for found in parse_emulnk(index)], [("Wind Waker", "gc")])


class NativePortTest(unittest.TestCase):
    def test_peanuts_takes_companion_text_from_eden_duo(self):
        readme = ("| Metroid Dread | `010093801237C000` | 2.1.0 | Yes | |\n| Bayonetta | `010076F0049A2000` | 1.1 | No |  |\n")
        dread, bayonetta = parse_peanuts(readme, [{"title_id": "010093801237C000", "screen": "Area map"}])
        self.assertEqual((dread["kind"], dread["screen"], dread["single"]), ("port", "Area map", False))
        self.assertEqual((bayonetta["screen"], bayonetta["single"]), ("", True))

    def test_banana_platform_edition_suffix_and_status(self):
        readme = ("| [Super Mario Odyssey - Nintendo Switch 2 Edition](dm/games/0400000000010000/README.md) | 1.4.1 | Experimental |  |\n"
                  "| [DRAGON BALL FighterZ](dm/games/0100A250097F0000/README.md) | 1.33 | Supported |\n")
        self.assertEqual([(found["title"], found["platform"], found["note"]) for found in parse_banana(readme)], [
            ("Super Mario Odyssey", "switch2", "Experimental. Needs game version 1.4.1"), ("DRAGON BALL FighterZ", "switch", "Needs game version 1.33")])


class PocketAndPokeDaisyTest(unittest.TestCase):
    def test_pocket_native_skips_broken_games(self):
        document = ("| Status | Means |\n|---|---|\n| **Broken** | Crashes |\n\n## Games\n\n| Game | Status | Tried on | Notes |\n|---|---|---|---|\n"
                    "| Mario Kart 7 | Playable | R36S | |\n| Bad Game | Broken | PC | |\n")
        [found] = parse_pocket_native(document)
        self.assertEqual((found["title"], found["platform"], found["note"], found["single"]), ("Mario Kart 7", "3ds", "Reported: playable", True))

    def test_pokedaisy_systems_titles_and_hacks(self):
        readme = ("| Game | Version | Party | Bag | Battle |\n| --- | --- | :---: | :---: | :---: |\n| Red / Blue (GB) | USA | ✅ | ✅ | ◐ |\n"
                  "| Unbound | 2.1.1 | ✅ | — | ◐ |\n| Shin Pokémon Red (GB) | 1.25 | ✅ | ✅ | — |\n| X / Y (3DS, Android + computers) | USA | ✅ | ✅ | ◐ |\n"
                  "| FireRed / Emerald, randomized | UPR | ✅ | ✅ | ✅ |\n")
        curated = {"options": [], "titles": {"Pokémon Red / Blue": ["Pokémon Red", "Pokémon Blue"], "Pokémon X / Y": ["Pokémon X", "Pokémon Y"]}}
        found = all_options({"options": parse_pokedaisy(readme)}, curated)
        self.assertEqual([(entry["title"], entry["platform"], entry["hack"]) for entry in found], [
            ("Pokémon Red", "gb", False), ("Pokémon Blue", "gb", False), ("Pokémon Unbound", "gba", True), ("Shin Pokémon Red", "gb", True),
            ("Pokémon X", "3ds", False), ("Pokémon Y", "3ds", False)])
        self.assertEqual(found[2]["screen"], "Party, Battle")


class PixelNavigatorTest(unittest.TestCase):
    TABLE = ("Pack source:\n\n| Game ID | Game | Family | System | Declared version | Tracking route | Pack shards |\n| --- | --- | --- | --- | --- | --- | --- |\n"
             "| zelda_oracle_of_ages | Oracle of Ages | The Legend of Zelda | game_boy | USA | LIVE | 1 |\n"
             "| zelda_a_link_to_the_past_gba | A Link to the Past GBA | The Legend of Zelda | game_boy_advance | USA /\nDefinitive | LIVE | 1 |\n"
             "| some_game | Some Game | Some | game_boy | v1 | LAUNCH_ONLY | 0 |\n\nMore text\n")

    def test_broken_row_is_joined_and_launch_only_skipped(self):
        found = parse_pixel_navigator(self.TABLE)
        self.assertEqual([(entry["title"], entry["note"]) for entry in found],
                         [("Oracle of Ages", "Made for game version USA"), ("A Link to the Past", "Made for game version USA / Definitive")])

    def test_joins_existing_games_by_family_and_either_game_boy(self):
        ages, past = parse_pixel_navigator(self.TABLE)
        self.assertIn(("legend of zelda oracle of ages", "gbc"), option_keys(ages))
        versions = [{"title": "The Legend of Zelda: Oracle of Ages", "platform": "gbc", "repos": ["a/b"]}]
        attach_options(versions, [ages, past])
        self.assertEqual([(version["title"], version["platform"]) for version in versions],
                         [("The Legend of Zelda: Oracle of Ages", "gbc"), ("A Link to the Past", "gba")])


class AttachTest(unittest.TestCase):
    def option(self, title, repo="igawa6/eden-duo"):
        return {"repo": repo, "app": "Eden Duo", "kind": "emulator", "title": title, "platform": "switch", "screen": "", "url": "", "note": ""}

    def test_joins_existing_game_creates_missing_and_lists_a_repo_once(self):
        versions = [{"title": "Metroid Dread", "platform": "switch", "repos": ["a/b"]}]
        attach_options(versions, [self.option("Metroid Dread"), self.option("Metroid Dread"), self.option("Hades II")])
        self.assertEqual([(version["title"], len(version["repos"]), len(version["options"])) for version in versions], [("Metroid Dread", 1, 1), ("Hades II", 0, 1)])
        self.assertEqual(versions[1]["id"], "g-hades-2-switch")

    def test_combined_titles_are_split(self):
        feed = {"options": [self.option("A and B")]}
        self.assertEqual([found["title"] for found in all_options(feed, {"options": [], "titles": {"A and B": ["A", "B"]}})], ["A", "B"])

    def test_tools_leave_the_game_list_unless_another_catalog_has_them(self):
        claims = {"x/tool": {"gaft"}, "igawa6/eden-duo": {"gaft"}, "y/both": {"gaft", "recompa_apk"}}
        apply_dual_screen_list(claims, {}, {"ports": [], "tools": ["x/tool", "y/both"]}, [self.option("Hades II")])
        self.assertEqual(set(claims), {"y/both"})


class ReviewQueueTest(unittest.TestCase):
    def test_listed_repos_from_both_tables(self):
        readme = ("| [New Port 🤖](https://github.com/A/Port) | Some Game | Map. |\n| [Helper](https://github.com/B/Helper) | Shows guides. |\n"
                  "| [X](https://github.com/igawa6/eden-duo-companions) | Y | Z |")
        self.assertEqual(parse_listed(readme), {"a/port": {"app": "New Port", "title": "Some Game", "text": "Map."},
                                                "b/helper": {"app": "Helper", "title": "", "text": "Shows guides."}})

    def test_only_unidentified_repos_are_new(self):
        gaft = [{"project": "https://github.com/" + repo, "title": repo, "category": "companion"} for repo in ("n/new", "k/known", "o/other")]
        feeds = {"gaft_projects": gaft, "dual_screen": {"listed": {"a/port": {"app": "P", "title": "G", "text": ""}, "o/other": {"app": "O", "title": "", "text": ""}}}}
        claims = {"n/new": {"gaft"}, "k/known": {"gaft"}, "o/other": {"gaft", "recompa_apk"}}
        found = find_new_dual_screen(feeds, claims, {"o/other": [("recompa", "Other", "pc")]}, {"listed": {"k/known"}})
        self.assertEqual([(item["repo"], item["source"]) for item in found], [("a/port", "Dual-Screen-Games: game"), ("n/new", "GAFT: companion")])

    def test_decisions_join_the_hand_list(self):
        decisions = {"a/a": {"kind": "tool"}, "b/b": {"kind": "port", "games": {"pc": ["One"]}}, "c/c": {"kind": "companion", "games": {"gb": ["One"], "gba": ["Two", "Three"]}}}
        merged = merge_decisions({"tools": [], "ports": [], "options": [], "decisions": decisions})
        self.assertEqual((merged["tools"], merged["ports"][0]["title"], [(entry["platform"], list(entry["games"])) for entry in merged["options"]]),
                         (["a/a"], "One", [("gb", ["One"]), ("gba", ["Two", "Three"])]))


if __name__ == "__main__":
    unittest.main()
