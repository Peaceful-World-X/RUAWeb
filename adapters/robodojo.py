"""One ARX X5 task driven through the official RoboDojo evaluation environment."""

from __future__ import annotations

import argparse
import sys
from importlib.machinery import ModuleSpec
from importlib.util import module_from_spec
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import numpy as np

from motion import display, error, require, unpack
from ._x5 import ArmDrive, solve_targets
from ._dojo_loader import opening, cache_planners

ROOT = Path(__file__).resolve().parents[1] / "benchmarks" / "RoboDojo"


@contextmanager
def launch(folder):
    """Start Kit exactly once per worker. No SDK import in the HTTP process."""
    from isaaclab.app import AppLauncher
    from env.camera_manager.capture.render_sync import add_zero_delay_kit_args

    parser = argparse.ArgumentParser()
    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args(["--headless", "--enable_cameras", "--device", "cpu"])
    args.kit_args = (
        f"--portable --portable-root {folder / 'kit'} "
        f"--/UJITSO/datastore/localCachePath={folder / 'mesh_cache'} "
        "--/renderer/multiGpu/enabled=false --/renderer/activeGpu=0 "
        "--/physics/cudaDevice=0"
    )
    add_zero_delay_kit_args(args)
    launcher = AppLauncher(args)
    try:
        # Upstream uses namespace packages. Kit adds an unrelated top-level
        # utils package during launch. Resolve Dojo imports in this worker only.
        for name in ("utils", "task", "env", "env_cfg"):
            spec = ModuleSpec(name, loader=None, is_package=True)
            spec.submodule_search_locations = [str(ROOT / name)]
            sys.modules[name] = module_from_spec(spec)
        cache_planners()
        yield launcher.app
    except BaseException:
        import traceback

        traceback.print_exc()
        raise
    finally:
        launcher.app.close()


class _ManualInput:
    """The official reset calls a policy RPC. Manual actions originate in RUAWeb."""

    def __init__(self, **options):
        pass

    def call(self, func_name, **kwargs):
        if func_name != "reset":
            raise RuntimeError("Remote policies are disabled in manual sessions")


def _config(task):
    from omegaconf import OmegaConf
    from task.RoboDojo.task_registry import task_config_path
    from utils.load_file import load_yaml
    from utils.pipeline_utils import process_config, process_randomization

    cfg_dir = ROOT / "env_cfg"
    cfg = load_yaml(str(cfg_dir / "arx_x5.yml"))
    cfg.update(
        task_name=task,
        num_envs=1,
        seed=0,
        device_id=0,
        policy_name="ruaweb",
        additional_info="manual",
        eval_batch=False,
        physx_monitor_enabled=False,
    )
    modules = {
        name: load_yaml(str(cfg_dir / name / (cfg["config"][name] + ".yml")))
        for name in ("sim", "scene", "robot", "camera")
    }
    path = task_config_path(str(ROOT / "task/RoboDojo/config"), task)
    conf = OmegaConf.create(
        dict(
            modules,
            task_env=load_yaml(path),
            eval_cfg=cfg,
            deploy_cfg=dict(policy_name="ruaweb", port=0),
        )
    )
    conf.sim.scene.num_envs = 1
    conf, count = process_config(process_randomization(conf), task_name=task)
    conf.eval_cfg.eval_num = count
    conf.camera.default_frequency = cfg["observation"]["collect_freq"]
    conf.sim.seed = [0]
    return conf


class RoboDojo:
    views = ("Head", "Left wrist", "Right wrist")
    camera_keys = ("cam_head", "cam_left_wrist", "cam_right_wrist")

    def __init__(self, task, seed, standard, app, stage):
        from src.eval_client import eval_env

        self.task, self.seed = task, seed
        self.env = None
        self.standard = standard
        try:
            with opening(stage, lambda: not self.standard), patch.object(
                eval_env, "WsModelClient", _ManualInput
            ):
                self.env = eval_env.create_eval_env(_config(task), app)
            self.limit = int(self.env.step_lim)
            self.env._stream_vision = self._capture_final
            self.reset(standard)
        except BaseException:
            self.close()
            raise

    def reusable(self, task, seed):
        if (task, seed) != (self.task, self.seed) or task.endswith("_random"):
            return False
        layouts = self.env.scene_manager.layout_manager
        return not any(
            layouts.get_layout_records(0, key)
            for key in ("articulation", "garment", "fluid")
            if key in layouts.object_records_by_type
        )

    def reset(self, standard):
        n = self.env
        self.standard = standard
        self.final = None
        n.step_lim = self.limit
        n.reset(seed=[self.seed])
        require(n.current_env_seed_map.get(0) == self.seed, "布局编号不一致")
        require(
            Path(n.seed_manager.seed_info[self.seed]["scene_layout"]).name
            == f"{self.task}_{self.seed}.json",
            "布局文件与任务不匹配",
        )
        n.run_reward()
        if hasattr(n, "get_score"):
            n.get_score()
        require(not n.is_episode_end(), "初始场景已终止")
        if not standard:
            n.step_lim = float("inf")
        self.initial = n.get_obs()
        self.instruction = str(self.initial["instruction"])
        self.detail = str(self.initial["extra_info"].get("detailed_instruction") or "")
        rm = n.robot_manager
        self.robots = {
            r.arm_name.removesuffix("_arm"): r for r in rm.robot_list if r.type == "target"
        }
        require(set(self.robots) == {"left", "right"}, "需要两台 X5")
        self.drives = {s: ArmDrive(rm, r) for s, r in self.robots.items()}
        self.joints = {s: rm.get_joint(r, [0])[0].copy() for s, r in self.robots.items()}
        self.grips = {
            s: drive.opening(np.mean(self.fingers(s))) for s, drive in self.drives.items()
        }
        self.commands = {
            s: drive.grip_target(self.grips[s], practice=False) for s, drive in self.drives.items()
        }
        self.finish()

    def _capture_final(self, index, obs):
        if self.env.end_flag[index]:
            self.final = obs

    def fingers(self, side):
        return self.env.robot_manager.get_end_effector_real_val(self.robots[side], [0])[0][:2]

    def poses(self):
        rm = self.env.robot_manager
        return {s: unpack(rm.get_real_endpose(r, [0])[0]) for s, r in self.robots.items()}

    def states(self):
        result = {}
        for side, pose in self.poses().items():
            q = self.env.robot_manager.get_joint(self.robots[side], [0])[0]
            fingers = self.fingers(side)
            result[side] = dict(
                pose=display(pose),
                joints=np.rad2deg(q).tolist(),
                opening=self.drives[side].opening(np.mean(fingers)),
                width=float(np.sum(fingers) * 1000),
                grip=self.grips[side],
            )
        return result

    def cameras(self, preview):
        obs = self.final or self.initial or self.env.get_obs()
        self.initial = None
        return [obs["vision"][key]["color"] for key in self.camera_keys], None

    def _ik_solutions(self, robot, target):
        # Target is already the wrist link in world metres and wxyz.
        result = self.env.robot_manager.solve_ik(target, 0, robot, trans="world")
        if result["status"] == "Success":
            yield np.asarray(result["joint_value"], dtype=float)

    def set_target(self, targets, grips, home=False):
        goal = solve_targets(self, targets)
        self.finish()
        self.goal, self.home, self.pending = goal, home, dict(grips)
        for side, percent in grips.items():
            start = self.drives[side].opening(np.mean(self.fingers(side)))
            if not self.standard and start > percent:
                self.closing[side] = (start, int(np.ceil((start - percent) / 25)))
        self.grip_steps = max([1] + [n for _, n in self.closing.values()])
        self.max_steps = 96 if home else 48 if goal else self.grip_steps

    def finish(self):
        self.goal, self.pending, self.closing = {}, {}, {}
        self.period, self.home, self.grip_steps = 0, False, 1

    def convergence(self, targets):
        actual = self.poses()
        residuals = (error(actual[s], p) for s, p in targets.items())
        distance = max(max(mm / 3, deg / 1.15) for mm, deg in residuals)
        if not self.home:
            return distance, distance <= 1
        side, goal = next(iter(self.goal.items()))
        q = self.env.robot_manager.get_joint(self.robots[side], [0])[0]
        return float(np.max(np.abs(goal - q))) / 0.01, distance <= 1 and np.allclose(
            goal, self.joints[side]
        )

    def diagnostics(self):
        parser = self.env.reward_manager.func_parser
        result = {}
        for name in parser.get_label_by_prefix("")[0]:
            try:
                p, q = parser.get_label_pose(name)
                result[name] = np.r_[p[0], q[0]].tolist()
            except (ValueError, KeyError, IndexError):
                continue
        return result

    def hold(self):
        for side in self.goal:
            self.joints[side] = self.env.robot_manager.get_joint(self.robots[side], [0])[0].copy()
        self.finish()

    def advance(self):
        n, i = self.env, self.period
        self.initial = None
        for s, goal in self.goal.items():
            if self.home:
                q = n.robot_manager.get_joint(self.robots[s], [0])[0]
                travel = float(np.max(np.abs(goal - q)))
                stride = min(0.12, 0.06 + 0.03 * i, max(0.025, 0.55 * travel))
                self.joints[s] = goal if travel <= stride else q + (goal - q) * (stride / travel)
            elif not i:
                self.joints[s] = goal
                if not self.standard:
                    self.drives[s].arm_target(goal)
        for s, target in self.pending.items():
            start, count = self.closing.get(s, (target, 1))
            if i < count:
                value = start + (target - start) * (i + 1) / count
                self.commands[s] = self.drives[s].grip_target(
                    value, practice=not self.standard, closing=s in self.closing
                )
                self.grips[s] = value
        action = {}
        for s, r in self.robots.items():
            action[n.robot_manager.process_name(r.arm_name)] = self.joints[s].copy()
            action[n.robot_manager.process_name(r.gripper_name)] = np.array([self.commands[s]])
        drives = [d for d in self.drives.values() if d.targets]
        if not drives:
            n.take_action(action)
        else:
            control = n.robot_manager.control_robot

            def direct(*args, **kwargs):
                control(*args, **kwargs)
                for drive in drives:
                    drive.drive(n.dt, n.obs_manager.collect_interval)

            try:
                with patch.object(n.robot_manager, "control_robot", direct):
                    n.take_action(action)
            finally:
                for drive in drives:
                    drive.clear()
        self.period += 1

    @property
    def step(self):
        return int(self.env.take_action_cnt[0])

    @property
    def end(self):
        if not self.env.end_flag[0]:
            return None
        if 0 in self.env.unstable_envs:
            return "unstable"
        if self.env.success[0]:
            return "success"
        return "limit" if self.standard and self.step >= self.limit else "failed"

    @property
    def score(self):
        return (
            float(self.env.reward_manager.get_score()[0])
            if hasattr(self.env, "get_score")
            else None
        )

    @property
    def phases(self):
        rm = self.env.reward_manager
        result = []
        for prefix in ("", "final_"):
            meta = getattr(rm, prefix + "score_meta")[0]
            if meta["mode"]:
                passed = getattr(rm, prefix + "score_achieved")[0]
                count = getattr(rm, prefix + "score_completed_count")[0]
                result.append(
                    dict(
                        mode=meta["mode"],
                        count=len(passed) if meta["mode"] == "paired" else int(count),
                        values=[float(v) for v in passed],
                        final=bool(prefix),
                    )
                )
        return result

    def close(self):
        env, self.env = self.env, None
        if env is not None:
            env.close()


def create(task, seed, standard, *, app, stage):
    return RoboDojo(task, seed, standard, app, stage)
