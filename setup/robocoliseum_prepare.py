"""Validate the fixed-base G2 practice subset against Git and the GenieSimAssets index."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "benchmarks/genie_sim"
REV = "2ae8fea37fa081f95c63bfb19ab5dcafb576018e"
BENCH = SOURCE / "source/geniesim_benchmark/src/geniesim_benchmark"
CONFIG = BENCH / "benchmark/config"
DATA = ROOT / "assets/genie_sim"
LAYOUTS = ROOT / "assets/genie_sim-layouts"
# The v3.5.0 checkout predates the official asset inventory. Use data only, never its CLI.
INDEX = ROOT / "assets/genie_sim-index.json.gz"
INDEX_URL = (
    "https://raw.githubusercontent.com/AgibotTech/genie_sim/"
    "3e8c8719494c3664dfd45c60d399e275c8115555/source/geniesim_cli/src/geniesim_cli/_asset_index.json.gz"
)
INDEX_SHA = "0206b715af78340d7ac7bc40a0d6fc41a803135ec5705e4fbcd4dfa9903581cc"
MANIP = {
    "place_block_into_box",
    "bimanual_hold_pot",
    "clean_the_desktop",
    "open_door",
    "stock_and_straighten_shelf",
    "take_wrong_item_shelf",
    "pour_workpiece",
}
CROSS = {
    "hang_cups_on_cup_tree_g2_omnipicker",
    "keyboard_keycap_swap_g2_omnipicker",
    "scrape_chicken_bone_into_bin_g2_omnipicker",
    "open_short_trash_can_and_throw_garbage_multi_robot_g2",
}


def git(*args):
    return subprocess.check_output(["git", "-C", SOURCE, *args], text=True).strip()


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ensure_file(path, expected, url, staging, size=None):
    if path.is_file():
        if (size is None or path.stat().st_size == size) and sha256(path) == expected:
            return
        raise ValueError(f"Checksum mismatch, existing file preserved: {path}")
    if staging is None:
        raise FileNotFoundError(f"Missing {path}. Link verified data or run setup with --fetch.")
    if path.resolve() != path:
        raise ValueError(f"Cannot download through an asset link: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = staging / path.relative_to(ROOT / "assets")
    pending.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "curl",
            "-fsSL",
            "--retry",
            "3",
            "--connect-timeout",
            "20",
            "--max-time",
            "1800",
            "-o",
            pending,
            url,
        ],
        check=True,
    )
    if sha256(pending) != expected:
        raise ValueError(f"Download checksum mismatch: {path}")
    pending.rename(path)


def selected(index):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from adapters._catalog import platform_rows

    catalog = platform_rows("robocoliseum")
    for item in catalog:
        if item["robot"] != "Genie G2 OmniPicker":
            continue
        task = item["id"]
        if task in MANIP:
            yield task, "g2op_manip_" + task
        elif task in CROSS:
            suffix = task.rsplit("_g2_omnipicker", 1)[0].rsplit("_multi_robot_g2", 1)[0]
            yield task, "g2op_crsemb_" + suffix
        else:
            for category in ("if", "spatial"):
                key = f"g2op_{category}_{task}"
                if key in index["tasks"]:
                    yield task, key


def presets(index):
    import yaml

    sys.path.insert(0, str(BENCH.parent))
    from geniesim_benchmark.benchmark.config.robot_init_states import TASK_INFO_DICT

    scenes = {}
    for task, key in selected(index):
        profile = BENCH / "config" / (key + ".yaml")
        if sha256(profile) != index["tasks"][key]["config_sha256"]:
            raise ValueError(f"Unexpected benchmark profile: {profile}")
        spec = yaml.safe_load(profile.read_text())["benchmark"]
        name, config = spec["sub_task_name"], spec["task_name"]
        robot = json.loads((CONFIG / "eval_tasks" / (config + ".json")).read_text())["robot"]
        pose = robot["robot_init_pose"]
        if (
            robot["robot_cfg"] != "G2_omnipicker.json"
            or "G2_omnipicker" not in TASK_INFO_DICT[name]
            or not {"position", "quaternion"} <= pose.get("workspace_00", pose).keys()
        ):
            raise ValueError(f"Missing fixed-base G2 preset: {task}")
        scenes[task] = dict(name=name, config=config, key=key)
    return scenes


def check_layouts(scenes, tasks, pool):
    # ls-tree reads the pinned tree even with a sparse checkout. Never fetch missing Git blobs.
    base = (CONFIG / "llm_task").relative_to(SOURCE)
    tree = git("ls-tree", "-r", REV, "--", base)
    blobs = {}
    for line in tree.splitlines():
        header, name = line.split("\t", 1)
        blobs[Path(name).relative_to(base)] = header.split()[-1]

    def check(rel):
        data = (LAYOUTS / rel).read_bytes()
        oid = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        if blobs.get(rel) != oid:
            raise ValueError(f"Layout does not match pinned Genie Sim: {rel}")
        if rel.name == "instructions.json" and not json.loads(data)["instructions"]:
            raise ValueError(f"Empty instructions: {rel}")

    paths = (
        Path(spec["name"]) / str(i) / name
        for task, spec in scenes.items()
        for i in range(tasks[task])
        for name in ("instructions.json", "scene.usda")
    )
    list(pool.map(check, paths))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--workers", type=int, default=6, help="Concurrent file checks or downloads"
    )
    parser.add_argument(
        "--fetch", action="store_true", help="Fetch missing index and ModelScope assets"
    )
    parser.add_argument(
        "--output", type=Path, help="Staging directory supplied by setup_robocoliseum.sh"
    )
    args = parser.parse_args()
    if args.fetch and not args.output:
        parser.error("Use setup_robocoliseum.sh --fetch")
    if git("rev-parse", "HEAD") != REV:
        parser.error(f"Initialize benchmarks/genie_sim at {REV}")
    if not LAYOUTS.is_dir():
        parser.error("Link the pinned llm_task directory as assets/genie_sim-layouts first")
    staging = args.output if args.fetch else None
    ensure_file(INDEX, INDEX_SHA, INDEX_URL, staging)
    index = json.loads(gzip.decompress(INDEX.read_bytes()))
    scenes = presets(index)
    records = {task: index["tasks"][s["key"]] for task, s in scenes.items()}
    tasks = {task: record["instances"] for task, record in records.items()}
    if len(tasks) != 29 or sum(tasks.values()) != 749:
        raise ValueError("Expected the 29 G2 practice tasks and 749 pinned layouts")
    files = sorted({i for record in records.values() for i in record["files"]})
    src = index["sources"]["modelscope"]

    def check_asset(i):
        path, size, digest = index["files"][i]
        query = urlencode(dict(Source="SDK", Revision=src["revision"], FilePath=path, View=False))
        url = f"{src['endpoint']}/api/v1/datasets/{src['dataset']}/repo?{query}"
        ensure_file(DATA / path, digest, url, staging, size)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        check_layouts(scenes, tasks, pool)
        print(
            f"Verified {sum(tasks.values())} layouts. Checking {len(files)} assets...", flush=True
        )
        list(pool.map(check_asset, files))
    print(f"Verified {len(files)} SHA-256 digests for {len(tasks)} G2 practice tasks (no scoring)")
    if args.output:
        for name, payload in (("scenes", scenes), ("tasks", tasks)):
            (args.output / (name + ".json")).write_text(json.dumps(payload, indent=2) + "\n")


if __name__ == "__main__":
    main()
