from client import Client, asyncio, sys
import math


async def run():
    c = Client(sys.argv[1])
    await c.connect()
    if (
        not c.frame
        or c.frame["task"] != "press_by_number"
        or c.config["seed"] != 14
        or c.frame["step"]
    ):
        await c.open("press_by_number", seed=14, standard=True)
    left, right = "left", "right"
    home = {s: a["pose"] for s, a in c.frame["arms"].items()}

    def wrist(x, z):
        return [x, -247.5, z + 155 * math.sin(math.pi / 3), 0, 60, 90]

    async def place(poses, grip=None):
        for side in [right, left]:
            if c.frame["end"]:
                break
            await c.call(
                "move",
                absolute=True,
                poses={side: poses[side]},
                grips={} if grip is None else {side: grip},
            )

    async def press(side, x):
        for z in [788, 841]:
            await c.call("move", absolute=True, poses={side: wrist(x, z)})

    await place({left: wrist(-150, 841), right: wrist(150, 841)}, 0)
    await press(left, -150)
    await press(left, -150)
    await press(right, 150)
    await place({left: wrist(0, 841), right: wrist(240, 880)})
    await press(left, 0)
    await place({left: wrist(-150, 841), right: wrist(150, 841)})
    await press(right, 150)
    await place(home, 100)
    await c.ws.close()


asyncio.run(run())
