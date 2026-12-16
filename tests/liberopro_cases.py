"""One real reset, three observations and a physics step per non-BASE case."""

import argparse
import gc
import json
import os
from pathlib import Path
import time
import traceback

import numpy as np
from adapters.liberopro import create


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--shards", type=int, default=1)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--case")
    parser.add_argument("--task")
    args = parser.parse_args()
    root = Path(os.environ["LIBERO_CONFIG_PATH"])
    variants = json.loads((root / "cases.json").read_text())
    work = [
        (key, case)
        for key, ids in variants.items()
        for case in ids
        if case != "BASE"
        and (not args.case or args.case == case)
        and (not args.task or args.task == key)
    ]
    assert 0 <= args.shard < args.shards <= len(work)
    failed = 0
    for key, case in work[args.shard :: args.shards]:
        start = time.monotonic()
        row = dict(task=key, case=case, seed=args.seed)
        try:
            scene = create(key, args.seed, True, case=case)
            try:
                plan = scene.env.get_perturbation_plan()
                assert plan["case_id"] == case and plan["mechanisms"]
                assert not scene.end and scene.instruction
                xyz, rot = scene.pose()
                scene.set_target({"left": (xyz + [0.0, 0.0, 5.0], rot)}, {})
                scene.advance()
                state = scene.states()["left"]
                assert np.isfinite(state["pose"] + state["joints"]).all()
                images, _ = scene.cameras(False)
                assert len(images) == 3 and all(img.shape == (480, 640, 3) for img in images)
                assert scene.step == 1 and scene.limit > 0
                row.update(mechanisms=plan["mechanisms"])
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
