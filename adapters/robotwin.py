"""SAPIEN driver for RUAWeb. The native task owns the physics and success flag."""

import gc
import numpy as np
from motion import SIDES
from ._twin_scene import Arm, TASKS, cameras, create as open_native


class RoboTwin:
    views = ("Head", "Left wrist", "Right wrist")
    detail = "RoboTwin 2.0 · demo_clean · ALOHA AgileX"
    max_steps = 7
    score = None

    def __init__(self, task, seed, standard):
        self.env, self.seed = open_native(task, seed)
        try:
            self.limit = int(self.env.step_lim)
            self.standard = standard
            if not standard:
                self.env.step_lim = float("inf")
            self.instruction = TASKS[task]["name"]
            self.phases = []
            self.arms = {s: Arm(self.env.robot, s) for s in SIDES}
            self.grips = dict.fromkeys(SIDES, 100.0)
            self.joints, self.pending = {}, {}
        except Exception:
            self.close()
            raise

    @property
    def step(self):
        return int(self.env.take_action_cnt)

    @property
    def end(self):
        if self.env.eval_success:
            return "success"
        if self.standard and self.step >= self.limit:
            return "limit"
        return None

    def cameras(self, preview):
        return cameras(self.env, preview)

    def states(self):
        return {s: a.state(self.grips[s]) for s, a in self.arms.items()}

    def set_target(self, targets, grips, home=False):
        # Compute both IK solutions before modifying the active command.
        self.joints = {
            s: self.arms[s].start if home else self.arms[s].solve(p) for s, p in targets.items()
        }
        self.pending = dict(grips)
        self.grips.update(grips)

    def advance(self):
        values = []
        for side, arm in self.arms.items():
            q = getattr(self.env.robot, "get_" + side + "_arm_jointState")()
            values.extend(self.joints.get(side, q[:6]))
            values.append(arm.fraction(self.pending[side]) if side in self.pending else q[6])
        self.env.take_action(np.array(values), action_type="qpos")

    def on_interrupt(self, callback):
        self.env.on_step = callback

    def finish(self):
        self.joints, self.pending = {}, {}

    def hold(self):
        for s, a in self.arms.items():
            self.env.robot.set_arm_joints(a.entity.qpos[a.joints], np.zeros(6), s)
            if s in self.pending:
                self.grips[s] = a.state(0)["opening"]
                self.env.robot.set_gripper(a.fraction(self.grips[s]), s, gripper_eps=0)
        self.finish()

    def close(self):
        env, self.env = self.env, None
        self.arms = {}
        if env is not None:
            env.close_env()
            del env
            gc.collect()


def create(task, seed, standard):
    return RoboTwin(task, seed, standard)
