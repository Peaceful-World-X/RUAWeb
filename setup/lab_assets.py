"""Verify RoboLab-120 against the pinned Git tree and prepare its offline USD overlays."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "benchmarks/RoboLab"
ASSETS = ROOT / "assets/RoboLab"
OFFLINE = ROOT / "assets/RoboLab-offline"
REV = "364f1b8888b6e15f45a87bc918f815cc5ac845ab"
S3 = "https://omniverse-content-production.s3-us-west-2.amazonaws.com/"
ROBOT = "assets/robots/franka_robotiq_2f_85_flattened.usd"
HDR = "assets/backgrounds/default/home_office.exr"
# Only these dependencies of the robot and crate have no file in upstream LFS.
RUBBER = "Materials/2023_1/Base/Plastics/"
CRATE = "Assets/Isaac/4.5/Isaac/Props/KLT_Bin/"
S3_HASHES = {
    "Rubber_Textured.mdl": "c9bcb7378897899c987f1629470929bf2e857196d3342c773f45c689f6e935d7",
    "Rubber_Textured/Rubber_Textured_BaseColor.png": "25e715d7c65ba33a1c920d0e5c8ba119f3737c0dec183bc1cbec67b25fa19054",
    "Rubber_Textured/Rubber_Textured_Normal.png": "c9897ec963a360ff3c62b15013c88a8f7aa7534bbfea92251bf80e2a0933ff6a",
    "Rubber_Textured/Rubber_Textured_ORM.png": "e6368c9d99e2759151dc6205f107e6a87516884ab084ed3264efe4f63536b199",
    "small_KLT_visual_collision.usd": "2e6172432c1b5ee2b7ea047229e070ccf1d49b69d01b4796c0445531af392bb9",
    "small_KLT_visual.usd": "2810154bdae1532dea35603024a0fefd94eaf3909cecc5edbe09b6cb510e3a2b",
    "Materials/Textures/FOF_Map_Labels_D.png": "7ed4642ab31d970e22c7edf62508347c6fbb14bfdf47487696a6a9a681359f22",
    "Materials/Textures/FOF_Map_Magenta_Box_D.png": "191e3e8f6b583dc35232f5079d18b421f97dd09d79b374b03b1b1745dd9d8477",
    "Materials/Textures/FOF_Mesh_Labels_D.png": "7ed4642ab31d970e22c7edf62508347c6fbb14bfdf47487696a6a9a681359f22",
}


# Generated with the pinned Isaac image. These layers shadow (never replace) upstream files.
OVERLAYS = {
    "franka_robotiq_2f_85_flattened.usd": "381f3c1fe5c1e3cff667a8bffda63109178fd494858602bef08f794aa70b9e04",
    "grey_bin.usd": "b2f53f4a25906442d89194a3572b3c47e3e0b3355adc67281346c4178fba80a6",
    "table_maple.usd": "79e2e562170204b668ec194edb10eca5dbb92721e0daf443b66cb91a25623d6b",
    "table_oak.usd": "dd110026e8aa7abdd619166ec998a23a6147e8874e0ad9222df539300605d6f4",
    "bananas_5_in_crate.usda": "a66ea1d6b016860362f4fd9e2ef82d360f256036c300d526083a504c8f5bdaff",
    "bottles_crate.usda": "1dc62401be76957b737babd02d46cb83d92a8f55fe283aa865f28eecaf326bdd",
}
REFS_SHA = "400ec36c67ec3e0b6efa6c16d66c5df8788c0d9e3ea6a954320345a7e474ab89"


def verify(path, expected):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            if chunk.startswith(b"version https://git-lfs.github.com/spec/v1"):
                raise ValueError(f"Unresolved LFS pointer: {path}. Run git lfs pull before setup.")
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch: {path}")


def manifest():
    """Read Git blobs in bulk, independently of whether LFS has smudged the checkout."""
    git = ["git", "-C", SOURCE]
    if subprocess.check_output(git + ["rev-parse", "HEAD"], text=True).strip() != REV:
        raise ValueError(f"Initialize benchmarks/RoboLab at {REV}")
    listing = subprocess.check_output(git + ["ls-tree", "-r", "-z", REV, "--", "assets"])
    entries = [row.split(b"\t", 1) for row in listing.rstrip(b"\0").split(b"\0")]
    objects = b"".join(header.split()[-1] + b"\n" for header, _ in entries)
    stream = io.BytesIO(subprocess.check_output(git + ["cat-file", "--batch"], input=objects))
    files = {}
    for _, name in entries:
        size = int(stream.readline().split()[-1])
        data = stream.read(size)
        stream.read(1)  # Git's trailing newline
        oid = re.search(rb"^oid sha256:([0-9a-f]{64})$", data, re.MULTILINE)
        files[name.decode()] = oid[1].decode() if oid else hashlib.sha256(data).hexdigest()
    return files


def task_scenes():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from adapters._catalog import platform_rows

    catalog = {r["id"]: r["name"].strip() for r in platform_rows("lab")}
    tasks = SOURCE / "robolab/tasks"
    metadata = json.loads((tasks / "_metadata/task_metadata.json").read_text())
    scenes = {
        row["task_name"]: "assets/scenes/" + row["scene"]
        for row in metadata
        if catalog.get(row["task_name"]) == row["instruction"].strip()
        and (tasks / row["filename"]).is_file()
    }
    if len(scenes) != 120 or scenes.keys() != catalog.keys():
        raise ValueError("RoboLab catalog does not match the 120 pinned DROID tasks")
    return scenes


def prepare_offline(staging, layers):
    if OFFLINE.resolve() != OFFLINE or OFFLINE.exists():
        raise FileExistsError(
            "Preserving assets/RoboLab-offline. Use setup without --fetch for existing assets."
        )
    dest = staging.resolve() / "offline"
    dest.mkdir()
    for name, digest in S3_HASHES.items():
        path = dest / name
        path.parent.mkdir(parents=True, exist_ok=True)
        url = S3 + (RUBBER if name.startswith("Rubber") else CRATE) + name
        subprocess.run(
            ["curl", "-fsSL", "--retry", "3", "--max-time", "420", "-o", path, url], check=True
        )
        verify(path, digest)

    # Isaac's USD libraries are image-specific. Only the private staging directory is writable.
    image = os.environ.get("LAB_IMAGE", "nvcr.io/nvidia/isaac-lab:2.3.2")
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--pull=never",
            "--network=none",
            "--read-only",
            "-i",
            "--tmpfs",
            "/tmp:rw,exec,size=256m,mode=1777",
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
            "-v",
            f"{ASSETS.resolve(strict=True)}:/lab/RoboLab/assets:ro",
            "-v",
            f"{ROOT}/setup/lab_offline.py:/prepare.py:ro",
            "-v",
            f"{dest}:/offline",
            "--entrypoint",
            "/bin/bash",
            image,
            "-ec",
            """
            cd /isaac-sim
            source setup_python_env.sh
            usd=$(echo /isaac-sim/extscache/omni.usd.libs-*)
            export PYTHONPATH=$usd:$PYTHONPATH LD_LIBRARY_PATH=$usd/bin:$LD_LIBRARY_PATH
            /isaac-sim/kit/python/bin/python3 /prepare.py
            chown "$1" /offline/*.usd /offline/*.usda /offline/refs.json
         """,
            "bash",
            f"{os.getuid()}:{os.getgid()}",
        ],
        input=json.dumps(sorted(layers)),
        text=True,
        check=True,
    )
    return dest


def check_offline(path, layers):
    for name, digest in {**S3_HASHES, **OVERLAYS}.items():
        verify(path / name, digest)
    refs = json.loads((path / "refs.json").read_text())
    selected = {name: sorted(refs[name]) for name in layers}
    if hashlib.sha256(json.dumps(selected, sort_keys=True).encode()).hexdigest() != REFS_SHA:
        raise ValueError("Unexpected RoboLab USD dependency list in refs.json")
    return {
        os.path.normpath(os.path.join(os.path.dirname(name), ref))
        for name, items in selected.items()
        for ref in items
        if ref not in ("OmniPBR.mdl", "gltf/pbr.mdl") and "://" not in ref
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fetch", action="store_true", help="Build offline copies from NVIDIA and local LFS files"
    )
    parser.add_argument("--output", type=Path, help="Staging directory supplied by setup_lab.sh")
    args = parser.parse_args()
    if args.fetch and not args.output:
        parser.error("Use setup_lab.sh --fetch")
    if not ASSETS.is_dir():
        parser.error("Link the RoboLab LFS assets as assets/RoboLab first")
    files = manifest()
    tasks = task_scenes()
    scenes = set(tasks.values())
    checked = set()

    def check(name):
        verify(ASSETS / Path(name).relative_to("assets"), files[name])

    def check_group(names):
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(check, sorted(names - checked)))
        checked.update(names)

    check_group(scenes | {ROBOT, HDR})
    required = {
        name
        for name in files
        if name.startswith(("assets/materials/", "assets/fixtures/textures/"))
    }
    required.update(
        {
            "assets/fixtures/Props/instaceable_meshes.usd",
            "assets/objects/ycb/textures/obj_000010.png",
            "assets/objects/ycb/textures/obj_000013.png",
        }
    )
    for scene in scenes:
        text = (ASSETS / Path(scene).relative_to("assets")).read_text()
        for ref in re.findall(r"@([^@\n]+)@", text):
            if ref != "OmniPBR.mdl" and not ref.endswith("small_KLT_visual_collision.usd"):
                required.add(os.path.normpath(os.path.join(os.path.dirname(scene), ref)))
    check_group(required)
    layers = {name for name in checked if name.endswith(".usd")}
    offline = prepare_offline(args.output, layers) if args.fetch else OFFLINE
    check_group(check_offline(offline, layers))
    if args.fetch:
        offline.rename(OFFLINE)
    print(
        f"Verified {len(checked)} RoboLab files, {len(S3_HASHES)} NVIDIA dependencies and "
        f"{len(OVERLAYS)} overlays for {len(tasks)} tasks in {len(scenes)} scenes"
    )
    if args.output:
        index = dict.fromkeys(sorted(tasks), 1)
        (args.output / "tasks.json").write_text(json.dumps(index, indent=2) + "\n")


if __name__ == "__main__":
    main()
