"""Layout 0, wrist commands derived from the three-block center stack demonstration."""

from client import Client, asyncio, sys
import math


async def run():
    c = Client(sys.argv[1])
    await c.connect()
    if c.frame is None or c.frame["task"] != "stack_blocks" or c.frame["step"] or len(sys.argv) > 2:
        await c.open("stack_blocks", standard=True)
    home = c.frame["arms"]["right"]["pose"]

    async def at(x, y, z):
        return await c.call(
            "move",
            absolute=True,
            poses={"right": [x, y - 77.5, z + 155 * math.sin(math.pi / 3), 0, 60, 90]},
        )

    for x, y, h, drop in [
        (377.95, -169, 925, 802),
        (244.33, -227.86, 887, 818),
        (322.85, -54.71, 887, 854),
    ]:
        await at(x, y, h)
        if h > 900:
            await at(x, y, 815)
        await at(x, y, 779 if h > 900 else 781)
        await c.call("move", grips={"right": 0})
        await at(x, y, h)
        await at(0, -140, h)
        await at(0, -140, 783 if h > 900 else drop)
        await c.call("move", grips={"right": 100})
        await at(0, -140, 887)
    await c.call("move", absolute=True, poses={"right": home})
    await c.ws.close()


asyncio.run(run())
