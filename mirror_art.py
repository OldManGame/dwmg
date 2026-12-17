import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).parent
SITE_DATA_PATH = ROOT / "site" / "data.js"
ART_DIR = ROOT / "site" / "art"
COVER_URL = "https://images.igdb.com/igdb/image/upload/t_cover_big/{}.jpg"
DOWNLOAD_THREADS = 8
DOWNLOAD_ATTEMPTS = 3
JPEG_MAGIC = b"\xff\xd8\xff"


def used_image_ids():
    return sorted(set(re.findall(r'"art":"art/([A-Za-z0-9_-]+)\.jpg"', SITE_DATA_PATH.read_text(encoding="utf-8"))))


def download(image_id):
    request = urllib.request.Request(COVER_URL.format(image_id), headers={"User-Agent": "dwmg-mirror"})
    for attempt in range(DOWNLOAD_ATTEMPTS):
        try:
            body = urllib.request.urlopen(request, timeout=30).read()
            if body.startswith(JPEG_MAGIC):
                (ART_DIR / (image_id + ".jpg")).write_bytes(body)
                return True
        except urllib.error.URLError:
            pass
        time.sleep(1 + attempt)
    return False


def main():
    image_ids = used_image_ids()
    ART_DIR.mkdir(parents=True, exist_ok=True)
    missing = [image_id for image_id in image_ids if not (ART_DIR / (image_id + ".jpg")).exists()]
    print("covers used:", len(image_ids), "| already present:", len(image_ids) - len(missing), "| to download:", len(missing))
    with ThreadPoolExecutor(DOWNLOAD_THREADS) as pool:
        results = list(pool.map(download, missing))
    failed = [image_id for image_id, ok in zip(missing, results) if not ok]
    unused = [path for path in ART_DIR.glob("*.jpg") if path.stem not in set(image_ids)]
    for path in unused:
        path.unlink()
    total_bytes = sum(path.stat().st_size for path in ART_DIR.glob("*.jpg"))
    print("downloaded:", len(missing) - len(failed), "| failed:", len(failed), "| removed unused:", len(unused), "| art folder:", f"{total_bytes / 1e6:.1f} MB")
    if failed:
        print("failed ids:", failed[:20])
        sys.exit(1)


if __name__ == "__main__":
    main()
