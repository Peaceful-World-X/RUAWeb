"""Exercise real physics and three cameras per task. Shard only on idle test workers."""

import argparse
import gc
from adapters.base import SIMULATORS
import json
import os
from pathlib import Path
import time
import traceback

import numpy as np
from motion import error


def check(scene):
    before = scene.states()["left"]
    assert len(before["joints"]) == 7 and np.isfinite(before["pose"]).all()
    assert scene.instruction and not scene.end and scene.limit > 0
    images, cal = scene.cameras(False)
    assert len(images) == 3 and all(i.shape == (480, 640, 3) and i.std() > 3 for i in images)
    assert np.linalg.matrix_rank(cal["matrix"]) == 3 and cal["height"] > cal["table"]
    xyz, rot = scene.pose()
    goal = (xyz + [0.0, 0.0, 10.0], rot)
    scene.set_target({"left": goal}, {})
    for _ in range(scene.max_steps):
        scene.advance()
        mm, deg = error(scene.pose(), goal)
        if mm <= 0.5 and deg <= 0.2:
            break
    after, _ = scene.cameras(False)
    assert not np.array_equal(images[2], after[2])
    assert mm < 3 and deg < 1.15, (mm, deg)
    return dict(step=scene.step, mm=round(mm, 3), deg=round(deg, 3), limit=scene.limit)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--shards", type=int, default=1)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--task")
    args = parser.parse_args()
    root = Path(os.environ["LIBERO_CONFIG_PATH"])
    create = SIMULATORS[root.name].open
    tasks = json.loads((root / "tasks.json").read_text())
    keys = [args.task] if args.task else list(tasks)[args.shard :: args.shards]
    assert keys and all(key in tasks for key in keys)
    failed = 0
    for key in keys:
        start = time.monotonic()
        row = dict(platform=root.name, task=key, seed=args.seed)
        try:
            scene = create(key, args.seed, True)
            try:
                row.update(check(scene))
            finally:
                scene.close()
                del scene
                gc.collect()
        except Exception as exc:
            traceback.print_exc()
            row.update(error=repr(exc))
            failed += 1
        print(json.dumps(dict(row, seconds=round(time.monotonic() - start, 3))), flush=True)
    raise SystemExit(bool(failed))


if __name__ == "__main__":
    main()
