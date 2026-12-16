"""Build RUAWeb platform catalogs directly from the pinned RoboSim submodule."""

import base64
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "RoboSim/docs"
GROUPS_PATH = ROOT / "RoboSim/scripts/robotwin_groups.json"
SITE_URL = "/catalog/robosim/"
PLATFORMS = ("dojo", "twin", "casa", "lab", "libero", "liberopro", "robocoliseum", "ebench")
DOJO_GROUPS = {
    "Generalization": ("泛化", "泛化"),
    "Precision": ("精度", "精细操作"),
    "Memory": ("记忆", "记忆"),
    "Long-Horizon": ("长程", "长程任务"),
    "Open": ("开放", "开放任务"),
}

# RoboSim labels Pro clips by split, without the separate outcome flag.
REVIEWED_PRO = {
    "libero_10-0": "db94f5f17a0bc4303ebcbe98f5f27acf11d632b5516efab59f340f652b16b15d",
    "libero_10-1": "ecbd0a97dbdd1f7e6974c413f2fb38bc9abdc6508e485b1d8c119a2556151759",
    "libero_10-2": "fa201947b7e81b5fcdbd5feb0a35442423ee67a32aa12254afaa6f5a99ab801d",
    "libero_10-7": "6328b0d871fd8cade88e2a57a4c9189bd88da3e90a95a8311c5e39d4aa31bed6",
    "libero_10-9": "acc81e4a63ada190d8e1e14a0bca635d970f2f0336279cafb43630ea4c6a0a2f",
    "libero_goal-0": "3e629c0754531f9a7e272c14ff8f101f40d8250899fe641c54b46d5ac10512c7",
    "libero_goal-1": "73af8b056f097767dd5ae37339ac345036899b16e5e67ead30085a9cd2c16809",
    "libero_goal-2": "ec9a771a957987e8461c171e66f470ac768a3235f203a499dc4897c3542d8256",
    "libero_goal-3": "5ea398b198230ed404c46746753214be1e323161254d074244eabd01e9c9f3a3",
    "libero_goal-4": "4c0c296b3bbbfb4a9713cabc6b3cbbe3033462d3a8e06ee4ed94f4d36f1ffcd1",
    "libero_goal-5": "1db6b58b95dd2822c41fae41ad50faa869fb16a40baa8398c34ce68c10269121",
    "libero_goal-8": "f2dfb949e6257f4c301e4b3d02bcd34fc8555e1f5560133d17b6f72fe759ee86",
    "libero_goal-9": "c1ab2c4455ad29465cd1249f77f5bf34367c0f218971c89526bef3e9ae352493",
    "libero_object-0": "377b21fa1508b565ffb4e2a64a3ff099df66f0b0dc774583815a5eb2f3a87080",
    "libero_object-2": "db11c2a0d2b8ab12af4899ac842f577bddb91e4f4e0a76e6baed79d8356e663d",
    "libero_object-3": "9d9e89af5c4a5e00ca88f813ff6a923814eeaa4069d8f0d282b27b34abdee7df",
    "libero_object-4": "777fdcdf720eeb1a716d129c4e2f0d21d951b58fbc665bdc705794b1f3d84a09",
    "libero_object-5": "5b82ae9e98c8dc4fd93386b95a9bcbf48fb3b39a27176e2eb20e41f6010de8ec",
    "libero_object-6": "e0a52ee43fd93c55fd85f3ff83d9567e5d6ff6be85ff3ce0ac2b90823f173ecf",
    "libero_object-7": "327aa0620b35d7ea855240656aa6a08dd35429cbe32f0ead9b4f40078f046523",
    "libero_object-8": "d3651784949d23913a32bd514ac150f41c982c924844a7b5b392eb3593c1227a",
    "libero_object-9": "27d1811b5115f3fe9c41a1e885e035cb687b45b8668fcbfd14ad61007e940422",
    "libero_spatial-0": "708d6acc3cd24a1d2f241e04d497274ed3733d921d882811ae512965ad38c737",
    "libero_spatial-1": "e76a06127a96373875a79df6011c638e701eebef954b1c7bfab872d2e6c5c4e2",
    "libero_spatial-2": "64df840a3493ccb2a306aae55e871e64ca2fd6f8c663ea9b692e0b18a0836dad",
    "libero_spatial-3": "41c83ff05d4b789922b46f9ed288fd5965d129e61b47b04554bcff7fe727bd40",
    "libero_spatial-4": "a732a886ce84f087d14d05bfaec1fe2c4abc80fb531dd2968365292658af4e72",
    "libero_spatial-5": "e86b0e80f8e7dbd14b4e9174eda525aac58039af2932e7edba3eaf1d4e2d85a4",
    "libero_spatial-6": "38d2600f1bf14d10682d4cc344b0e6cace3102ad14bdcb54e9d2bdea7a5c365a",
    "libero_spatial-7": "df546bc094d9335b2b237b9ce24bff4b279011a032ae45dcf92c18e23c66ee26",
    "libero_spatial-8": "83ae84b17c6e4e8f8d91ead4d3fa598904d890cf8d068798ba1b418afbd79b23",
    "libero_spatial-9": "784ec1d7c339119c30ac5f90d2f40eb93b2a3af4a786c49b47695d0fe92f59ed",
}

LAB_DEMO_STILLS = {
    "BlackItemsInBinTask",
    "ClutterPlasticTask",
    "ClutterPumpkinTask",
    "CookingClearPlateTask",
    "FoodPacking3CansTask",
    "FoodPackingByColorTask",
    "PutTwoMugsOnShelfTask",
    "ReorientRedMugTask",
    "ReorientWhiteMugsTask",
    "TakeMugsOffOfShelfTask",
    "TakeSpatulaOffShelfTask",
    "ToolOrganizationBothTask",
    "UtensilsInMugTask",
    "WhiteMugsInBinTask",
}


def media_url(name):
    if not re.fullmatch(r"media/(?:[\w.-]+/)*[\w.-]+\.(?:jpg|webp|webm)", name, re.ASCII):
        raise ValueError(f"Invalid media path: {name}")
    path = SITE / name
    if ".." in Path(name).parts or not path.is_file() or not path.stat().st_size:
        raise ValueError(f"Missing or unsafe media: {name}")
    return SITE_URL + name


def _task_row(key, task):
    ident = task["id"]
    image = media_url(task["image"])
    if key == "dojo":
        category, group = DOJO_GROUPS[task["categories"][0]]
        jpeg = (SITE / task["image"]).read_bytes()
        row = {
            "id": ident,
            "name": task["nameZh"],
            "group": group,
            "layouts": task["layouts"],
            "category": category,
            "thumbnail": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii"),
        }
    else:
        row = {
            k: task[k]
            for k in ("id", "name", "nameZh", "categories", "robot", "split")
            if k in task
        }
        row["image"] = image
        row["kind"] = "demo" if key == "lab" and ident in LAB_DEMO_STILLS else "frame"

    if "poster" in task:
        row["mainPoster"] = media_url(task["poster"])
    for kind, path in task["clips"]:
        url = media_url(path)
        if kind == "overlook":
            row["overlookVideo"] = url
        elif kind == "success":
            row.update(video=url, videoSuccess=True)
        elif kind == "demo":
            row.update(
                referenceVideo=url,
                referenceCaption="模型回放" if key == "lab" else "任务演示",
            )
        elif key == "liberopro" and kind in ("training", "replay"):
            training = kind == "training"
            row["kind"] = "trainingVideo" if training else "evaluationReplay"
            if hashlib.sha256((SITE / path).read_bytes()).hexdigest() == REVIEWED_PRO.get(ident):
                row.update(video=url, videoSuccess=True)
            else:
                row.update(
                    referenceVideo=url,
                    referenceCaption="训练演示" if training else "模型回放",
                )
        else:
            raise ValueError(f"Unknown clip type for {key}/{ident}: {kind}")
    if "worldViews" in task:
        row["worldViews"] = [
            {
                "model": view["model"],
                "code": view["code"],
                "camera": view["camera"],
                "video": media_url(view["video"]),
                "poster": media_url(view["poster"]),
            }
            for view in task["worldViews"]
        ]
    return row


@lru_cache(maxsize=None)
def _all_platforms():
    raw = json.loads((SITE / "catalog.json").read_text(encoding="utf-8"))
    by_key = {p["key"]: p["tasks"] for p in raw}
    if set(by_key) != set(PLATFORMS):
        raise ValueError("Unexpected RoboSim platform list")
    return by_key


@lru_cache(maxsize=None)
def platform_rows(key):
    if key not in PLATFORMS:
        raise KeyError(f"Unknown platform: {key}")
    tasks = _all_platforms()[key]
    rows = [_task_row(key, task) for task in tasks]
    ids = {r["id"] for r in rows}
    if not rows or len(ids) != len(rows):
        raise ValueError(f"Empty or duplicate task IDs in {key}")
    if key == "twin" and GROUPS_PATH.is_file():
        groups = json.loads(GROUPS_PATH.read_text(encoding="utf-8"))
        grouped = [task for items in groups.values() for task in items]
        if len(grouped) != len(ids) or set(grouped) != ids:
            raise ValueError("RoboTwin groups must cover every task exactly once")
    return tuple(rows)
