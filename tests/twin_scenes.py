"""Live clean scene smoke. From RoboTwin cwd, PYTHONPATH=/rua:/twin:/rua/app."""

import argparse
import base64
import gc
import json
import time
import traceback

import cv2
import numpy as np
from adapters._twin_scene import TASKS, Arm, cameras, create
from motion import SIDES, Path, error


def check(task, seed):
    start = time.monotonic()
    env, actual = create(task, seed)
    try:
        arms = {s: Arm(env.robot, s) for s in SIDES}
        path = Path(
            {s: a.pose() for s, a in arms.items()},
            dict(mode="linked", poses=dict(left=[0, 0, 10, 0, 0, 0])),
        )
        move = []
        for side, arm in arms.items():
            move.extend(arm.solve(path.goal[side]))
            move.append(arm.fraction(75 if side == "left" else 100))
        for _ in range(5):
            env.take_action(np.array(move))
            if env.eval_success:
                break
        images, camera = cameras(env, False)
        for image in images:
            rgb = cv2.imdecode(np.frombuffer(base64.b64decode(image), np.uint8), cv2.IMREAD_COLOR)
            assert rgb.shape == (480, 640, 3) and rgb.std() > 2
        assert camera["height"] > camera["table"]
        assert env.step_lim > env.take_action_cnt >= 1
        mm = [error(arm.pose(), path.goal[s])[0] for s, arm in arms.items()]
        grip = [arm.state(0)["opening"] for arm in arms.values()]
        result = dict(
            task=task,
            seed=actual,
            mm=mm,
            grip=grip,
            limit=int(env.step_lim),
            seconds=round(time.monotonic() - start, 2),
        )
        assert max(mm) < 3 and abs(grip[0] - 75) < 4 and grip[1] > 96, result
        return result
    finally:
        env.close_env()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("tasks", nargs="*")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    failures = 0
    for task in args.tasks or TASKS:
        try:
            print("PASS", json.dumps(check(task, args.seed)), flush=True)
        except Exception as exc:
            failures += 1
            print("FAIL", task, repr(exc)[:600], flush=True)
            traceback.print_exc()
        gc.collect()
    print("FAILURES", failures, flush=True)
    raise SystemExit(bool(failures))
