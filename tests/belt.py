from client import Client, asyncio, sys


async def run():
    c = Client(sys.argv[1])
    await c.connect()
    if (
        not c.frame
        or c.config["seed"] != 8
        or c.frame["task"] != "match_and_pick_from_conveyor"
        or c.frame["step"] > 330
    ):
        await c.open("match_and_pick_from_conveyor", seed=8, standard=True)

    async def pose(z):
        await c.call("move", absolute=True, poses={"right": [228, -66.5, z + 152.65, 0, 80, 90]})

    if not c.frame["step"]:
        await c.call("advance", steps=268)
    await pose(942)
    if c.frame["step"] < 358:
        await c.call("advance", steps=358 - c.frame["step"])
    await pose(858)
    await c.call("move", grips={"right": 0})
    await pose(977)
    await c.ws.close()


asyncio.run(run())
