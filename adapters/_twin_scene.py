"""RoboTwin 2.0 demo_clean adapter. Run inside SAPIEN, with the upstream tree as cwd."""

import base64
import gc
import importlib
from pathlib import Path
import sys

import cv2
import numpy as np
import sapien
import yaml
from motion import LABEL, SIDES, display, native, require, unpack


class ManualGripper:
    """Only the gripper interpolation from the upstream setup is needed."""

    def __init__(self, *args, **kwargs):
        pass

    def plan_grippers(self, *args, **kwargs):
        return robot_module.MplibPlanner.plan_grippers(self, *args, **kwargs)


# Upstream imports the optional expert planner unconditionally. Interactive
# control uses Pinocchio IK and native take_action(qpos) with MPLib TOPP.
try:
    import envs.robot.robot as robot_module
except ImportError as exc:
    if "CuroboPlanner" not in str(exc):
        raise
    planner = sys.modules["envs.robot.planner"]
    planner.CuroboPlanner = ManualGripper
    print("RUAWeb: cuRobo expert disabled, using Pinocchio and MPLib TOPP.", file=sys.stderr)
    import envs.robot.robot as robot_module

from envs.utils.create_actor import UnStableError  # noqa: E402


# Scoped to this worker. Leave Robot.set_planner's native TOPP setup intact.
robot_module.CuroboPlanner = ManualGripper
from ._catalog import platform_rows  # noqa: E402

TASKS = {row["id"]: row for row in platform_rows("twin")}


def create(task, seed):
    require(task in TASKS and type(seed) is int and 0 <= seed < 50, "配置或布局编号无效")
    mod = importlib.import_module("envs." + task)

    class Interactive(getattr(mod, task)):
        on_step = None

        def _update_render(self):
            super()._update_render()
            if self.on_step:
                # get_obs calls _update_render too. Do not recurse when
                # emitting an intermediate frame from a native action.
                callback, self.on_step = self.on_step, None
                try:
                    callback()
                finally:
                    self.on_step = callback

        def setup_scene(self, **kwargs):
            super().setup_scene(**kwargs)
            # RGB rasterization avoids blocking each web frame on RT denoising.
            sapien.render.set_camera_shader_dir("default")

    args = yaml.safe_load(Path("task_config/demo_clean.yml").read_text())
    folder = Path("assets/embodiments/aloha-agilex")
    for side in SIDES:
        args[side + "_robot_file"] = str(folder)
        args[side + "_embodiment_config"] = yaml.safe_load((folder / "config.yml").read_text())
    args["camera"].update(head_camera_type="Large_D435", wrist_camera_type="Large_D435")
    args.update(
        task_name=task,
        now_ep_num=0,
        eval_mode=True,
        is_test=True,
        dual_arm_embodied=True,
        save_data=False,
        eval_video_log=False,
        render_freq=0,
        collect_data=False,
    )
    # As in eval_policy, skip unstable layouts. Never bypass check_stable.
    for offset in range(12):
        actual = (seed + offset) % 50
        env = Interactive()
        try:
            env.setup_demo(seed=actual, **args)
        except UnStableError:
            env.close_env()
            del env
            gc.collect()
            continue
        # The 37° dataset crop hides both wrists at the home pose. Retain
        # the calibrated mounts, widen the live view and read back K below.
        cams = env.cameras
        cams.static_camera_list[cams.head_camera_id].set_fovy(np.deg2rad(70))
        for wrist in (cams.left_camera, cams.right_camera):
            wrist.set_fovy(np.deg2rad(75))
        # The upstream expert assigns these before its first movement.
        # Manual sessions start from setup_demo without executing play_once.
        if task == "open_laptop":
            face = mod.get_face_prod(env.laptop.get_pose().q, [1, 0, 0], [1, 0, 0])
            env.arm_tag = mod.ArmTag("left" if face > 0 else "right")
        elif task in ("place_object_scale", "put_object_cabinet"):
            p = env.object.get_pose().p
            env.arm_tag = mod.ArmTag("right" if p[0] > 0 else "left")
            if task == "put_object_cabinet":
                env.origin_z = p[2]
        return env, actual
    raise ValueError("场景初始化不稳定，请选择其他布局")


class Arm:
    def __init__(self, robot, side):
        self.side = side
        self.entity = a = getattr(robot, side + "_entity")
        self.link = getattr(robot, side + "_ee").child_link
        self.index = a.links.index(self.link)
        self.joints = [a.active_joints.index(j) for j in getattr(robot, side + "_arm_joints")]
        self.fingers = [a.active_joints.index(j[0]) for j in getattr(robot, side + "_gripper")]
        self.scale = getattr(robot, side + "_gripper_scale")
        self.lo = max(self.scale[0], float(a.get_qlimits()[self.fingers[0], 0]))
        self.hi = min(self.scale[1], float(a.get_qlimits()[self.fingers[0], 1]))
        self.mask = np.zeros(a.dof, dtype=np.int32)
        self.mask[self.joints] = 1
        self.model = a.create_pinocchio_model()
        self.home = self.pose()
        self.start = a.qpos[self.joints].copy()

    def pose(self):
        p = self.link.entity_pose
        return unpack(np.r_[p.p, p.q])

    def solve(self, pose):
        xyzq = native(pose)
        target = self.entity.get_root_pose().inv() * sapien.Pose(xyzq[:3], xyzq[3:])
        start = self.entity.qpos
        q, ok, _ = self.model.compute_inverse_kinematics(
            self.index, target, start, self.mask, eps=1e-6, max_iterations=600, dt=0.3, damp=1e-6
        )
        # ALOHA's two wrists share an articulation. Only select this arm's six axes.
        prev = start[self.joints]
        goal = prev + (q[self.joints] - prev + np.pi) % (2 * np.pi) - np.pi
        lo, hi = self.entity.get_qlimits()[self.joints].T
        require(
            ok and np.all((lo <= goal) & (goal <= hi)),
            LABEL[self.side] + "目标无可行逆解，请调整位置或姿态",
        )
        return goal

    def fraction(self, percent):
        # ALOHA uses a negative closing preload. Map intermediate UI percentages
        # to the physically attainable finger range, retaining preload at zero.
        if percent <= 0:
            return 0.0
        width = self.lo + (self.hi - self.lo) * percent / 100
        return (width - self.scale[0]) / (self.scale[1] - self.scale[0])

    def state(self, grip):
        q = self.entity.qpos
        width = q[self.fingers]
        opening = float(np.clip((np.mean(width) - self.lo) / (self.hi - self.lo), 0, 1))
        return dict(
            pose=display(self.pose()),
            joints=np.rad2deg(q[self.joints]).tolist(),
            opening=100 * opening,
            width=float(width.sum() * 1000),
            grip=grip,
        )


def cameras(env, preview):
    obs = env.get_obs()["observation"]
    images = []
    for key in ("head_camera", "left_camera", "right_camera"):
        rgb = obs[key]["rgb"]
        require(rgb.shape == (480, 640, 3), "相机尺寸异常")
        ok, jpg = cv2.imencode(
            ".jpg",
            cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR),
            [cv2.IMWRITE_JPEG_QUALITY, 68 if preview else 84],
        )
        require(ok, "画面编码失败")
        images.append(base64.b64encode(jpg).decode("ascii"))
    head = obs["head_camera"]
    k = head["intrinsic_cv"].astype(float)
    extrinsic = head["extrinsic_cv"][:3].astype(float).copy()
    extrinsic[:, 3] *= 1000
    # OpenCV world (mm) -> pixels. SAPIEN uses pixel corners as its origin.
    origin = -extrinsic[:, :3].T @ extrinsic[:, 3]
    return images, dict(
        matrix=(k @ extrinsic).tolist(),
        height=float(origin[2]),
        table=740 + 1000 * float(env.table_z_bias),
    )
