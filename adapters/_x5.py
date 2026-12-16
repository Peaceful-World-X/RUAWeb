"""X5 joint limits and practice-mode drives. Never use these on hardware."""

import math
import numpy as np
from motion import LABEL, native


def solve(ctrl, s, p):
    """Pick the closest equivalent endpoint within the actual X5 joint limits."""
    manager = ctrl.env.robot_manager
    robot = ctrl.robots[s]
    prev = manager.get_joint(robot, [0])[0]
    arm = manager.robot_key[manager.robot_list.index(robot)]
    limits = arm.data.joint_pos_limits[0, robot.arm_joint_indices].cpu().numpy()
    lower, upper = limits.T
    best = None
    distance = math.inf
    for q in ctrl._ik_solutions(robot, native(p)):
        if not np.isfinite(q).all():
            continue
        # Find the nearest valid 2π representative without clipping the pose.
        period = 2 * np.pi
        first = np.ceil((lower - q - 1e-6) / period)
        last = np.floor((upper - q + 1e-6) / period)
        if np.any(first > last):
            continue
        q = q + period * np.clip(np.round((prev - q) / period), first, last)
        cost = np.linalg.norm(q - prev)
        if cost < distance:
            best, distance = q, cost
    if best is None:
        raise ValueError(LABEL[s] + "目标无可行逆解，请调整位置或姿态")
    return best


def solve_targets(ctrl, targets):
    # Validate every requested wrist before changing any arm or finger target.
    return {s: solve(ctrl, s, p) for s, p in targets.items()}


class ArmDrive:
    """Local targets for one arm and its two fingers during a practice command."""

    def __init__(self, manager, robot):
        self.arm = manager.robot_key[manager.robot_list.index(robot)]
        self.joints = robot.arm_joint_indices
        self.ids = robot.gripper_joint_indices
        self.scale = robot.gripper_scale
        self.sign = robot.gripper_move["sign"]
        self.mimic = robot.gripper_move["mimic"][1:]
        data = self.arm.data
        limits = data.joint_pos_limits[0, self.ids[0]]
        self.lo = max(self.scale[0], float(limits[0]))
        self.hi = min(self.scale[1], float(limits[1]))
        self.targets = []
        self.original_speed = None

    def opening(self, value):
        return float(np.clip((value - self.lo) / (self.hi - self.lo), 0, 1) * 100)

    def arm_target(self, q):
        data = self.arm.data
        target = data.joint_pos.new_tensor(q).reshape(1, -1)
        self.start = data.joint_pos[:, self.joints].clone()
        self.phase = 0
        travel = float((target - self.start).abs().max())
        if travel > 0.2:
            # Practice only. Bound the ramp by available actuator travel;
            # restore the official speed before any subsequent simulation.
            self.original_speed = data.joint_vel_limits[:, self.joints].clone()
            self.arm.write_joint_velocity_limit_to_sim(40.0, joint_ids=self.joints)
            self.ramp = 0.8 if travel > 1 else 0.7
        self.targets.append((self.joints, target))

    def grip_target(self, percent, *, practice, closing=False):
        low, high = self.scale
        value = self.lo + (self.hi - self.lo) * percent / 100
        # Keep the model's full close command to grip against contact.
        if percent == 0:
            value = low
        factor, bias = self.mimic
        if practice:
            self.closing = closing
            if closing:
                self.finger_start = self.arm.data.joint_pos[:, self.ids].clone()
                self.finger_phase = 0
            self.targets.append(
                (self.ids, self.arm.data.joint_pos.new_tensor([[value, value * factor + bias]]))
            )
        normalized = (value - low) / (high - low)
        return normalized if self.sign == 1 else 1.0 - normalized

    def drive(self, dt, substeps):
        # Ramp closing positions within each control period, leaving time to settle.
        data = self.arm.data
        for ids, target in self.targets:
            position = data.joint_pos[:, ids]
            bounds = data.joint_pos_limits[:, ids]
            speed = data.joint_vel_limits[:, ids]
            if ids is self.ids and self.closing:
                self.finger_phase += 1
                fraction = min(1.0, self.finger_phase / (substeps * 0.75))
                target = self.finger_start + (target - self.finger_start) * fraction
            gap = target.clamp(bounds[:, :, 0], bounds[:, :, 1]) - position
            velocity = (gap / dt).clamp(-speed, speed)
            if ids is self.joints and self.original_speed is not None:
                self.phase += 1
                fraction = min(1.0, self.phase / (substeps * self.ramp))
                target = self.start + (target - self.start) * fraction
                velocity.zero_()
            self.arm.set_joint_position_target(target, joint_ids=ids)
            self.arm.set_joint_velocity_target(velocity, joint_ids=ids)

    def clear(self):
        # Never latch a feed-forward velocity across pauses, resets or contact.
        for ids, target in self.targets:
            self.arm.set_joint_velocity_target(target.new_zeros(target.shape), joint_ids=ids)
        if self.original_speed is not None:
            self.arm.write_joint_velocity_limit_to_sim(self.original_speed, joint_ids=self.joints)
            self.original_speed = None
        self.targets.clear()
