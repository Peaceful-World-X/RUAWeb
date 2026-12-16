"""Check the actual worker imports and read-only data, without a scene or socket."""

import importlib
import json
import os
import sys
from pathlib import Path


def check_dojo():
    for package in (
        "aiohttp",
        "PIL.Image",
        "adapters.robodojo",
        "client_server.ws.model_client",
        "env.camera_manager.capture.render_sync",
        "isaaclab.app",
        "curobo",
        "omegaconf",
        "shapely",
        "rtree",
    ):
        importlib.import_module(package)

    assets = Path(os.environ["NATIVE_ROOT"]) / "Assets"
    layout = assets / "Eval_Layout/RoboDojo/arx_x5/0/stack_bowls_0.json"
    json.loads(layout.read_text())
    robot = assets / "Robots/x5"
    for name in ("X5A.urdf", "curobo.yml"):
        if not (robot / name).is_file():
            raise SystemExit(f"Missing {robot / name}. See setup/AI_INSTALL.md")
    return robot / "ARX.usd"


def check_twin():
    from adapters import robotwin

    if len(robotwin.TASKS) != 50:
        raise SystemExit("Expected the pinned 50-task RoboTwin catalog")
    for task in robotwin.TASKS:
        importlib.import_module(f"envs.{task}")
    print(f"Imported {len(robotwin.TASKS)} RoboTwin task modules")
    return Path("assets/embodiments/aloha-agilex/config.yml")


if __name__ == "__main__":
    platform = sys.argv[1]
    asset = {"dojo": check_dojo, "twin": check_twin}[platform]()
    with asset.open("rb") as stream:
        header = stream.read(64)
    if not header or header.startswith(b"version https://git-lfs.github.com/"):
        raise SystemExit(f"Missing asset data at {asset}")
    if os.getuid() == 0 or os.access(asset, os.W_OK) or os.access(__file__, os.W_OK):
        raise SystemExit("Expected non-root execution and read-only code and assets")
    version = sys.version.split()[0]
    print(f"{platform} imports and mounts OK | Python {version} | UID {os.getuid()}")
