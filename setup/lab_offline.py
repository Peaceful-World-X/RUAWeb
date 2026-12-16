"""Export local USD overlays in an isolated Isaac container. Never edit the input layers."""

import json
from pathlib import Path
import sys

from pxr import Sdf, UsdUtils

ASSETS = Path("/lab/RoboLab/assets")
OUTPUT = Path("/offline")
CRATE_URL = (
    "https://omniverse-content-production.s3-us-west-2.amazonaws.com/"
    "Assets/Isaac/4.5/Isaac/Props/KLT_Bin/small_KLT_visual_collision.usd"
)


def local_path(ref):
    if not ref.startswith(
        ("https://omniverse-content-production.", "http://omniverse-content-production.")
    ):
        return ref
    name = ref.rsplit("/", 1)[-1]
    if name == "011_banana_COLOR.png":
        return "../objects/ycb/textures/obj_000010.png"
    if name == "024_bowl_COLOR.png":
        return "../objects/ycb/textures/obj_000013.png"
    if name == "Rubber_Textured.mdl":
        return "/lab/offline/Rubber_Textured.mdl"
    if "DigitalTwin" in ref:
        return ("./materials/" if name.endswith(".mdl") else "./textures/") + name
    return "../materials/" + ref.split("/Materials/")[-1]


def main():
    for name in (
        "robots/franka_robotiq_2f_85_flattened.usd",
        "fixtures/grey_bin.usd",
        "fixtures/table_oak.usd",
        "fixtures/table_maple.usd",
    ):
        layer = Sdf.Layer.FindOrOpen(str(ASSETS / name))
        UsdUtils.ModifyAssetPaths(layer, local_path)
        if not layer.Export(str(OUTPUT / Path(name).name)):
            raise RuntimeError(f"Could not export {name}")

    for name in ("bananas_5_in_crate.usda", "bottles_crate.usda"):
        text = (ASSETS / "scenes" / name).read_text()
        if CRATE_URL not in text:
            raise ValueError(f"Missing NVIDIA KLT reference in {name}")
        (OUTPUT / name).write_text(
            text.replace(CRATE_URL, "/lab/offline/small_KLT_visual_collision.usd")
        )

    # Only inspect the selected DROID layers. Full LFS checkouts also contain unrelated scenes.
    refs = {}
    for name in json.load(sys.stdin):
        refs[name] = sum(UsdUtils.ExtractExternalReferences(str(ASSETS.parent / name)), [])
    (OUTPUT / "refs.json").write_text(json.dumps(refs))


if __name__ == "__main__":
    main()
