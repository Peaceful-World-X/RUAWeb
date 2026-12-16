"""Attach local data directories without writing into shared assets or tracked files."""

import argparse
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKS = {
    "RoboDojo": "Eval_Layout/RoboDojo/arx_x5/0",
    "RoboTwin": "embodiments/aloha-agilex/config.yml",
    "RoboLab": "robots/franka_robotiq_2f_85_flattened.usd",
    "RoboLab-offline": "Rubber_Textured.mdl",
    "genie_sim": "robot",
    "genie_sim-layouts": "pick_block_color",
}


def link(path, target):
    if path.is_symlink() and path.resolve() == target:
        return
    if path.exists() or path.is_symlink():
        raise FileExistsError(f"Existing asset path is preserved: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.symlink_to(target, target_is_directory=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=CHECKS)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    folder = args.directory.expanduser().resolve(strict=True)
    if not folder.is_dir() or not (folder / CHECKS[args.name]).exists():
        parser.error(f"Missing {CHECKS[args.name]} in asset directory")
    if folder in (ROOT, Path("/")) or folder in ROOT.parents:
        parser.error("Expected an asset directory, not a parent of the project")
    dest = ROOT / "assets" / args.name
    if dest != folder:
        link(dest, folder)
    if args.name == "RoboDojo":
        repo = ROOT / "benchmarks/RoboDojo"
        if not (repo / "env/global_configs.py").is_file():
            parser.error("Initialize benchmarks/RoboDojo first")
        original = repo / "Assets"
        if original != folder:
            if not original.exists() and not original.is_symlink():
                original.symlink_to(os.path.relpath(dest, repo), target_is_directory=True)
            elif original.resolve() != folder:
                parser.error("RoboDojo/Assets already points to a different data set")
    print(f"{args.name} assets ready")


if __name__ == "__main__":
    main()
