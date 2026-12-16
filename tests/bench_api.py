"""Live RUAWeb check. Use only an idle test port. Requires a native installation."""

import asyncio
import base64
import io
import json
import sys

from PIL import Image, ImageStat
import websockets
from client import Client


async def run(port, key, task):
    uri = f"ws://127.0.0.1:{port}/ws"
    async with websockets.connect(uri) as ws:
        d = json.loads(await ws.recv())
        assert d["type"] == "sync" and not d.get("active"), d["type"]
        caps = d["benchmarks"][key]
        assert task in caps["tasks"], caps
        print(key, len(caps["tasks"]), "/", caps["catalog"], flush=True)
    await asyncio.sleep(0.2)
    c = Client(port)
    await c.connect()
    sides = ["left"] if key in ("lab", "libero", "liberopro") else ["left", "right"]

    async def reject(op, **data):
        old = c.episode
        try:
            await c.call(op, **data)
        except RuntimeError as e:
            assert not e.args[0].get("fatal") and old == c.episode
        else:
            raise AssertionError("Invalid request accepted")

    cfg = dict(platform=key, task=task, standard=False, seed=0)
    try:
        await reject("open", **dict(cfg, seed=caps["tasks"][task]))
        await reject(
            "open", **dict(cfg, platform="lab" if key == "robocoliseum" else "robocoliseum")
        )
        if not caps["standard"]:
            await reject("open", **dict(cfg, standard=True))
        await c.call("open", **cfg)
        f = c.frame
        assert f["platform"] == key and f["task"] == task and f["step"] == 0 and f["instruction"]
        assert set(f["arms"]) == set(sides) and all(
            len(a["joints"]) == 7 for a in f["arms"].values()
        )
        assert 3 == len(f["images"]) == len(f["views"])
        for jpg in f["images"]:
            image = Image.open(io.BytesIO(base64.b64decode(jpg)))
            assert (
                image.size == (640, 480)
                and max(ImageStat.Stat(image.crop((0, 60, 640, 420))).stddev) > 3
            )
        if len(sides) == 1:
            await reject("move", grips={"right": 0})
            await reject("move", mode="linked", poses={"left": [0, 0, 1, 0, 0, 0]})
        await reject("move", poses={"left": [5000, 0, 0, 0, 0, 0]}, grips={"left": 0})
        await c.call("advance", steps=1)
        assert c.frame["step"] == 1 and c.frame["commands"] == 0
        result = await c.call("move", poses={"left": [0, 0, 10, 0, 0, 0]})
        assert not result["missed"] and c.frame["images"] != f["images"], result
        assert abs(c.frame["arms"]["left"]["pose"][2] - f["arms"]["left"]["pose"][2] - 10) < 3
        if len(sides) > 1:
            result = await c.call("move", mode="linked", poses={"left": [0, 0, 3, 0, 0, 1]})
            assert set(result["errors"]) == set(sides) and not result["missed"], result
        await c.call("move", absolute=True, home=True, poses={"left": f["home"]["left"]})
        await c.call("move", grips={"left": 50})
        assert abs(c.frame["arms"]["left"]["opening"] - 50) < 3
        await c.call("move", grips={"left": 0})
        assert c.frame["arms"]["left"]["opening"] < 12
        await c.call("move", grips={"left": 100})
        assert c.frame["arms"]["left"]["opening"] > 88
        await c.call("run")
        while not c.frame["running"] or c.frame["step"] <= result["step"] + 2:
            await c.recv()
        await c.call("pause")
        while c.frame["running"]:
            await c.recv()
        ep, step = c.episode, c.frame["step"]
        await c.ws.close()
        await asyncio.sleep(0.15)
        c = Client(port)
        await c.connect()
        assert c.episode == ep and c.frame["step"] == step and c.config == cfg
        await c.call("open", **dict(cfg, standard=caps["standard"]))
        assert c.episode != ep and c.frame["step"] == c.frame["commands"] == 0
        if key == "lab":
            assert c.frame["binaryGrip"] and c.frame["camera"] and c.frame["limit"] > 0
            await reject("move", grips={"left": 50})
        if key in ("libero", "liberopro"):
            assert c.frame["camera"] and not c.frame["binaryGrip"] and c.frame["limit"] > 0
            assert c.frame["judged"] and c.frame["score"] is None
            r = await c.call("move", poses={"left": [0, 0, 0, 0, 0, 5]}, grips={"left": 50})
            assert not r["missed"] and abs(c.frame["arms"]["left"]["opening"] - 50) < 3, r
        print("PASS", key, task, c.frame["detail"], c.frame["views"], flush=True)
    finally:
        await c.ws.close()


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(run(int(sys.argv[1]), *sys.argv[2:]), 600))
