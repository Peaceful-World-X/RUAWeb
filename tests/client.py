import asyncio
import sys
import time
import uuid
import json
import base64
from pathlib import Path
import websockets


class Client:
    def __init__(self, port):
        self.port = port
        self.folder = Path("runtime") / str(port)
        self.folder.mkdir(exist_ok=True)
        self.frame = None
        self.index = 0

    async def connect(self):
        self.ws = await websockets.connect(f"ws://127.0.0.1:{self.port}/ws", max_size=6 * 1024**2)
        hello = json.loads(await self.ws.recv())
        assert hello["type"] == "sync", hello
        self.episode = hello["episode"]
        self.config = hello.get("config")
        if self.episode and not (hello.get("last") or {}).get("fatal") and not hello["active"]:
            await self.recv()
        if hello["active"]:
            while (await self.recv())["type"] not in ("done", "error"):
                pass

    async def recv(self):
        d = json.loads(await self.ws.recv())
        if d["type"] == "frame":
            self.frame = d
            await self.ws.send(json.dumps(dict(op="ack", seq=d["seq"])))
        if "episode" in d:
            self.episode = d["episode"]
        return d

    async def call(self, op, **params):
        key = str(uuid.uuid4())
        t = time.monotonic()
        await self.ws.send(json.dumps(dict(id=key, episode=self.episode, op=op, **params)))
        first = None
        while True:
            d = await self.recv()
            if d["type"] == "frame" and first is None:
                first = time.monotonic() - t
            if d["type"] in ("error", "reject"):
                raise RuntimeError(d)
            if d["type"] == "done" and d["id"] == key:
                break
        while (
            self.frame is None
            or self.frame["episode"] != d["episode"]
            or self.frame["step"] < d["step"]
        ):
            await self.recv()
        f = self.frame
        self.index += 1
        print(
            f["task"],
            f["step"],
            op,
            round(time.monotonic() - t, 2),
            d["message"],
            f["score"],
            f["end"],
            d.get("errors", ""),
            flush=True,
        )
        with (self.folder / "commands.jsonl").open("a") as log:
            print(
                json.dumps(
                    dict(
                        command=dict(op=op, **params),
                        first=first,
                        result=d,
                        state={k: v for k, v in f.items() if k != "images"},
                    ),
                    ensure_ascii=False,
                ),
                file=log,
            )
        for i, p in enumerate(f["images"]):
            (self.folder / f"{i}.jpg").write_bytes(base64.b64decode(p))
        return d

    async def open(self, task, seed=0, standard=False):
        return await self.call("open", task=task, seed=seed, standard=standard)


async def cli():
    c = Client(sys.argv[1])
    await c.connect()
    for arg in sys.argv[2:]:
        if arg.startswith("{"):
            await c.call(**json.loads(arg))
        elif arg.isdigit():
            await c.call("advance", steps=int(arg))
        elif arg == "up":
            await c.call("move", poses=dict(left=[0, 0, 10, 0, 0, 0]))
        else:
            await c.open(arg)
    await c.ws.close()


if __name__ == "__main__":
    asyncio.run(cli())
