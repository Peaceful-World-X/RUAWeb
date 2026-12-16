"""RoboColiseum practice on the official Genie Sim 3.5 layouts, G2 USD and Isaac Sim 5.1."""

import atexit
import os
import json
import time
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from motion import display, require


ROOT = Path(__file__).resolve().parents[1] / "runtime" / "robocoliseum"
BENCH = Path("/genie/source/geniesim_benchmark/src/geniesim_benchmark")
CONFIG = BENCH / "benchmark/config"
ASSETS = Path("/geniesim_assets")
SIDES = ("left", "right")
APP = None


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _shutdown():
    global APP
    if APP is not None:
        app, APP = APP, None
        app.close()


def _start():
    global APP
    if APP is None:
        from isaacsim import SimulationApp

        APP = SimulationApp(
            dict(
                headless=True,
                multi_gpu=False,
                active_gpu=0,
                physics_gpu=0,
                renderer="RaytracedLighting",
                anti_aliasing=0,
                disable_viewport_updates=True,
                extra_args=[
                    "--/app/file/ignoreUnsavedOnExit=true",
                    "--/app/extensions/registryEnabled=false",
                    "--/app/limitCpuThreads=4",
                    "--/rtx-transient/dlssg/enabled=false",
                    "--/app/renderer/waitIdle=true",
                ],
            )
        )
        atexit.register(_shutdown)


def _mat(prim):
    from pxr import Usd, UsdGeom

    return np.asarray(
        UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default())
    ).T


class Arm:
    def __init__(self, scene, side, robot):
        from pxr import Usd, UsdGeom, UsdPhysics

        self.side = side
        self.bot = scene.bot
        self.tcp = scene.world.stage.GetPrimAtPath(robot["gripper"]["end_effector_prim_path"][side])
        self.finger = self.bot.dof_names.index(robot["gripper"]["finger_names"][side][0])
        self.ids = scene.arm_ids[side]
        self.joints = []
        for i in self.ids:
            joint = UsdPhysics.RevoluteJoint(
                scene.world.stage.GetPrimAtPath("/genie/joints/" + self.bot.dof_names[i])
            )
            link = scene.world.stage.GetPrimAtPath(joint.GetBody1Rel().GetTargets()[0])
            axis = np.eye(3)["XYZ".index(joint.GetAxisAttr().Get())]
            rot = joint.GetLocalRot1Attr().Get()
            self.joints.append(
                (
                    link,
                    np.array(joint.GetLocalPos1Attr().Get()),
                    Rotation.from_quat([*rot.GetImaginary(), rot.GetReal()]).apply(axis),
                )
            )
        # Project the actual finger surfaces onto the TCP closing axis.
        self.pads = []
        for tag in ("inner", "outer"):
            link = scene.world.stage.GetPrimAtPath(f"/genie/gripper_{side[0]}_{tag}_link4")
            mesh = next(
                p
                for p in Usd.PrimRange(link)
                if p.IsA(UsdGeom.Mesh) and "/visuals/" in str(p.GetPath())
            )
            points = np.array(UsdGeom.Mesh(mesh).GetPointsAttr().Get())
            t = np.linalg.inv(_mat(link)) @ _mat(mesh)
            self.pads.append((link, points @ t[:3, :3].T + t[:3, 3]))
        self.home = scene.q[self.ids].copy()
        self.goal = self.home
        self.grip = float(100 * scene.q[self.finger] / self.max_angle)

    @property
    def max_angle(self):
        return float(self.bot.dof_properties["upper"][self.finger])

    def state(self, q):
        m = _mat(self.tcp)
        projections = []
        for link, points in self.pads:
            row = m[:3, 0] @ _mat(link)[:3, :]
            projections.append(points @ row[:3] + row[3])
        a, b = projections
        width = max(0.0, float(max(a.min() - b.max(), b.min() - a.max()) * 1000))
        return dict(
            pose=display((1000 * m[:3, 3], Rotation.from_matrix(m[:3, :3]))),
            joints=np.degrees(q[self.ids]).tolist(),
            width=width,
            grip=self.grip,
            opening=float(np.clip(100 * q[self.finger] / self.max_angle, 0.0, 100.0)),
        )

    def solve(self, target):
        """Apply joint deltas about the measured USD axes, distal to proximal."""
        xyz, rot = target
        xyz = np.asarray(xyz, dtype=float) / 1000
        require(
            xyz.shape == (3,)
            and np.isfinite(xyz).all()
            and isinstance(rot, Rotation)
            and rot.single,
            "无效腕部目标",
        )
        q = self.bot.get_joint_positions()[self.ids].astype(float)
        props = self.bot.dof_properties[self.ids]
        lo, hi = props["lower"], props["upper"]
        m = _mat(self.tcp)
        axes, centers = [], []
        for link, origin, axis in self.joints:
            t = _mat(link)
            centers.append(t[:3, :3] @ origin + t[:3, 3])
            axes.append(t[:3, :3] @ axis)
        axes = np.array(axes)

        def residual(candidate):
            p, r = m[:3, 3], m[:3, :3]
            turns = Rotation.from_rotvec((candidate - q)[:, None] * axes).as_matrix()
            for a, c in zip(turns[::-1], centers[::-1]):
                p, r = a @ (p - c) + c, a @ r
            angle = (Rotation.from_matrix(r) * rot.inv()).as_rotvec()
            return np.r_[p - xyz, 0.18 * angle, 0.0005 * (candidate - q)]

        result = least_squares(residual, np.clip(q, lo, hi), bounds=(lo, hi), max_nfev=65)
        require(
            np.linalg.norm(result.fun[:3]) < 0.00045 and np.linalg.norm(result.fun[3:6]) < 0.0006,
            "G2 目标超出关节范围或无可行逆解",
        )
        return result.x


class Scene:
    judged = False
    limit = end = score = None
    max_steps = 100
    views = ["Head", "Left wrist", "Right wrist"]

    def __init__(self):
        self.world = None
        self.sensors = []
        self.step = 0
        self.rendered = -1

    def load(self, task, seed, spec):
        from geniesim_benchmark.benchmark.config.robot_init_states import TASK_INFO_DICT
        from geniesim_benchmark.benchmark.instruction_segments import get_episode_segments
        from isaacsim.core.api import World
        from isaacsim.core.prims import SingleArticulation
        from isaacsim.core.utils.stage import add_reference_to_stage
        from isaacsim.sensors.camera import Camera

        self.seed = seed
        name = spec["name"]
        cfg = _read(CONFIG / "eval_tasks" / (spec["config"] + ".json"))
        layout = Path(os.environ.get("RUA_GENIE_LAYOUTS", CONFIG / "llm_task")) / name / str(seed)
        text = _read(layout / "instructions.json")
        choices = text["instructions"]
        # Use only authored instructions. Prefer the example on the task card when available.
        hint = {
            "pick_block_color": "green",
            "pick_billiards_color": "green",
            "pick_block_number": "number 7",
            "pick_block_shape": "hexagonal prism",
            "pick_block_size": "largest",
            "pick_common_sense": "tea drink",
            "pick_object_type": "fruit",
            "pick_specific_object": "orange",
            "pick_follow_logic_or": "cube or triangular",
            "straighten_object": "sprite",
        }.get(task, "")
        episode = next(
            (
                i
                for i, choice in enumerate(choices)
                if hint in (choice["instruction"] if isinstance(choice, dict) else choice).lower()
            ),
            0,
        )
        item = choices[episode]
        self.instruction = item["instruction"] if isinstance(item, dict) else item
        self.phases = get_episode_segments(text.get("subtask_steps"), episode)
        self.detail = (
            "Genie G2 OmniPicker · Genie Sim 3.5 USD · Isaac Sim 5.1 PhysX · 练习（无官方判分）"
        )
        robot = _read(BENCH / "app/robot_cfg" / cfg["robot"]["robot_cfg"])
        base = cfg["robot"]["robot_init_pose"]
        pose = base.get("workspace_00", base)
        start = TASK_INFO_DICT[name]["G2_omnipicker"]
        self.world = World(stage_units_in_meters=1.0, physics_dt=1 / 120, rendering_dt=1 / 30)
        add_reference_to_stage(str(layout / "scene.usda"), "/Workspace")
        add_reference_to_stage(str(ASSETS / cfg["scene"]["scene_usd"].lstrip("/")), "/World")
        add_reference_to_stage(str(ASSETS / robot["robot"]["robot_usd"]), "/genie")
        self.bot = self.world.scene.add(
            SingleArticulation(
                prim_path="/genie",
                name="g2",
                position=np.array(pose["position"], dtype=float),
                orientation=np.array(pose["quaternion"], dtype=float),
            )
        )
        # Some layouts (e.g. the keyboard) embed a second 60 Hz scene. PhysX
        # requires equal rates for callbacks across scenes within one stage.
        from pxr import PhysxSchema, UsdPhysics

        for prim in self.world.stage.GetPrimAtPath("/Workspace").GetChildren():
            if prim.IsA(UsdPhysics.Scene):
                PhysxSchema.PhysxSceneAPI.Apply(prim).CreateTimeStepsPerSecondAttr(120)
        self.world.reset()
        self.q = self.bot.get_joint_positions().copy()
        names = self.bot.dof_names
        self.arm_ids = {}
        for key, group in (
            ("body_state", "body_joint"),
            ("head_state", "head_joint"),
            ("init_arm", "_arm_"),
        ):
            ids = [names.index(n) for n in sorted(names) if group in n]
            self.q[ids] = start[key]
            if key == "init_arm":
                self.arm_ids = dict(left=ids[:7], right=ids[7:])
        self.bot.set_joint_positions(self.q)
        # The official G2 OmniPicker preset starts open, regardless of instruction.
        for side in SIDES:
            self.q[names.index(robot["gripper"]["finger_names"][side][0])] = 0.785
        self._drive()
        for _ in range(150):
            self.world.step(render=False)
        self.arms = {side: Arm(self, side, robot) for side in SIDES}
        for i, path in enumerate(cfg["recording_setting"]["camera_list"][:3]):
            sensor = Camera(prim_path=path, name=f"rc{i}", resolution=(640, 480))
            self.sensors.append(sensor)
            sensor.initialize()

    def _drive(self):
        from isaacsim.core.utils.types import ArticulationAction

        self.bot.apply_action(ArticulationAction(joint_positions=self.q.copy()))

    def states(self):
        q = self.bot.get_joint_positions()
        return {s: arm.state(q) for s, arm in self.arms.items()}

    def set_target(self, targets, grips, home=False):
        require(set(targets) | set(grips) <= set(SIDES), "无效机械臂")
        require(
            all(type(v) in (int, float) and 0 <= v <= 100 for v in grips.values()), "无效夹爪开度"
        )
        goals = {
            s: self.arms[s].home if home else self.arms[s].solve(p) for s, p in targets.items()
        }
        for s, q in goals.items():
            self.arms[s].goal = q
        for s, value in grips.items():
            self.arms[s].grip = float(value)

    def advance(self):
        # One 30 Hz command, four native 120 Hz physics steps.
        for arm in self.arms.values():
            delta = arm.goal - self.q[arm.ids]
            self.q[arm.ids] += delta / max(1.0, np.max(np.abs(delta)) / 0.065)
            self.q[arm.finger] = arm.max_angle * arm.grip / 100
        self._drive()
        for _ in range(4):
            self.world.step(render=False)
        self.step += 1

    def hold(self):
        q = self.bot.get_joint_positions()
        for arm in self.arms.values():
            arm.goal = q[arm.ids].copy()
            self.q[arm.ids] = arm.goal
            self.q[arm.finger] = np.clip(q[arm.finger], 0.0, arm.max_angle)
            arm.grip = float(100 * self.q[arm.finger] / arm.max_angle)
        self._drive()

    def cameras(self, preview):
        if self.rendered == self.step:
            return self.frames, None
        cold = self.rendered < 0
        for _ in range(10 if cold else 2):
            self.world.render()
        # RTX can finish attaching a render product after the first Kit updates.
        # Pump only the renderer. Never advance physics or reuse a previous frame.
        deadline = time.monotonic() + (30.0 if cold else 3.0)
        for attempt in range(301 if cold else 61):
            missing, frames = [], []
            for name, cam in zip(self.views, self.sensors):
                try:
                    image = cam.get_rgb()
                except (IndexError, RuntimeError, ValueError) as exc:
                    missing.append(f"{name}: {exc}")
                    continue
                if (
                    not isinstance(image, np.ndarray)
                    or image.shape != (480, 640, 3)
                    or image.dtype != np.uint8
                    or (cold and not image.any())
                ):
                    missing.append(f"{name}: {getattr(image, 'shape', None)}")
                else:
                    frames.append(image)
            if len(frames) == len(self.views):
                self.frames = [np.array(im, copy=True, order="C") for im in frames]
                self.rendered = self.step
                return self.frames, None
            if time.monotonic() >= deadline:
                break
            time.sleep(0.05)
            self.world.render()
        raise RuntimeError(f"G2 RGB timeout after {attempt + 1} reads: {', '.join(missing)}")

    def close(self):
        if self.world is None:
            return
        from isaacsim.core.utils.stage import create_new_stage

        # Detach all annotators while all sibling render products are still alive.
        for sensor in self.sensors:
            try:
                sensor.detach_annotator("rgb")
            except TypeError as exc:
                # Replicator 1.12 can invalidate a shared Py_Node during detach.
                # Camera has already removed the annotator at this point.
                if "Invalid NodeObj" not in str(exc):
                    raise
        for sensor in self.sensors:
            sensor.destroy()
        self.sensors.clear()
        self.world.stop()
        self.world.clear_instance()
        self.world = None
        create_new_stage()


def create(task: str, seed: int, standard: bool):
    require(not standard, "RoboColiseum 仅支持物理练习，未接入官方评测")
    tasks = _read(ROOT / "tasks.json")
    require(task in tasks, "未安装或尚未验证该 RoboColiseum 任务")
    require(type(seed) is int and 0 <= seed < tasks[task], "无效布局编号")
    spec = _read(ROOT / "scenes.json")[task]
    _start()
    scene = Scene()
    try:
        scene.load(task, seed, spec)
        return scene
    except BaseException:
        scene.close()
        raise
