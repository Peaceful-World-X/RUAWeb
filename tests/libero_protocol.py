"""Use a test-only server. Exercise Pro configuration validation and real step limits."""

import asyncio
import sys

from client import Client


async def test(port):
    client = Client(port)
    await client.connect()
    try:
        options = dict(platform="liberopro", task="libero_spatial-1", seed=0, standard=True)
        for key in ["D19", "S00", "../BASE", None, ["BASE"]]:
            old = client.episode
            try:
                await client.call("open", **options, proCase=key)
            except RuntimeError as exc:
                assert exc.args[0]["type"] == "reject" and client.episode == old
            else:
                raise AssertionError(f"Invalid case accepted {key}")
        for case in ["S16", "D01", "S21", "S06"]:
            cfg = dict(options, proCase=case)
            await client.call("open", **cfg)
            f = client.frame
            assert f["seed"] == 0 and case in f["detail"] and len(f["images"]) == 3
            assert (f["camera"] is None) == (case == "S16")
            await client.call("advance", steps=2)
            assert client.frame["step"] == 2
            if case == "S16":
                await client.ws.close()
                await asyncio.sleep(0.3)
                client = Client(port)
                await client.connect()
                assert client.config == cfg and client.frame["step"] == 2
            print("PASS", case, f["detail"], flush=True)
        for key, task in [
            ("liberopro", "libero_spatial-1"),
            ("libero", "open_the_middle_drawer_of_the_cabinet"),
        ]:
            await client.call("open", platform=key, task=task, seed=49, standard=True)
            limit = client.frame["limit"]
            await client.call("advance", steps=limit + 1)
            assert client.frame["step"] == limit and client.frame["end"] == "limit"
            await client.call("open", platform=key, task=task, seed=49, standard=False)
            await client.call("advance", steps=limit + 1)
            assert client.frame["step"] == limit + 1 and client.frame["end"] is None
            print("PASS limits", key, limit, flush=True)
    finally:
        await client.ws.close()


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(test(sys.argv[1]), 300))
