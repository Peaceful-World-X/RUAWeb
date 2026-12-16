"""Confirm the native success signal against a cached successful demo's endpoint.

This is a fixture test for the detector. It never runs on the active service.
"""

import hashlib
from adapters.base import SIMULATORS
import json
import os
from pathlib import Path

import numpy as np

root = Path(os.environ["LIBERO_CONFIG_PATH"])
name = "open_the_middle_drawer_of_the_cabinet"
entry = hashlib.sha256(name.encode()).hexdigest()[:16]
fixture = root.parent / "catalog-video/libero-hq/states" / (entry + ".npz")
with np.load(fixture, allow_pickle=False) as demo:
    assert str(demo["id"]) == name
    terminal = demo["states"][-1]
catalog = json.loads((root / "scenes.json").read_text())
task = next(
    k for k, cfg in catalog.items() if Path(cfg["bddl"]).stem.removeprefix("BASE__") == name
)
scene = SIMULATORS[root.name].open(task, 0, True)
try:
    assert not scene.end and not scene.env.check_success()
    assert scene.env.get_sim_state().shape == terminal.shape
    scene.env.set_init_state(terminal)
    scene.hold()
    scene.advance()
    assert scene.env.check_success() and scene.end == "success"
    print("PASS", root.name, task, scene.end)
finally:
    scene.close()
