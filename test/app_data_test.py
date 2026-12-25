import hashlib
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))  # -I leaves the script folder off the path
import app_data  # noqa: E402
import build  # noqa: E402

IGDB_ART = "https://images.igdb.com/igdb/image/upload/t_cover_big/abc1.jpg"
RELEASE = {"tag_name": "v0.2", "published_at": "2027-01-10T08:00:00Z", "body": "\n## Left stick, live data\nMore detail."}
ENTRY = {"version": "0.2", "date": "2027-01-10", "summary": "Left stick, live data"}


def read_script(path):
    text = path.read_text(encoding="utf-8")
    return json.loads(text[text.index("{"):text.rindex("}") + 1])


def site_data():
    arts = [IGDB_ART, "https://cdn2.steamgriddb.com/thumb/a.jpg", "https://example.com/capsule.png", None]
    versions = [{"id": str(number), "title": "Game", "repos": ["a/port"], **({"art": art} if art else {})} for number, art in enumerate(arts)]
    records = {"a/port": {"name": "a/port"}}
    line = {"repo": "a/port", "package": "com.port", "signer_sha256": "f00d"}
    feeds = {"recompa_ports": [{"forks": [line]}], "recomp_launcher": {"apps": []}}
    return versions, records, feeds


class SiteTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "web").mkdir()
        (self.root / "web" / "igdb_meta.js").write_bytes(b'window.DWMG_IGDB = {"v":1};\r\n')
        paths = (build.ROOT, build.SITE_DATA_PATH, build.SITE_APP_DIR)
        self.addCleanup(lambda: (setattr(build, "ROOT", paths[0]), setattr(build, "SITE_DATA_PATH", paths[1]), setattr(build, "SITE_APP_DIR", paths[2])))
        build.ROOT, build.SITE_DATA_PATH, build.SITE_APP_DIR = self.root, self.root / "site" / "data.js", self.root / "site" / "app"
        versions, records, feeds = site_data()
        build.write_site([], versions, records, {}, feeds, {}, ENTRY)

    def test_app_file_has_package_ids_and_only_igdb_art(self):
        app = read_script(self.root / "site" / "app" / "data.js")
        self.assertEqual(app["repos"]["a/port"]["packages"], {"com.port": ["f00d"]})
        self.assertEqual([version.get("art") for version in app["gameVersions"]], [IGDB_ART, None, None, None])

    def test_public_file_is_unchanged_by_the_app_copy(self):
        public = read_script(self.root / "site" / "data.js")
        self.assertNotIn("packages", public["repos"]["a/port"])
        self.assertEqual(public["gameVersions"][0]["art"], "art/abc1.jpg")

    def test_manifest_matches_the_files(self):
        folder = self.root / "site" / "app"
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(manifest["files"]), ["data.js", "igdb_meta.js"])  # no descriptions.js was built
        for name, expected in manifest["files"].items():
            body = (folder / name).read_bytes()
            self.assertEqual(expected, {"size": len(body), "sha256": hashlib.sha256(body).hexdigest()})
        self.assertEqual((manifest["format"], manifest["app"]), (app_data.FORMAT, ENTRY))
        self.assertRegex(manifest["built"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


class AppEntryTest(unittest.TestCase):
    def entry(self, release_reply, live_reply=None):
        def fetch(url):
            reply = release_reply if url == app_data.RELEASE_URL else live_reply
            if isinstance(reply, Exception):
                raise reply
            return reply
        return app_data.app_entry(fetch)

    def test_release_becomes_the_entry(self):
        self.assertEqual(self.entry(RELEASE), ENTRY)

    def test_no_entry_for_a_private_repo_or_an_odd_tag(self):
        not_found = urllib.error.HTTPError(app_data.RELEASE_URL, 404, "Not Found", {}, None)
        self.assertIsNone(self.entry(not_found, {"app": ENTRY}))
        self.assertIsNone(self.entry({**RELEASE, "tag_name": "nightly"}, {"app": ENTRY}))

    def test_live_entry_stays_when_github_does_not_answer(self):
        limited = urllib.error.HTTPError(app_data.RELEASE_URL, 403, "rate limit", {}, None)
        self.assertEqual(self.entry(limited, {"app": ENTRY}), ENTRY)
        self.assertEqual(self.entry(urllib.error.URLError("offline"), {"app": ENTRY}), ENTRY)
        self.assertIsNone(self.entry(urllib.error.URLError("offline"), urllib.error.URLError("offline")))


if __name__ == "__main__":
    unittest.main()
