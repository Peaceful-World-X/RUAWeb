"""Build a standalone static RUAWeb bundle for GitHub Pages."""

import argparse
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from adapters._catalog import PLATFORMS, platform_rows  # noqa: E402


def rewrite_media(value, external_prefix):
    if isinstance(value, str):
        if value.startswith("/catalog/robosim/"):
            return external_prefix + value[len("/catalog/robosim/") :]
        return value
    if isinstance(value, (list, tuple)):
        return [rewrite_media(item, external_prefix) for item in value]
    if isinstance(value, dict):
        return {key: rewrite_media(item, external_prefix) for key, item in value.items()}
    return value


def build(out_dir: Path, external_robosim: str = ""):
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(ROOT / "web", out_dir)
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    dojo = platform_rows("dojo")
    if external_robosim:
        dojo = rewrite_media(dojo, external_robosim.rstrip("/") + "/")
    (out_dir / "tasks.json").write_text(
        json.dumps(dojo, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

    cat_dir = out_dir / "catalog"
    cat_dir.mkdir(parents=True, exist_ok=True)
    for key in PLATFORMS:
        if key == "dojo":
            continue
        rows = platform_rows(key)
        if external_robosim:
            rows = rewrite_media(rows, external_robosim.rstrip("/") + "/")
        (cat_dir / f"{key}.json").write_text(
            json.dumps(rows, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )

    groups_src = ROOT / "RoboSim/scripts/robotwin_groups.json"
    if external_robosim and groups_src.is_file():
        shutil.copy2(groups_src, out_dir / "preview/robotwin_groups.json")
    site_dir = ROOT / "RoboSim/docs"
    if not external_robosim and (site_dir / "catalog.json").is_file():
        shutil.copytree(site_dir, cat_dir / "robosim", dirs_exist_ok=True)
        shutil.copy2(ROOT / "RoboSim/scripts/robotwin_groups.json", cat_dir / "robosim/robotwin_groups.json")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", nargs="?", default="_site")
    parser.add_argument(
        "--external-robosim",
        default="",
        help="Rewrite RoboSim asset URLs to a hosted base path (e.g. /RoboSim/) instead of copying 250MB media.",
    )
    args = parser.parse_args()
    build(Path(args.out), args.external_robosim)


if __name__ == "__main__":
    main()
