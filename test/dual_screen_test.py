import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from build import apply_dual_screen_list, attach_options
from dual_screen import all_options, parse_eden_duo, parse_emulnk, parse_gba_ds, parse_gba_duo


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

    def test_emulnk_ignores_overlay_only_games(self):
        index = ('{"games":[{"name":"MH4U","console":"3DS","themes":[{"type":"overlay","description":"x"}]},'
                 '{"name":"Wind Waker","console":"GCN","themes":[{"type":"theme","description":"minimap"}]}]}')
        self.assertEqual([(found["title"], found["platform"]) for found in parse_emulnk(index)], [("Wind Waker", "gc")])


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


if __name__ == "__main__":
    unittest.main()
