"""Validate the official task modules, configs and the installed layout set."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from adapters._catalog import platform_rows  # noqa: E402

native = ROOT / "benchmarks/RoboDojo"
base = native / "task/RoboDojo"
tasks = platform_rows("dojo")
keys = {t["id"] for t in tasks}
cfg = {p.stem for p in (base / "config").glob("*.yml") if not p.name.startswith("_")}
assert keys == cfg and len(keys) == len(tasks) == 54, (keys - cfg, cfg - keys)
assert sum(t.endswith("_random") for t in keys) == 12
layout = native / "Assets/Eval_Layout/RoboDojo/arx_x5/0"
files = {f.name for f in layout.glob("*.json")}
for task in tasks:
    key = task["id"]
    assert (base / "tasks" / f"{key}.py").is_file(), key
    ids = sorted(
        int(name[len(key) + 1 : -5])
        for name in files
        if name.startswith(key + "_") and name[len(key) + 1 : -5].isdigit()
    )
    assert ids and ids == list(range(len(ids))), key
    assert task["layouts"] == len(ids), (key, task["layouts"], len(ids))
print(len(tasks), "configs,", sum(t["layouts"] for t in tasks), "layouts")
