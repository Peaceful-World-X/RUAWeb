"""Run from the host, with no HTTP service. Exercises only the isolated lab worker."""

import base64
import json
import math
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def main(task="AnimalsInBinTask", second="BananasInCrateTask"):
    worker = subprocess.Popen(
        [str(ROOT / "runtime/lab/python"), "-u", "app/bench_worker.py", "lab"],
        cwd=ROOT,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    start = time.monotonic()

    def receive():
        line = worker.stdout.readline()
        assert line.startswith(b"RDW "), line[:150]
        return json.loads(line[4:])

    def command(op, episode=1, **fields):
        request = dict(op=op, episode=episode, id=op, **fields)
        worker.stdin.write((json.dumps(request) + "\n").encode())
        worker.stdin.flush()
        frame = None
        while True:
            event = receive()
            assert event["type"] != "error", event
            if event["type"] == "frame":
                frame = event
            if event["type"] == "done":
                assert frame is not None
                cam = frame["camera"]
                assert len(cam["matrix"]) == 3 and cam["height"] > 0
                if op == "open":
                    print("CAMERA", cam, flush=True)
                assert len(frame["views"]) == len(frame["images"]) == 3
                assert all(base64.b64decode(x).startswith(b"\xff\xd8") for x in frame["images"])
                print(
                    round(time.monotonic() - start, 2),
                    op,
                    frame["task"],
                    frame["standard"],
                    frame.get("binaryGrip"),
                    frame["step"],
                    frame["limit"],
                    frame["arms"],
                    [len(x) for x in frame["images"]],
                    frame["score"],
                    flush=True,
                )
                return frame

    try:
        assert receive()["type"] == "warm"
        initial = command("open", task=task, seed=0, standard=False)
        assert initial["step"] == 0
        moved = command("move", poses={"left": [20, 0, 0, 0, 0, 0]})
        assert moved["images"] != initial["images"]
        x0 = initial["arms"]["left"]["pose"][0]
        assert math.isclose(moved["arms"]["left"]["pose"][0], x0 + 20, abs_tol=3)
        grip = command("move", grips={"left": 50})
        assert abs(grip["arms"]["left"]["opening"] - 50) < 3
        command("advance", steps=2)
        if second:
            reset = command("open", episode=2, task=second, seed=0, standard=True)
            assert reset["step"] == 0 and reset["limit"] > 0
            command("advance", episode=2, steps=2)
    finally:
        worker.stdin.close()
        worker.wait(timeout=45)
    print("PASS", flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
