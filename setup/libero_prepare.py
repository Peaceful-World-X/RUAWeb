"""Index the pinned SDK for one isolated LIBERO worker."""

import hashlib
import json
import os
import pickletools
from pathlib import Path
import sys
from zipfile import ZipFile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DEST = Path(os.environ["LIBERO_CONFIG_PATH"])
SOURCE = Path(os.environ["LIBERO_SDK"])
SDK = SOURCE / "libero/libero"
PRO = DEST.name == "liberopro"
MANIFEST_DIR = SOURCE.parent / "service-source/assets"


def save_json(name, data):
    tmp = DEST / (name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(DEST / name)


def read_states(path):
    """Read the fixed releases' single C-order NumPy array without executing pickle."""
    with ZipFile(path) as archive:
        payload = archive.read("archive/data.pkl")

    # Protocol 2 encodes the raw bytes as a Latin-1 string. Neither SDK stores
    # tensor objects. The integers describe array/dtype versions, shape and flags.
    # Check this signature before interpreting bytes as little-endian float64.
    strings, flags, integers = [], [], []
    for op, value, _ in pickletools.genops(payload):
        if op.name == "BINUNICODE":
            strings.append(value)
        elif op.name in {"NEWFALSE", "NEWTRUE"}:
            flags.append(op.name == "NEWTRUE")
        elif op.name.startswith("BININT"):
            integers.append(value)
    if (
        len(strings) != 5
        or strings[:4] != ["b", "latin1", "f8", "<"]
        or flags != [False, True, False]
        or len(integers) != 8
        or integers[:3] != [0, 1, 50]
        or integers[4:] != [3, -1, -1, 0]
    ):
        raise ValueError(f"Unsupported LIBERO state format in {path}")
    rows, columns = integers[2:4]
    states = np.frombuffer(strings[-1].encode("latin1"), dtype="<f8")
    if states.size != rows * columns or columns <= 0 or not np.isfinite(states).all():
        raise ValueError(f"Invalid initial states in {path}")
    return states.reshape(rows, columns)


def classic_index():
    for init in sorted(SDK.glob("init_files/*/*.pruned_init")):
        suite, name = init.parent.name, init.stem
        bddl = SDK / "bddl_files" / suite / (name + ".bddl")
        # Upstream's default evaluation config sets max_steps=600.
        yield name, init, {"bddl": str(bddl), "suite": suite, "limit": 600, "settle": 5}


def pro_index():
    manifest = json.loads((MANIFEST_DIR / "task_manifest.json").read_text())
    cases = {}
    for item in manifest["tasks"]:
        bddl = MANIFEST_DIR / item["bddl_path"]
        if hashlib.sha256(bddl.read_bytes()).hexdigest() != item["bddl_sha256"]:
            raise ValueError(f"Corrupt BDDL {bddl}")
        key = f"{item['suite']}-{item['base_task_id']}"
        variants = cases.setdefault(key, {})
        case = item["case_id"]
        if case in variants:
            raise ValueError(f"Duplicate perturbation {key} {case}")
        variants[case] = {
            "bddl": str(bddl),
            "limit": item["max_steps"],
            "settle": item["reset_stabilization_steps"],
        }

    for key, variants in cases.items():
        suite = key.rsplit("-", 1)[0]
        base = variants["BASE"]
        name = Path(base["bddl"]).stem.removeprefix("BASE__")
        init = SDK / "init_files" / suite / (name + ".pruned_init")
        yield key, init, dict(base, suite=suite, cases=variants)


def main():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from adapters._catalog import platform_rows

    ids = {task["id"] for task in platform_rows(DEST.name)}
    (DEST / "states").mkdir(exist_ok=True)
    (DEST / "datasets").mkdir(exist_ok=True)
    paths = {
        "benchmark_root": SDK,
        "bddl_files": SDK / "bddl_files",
        "init_states": SDK / "init_files",
        "assets": SDK / "assets",
        "datasets": DEST / "datasets",
    }
    for path in paths.values():
        if not path.is_dir():
            raise FileNotFoundError(path)

    tasks, scenes = {}, {}
    for key, init, scene in pro_index() if PRO else classic_index():
        if key not in ids or key in tasks or not Path(scene["bddl"]).is_file():
            raise ValueError(f"Invalid task {key} in {init}")
        states = read_states(init)
        tmp = DEST / "states" / (key + ".tmp.npy")
        np.save(tmp, states, allow_pickle=False)
        tmp.replace(DEST / "states" / (key + ".npy"))
        tasks[key] = len(states)
        scenes[key] = scene
    if ids != tasks.keys():
        raise ValueError(f"Catalog mismatch: {ids ^ tasks.keys()}")
    save_json("config.yaml", {k: str(v) for k, v in paths.items()})
    if PRO:
        save_json("cases.json", {k: sorted(v["cases"]) for k, v in scenes.items()})
    save_json("scenes.json", scenes)
    save_json("tasks.json", tasks)
    (DEST / "standard.flag").touch()
    print(DEST.name, len(tasks), "tasks", sum(tasks.values()), "initial states")


if __name__ == "__main__":
    main()
