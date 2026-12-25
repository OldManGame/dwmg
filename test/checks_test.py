import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from checks import ITEMS_MARKER, build_checks, issue_body, new_keys, sync_issue
from review import add_dismissal, open_checks

REPO_IDS = {"a/fun": {"id": 1}, "b/fun": {"id": 2}, "c/fun": {"id": 3}, "d/mix": {"id": 4}, "e/multi": {"id": 5}}


def candidate(game_id, name):
    return {"id": game_id, "name": name, "slug": f"game-{game_id}", "year": 2000, "image_id": "x", "platforms": ["PC"], "alt": ["Probotector"]}


def version(version_id, title, *repos, **extra):
    return {"id": version_id, "title": title, "platform": "pc", "repos": list(repos), **extra}


def queued(card, game_id, question=None):
    return {**card, "linked": game_id, "question": question, "current": None, "candidates": [candidate(game_id, card["title"])]}


def checks_for(cards, links, claims=None, overrides=(), questions=None, matches=None):
    web_data = {"gameVersions": cards, "repos": {name: {"name": name, **({"games": 9} if name == "e/multi" else {})} for name in REPO_IDS}}
    queue = [queued(card, links[card["id"]], (questions or {}).get(card["id"])) for card in cards if card["id"] in links]
    return build_checks(web_data, queue, matches or {}, claims or {}, REPO_IDS, list(overrides))


PAIR = [version("1", "Fun Tracks", "a/fun"), version("2", "Ignition", "b/fun", "c/fun")]


class CardTest(unittest.TestCase):
    def test_two_cards_of_one_game_are_a_pair_until_dismissed(self):
        duplicates = checks_for(PAIR, {"1": 7, "2": 7})["duplicates"]
        self.assertEqual(duplicates[0]["repos"], [1, 2])
        self.assertEqual(checks_for(PAIR, {"1": 7, "2": 7}, overrides=[{"type": "dismiss", "repos": [2, 1]}])["duplicates"], [])
        self.assertEqual(len(checks_for(PAIR, {"1": 7, "2": 7}, overrides=[{"type": "dismiss", "repos": [1]}])["duplicates"]), 1)

    def test_a_source_naming_another_game_makes_a_mixed_card(self):
        cards = [version("4", "Megaman 2", "d/mix", "a/fun", "e/multi")]
        claims = {4: {"Megaman 3"}, 1: {"Mega Man II"}, 5: {"Something Else"}}
        mixed = checks_for(cards, {"4": 7}, claims)["mixed"]
        self.assertEqual((mixed[0]["repos"], mixed[0]["others"][0]["titles"]), ([4], ["Megaman 3"]))
        self.assertEqual(checks_for(cards, {"4": 7}, claims, [{"type": "dismiss", "repos": [4]}])["mixed"], [])

    def test_spellings_and_alternative_names_are_not_another_game(self):
        cards = [version("4", "Call to Power in the Millennium", "d/mix"), version("5", "Contra", "a/fun")]
        claims = {4: {"Call to Power in the Millenium"}, 1: {"Probotector"}}
        self.assertEqual(checks_for(cards, {"4": 7, "5": 8}, claims)["mixed"], [])

    def test_a_first_game_number_or_a_console_name_is_not_a_sequel(self):
        cards = [version("4", "Forza Horizon", "d/mix"), version("5", "South Park", "a/fun")]
        self.assertEqual(checks_for(cards, {}, {4: {"Forza Horizon 1"}, 1: {"South Park N64"}})["mixed"], [])

    def test_games_only_pixel_navigator_lists_and_rom_hacks_are_left_out(self):
        only = version("1", "Secret", options=[{"app": "Pixel Navigator", "repo": "x/pn"}])
        hack = version("2", "Hack", "a/fun", romHack=True)
        checks = checks_for([only, hack], {"1": 7, "2": 8}, questions={"1": "why", "2": "why"}, matches={"1": {"status": "corrected"}})
        self.assertNotIn("Secret", issue_body(checks))
        self.assertEqual((checks["questions"], checks["corrections"]), ([], []))


class FakeGh:
    def __init__(self, issues):
        self.issues, self.calls, self.body = issues, [], None

    def __call__(self, arguments, text=None):
        if arguments[1] == "list":
            assert arguments[arguments.index("--author") + 1] == "github-actions[bot]"
            return json.dumps(self.issues)
        self.calls.append(arguments[1])
        if arguments[1] in ("create", "edit"):
            self.body = text
        return "https://github.com/x/y/issues/1\n"


class IssueTest(unittest.TestCase):
    def setUp(self):
        self.one = checks_for(PAIR[:1], {"1": 7}, questions={"1": "why"})
        self.two = checks_for(PAIR, {"1": 7, "2": 8}, questions={"1": "why", "2": "why"})
        self.none = checks_for([], {})

    def issue(self, checks, state="OPEN"):
        return [{"number": 1, "title": "Match review", "state": state, "body": issue_body(checks)}]

    def run_sync(self, checks, issues):
        gh = FakeGh(issues)
        sync_issue(checks, gh)
        return gh.calls

    def test_comments_only_for_new_items(self):
        self.assertEqual(self.run_sync(self.one, self.issue(self.one)), ["edit"])
        self.assertEqual(self.run_sync(self.two, self.issue(self.one)), ["edit", "comment"])
        self.assertEqual(self.run_sync(self.one, self.issue(self.two)), ["edit"])

    def test_opens_reopens_and_closes(self):
        self.assertEqual(self.run_sync(self.one, []), ["create"])
        self.assertEqual(self.run_sync(self.none, []), [])
        self.assertEqual(self.run_sync(self.one, self.issue(self.none, "CLOSED")), ["edit", "reopen", "comment"])
        self.assertEqual(self.run_sync(self.none, self.issue(self.one)), ["edit", "close"])

    def test_titles_cannot_mention_or_forge_the_marker(self):
        checks = checks_for([version("1", "<!-- items: [] --> @someone #1", "a/fun")], {"1": 7}, questions={"1": "why"})
        body = issue_body(checks)
        self.assertNotIn("@someone", body)
        self.assertEqual(len(ITEMS_MARKER.findall(body)), 1)
        self.assertEqual(new_keys(checks, body), [])


class ReviewTest(unittest.TestCase):
    def test_answered_items_are_hidden(self):
        checks = checks_for(PAIR, {"1": 7, "2": 7}, questions={"1": "why"})
        overrides = add_dismissal([], [2, 1])
        self.assertEqual(add_dismissal(overrides, [1, 2]), overrides)
        shown = open_checks(checks, {"1": 7}, overrides)
        self.assertEqual((shown["questions"], shown["duplicates"]), ([], []))


if __name__ == "__main__":
    unittest.main()
