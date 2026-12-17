import json
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).parent
REPO_ID_CACHE = ROOT / "data" / "repo_ids.json"
README_CACHE = ROOT / "data" / "cache" / "readmes.json"
README_CHARS = 6000
README_NAMES = ["README.md", "readme.md", "README.rst", "README"]


def fetch_readme(full_name):
    for name in README_NAMES:
        url = f"https://raw.githubusercontent.com/{full_name}/HEAD/{name}"
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "dwmg-fetch"})
            return urllib.request.urlopen(request, timeout=30).read().decode("utf-8", "replace")[:README_CHARS]
        except urllib.error.HTTPError:
            continue
        except Exception:
            return None
    return ""


def main():
    repo_ids = json.loads(REPO_ID_CACHE.read_text(encoding="utf-8"))
    cache = json.loads(README_CACHE.read_text(encoding="utf-8")) if README_CACHE.exists() else {}
    missing = {repo: info["full_name"] for repo, info in repo_ids.items() if not info.get("dead") and repo not in cache}
    print("readmes cached:", len(cache), "| to fetch:", len(missing))
    with ThreadPoolExecutor(12) as pool:
        fetched = list(pool.map(fetch_readme, missing.values()))
    for repo, text in zip(missing, fetched):
        if text is not None:
            cache[repo] = text
    README_CACHE.parent.mkdir(parents=True, exist_ok=True)
    README_CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    print("readmes now:", len(cache), "| empty:", sum(1 for text in cache.values() if not text))


if __name__ == "__main__":
    main()
