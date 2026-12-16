"""Device I/O is independent from simulation time, evaluation and browser sessions."""

from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
from typing import Any, Mapping, Optional, Protocol, Sequence, TYPE_CHECKING

if TYPE_CHECKING:
    from numpy import ndarray
    from scipy.spatial.transform import Rotation


class Robot(Protocol):
    """World targets use millimetres and Rotation. Measurements use XYZRPW in mm/deg.

    Commands target named arms. A grip is 0 (closed) to 100 (open). A device
    implementation owns its feedback loop, calibration, limits and stop policy.
    """

    def states(self) -> Mapping[str, Mapping[str, Any]]: ...
    def set_target(
        self,
        targets: Mapping[str, tuple[ndarray, Rotation]],
        grips: Mapping[str, float],
        home: bool = False,
    ) -> None: ...
    def hold(self) -> None: ...
    def close(self) -> None: ...


class Cameras(Protocol):
    views: Sequence[str]

    def cameras(self, preview: bool) -> tuple[Sequence[Any], dict | None]: ...


class Simulation(Robot, Cameras, Protocol):
    """Only virtual scenes expose a clock and task results."""

    seed: int
    step: int
    limit: int | None
    end: str | None
    score: float | None
    phases: Sequence[Any]
    instruction: str
    detail: str

    def advance(self) -> None: ...


@dataclass(frozen=True)
class Backend:
    module: str
    checkout: Optional[str]  # Pro ships a checksummed SDK in its evaluation release.
    arms: tuple[str, ...]
    evaluation: str  # native, success or practice

    def open(self, task: str, seed: int, standard: bool, **options) -> Simulation:
        if not isinstance(task, str) or not task:
            raise ValueError("Invalid task")
        if type(seed) is not int or seed < 0 or type(standard) is not bool:
            raise ValueError("Invalid layout or evaluation mode")
        if standard and self.evaluation == "practice":
            raise ValueError("This environment only supports practice")
        return import_module(self.module).create(task, seed, standard, **options)


# Fixed allowlist. Never use a request string as a module name or device address.
DUAL = ("left", "right")
SIMULATORS = {
    "dojo": Backend("adapters.robodojo", "RoboDojo", DUAL, "native"),
    "twin": Backend("adapters.robotwin", "RoboTwin", DUAL, "success"),
    "libero": Backend("adapters.libero", "LIBERO", ("left",), "success"),
    "liberopro": Backend("adapters.liberopro", None, ("left",), "success"),
    "lab": Backend("adapters.robolab", "RoboLab", ("left",), "native"),
    "robocoliseum": Backend("adapters.robocoliseum", "genie_sim", DUAL, "practice"),
}

# These environments have host-side launchers and use the same stream worker as
# RoboTwin. RoboDojo instead has two optional in-process Kit worker slots.
BENCHMARKS = tuple(key for key in SIMULATORS if key not in ("dojo", "twin"))
