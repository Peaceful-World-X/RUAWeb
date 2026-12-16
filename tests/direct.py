"""Exercise direct controls on an isolated RUAWeb instance. Resets its scene."""

import asyncio
import math
import sys
from client import Client


async def main(port):
    c = Client(port)
    await c.connect()
    try:

        async def move(**cmd):
            step, count = c.frame["step"], c.frame["commands"]
            periods = 1
            if not c.frame["standard"]:
                for side, goal in cmd.get("grips", {}).items():
                    periods = max(
                        periods, math.ceil((c.frame["arms"][side]["opening"] - goal) / 25)
                    )
            result = await c.call("move", **cmd)
            assert c.frame["step"] == step + result["used"] and c.frame["commands"] == count + 1
            assert result["used"] >= 1 and not result["missed"]
            assert result["used"] >= periods
            if not cmd.get("poses"):
                assert result["used"] == periods
            assert len(c.frame["images"]) == 3 and not c.frame["end"]
            for side, percent in cmd.get("grips", {}).items():
                arm = c.frame["arms"][side]
                print(side, "opening", round(arm["opening"], 3), "target", percent)
                assert arm["grip"] == percent
                if not c.frame["standard"]:
                    assert abs(arm["opening"] - percent) < 1
            return result

        await c.open("stack_blocks")
        for _ in range(2):
            x = c.frame["arms"]["left"]["pose"][0]
            result = await move(poses={"left": [100, 0, 0, 0, 0, 0]})
            assert abs(c.frame["arms"]["left"]["pose"][0] - x - 100) < 3
        await c.open("stack_blocks")
        for side in ["left", "right"]:
            for percent in (0, 100, 50, 100):
                await move(grips={side: percent})
        start = c.frame["arms"]["left"]["pose"]
        result = await move(poses={"left": [0, 0, 50, 0, 0, 0]}, grips={"left": 35})
        assert abs(result["target"]["left"][2] - start[2] - 50) < 1e-5
        await c.call("advance", steps=4)
        assert abs(c.frame["arms"]["left"]["pose"][2] - start[2] - 50) < 3
        yaw = c.frame["arms"]["right"]["pose"][5]
        rotation = await move(poses={"right": [0, 0, 0, 0, 0, 30]})
        assert c.frame["arms"]["right"]["pose"][5] > yaw + 5
        assert rotation["errors"]["right"][0] < 3
        assert abs(rotation["target"]["right"][5] - yaw - 30) < 1e-5
        await c.call("advance", steps=5)
        assert abs(c.frame["arms"]["right"]["pose"][5] - yaw - 30) < 1.15
        await move(
            mode="linked", poses={"left": [0, 0, -10, 0, 0, 0]}, grips={"left": 0, "right": 25}
        )
        grip = c.frame["arms"]["left"]["grip"]
        result = await move(absolute=True, home=True, poses={"left": start})
        assert result["used"] > 1 and c.frame["arms"]["left"]["grip"] == grip
        before = c.frame
        try:
            await c.call("move", poses={"left": [0, 0, 1800, 0, 0, 0]}, grips={"left": 100})
        except RuntimeError as exc:
            assert "逆解" in str(exc)
        else:
            raise AssertionError("Unreachable goal accepted")
        await c.call("advance", steps=1)
        assert c.frame["step"] == before["step"] + 1
        assert c.frame["arms"]["left"]["grip"] == before["arms"]["left"]["grip"]
        await c.open("stack_blocks", standard=True)
        await move(poses={"left": [0, 0, 50, 0, 0, 0]}, grips={"left": 0})
        assert 0 < c.frame["arms"]["left"]["opening"] < 100
        await move(grips={"right": 0})
        print("PASS: automatic arrival and progressive closing and fast opening")
    finally:
        await c.ws.close()


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1])))
