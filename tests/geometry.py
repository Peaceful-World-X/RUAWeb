"""Offline world-frame and linked-path invariants. Run under scripts/run.sh."""

import numpy as np
from motion import Path, Rot, display, unpack, native, error

r = Rot.from_euler("xyz", [20, 10, 80], degrees=True)
poses = {
    "left": (np.array([-100.0, 0.0, 0.0]), r),
    "right": (np.array([100.0, 0.0, 0.0]), Rot.identity()),
}
cmd = dict(mode="linked", poses={"left": [0, 0, 0, 0, 0, 90]})
for pivot in ["center", "self"]:
    path = Path(poses, {**cmd, "pivot": pivot})
    for t in np.linspace(0.0, 1.0, 101):
        (a, ra), (b, rb) = path.at(t).values()
        assert np.allclose(a + b, 0)
        assert abs(np.linalg.norm(a - b) - 200) < 1e-8
        assert np.allclose((rb.inv() * ra).as_matrix(), r.as_matrix())
        if pivot == "self":
            assert np.allclose(a, [-100, 0, 0])
    if pivot == "center":
        assert np.allclose(a, [0, -100, 0])
for arm, p in poses.items():
    g = Path(poses, dict(poses={arm: [0, 10, 0, 0, 0, 0]})).goal[arm]
    assert np.allclose(g[0] - p[0], [0, 10, 0])
    assert max(error(unpack(native(p)), p)) < 1e-8
    assert max(error(Path(poses, dict(poses={arm: display(p)}, absolute=True)).goal[arm], p)) < 1e-8
for invalid in [
    dict(cmd, mode="dual"),
    dict(cmd, frame="tool"),
    dict(cmd, absolute=True),
    dict(grips={"left": 110}),
    dict(poses={"left": [float("nan")] * 6}),
]:
    try:
        Path(poses, invalid)
    except ValueError:
        continue
    raise AssertionError(invalid)
print("world coordinates, midpoint arcs, independent pivots, absolute poses and validation passed")
