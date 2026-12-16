"""From project root run python3 tests/robocoliseum_protocol.py [TASK ...] on the host."""

import base64
import json
from pathlib import Path
import subprocess
import sys


def read(worker):
    line = worker.stdout.readline()
    assert line.startswith(b"RDW "), line[:200]
    event = json.loads(line[4:])
    if event["type"] == "error":
        raise ValueError(event["message"])
    return event


def send(worker, episode, **command):
    payload = dict(id=episode, episode=episode, **command)
    worker.stdin.write((json.dumps(payload) + "\n").encode())
    worker.stdin.flush()
    frame = None
    while True:
        event = read(worker)
        if event["type"] == "frame":
            frame = event
            assert frame["judged"] is False and frame["score"] is None and frame["limit"] is None
            assert len(frame["images"]) == len(frame["views"]) == 3
            assert all(
                base64.b64decode(x).startswith(b"\xff\xd8") and len(x) > 2500
                for x in frame["images"]
            )
        if event["type"] == "done":
            assert frame is not None
            return frame, event


def main(names):
    tasks = json.loads(Path("runtime/robocoliseum/tasks.json").read_text())
    worker = subprocess.Popen(
        ["runtime/robocoliseum/python", "-u", "app/bench_worker.py", "robocoliseum"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    try:
        assert read(worker)["type"] == "warm"
        for idx, task in enumerate(names or tasks, 1):
            first, opened = send(worker, idx, op="open", task=task, seed=0, standard=False)
            frame, move = send(
                worker, idx, op="move", poses={"left": [0, 0, 10, 0, 0, 0]}, grips={"left": 65}
            )
            assert (
                not move["missed"]
                and frame["step"] > 0
                and frame["images"][1] != first["images"][1]
            )
            assert abs(frame["arms"]["left"]["opening"] - 65) <= 2
            print("PASS", task, opened["seconds"], move["used"], move["errors"], flush=True)
    finally:
        worker.stdin.close()
        worker.wait(timeout=60)
    assert worker.returncode == 0


if __name__ == "__main__":
    main(sys.argv[1:])
