import json
import os
import re
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))  # -I leaves the script folder off the path
from dual_screen import fetch_dual_screen

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).parent
SNAPSHOT_DIR = ROOT.parent / "_cache" / "catalog-snapshots-2026-12-16"
CACHE_DIR = ROOT / "data" / "cache"

RECOMPA_URL = "https://recompa.app/index.json"
QUIVER_API = "https://api.quiverlauncher.com/api/v1/apps"
BUDDY_URL = "https://tanookistudios.com/decomp-buddy/catalog.json"
RECOMP_LAUNCHER_URL = "https://recomplauncher.com/pc-catalog.json"
GAFT_TREE_URL = "https://api.github.com/repos/andreyvelsk/GAFT/git/trees/HEAD?recursive=1"
GAFT_RAW_URL = "https://raw.githubusercontent.com/andreyvelsk/GAFT/HEAD/"
OBTAINIUM_README_URL = "https://codeberg.org/BBoi34/Obtainium-Recomp-Decomp/raw/branch/main/README.md"


def fetch_bytes(url):
    headers = {"User-Agent": "dwmg-fetch"}
    if os.environ.get("GH_TOKEN") and url.startswith("https://api.github.com/"):
        headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    request = urllib.request.Request(url, headers=headers)
    return urllib.request.urlopen(request, timeout=60).read()


def fetch_json(url):
    return json.loads(fetch_bytes(url))


def fetch_text(url):
    return fetch_bytes(url).decode("utf-8")


def fetch_quiver_apps():
    apps = []
    cursor = None
    while True:
        url = QUIVER_API + "?limit=100"
        if cursor:
            url += "&cursor=" + urllib.parse.quote(cursor)
        page = fetch_json(url)
        apps += page["items"]
        if page.get("isDone") or not page.get("nextCursor"):
            return apps
        cursor = page["nextCursor"]


def fetch_quiver_project(slug):
    last_error = ""
    for _ in range(3):
        try:
            return fetch_json(QUIVER_API + "/" + slug)["project"]
        except Exception as error:
            last_error = str(error)
    return {"error": last_error, "slug": slug}


def fetch_quiver_projects(apps):
    cache_path = CACHE_DIR / "qprojects.json"
    seed_path = SNAPSHOT_DIR / "qprojects.json"
    cache_source = next((path for path in (cache_path, seed_path) if path.exists()), None)
    cached = {project["id"]: project for project in json.loads(cache_source.read_text(encoding="utf-8")) if "id" in project} if cache_source else {}
    slug_by_project = {}
    for app in apps:
        slug_by_project.setdefault(app["projectId"], app["slug"])
    missing = {project_id: slug for project_id, slug in slug_by_project.items() if project_id not in cached}
    print(f"quiver projects: {len(slug_by_project)} total, {len(missing)} to fetch")
    with ThreadPoolExecutor(12) as pool:
        fetched = list(pool.map(fetch_quiver_project, missing.values()))
    for project in fetched:
        if "id" in project:
            cached[project["id"]] = project
    errors = [project for project in fetched if "id" not in project]
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(list(cached.values())), encoding="utf-8")
    print(f"quiver project errors: {len(errors)}")
    return [cached[project_id] for project_id in slug_by_project if project_id in cached]


def parse_frontmatter(markdown):
    block = markdown.split("---", 2)[1]
    fields = {}
    for line in block.splitlines():
        match = re.match(r"^(\w+):\s*\"?(.*?)\"?\s*$", line)
        if match and match.group(2):
            fields[match.group(1)] = match.group(2)
    tags = re.findall(r"^  - (.+)$", block.split("tags:", 1)[-1].split("\n\n")[0], re.M) if "tags:" in block else []
    fields["tag_list"] = [tag for tag in tags if not tag.startswith(("type:", "url:"))]
    return fields


def fetch_gaft():
    tree = fetch_json(GAFT_TREE_URL)["tree"]
    paths = [entry["path"] for entry in tree if entry["path"].startswith("content/") and entry["path"].endswith("/index.md")]
    with ThreadPoolExecutor(8) as pool:
        pages = list(pool.map(lambda path: fetch_text(GAFT_RAW_URL + path), paths))
    projects = []
    for path, page in zip(paths, pages):
        fields = parse_frontmatter(page)
        projects.append({
            "slug": fields.get("slug") or path.split("/")[1],
            "title": fields.get("title"),
            "description": fields.get("description"),
            "category": fields.get("category"),
            "project": fields.get("project_page"),
            "source": fields.get("source"),
            "date": fields.get("date"),
            "tags": fields["tag_list"],
        })
    return projects


def fetch_obtainium_pack():
    readme = fetch_text(OBTAINIUM_README_URL)
    rows = []
    for line in readme.splitlines():
        if "apps.obtainium.page" not in line:
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        name_match = re.match(r"\[(.+?)\]\(https://github\.com/([^)]+?)\)", cells[1])
        if name_match:
            rows.append([name_match.group(1), name_match.group(2).lower(), cells[3], cells[4]])
    return rows


def write_json(output_dir, filename, data):
    path = output_dir / filename
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(f"{filename}: {path.stat().st_size:,} bytes")


def main():
    output_dir = ROOT / "data" / "raw" / date.today().isoformat()
    output_dir.mkdir(parents=True, exist_ok=True)
    recompa = fetch_json(RECOMPA_URL)
    write_json(output_dir, "recompa.json", recompa)
    quiver_apps = fetch_quiver_apps()
    write_json(output_dir, "quiver.json", quiver_apps)
    write_json(output_dir, "qprojects.json", fetch_quiver_projects(quiver_apps))
    write_json(output_dir, "buddy.json", fetch_json(BUDDY_URL))
    write_json(output_dir, "rl-pc-catalog.json", fetch_json(RECOMP_LAUNCHER_URL))
    write_json(output_dir, "gaft.json", fetch_gaft())
    write_json(output_dir, "obtainium-pack.json", fetch_obtainium_pack())
    write_json(output_dir, "dual-screen.json", fetch_dual_screen(fetch_text))
    print(f"ports {len(recompa['ports'])}, quiver apps {len(quiver_apps)}")


if __name__ == "__main__":
    main()
