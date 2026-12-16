"""Check the RUAWeb frontend, RoboSim media, and generated platform catalogs."""

import base64
from collections import Counter
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from adapters._catalog import PLATFORMS, SITE, platform_rows  # noqa: E402

COUNTS = {
    "casa": 365,
    "dojo": 54,
    "ebench": 26,
    "lab": 120,
    "libero": 130,
    "liberopro": 40,
    "robocoliseum": 77,
    "twin": 50,
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def resolve_ref(web, ref, parent=None):
    url = urlsplit(ref)
    check(not url.scheme and not url.netloc and not ref.startswith("//"), ref)
    path = unquote(url.path)
    check(path and "\\" not in path and ".." not in Path(path).parts, ref)
    if path.startswith("/catalog/robosim/"):
        file = SITE / path[len("/catalog/robosim/") :]
    else:
        file = (web if path.startswith("/") else parent or web) / path.lstrip("/")
    check(file.is_file() and file.stat().st_size, f"Missing or empty asset: {ref}")
    return file


class Page(HTMLParser):
    def __init__(self, web, file):
        super().__init__()
        self.web = web
        self.file = file
        self.platforms = set()
        self.feed(file.read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if "data-platform" in fields:
            self.platforms.add(fields["data-platform"])
        for key in ("src", "poster", "href"):
            ref = fields.get(key)
            if not ref or ref.startswith(("data:", "#")):
                continue
            if tag == "a" and urlsplit(ref).scheme in ("http", "https"):
                continue
            if (
                self.file in (SITE / "index.html", self.web / "index.html")
                and fields.get("id") == "visitBadge"
                and ref.startswith("https://visitor-badge.laobi.icu/badge?")
            ):
                continue
            resolve_ref(self.web, ref, self.file.parent)


def check_header(path):
    with path.open("rb") as stream:
        data = stream.read(12)
    if path.suffix == ".jpg":
        check(data.startswith(b"\xff\xd8"), path)
    elif path.suffix == ".webp":
        check(data[:4] == b"RIFF" and data[8:12] == b"WEBP", path)
    elif path.suffix == ".webm":
        check(data.startswith(b"\x1a\x45\xdf\xa3"), path)
    else:
        raise ValueError(f"Unexpected asset type: {path}")


def verify():
    web = ROOT / "web"
    check((SITE / "catalog.json").is_file(), "Initialize RoboSim submodule first")
    check(not web.is_symlink() and not SITE.is_symlink(), "Refusing symlinked web or RoboSim")

    for base in (web, SITE):
        for file in base.rglob("*"):
            check(not file.is_symlink(), f"Symlink: {file}")
            if file.suffix == ".html":
                page = Page(web, file)
                if file == web / "index.html":
                    check(page.platforms == COUNTS.keys(), "Unexpected platform buttons")
            if file.suffix in (".css", ".html"):
                for ref in re.findall(
                    r"""url\(\s*['"]?([^'")\s]+)""", file.read_text(encoding="utf-8")
                ):
                    if not ref.startswith("data:"):
                        resolve_ref(web, ref, file.parent)

    resolve_ref(web, "/index.html")
    resolve_ref(SITE, "index.html")

    platforms = json.loads((SITE / "catalog.json").read_text(encoding="utf-8"))
    check(Counter(p["key"] for p in platforms) == Counter(PLATFORMS), "Platform mismatch")

    checked = set()
    stats = Counter()
    for platform in platforms:
        key = platform["key"]
        rows = platform_rows(key)
        check(len(rows) == COUNTS[key], f"Wrong count: {key}")
        for row, source in zip(rows, platform["tasks"]):
            label = f"{key}/{row['id']}"
            if key == "dojo":
                head, payload = row["thumbnail"].split(",", 1)
                check(head == "data:image/jpeg;base64", label)
                jpg = base64.b64decode(payload, validate=True)
                check(jpg.startswith(b"\xff\xd8") and jpg.endswith(b"\xff\xff") is False, label)
                check(jpg.endswith(b"\xff\xd9"), label)
                check(
                    row["layouts"] == source["layouts"] and row["name"] == source["nameZh"], label
                )
            else:
                target = resolve_ref(web, row["image"])
                if target not in checked:
                    check_header(target)
                    checked.add(target)
            if "mainPoster" in row:
                target = resolve_ref(web, row["mainPoster"])
                if target not in checked:
                    check_header(target)
                    checked.add(target)
            for field in ("video", "referenceVideo", "overlookVideo"):
                if field in row:
                    target = resolve_ref(web, row[field])
                    if target not in checked:
                        check_header(target)
                        checked.add(target)
                    stats["clips"] += 1
            for view in row.get("worldViews", ()):
                for field in ("video", "poster"):
                    target = resolve_ref(web, view[field])
                    if target not in checked:
                        check_header(target)
                        checked.add(target)
                stats["views"] += 1
            stats["success"] += int(row.get("videoSuccess", False))
        print(key, len(rows))

    check(stats == {"views": 230, "clips": 872, "success": 698}, stats)
    print(f"{sum(COUNTS.values())} tasks, {stats['clips']} clips, {stats['views']} world views")


if __name__ == "__main__":
    verify()
