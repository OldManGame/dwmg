"""Local review tool: python -I review.py, then open http://127.0.0.1:8765"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).parent
REVIEW_PATH = ROOT / "data" / "review.json"
ALL_VERSIONS_PATH = ROOT / "data" / "all_versions.json"
OVERRIDES_PATH = ROOT / "overrides.json"
PAGE_PATH = ROOT / "review" / "index.html"
IGDB_QUEUE_PATH = ROOT / "data" / "igdb_queue.json"
IGDB_DECISIONS_PATH = ROOT / "igdb_decisions.json"
DUAL_SCREEN_QUEUE_PATH = ROOT / "data" / "dual_screen_queue.json"
DUAL_SCREEN_DECISIONS_PATH = ROOT / "dual_screen_decisions.json"
WEB_DATA_PATH = ROOT / "web" / "data.js"
DUAL_SCREEN_KINDS = ["companion", "emulator", "port", "tool"]
PUBLISHED_FILES = ["overrides.json", "igdb_decisions.json", "dual_screen_decisions.json"]
WORKFLOW_FILE = "refresh.yml"
CHECKS_PATH = ROOT / "data" / "match_checks.json"
CHECKS_ARTIFACT = "match-checks"
PORT = 8765
PLATFORMS = [
    "pc", "mobile", "dos", "switch", "switch2", "wii", "wiiu", "gc", "n64", "snes", "nes", "gb", "gbc", "gba", "nds", "3ds",
    "x360", "xbox", "ps1", "ps2", "ps3", "ps4", "ps5", "psp", "vita", "genesis", "saturn", "dc", "sms", "gg", "arcade", "amiga", "other",
]


def read_overrides():
    return json.loads(OVERRIDES_PATH.read_text(encoding="utf-8"))


def write_overrides(overrides):
    OVERRIDES_PATH.write_text(json.dumps(overrides, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def decisions_by_repo(overrides):
    decisions = {}
    for override in overrides:
        if override["type"] == "set" and "platform" in override:
            decisions.setdefault(override["repo"], {})["platform"] = override["platform"]
        elif override["type"] == "hide":
            decisions.setdefault(override["repo"], {})["hidden"] = True
    return decisions


def apply_decision(overrides, request):
    repo_id = request["repo"]
    kept = [override for override in overrides
            if not (override.get("repo") == repo_id and (override["type"] == "hide" or (override["type"] == "set" and "title" not in override)))]
    existing_set = next((override for override in overrides if override.get("repo") == repo_id and override["type"] == "set" and "title" in override), None)
    if request.get("hide"):
        kept.append({"type": "hide", "repo": repo_id})
    elif request.get("platform"):
        if existing_set:
            existing_set["platform"] = request["platform"]
        else:
            kept.append({"type": "set", "repo": repo_id, "platform": request["platform"]})
    return kept


def validate_decision(request):
    if not isinstance(request.get("repo"), int):
        return "repo must be a numeric id"
    if request.get("platform") and request["platform"] not in PLATFORMS:
        return "unknown platform"
    return None


def read_igdb_decisions():
    return json.loads(IGDB_DECISIONS_PATH.read_text(encoding="utf-8")) if IGDB_DECISIONS_PATH.exists() else {}


def parse_igdb_reference(text):
    """An IGDB game id, an igdb.com/games/<slug> URL, or a bare slug."""
    text = str(text).strip()
    if text.isdigit():
        return int(text)
    slug = re.search(r"igdb\.com/games/([a-z0-9-]+)", text) or re.fullmatch(r"([a-z0-9-]+)", text)
    return slug.group(1) if slug else None


def apply_igdb_decision(decisions, request):
    version_id = request["id"]
    if request.get("clear"):
        decisions.pop(version_id, None)
    elif request.get("igdb") is None:
        decisions[version_id] = None
    else:
        reference = parse_igdb_reference(request["igdb"])
        if reference is None:
            return decisions, "not an IGDB id, slug or igdb.com/games URL"
        decisions[version_id] = reference
    return decisions, None


def read_dual_decisions():
    return json.loads(DUAL_SCREEN_DECISIONS_PATH.read_text(encoding="utf-8")) if DUAL_SCREEN_DECISIONS_PATH.exists() else {}


def apply_dual_decision(decisions, request):
    repo = request["repo"]
    if request.get("clear"):
        decisions.pop(repo, None)
        return decisions, None
    if request.get("kind") not in DUAL_SCREEN_KINDS:
        return decisions, "unknown kind"
    if request["kind"] == "tool":
        decisions[repo] = {"kind": "tool"}
        return decisions, None
    games = {}
    for row in request.get("games", []):
        titles = [title.strip() for title in row["titles"].split(";") if title.strip()]
        if not titles and not row["platform"]:
            continue
        if not titles or row["platform"] not in PLATFORMS:
            return decisions, "every row needs at least one game title and a platform"
        known = games.setdefault(row["platform"], [])
        known += [title for title in titles if title not in known]
    if not games:
        return decisions, "needs at least one game title and a platform"
    decisions[repo] = {"kind": request["kind"], "games": games}
    return decisions, None


def known_games():
    """Title -> platforms already in the index, so a decision can join the existing game."""
    text = WEB_DATA_PATH.read_text(encoding="utf-8")
    games = {}
    for version in json.loads(text[text.index("{"):text.rindex("}") + 1])["gameVersions"]:
        games.setdefault(version["title"], []).append(version["platform"])
    return games


def find_gh():
    on_path = shutil.which("gh")
    if on_path:
        return on_path
    winget_packages = Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "WinGet" / "Packages"
    return str(next(winget_packages.glob("GitHub.cli*/bin/gh.exe")))


def run_command(arguments):
    result = subprocess.run(arguments, capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
    return result.returncode, (result.stdout + result.stderr).strip()


def publish():
    """Commit the hand-made review files, push them, and start the site rebuild. Stops at the first failing step."""
    if not (ROOT / ".git").exists():
        return False, "this folder is not a git repository yet"
    existing = [name for name in PUBLISHED_FILES if (ROOT / name).exists()]
    steps = [("add", ["git", "add", *existing])]
    log = []
    code, output = run_command(steps[0][1])
    if code != 0:
        return False, output
    staged_code, _ = run_command(["git", "diff", "--cached", "--quiet"])
    if staged_code == 1:
        code, output = run_command(["git", "commit", "-m", "Review decisions"])
        log.append(output)
        if code != 0:
            return False, "\n".join(log)
    else:
        log.append("no review changes to commit")
    for arguments in (["git", "pull", "--rebase", "--autostash"], ["git", "push"], [find_gh(), "workflow", "run", WORKFLOW_FILE]):
        code, output = run_command(arguments)
        log.append(output)
        if code != 0:
            return False, "\n".join(log)
    return True, "\n".join(log)


def latest_checks():
    """match_checks.json from the newest workflow run that uploaded one, else the one a local run wrote."""
    code, output = run_command([find_gh(), "run", "list", "--workflow", WORKFLOW_FILE, "--limit", "5", "--json", "databaseId"])
    for run in json.loads(output) if code == 0 else []:
        with tempfile.TemporaryDirectory() as folder:
            code, _ = run_command([find_gh(), "run", "download", str(run["databaseId"]), "--name", CHECKS_ARTIFACT, "--dir", folder])
            downloaded = Path(folder) / CHECKS_PATH.name
            if code == 0 and downloaded.exists():
                return json.loads(downloaded.read_text(encoding="utf-8")), f"workflow run {run['databaseId']}"
    if CHECKS_PATH.exists():
        return json.loads(CHECKS_PATH.read_text(encoding="utf-8")), "last local run"
    return {}, "no checks yet"


def open_checks(checks, decisions, overrides):
    """Drop what was answered here since the run that wrote the list."""
    dismissed = [set(override["repos"]) for override in overrides if override["type"] == "dismiss" and "repos" in override]
    return {
        **{kind: [item for item in checks.get(kind, []) if item["id"] not in decisions] for kind in ("questions", "corrections")},
        **{kind: [item for item in checks.get(kind, []) if set(item["repos"]) not in dismissed] for kind in ("duplicates", "mixed")},
    }


def add_dismissal(overrides, repos):
    override = {"type": "dismiss", "repos": sorted(repos)}
    return overrides if override in overrides else overrides + [override]


def run_script(*script_args):
    result = subprocess.run([sys.executable, "-I", *script_args], capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
    return result.returncode == 0, (result.stdout + result.stderr)[-1500:]


class ReviewHandler(BaseHTTPRequestHandler):
    def send_body(self, status, content_type, body):
        encoded = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def send_json(self, payload, status=200):
        self.send_body(status, "application/json", json.dumps(payload, ensure_ascii=False))

    def do_GET(self):
        if self.path == "/":
            self.send_body(200, "text/html", PAGE_PATH.read_text(encoding="utf-8"))
        elif self.path == "/api/items":
            items = json.loads(REVIEW_PATH.read_text(encoding="utf-8"))
            self.send_json({"items": items, "decisions": decisions_by_repo(read_overrides()), "platforms": PLATFORMS})
        elif self.path == "/api/all-items":
            items = json.loads(ALL_VERSIONS_PATH.read_text(encoding="utf-8"))
            self.send_json({"items": items, "decisions": decisions_by_repo(read_overrides()), "platforms": PLATFORMS})
        elif self.path == "/api/igdb-queue":
            queue = json.loads(IGDB_QUEUE_PATH.read_text(encoding="utf-8")) if IGDB_QUEUE_PATH.exists() else []
            self.send_json({"items": queue, "decisions": read_igdb_decisions()})
        elif self.path == "/api/checks":
            checks, source = latest_checks()
            self.send_json({"checks": open_checks(checks, read_igdb_decisions(), read_overrides()), "source": source})
        elif self.path == "/api/dual-items":
            items = json.loads(DUAL_SCREEN_QUEUE_PATH.read_text(encoding="utf-8")) if DUAL_SCREEN_QUEUE_PATH.exists() else []
            self.send_json({"items": items, "decisions": read_dual_decisions(), "platforms": PLATFORMS, "games": known_games()})
        else:
            self.send_body(404, "text/plain", "not found")

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        request = json.loads(self.rfile.read(length) or b"{}")
        if self.path == "/api/decide":
            error = validate_decision(request)
            if error:
                self.send_json({"error": error}, 400)
                return
            write_overrides(apply_decision(read_overrides(), request))
            self.send_json({"decisions": decisions_by_repo(read_overrides())})
        elif self.path == "/api/dismiss":
            repos = request.get("repos")
            if not repos or not all(isinstance(repo, int) for repo in repos):
                self.send_json({"error": "repos must be numeric ids"}, 400)
                return
            write_overrides(add_dismissal(read_overrides(), repos))
            self.send_json({})
        elif self.path == "/api/igdb-decide":
            decisions, error = apply_igdb_decision(read_igdb_decisions(), request)
            if error:
                self.send_json({"error": error}, 400)
                return
            IGDB_DECISIONS_PATH.write_text(json.dumps(decisions, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
            self.send_json({"decisions": decisions})
        elif self.path == "/api/dual-decide":
            decisions, error = apply_dual_decision(read_dual_decisions(), request)
            if error:
                self.send_json({"error": error}, 400)
                return
            DUAL_SCREEN_DECISIONS_PATH.write_text(json.dumps(decisions, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
            self.send_json({"decisions": decisions})
        elif self.path == "/api/igdb-apply":
            ok, output = run_script(str(ROOT / "igdb_lookup.py"))
            if ok:
                ok, build_output = run_script(str(ROOT / "build.py"))
                output += build_output
            self.send_json({"ok": ok, "output": output[-1500:]})
        elif self.path == "/api/publish":
            ok, output = publish()
            self.send_json({"ok": ok, "output": output[-1500:]})
        elif self.path == "/api/rebuild":
            ok, output = run_script(str(ROOT / "build.py"))
            self.send_json({"ok": ok, "output": output})
        else:
            self.send_body(404, "text/plain", "not found")

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print(f"Review tool: http://127.0.0.1:{PORT}  (Ctrl+C to stop)")
    HTTPServer(("127.0.0.1", PORT), ReviewHandler).serve_forever()
