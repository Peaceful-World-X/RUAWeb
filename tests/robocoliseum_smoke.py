"""Run from the project root with runtime/robocoliseum/python -u tests/robocoliseum_smoke.py."""

import json
import sys
import time
import numpy as np
from scipy.spatial.transform import Rotation
from adapters import robocoliseum as rc


def exercise(task, seed):
    start = time.monotonic()
    scene = rc.create(task, seed, False)
    try:
        before = scene.states()
        print("INITIAL", task, seed, scene.instruction, json.dumps(before), flush=True)
        assert not scene.judged and scene.limit is None and scene.end is None and scene.step == 0
        assert set(before) == {"left", "right"}
        frames, _ = scene.cameras(False)
        assert len(frames) == 3 and all(
            im.shape == (480, 640, 3) and im.dtype == np.uint8 and im.std() > 4 for im in frames
        )
        print(
            "RGB",
            task,
            "seconds",
            round(time.monotonic() - start, 2),
            [round(float(im.std()), 2) for im in frames],
            flush=True,
        )
        targets = {}
        for s, a in before.items():
            p = a["pose"]
            targets[s] = (
                np.array(p[:3]) + [0.0, 0.0, 15.0],
                Rotation.from_euler("xyz", p[3:], degrees=True),
            )
        try:
            scene.set_target(
                dict(targets, right=(np.array([5000, 0, 0]), Rotation.identity())), {"left": 20}
            )
        except ValueError:
            assert before == scene.states()
        else:
            raise AssertionError("unreachable pose accepted")
        scene.set_target(targets, {"left": 15.0, "right": 55.0})
        for _ in range(45):
            scene.advance()
        now = scene.states()
        dist = {
            s: float(np.linalg.norm(np.asarray(now[s]["pose"][:3]) - targets[s][0])) for s in now
        }
        print("MOVED", task, dist, json.dumps(now), flush=True)
        assert scene.step == 45 and max(dist.values()) < 2.0
        assert all(now[s]["width"] < before[s]["width"] - 5 for s in now)
        assert abs(now["left"]["opening"] - 15.0) < 2 and abs(now["right"]["opening"] - 55.0) < 2
        updated, _ = scene.cameras(True)
        assert all(np.any(a != b) for a, b in zip(frames, updated))
        scene.hold()
        scene.advance()
        scene.set_target(targets, {}, home=True)
        for _ in range(40):
            scene.advance()
        assert all(
            np.linalg.norm(np.subtract(scene.states()[s]["pose"][:3], before[s]["pose"][:3])) < 2
            for s in now
        )
        print("PASS", task, seed, scene.step, flush=True)
    finally:
        scene.close()


if __name__ == "__main__":
    for item in sys.argv[1:] or ["pick_block_color:0", "pick_billiards_color:1"]:
        name, _, layout = item.partition(":")
        exercise(name, int(layout or 0))
