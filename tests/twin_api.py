"""Run against an idle, dedicated RUAWeb test port. No simulator bypasses."""

import asyncio
import sys

from client import Client


async def check(port):
    c = Client(port)
    await c.connect()

    async def load(task):
        await c.call("open", platform="twin", task=task, seed=0, standard=True)
        assert c.frame["platform"] == "twin" and c.frame["task"] == task
        assert c.frame["step"] == 0 and len(c.frame["images"]) == 3

    async def reject(op, **kw):
        try:
            await c.call(op, **kw)
        except RuntimeError as exc:
            assert exc.args[0]["type"] in ("error", "reject") and not exc.args[0].get("fatal")
        else:
            raise AssertionError("Expected rejection")

    try:
        await reject("open", task="adjust_bottle", platform="dojo", seed=0, standard=False)
        await reject("open", task="stack_blocks", platform="twin", seed=0, standard=False)
        await reject("open", task="adjust_bottle", platform="twin", seed=50, standard=True)
        await load("adjust_bottle")
        await reject("move", poses={"left": [2500, 0, 0, 0, 0, 0]}, grips={"left": 0})
        await c.call("advance", steps=1)
        assert c.frame["step"] == 1 and c.frame["arms"]["left"]["opening"] > 95
        result = await c.call(
            "move", mode="linked", pivot="center", poses={"left": [0, 0, 5, 0, 0, 2]}
        )
        assert set(result["errors"]) == {"left", "right"} and not result["missed"]
        await c.call("move", absolute=True, home=True, poses={"right": c.frame["home"]["right"]})
        await c.call("advance", steps=1000)
        assert c.frame["end"] == "limit" and c.frame["step"] == c.frame["limit"]
        await reject("advance", steps=1)
        for task, above, press in [("click_bell", 1004, 960), ("click_alarmclock", 1131, 1036)]:
            await load(task)
            assert c.frame["seed"] == 0
            # Seed 0, world link6 targets in mm and degrees. Native contact
            # detection ends the episode before the final target is reached.
            for z, pitch in [(above, 60), (press, 90)]:
                await c.call(
                    "move",
                    absolute=True,
                    poses={"left": [-58, -42, z, 0, pitch, 90]},
                    grips={"left": 0},
                )
                if c.frame["end"]:
                    break
            assert c.frame["end"] == "success", task
            await reject("advance", steps=1)
        print("PASS RoboTwin control, step limit and native task success")
    finally:
        await c.ws.close()


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(check(int(sys.argv[1])), 240))
