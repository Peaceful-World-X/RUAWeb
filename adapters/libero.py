"""Native LIBERO Panda scene. Each SDK is imported in its own interpreter."""

import gc
import json
import os
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from motion import display, require

CAMERAS = ("agentview", "birdview", "robot0_eye_in_hand")


def create(task, seed, standard):
    return PandaScene(task, seed, pro=False)


class PandaScene:
    views = ["Agent view", "Overhead", "Wrist"]
    score = None
    phases = ()
    max_steps = 35

    def __init__(self, task, seed, pro, case="BASE"):
        from libero.libero.envs import OffScreenRenderEnv
        from robosuite.utils.errors import RandomizationError

        config = Path(os.environ["LIBERO_CONFIG_PATH"])
        require(config.name == ("liberopro" if pro else "libero"), "LIBERO 运行环境不匹配")
        cfg = json.loads((config / "scenes.json").read_text()).get(task)
        require(cfg and type(seed) is int, "无效任务或布局")
        states = np.load(config / "states" / (task + ".npy"), allow_pickle=False)
        require(0 <= seed < len(states), "布局编号无效")
        self.case = case
        if pro:
            require(isinstance(case, str) and case in cfg["cases"], "无效扰动配置")
            cfg = dict(cfg["cases"][case], suite=cfg["suite"])
        self.seed, self.step, self.limit = seed, 0, cfg["limit"]
        self.detail = "Franka Emika Panda · " + cfg["suite"] + (" · " + case if pro else "")
        # Image perturbations need native per-step buffers, including delayed or dropped frames.
        # Other scenes can defer GPU readback until the browser requests a frame.
        self.image_obs = case in {"S16", "S19", "S20", "D08", "D09", "D10", "D11", "D12"}
        # The constructor samples a throwaway placement before reset() can set the
        # actual layout. Retry only that native error; never change the requested state.
        placement_errors = (RandomizationError,)
        if pro:
            from libero.libero.envs.nonphysical_perturbations import PerturbationValidationError

            placement_errors += (PerturbationValidationError,)
        np.random.seed(seed)
        for attempt in range(5):
            try:
                self.env = OffScreenRenderEnv(
                    bddl_file_name=cfg["bddl"],
                    use_camera_obs=self.image_obs,
                    camera_names=list(CAMERAS),
                    camera_widths=640,
                    camera_heights=480,
                    # Perturbed scenes must rebuild fixtures as in the Pro evaluation SDK.
                    hard_reset=case != "BASE",
                    ignore_done=True,
                )
                break
            except placement_errors:
                if attempt == 4:
                    raise
            gc.collect()
        try:
            self.env.seed(seed)
            if pro:
                self.env.set_perturbation_seed(seed)
            # Both the constructor and the first native reset sample temporary objects.
            # Apply the pinned state once and propagate all validation failures from it.
            # Calling the underlying reset avoids the classic SDK's unbounded retry loop.
            retries = 5 if pro else 50
            for attempt in range(retries):
                try:
                    self.env.env.reset()
                    break
                except placement_errors:
                    if attempt == retries - 1:
                        raise
            self.robot = self.env.robots[0]
            self.env.set_init_state(states[seed])
            noop = np.zeros(7)
            if pro:
                noop[-1] = -1
            for _ in range(cfg["settle"]):
                self.env.step(noop.copy())
            if pro:
                self.env.set_perturbation_seed(seed)
                self.obs = self.env.begin_perturbation_rollout()
                plan = self.env.get_perturbation_plan()
                require(plan["case_id"] == case, "扰动配置不匹配")
                if case != "BASE":
                    self.detail += " · " + ", ".join(plan["mechanisms"])
                    # eef_quat is the hand body; the controller acts at the gripper site.
                    body = self.env.sim.data.get_body_xquat(self.robot.robot_model.eef_name)
                    self.site_offset = Rotation.from_quat(np.roll(body, -1)).inv() * self.pose()[1]
            self.target = self.pose()
            self.grip = self.gripper_setpoint()
            self.end = "success" if self.env.check_success() else None
        except Exception:
            self.close()
            raise

    def pose(self):
        data, site = self.env.sim.data, self.robot.eef_site_id
        return (
            data.site_xpos[site] * 1000,
            Rotation.from_matrix(data.site_xmat[site].reshape(3, 3)),
        )

    def gripper_setpoint(self):
        return float(50 * (self.robot.gripper.current_action[0] + 1))

    @property
    def instruction(self):
        return self.env.language_instruction

    def states(self):
        if self.case == "BASE":
            pose = self.pose()
            q = self.env.sim.data.qpos
            fingers = q[self.robot._ref_gripper_joint_pos_indexes]
            joints = q[self.robot._ref_joint_pos_indexes]
        else:
            pose = (
                self.obs["robot0_eef_pos"] * 1000,
                Rotation.from_quat(self.obs["robot0_eef_quat"]) * self.site_offset,
            )
            fingers = self.obs["robot0_gripper_qpos"]
            joints = self.obs["robot0_joint_pos"]
        width = float(np.clip(1000 * (fingers[0] - fingers[1]), 0, 80))
        return {
            "left": dict(
                pose=display(pose),
                width=width,
                opening=width * 1.25,
                joints=np.degrees(joints).tolist(),
                grip=self.grip,
            )
        }

    def cameras(self, preview):
        sim = self.env.sim
        if self.image_obs:
            images = [self.obs[name + "_image"][::-1].copy() for name in CAMERAS]
            # A delayed, warped, or missing image cannot be measured using current extrinsics.
            return images, None
        images = [sim.render(640, 480, camera_name=name)[::-1].copy() for name in CAMERAS]
        # MuJoCo looks down local -Z. Convert to OpenCV and project world millimetres.
        cid = sim.model.camera_name2id(CAMERAS[0])
        origin = sim.data.cam_xpos[cid] * 1000
        axes = np.diag([1.0, -1.0, -1.0]) @ sim.data.cam_xmat[cid].reshape(3, 3).T
        f = 240 / np.tan(np.deg2rad(sim.model.cam_fovy[cid]) / 2)
        k = np.array([[f, 0, 320], [0, f, 240], [0, 0, 1]])
        matrix = k @ np.column_stack((axes, -axes @ origin))
        return images, dict(
            matrix=matrix.tolist(),
            height=float(origin[2]),
            table=float(self.env.env.workspace_offset[2] * 1000),
        )

    def set_target(self, targets, grips, home=False):
        require(
            self.end is None and set(targets) <= {"left"} and set(grips) <= {"left"},
            "单臂任务只支持一个机械臂",
        )
        target = targets.get("left", self.target)
        require(np.linalg.norm(target[0] / 1000 - self.robot.base_pos) < 1.2, "超出机械臂工作空间")
        grip = grips.get("left", self.grip)
        require(type(grip) in (int, float) and 0 <= grip <= 100, "无效夹爪开度")
        self.target, self.grip = target, float(grip)

    def hold(self):
        self.target = self.pose()
        self.grip = self.gripper_setpoint()

    def advance(self):
        require(self.end is None, "回合已结束")
        xyz, rot = self.pose()
        dx = (self.target[0] - xyz) / 1000
        dr = (self.target[1] * rot.inv()).as_rotvec()
        # OSC_POSE uses world deltas, scaled in metres and radians.
        delta = np.clip(np.r_[dx, dr] / self.robot.controller.output_max, -1.0, 1.0)
        # PandaGripper integrates sign(action) at each physics substep.
        diff = self.gripper_setpoint() - self.grip
        increment = (
            50
            * self.robot.gripper.speed
            * round(self.env.env.control_timestep / self.env.env.model_timestep)
        )
        finger = np.sign(diff) if abs(diff) > increment / 2 else 0.0
        self.obs, _, _, _ = self.env.step(np.r_[delta, finger])
        self.step += 1
        if self.env.check_success():
            self.end = "success"

    def close(self):
        self.env.close()
