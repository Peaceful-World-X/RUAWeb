"""Worker-local RoboDojo startup optimisations."""

from contextlib import contextmanager
from unittest.mock import patch
import os
import traceback
from pathlib import Path
import yaml
import numpy as np


def wrist_ik(manager, robot):
    """Use the native IK path without allocating two unused trajectory planners."""
    from env.planner_manager import curobo_planner as cp

    class WristIK(cp.CuroboPlanner):
        def __init__(self):
            self.yml_path = robot.curobo_yml_path
            self.dt = manager.dt
            self.robot_origin_pose = [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0]
            self.active_joints_name = self.all_joints = list(robot.arm_joints_name)
            with open(self.yml_path) as stream:
                config = cp.yaml.safe_load(stream)
            self.frame_bias = config["planner"]["frame_bias"]
            self.robot_cfg, self.scene_model = self._build_robot_and_scene_cfg(
                config, 0.74 - robot.entity_origin_pose[2]
            )
            self.device_cfg = cp.DeviceCfg()
            self.use_cuda_graph = True
            self.ik_solver = cp.InverseKinematics(self._build_ik_cfg())
            self.tool_frames = list(self.ik_solver.tool_frames)
            self.ee_link = self.tool_frames[0]
            self.cspace_joint_names = list(self.ik_solver.joint_names)
            cspace = self.robot_cfg["robot_cfg"]["kinematics"]["cspace"]
            names = cspace["joint_names"]
            defaults = cspace["default_joint_position"]
            if len(names) != len(defaults):
                raise ValueError("cuRobo cspace names and positions must have the same length")
            positions = dict(zip(names, defaults))
            self.cspace_retract_config = np.array(
                [positions.get(n, 0.0) for n in self.cspace_joint_names], dtype=np.float32
            )
            self._active_to_cspace_idx = [
                self.cspace_joint_names.index(n) for n in self.active_joints_name
            ]
            # Record the same IK graph on the default pose before accepting commands.
            js = self._build_joint_state([positions.get(n, 0.0) for n in self.active_joints_name])
            target = cp.GoalToolPose.from_poses(
                self.ik_solver.compute_kinematics(js).tool_poses.to_dict(),
                ordered_tool_frames=self.tool_frames,
                num_goalset=1,
            )
            self.ik_solver.solve_pose(goal_tool_poses=target, current_state=js, return_seeds=1)

    return WristIK()


@contextmanager
def opening(stage, practice):
    """Instrument only the factory used by this worker's single threaded open()."""
    from src.eval_client import eval_env

    factory = eval_env.create_eval_env

    def create(*args, **kwargs):
        native = factory(*args, **kwargs)
        # Keep this hook for same-scene resets. Read the current mode on each reset.
        setup = native.setup_scene

        def settle():
            stage("settle")
            if not practice() or os.getenv("RD_FULL_CAPTURE") == "1":
                setup()
            else:
                # At the pinned revision setup_scene discards 40 RGB observations.
                # Retain startup, the final pair and all physics, checks and render()
                # calls outside those pairs. In particular get_obs_batch() always
                # waits for real camera delivery after the final physics tick.
                obs = native.obs_manager
                render, read = obs.render_for_capture, obs.get_obs
                index = 0

                def capture():
                    nonlocal index
                    index += 1
                    if index <= 2 or index >= 39:
                        return render()

                def sample(*args, **kwargs):
                    if args or kwargs or index <= 2 or index >= 39:
                        return read(*args, **kwargs)

                with patch.object(obs, "render_for_capture", capture), patch.object(
                    obs, "get_obs", sample
                ):
                    setup()
            stage("camera")

        native.setup_scene = settle
        stage("scene")
        return native

    with patch.object(eval_env, "create_eval_env", create):
        yield


def cache_planners():
    # The same arm model, base and time step can share their per-side CUDA solver across scenes.
    from env.robot_manager.robot_manager import RobotManager

    if hasattr(RobotManager, "_rdw_cache"):
        return
    cache = RobotManager._rdw_cache = {}
    setup = RobotManager._setup_planner

    def reuse(manager, robot):
        # Shared benchmark assets can include a cuRobo config generated on
        # another machine. Resolve URDFs here without editing the asset tree.
        source = Path(robot.curobo_yml_path)
        config = yaml.safe_load(source.read_text())
        kin = config["robot_cfg"]["kinematics"]
        urdf = source.parent / Path(kin["urdf_path"]).name
        if not urdf.is_file():
            raise FileNotFoundError(urdf)
        kin.update(urdf_path=str(urdf), asset_root_path=str(source.parent))
        generated = Path(os.environ["RD_RUN"]) / (source.parent.name + "-curobo.yml")
        generated.write_text(yaml.safe_dump(config, sort_keys=False))
        robot.curobo_yml_path = str(generated)
        key = (
            robot.robot_name,
            str(robot.curobo_yml_path),
            tuple(robot.arm_joints_name),
            float(manager.dt),
            tuple(robot.entity_origin_pose),
        )
        if key not in cache:
            if os.getenv("RD_FULL_PLANNER") != "1" and robot.robot_type == "arm":
                try:
                    cache[key] = wrist_ik(manager, robot)
                except Exception:
                    traceback.print_exc()
            if key not in cache:
                setup(manager, robot)
                cache[key] = manager.ik_solver[robot.robot_name]
        manager.planner[robot.robot_name] = manager.ik_solver[robot.robot_name] = cache[key]

    RobotManager._setup_planner = reuse
