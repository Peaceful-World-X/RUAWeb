"""Check all catalog IDs against the official DROID IK factory, no physics steps."""

import json
from pathlib import Path
import sys
import tempfile
import traceback

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from adapters import robolab as lab_scene  # noqa: E402


def main():
    lab_scene._start()
    from robolab import constants
    from robolab.core.environments.factory import get_envs
    from robolab.core.environments.config import parse_env_cfg
    from robolab.registrations.droid.auto_env_registrations_abs_ik import (
        auto_register_droid_abs_ik_envs,
    )

    constants.set_output_dir(tempfile.mkdtemp(prefix="lab-check-"))
    from adapters._catalog import platform_rows

    catalog = {row["id"]: row["name"].strip() for row in platform_rows("lab")}
    base = Path(constants.TASK_DIR)
    ok = {}
    for row in json.loads((base / "_metadata/task_metadata.json").read_text()):
        task = row["task_name"]
        if task not in catalog:
            continue
        try:
            auto_register_droid_abs_ik_envs(task_dirs=None, task=str(base / row["filename"]))
            (name,) = get_envs(task=task)
            cfg = parse_env_cfg(name, seed=0, num_envs=1, use_fabric=True)
            assert cfg.instruction["default"].strip() == catalog[task]
            assert cfg.terminations.time_out.time_out
            assert abs(cfg.sim.dt * cfg.decimation - 1 / 15) < 1e-8
            assert cfg.episode_length_s == int(row["episode_s"])
            ok[task] = 1
            print("REGISTERED", task, int(cfg.episode_length_s * 15), flush=True)
        except Exception:
            print("UNSUPPORTED", task, flush=True)
            traceback.print_exc()
    print("TOTAL", len(ok), len(catalog), flush=True)
    assert ok.keys() == catalog.keys()


if __name__ == "__main__":
    main()
