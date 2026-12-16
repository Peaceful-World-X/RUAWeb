"""One NVlabs RoboLab-120 DROID environment, hosted inside a single Kit process."""

import atexit
import json
from pathlib import Path
import tempfile

import numpy as np
from scipy.spatial.transform import Rotation

from motion import display, native, require, unpack

_ROOT = Path(__file__).resolve().parents[1]
_LAUNCHER = None
_REGISTERED = set()
_SENSORS = ("egocentric_mirrored_camera", "over_shoulder_left_camera", "wrist_cam")


def _start():
    global _LAUNCHER
    if _LAUNCHER is None:
        # Kit must start before imports of Isaac Lab environments and USD extensions.
        import cv2  # noqa: F401
        import torch  # noqa: F401
        from isaaclab.app import AppLauncher

        _LAUNCHER = AppLauncher(
            headless=True,
            enable_cameras=True,
            device="cuda:0",
            kit_args="--/renderer/multiGpu/enabled=false "
            "--/renderer/activeGpu=0 --/physics/cudaDevice=0",
        )
        atexit.register(_LAUNCHER.app.close)


def create(task: str, seed: int, standard: bool):
    supported = json.loads((_ROOT / "runtime/lab/tasks.json").read_text())
    require(
        task in supported and type(seed) is int and 0 <= seed < supported[task],
        "RoboLab 任务或布局不可用",
    )
    require(type(standard) is bool, "评测模式无效")
    _start()
    return LabScene(task, seed, standard)


class LabScene:
    views = ["Front", "Left shoulder", "Wrist"]
    detail = "RoboLab-120 · DROID (Franka Panda + Robotiq 2F-85) · Isaac Sim 5.1 · 15 Hz"
    max_steps = 60

    def __init__(self, task, seed, standard):
        from robolab import constants
        from robolab.core.environments.config import parse_env_cfg
        from robolab.core.environments.factory import get_envs
        from robolab.core.environments.runtime import create_env
        from robolab.core.events.subtask_recorder import SubtaskCompletionRecorderTerm
        from robolab.registrations.droid.auto_env_registrations_abs_ik import (
            auto_register_droid_abs_ik_envs,
        )
        from robolab.robots.droid import EEF_OFFSET_ROT

        self.seed, self.step, self.end = seed, 0, None
        self.standard = self.binary_grip = standard
        self.score, self.phases = None, []
        self.env = None
        self._tmp = tempfile.TemporaryDirectory(prefix="robolab-")
        try:
            constants.set_output_dir(self._tmp.name)
            constants.RECORD_IMAGE_DATA = False
            constants.ENABLE_SUBTASK_PROGRESS_CHECKING = True
            # Pass the exact official task file. Discovering all classes otherwise
            # opens unrelated USD stages and probes their remote material references.
            if task not in _REGISTERED:
                tasks = Path(constants.TASK_DIR)
                rows = json.loads((tasks / "_metadata/task_metadata.json").read_text())
                filename = next(row["filename"] for row in rows if row["task_name"] == task)
                auto_register_droid_abs_ik_envs(task_dirs=None, task=str(tasks / filename))
                _REGISTERED.add(task)
            (name,) = get_envs(task=task)
            cfg = parse_env_cfg(name, seed=seed, num_envs=1, use_fabric=True)
            if not standard:
                from isaaclab.envs.mdp import JointPositionActionCfg

                cfg.terminations.time_out = None
                # Practice accepts continuous travel. The official binary term is
                # untouched in standard mode. DROID maps pi/4 radians to closed.
                cfg.actions.finger_joint = JointPositionActionCfg(
                    asset_name="robot",
                    joint_names=["finger_joint"],
                    scale=float(np.pi / 4),
                    use_default_offset=False,
                )
            for sensor in _SENSORS:
                camera = getattr(cfg.scene, sensor)
                camera.width, camera.height = 640, 480
            cfg.rerender_on_reset = False
            cfg.num_rerenders_on_reset = 5
            cfg.wait_for_textures = False
            self.env, cfg = create_env(cfg, instruction_type="default")
            self.env.reset()
            self.instruction = (
                cfg.instruction if isinstance(cfg.instruction, str) else cfg.instruction["default"]
            ).strip()
            self.limit = int(self.env.max_episode_length)
            self.robot = self.env.scene["robot"]
            names = self.robot.data.joint_names
            self.arm = [names.index(f"panda_joint{i}") for i in range(1, 8)]
            self.finger = names.index("finger_joint")
            bodies = self.robot.data.body_names
            self.pads = [bodies.index(s + "_inner_finger") for s in ("left", "right")]
            self.frames = self.env.scene["frames"]
            self.eef = self.frames.data.target_frame_names.index("eef_frame")
            self.offset = Rotation.from_quat(np.roll(EEF_OFFSET_ROT, -1))
            self.tracker = self.env.recorder_manager.get_term(SubtaskCompletionRecorderTerm)
            self._progress()
            self.grip = 100.0
            self.home = self.target = self._pose()
        except BaseException:
            self.close()
            raise

    def _pose(self):
        f = self.frames.data
        return unpack(
            [*f.target_pos_w[0, self.eef].tolist(), *f.target_quat_w[0, self.eef].tolist()]
        )

    def states(self):
        q = self.robot.data.joint_pos[0].detach().cpu().numpy()
        # DROID defines gripper position as measured finger_joint / (pi/4).
        opening = float(np.clip(100 * (1 - q[self.finger] / (np.pi / 4)), 0, 100))
        pose = self._pose()
        # In this flattened DROID USD both inner finger frames coincide when
        # open. The two parallel pads travel along the eef_frame X axis.
        pads = self.robot.data.body_pos_w[0, self.pads].detach().cpu().numpy()
        travel = pose[1].inv().apply(pads[0] - pads[1])[0] * 1000
        width = float(np.clip(85.0 - travel, 0, 85))
        return {
            "left": dict(
                pose=display(pose),
                joints=np.degrees(q[self.arm]).tolist(),
                opening=opening,
                width=width,
                grip=self.grip,
            )
        }

    def cameras(self, preview):
        images = [
            self.env.scene[key].data.output["rgb"][0, ..., :3].contiguous().cpu().numpy().copy()
            for key in _SENSORS
        ]
        # OpenCV projection of millimetres in RoboLab's table-mount frame.
        camera = self.env.scene[_SENSORS[0]].data
        origin, rot = unpack([*camera.pos_w[0].tolist(), *camera.quat_w_ros[0].tolist()])
        world_to_cv = rot.inv().as_matrix()
        k = camera.intrinsic_matrices[0].cpu().numpy()
        matrix = k @ np.column_stack((world_to_cv, -world_to_cv @ origin))
        return images, dict(matrix=matrix.tolist(), height=float(origin[2]), table=0.0)

    def set_target(self, targets, grips, home=False):
        require(
            self.end is None and set(targets) <= {"left"} and set(grips) <= {"left"},
            "DROID 仅支持单臂控制",
        )
        grip = grips.get("left", self.grip)
        require(isinstance(grip, (int, float)) and 0 <= grip <= 100, "夹爪开度无效")
        require(
            not self.binary_grip or grip in (0, 100), "RoboLab 原生夹爪只支持全闭 0% 或全开 100%"
        )
        xyz, rot = self.home if home else targets.get("left", self.target)
        xyz = np.asarray(xyz, dtype=float)
        require(
            xyz.shape == (3,)
            and np.isfinite(xyz).all()
            and isinstance(rot, Rotation)
            and rot.single
            and np.isfinite(rot.as_quat()).all(),
            "末端位姿无效",
        )
        # Conservative outer bound about the Panda shoulder. Differential IK
        # handles joint limits and contact during tracking.
        shoulder = self.robot.data.root_pos_w[0].cpu().numpy() * 1000 + [0, 0, 333]
        require(np.linalg.norm(xyz - shoulder) <= 1000, "目标超出 DROID 工作范围")
        self.target, self.grip = (xyz.copy(), rot), float(grip)

    def _progress(self):
        tracker = self.tracker.subtask_state_machine if self.tracker else None
        if tracker:
            progress = tracker.get_subtask_state()
            self.score = float(progress["score"])
            self.phases = [f"Subtasks {progress['completed']}/{progress['total']}"]

    def advance(self):
        import torch

        require(self.end is None, "回合已结束")
        x, r = self._pose()
        dx = self.target[0] - x
        dr = (self.target[1] * r.inv()).as_rotvec()
        # Bound each IK command, without adding hidden simulation steps.
        scale = 1 / max(1.0, np.linalg.norm(dx) / 25, np.linalg.norm(dr) / 0.12)
        x, r = x + dx * scale, Rotation.from_rotvec(dr * scale) * r
        robot = self.robot.data
        origin, root = unpack(robot.root_state_w[0, :7].tolist())
        # Official absolute IK acts on base_link, relative to the robot root.
        action = native((root.inv().apply(x - origin), root.inv() * r * self.offset.inv()))
        with torch.inference_mode():
            self.env.step(
                torch.tensor(
                    [[*action, 1 - self.grip / 100]], device=self.env.device, dtype=torch.float32
                )
            )
        self.step = int(self.env.episode_length_buf[0].item())
        self._progress()
        if self.env.all_terminated:
            if self.env.get_env_results()[0]["success"]:
                self.end = "success"
            elif self.standard and self.step >= self.limit:
                self.end = "limit"
            else:
                self.end = "failure"

    def hold(self):
        self.target = self._pose()
        if not self.binary_grip:
            self.grip = self.states()["left"]["opening"]

    def close(self):
        env, self.env = self.env, None
        try:
            if env is not None:
                env.close()
        finally:
            self._tmp.cleanup()
