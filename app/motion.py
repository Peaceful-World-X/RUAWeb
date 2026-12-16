"""Wrist poses are (world millimeters, scipy Rotation). Only the IK boundary uses meters and wxyz."""

import math
import warnings
import numpy as np
from scipy.spatial.transform import Rotation as Rot

SIDES = ("left", "right")
LABEL = dict(left="左腕", right="右腕")


def unpack(v):
    return np.array(v[:3], float) * 1000, Rot.from_quat(np.roll(v[3:], -1))


def native(p):
    x, r = p
    return [*(x / 1000).tolist(), *np.roll(r.as_quat(), 1).tolist()]


def display(p):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        return [*p[0].tolist(), *p[1].as_euler("xyz", degrees=True).tolist()]


def error(current, goal):
    return [
        float(np.linalg.norm(current[0] - goal[0])),
        math.degrees((current[1] * goal[1].inv()).magnitude()),
    ]


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def finite(v):
    return type(v) in (int, float) and abs(v) < 1e8


class Path:
    def __init__(self, poses, cmd):
        self.start = poses
        mode = cmd.get("mode", "single")
        absolute = cmd.get("absolute", False)
        require(cmd.get("frame", "world") == "world", "仅支持世界坐标系")
        linked = mode == "linked"
        values = cmd.get("poses", {})
        self.grips = cmd.get("grips", {})
        require(
            mode in ("single", "linked")
            and cmd.get("pivot", "center") in ("center", "self")
            and isinstance(absolute, bool),
            "控制模式无效",
        )
        require(not absolute or not linked, "绝对目标仅支持单臂或双臂独立的世界坐标")
        require(
            isinstance(self.grips, dict)
            and all(s in SIDES and finite(g) and 0 <= g <= 100 for s, g in self.grips.items()),
            "夹爪开度需在 0 到 100 之间",
        )
        require(isinstance(values, dict) and (values or self.grips), "请输入位姿或开度")
        require(
            set(values) <= set(SIDES)
            and (mode != "single" or len(set(values) | set(self.grips)) <= 1),
            "请选择控制臂",
        )
        if linked:
            require(set(values) == {"left"}, "联动需要一组公共变化量")
            values = dict.fromkeys(SIDES, values["left"])
        self.parts = {}
        for s, v in values.items():
            require(
                isinstance(v, list) and len(v) == 6 and all(finite(i) for i in v),
                "请输入 6 个有效数值",
            )
            x, r = poses[s]
            delta = Rot.from_euler("xyz", v[3:], degrees=True)
            dx = np.array(v[:3]) - x if absolute else np.array(v[:3])
            dr = delta * r.inv() if absolute else delta
            origin = (
                np.mean([poses[a][0] for a in SIDES], axis=0)
                if linked and cmd.get("pivot", "center") == "center"
                else x
            )
            angle = dr.magnitude()
            length = np.linalg.norm(dx) + np.linalg.norm(x - origin) * angle
            require(length < 4000, "超出机械臂工作空间")
            self.parts[s] = (origin, dx, dr.as_rotvec())
        self.goal = self.at(1.0)

    def at(self, t):
        out = {}
        for s, (o, d, w) in self.parts.items():
            x, r = self.start[s]
            rot = Rot.from_rotvec(t * w)
            out[s] = (o + t * d + rot.apply(x - o), rot * r)
        return out
