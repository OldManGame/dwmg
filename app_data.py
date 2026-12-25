"""The data the installed app downloads (site/app/): the manifest and the app's own release notice.

`python -I app_data.py --bundle <assets folder>` records which data an APK is built with (see dwmg-app/stage_assets.sh).
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent
FORMAT = 1  # raise when an installed app can no longer read the data
DATA_FILES = ("data.js", "igdb_meta.js", "descriptions.js")
RELEASE_URL = "https://api.github.com/repos/OldManGame/dwmg-app/releases/latest"
LIVE_MANIFEST_URL = "https://oldmangame.github.io/dwmg/app/manifest.json"
VERSION_PATTERN = re.compile(r"\d+(\.\d+)*")
MAX_SUMMARY_LENGTH = 100


def fetch_json(url):
    headers = {"User-Agent": "dwmg-build"}
    if url.startswith("https://api.github.com/") and os.environ.get("GH_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as reply:
        return json.loads(reply.read().decode("utf-8"))


def release_entry(release):
    version = release.get("tag_name", "").removeprefix("v")
    if not VERSION_PATTERN.fullmatch(version):
        return None
    lines = [line.strip(" #*-") for line in (release.get("body") or "").splitlines()]
    summary = next((line for line in lines if line), "")
    return {"version": version, "date": (release.get("published_at") or "")[:10], "summary": summary[:MAX_SUMMARY_LENGTH]}


def live_entry(fetch):
    try:
        return fetch(LIVE_MANIFEST_URL).get("app")
    except (OSError, ValueError):
        return None


def app_entry(fetch=fetch_json):
    """The latest release of the app. 404 means none anyone can see; when GitHub does not answer, the live entry stays."""
    try:
        return release_entry(fetch(RELEASE_URL))
    except urllib.error.HTTPError as error:
        return None if error.code == 404 else live_entry(fetch)
    except (OSError, ValueError):
        return live_entry(fetch)


def build_time(timestamp=None):
    moment = datetime.now(timezone.utc) if timestamp is None else datetime.fromtimestamp(timestamp, timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def describe(path):
    body = path.read_bytes()
    return {"size": len(body), "sha256": hashlib.sha256(body).hexdigest()}


def publish(web_dir, app_dir, entry):
    """app_dir already holds the app's data.js; the other data files are copied from web_dir."""
    for name in DATA_FILES[1:]:
        (app_dir / name).unlink(missing_ok=True)
        if (web_dir / name).exists():
            shutil.copyfile(web_dir / name, app_dir / name)
    files = {name: describe(app_dir / name) for name in DATA_FILES if (app_dir / name).exists()}
    manifest = {"format": FORMAT, "built": build_time(), "files": files}
    if entry:
        manifest["app"] = entry
    (app_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    print("app manifest:", ", ".join(files), "| app release:", entry["version"] if entry else "none")


def write_bundle_info(assets_dir, web_dir=ROOT / "web"):
    info = {"format": FORMAT, "built": build_time((web_dir / "data.js").stat().st_mtime)}
    (assets_dir / "bundle.json").write_text(json.dumps(info), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path, required=True, help="the app's assets folder")
    write_bundle_info(parser.parse_args().bundle)


if __name__ == "__main__":
    main()
