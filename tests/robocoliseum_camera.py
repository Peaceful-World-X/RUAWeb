"""No GPU required. Verify delayed sensor delivery and finite failure without physics."""

from unittest.mock import Mock, patch
import numpy as np
from adapters.robocoliseum import Scene


image = np.full((480, 640, 3), 10, np.uint8)
scene = Scene()
scene.world = Mock()
scene.sensors = [Mock(), Mock(), Mock()]
scene.sensors[0].get_rgb.return_value = image
scene.sensors[1].get_rgb.side_effect = [None, np.zeros_like(image), image, image]
scene.sensors[2].get_rgb.side_effect = [IndexError(), np.array([]), None, image]
with patch("adapters.robocoliseum.time.sleep"):
    first, _ = scene.cameras(False)
    assert len(first) == 3 and scene.world.render.call_count == 13
    assert scene.cameras(True)[0] is first and scene.step == 0
    scene.step += 1
    scene.sensors[1].get_rgb.side_effect = None
    scene.sensors[1].get_rgb.return_value = image
    scene.sensors[2].get_rgb.side_effect = None
    scene.sensors[2].get_rgb.return_value = None
    with patch("adapters.robocoliseum.time.monotonic", side_effect=[0.0, 1.0, 4.0]):
        try:
            scene.cameras(False)
        except RuntimeError as exc:
            assert "Right wrist" in str(exc)
        else:
            raise AssertionError("missing frame silently accepted")
    assert scene.rendered == 0 and scene.step == 1
    scene.world.step.assert_not_called()
print("PASS cold RGB retry, timeout, cache, no physics ticks")
