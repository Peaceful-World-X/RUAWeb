"""One live native benchmark per process. Commands share the RUAWeb world frame."""

import base64
from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
import select
import sys
import time
import traceback
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:  # noqa: E402
    import cv2
except ImportError:
    cv2 = None
import numpy as np  # noqa: E402
from PIL import Image, ImageOps  # noqa: E402
from scipy.spatial.transform import Rotation  # noqa: E402
from motion import Path, display, error, require  # noqa: E402

_JPEG_POOL = ThreadPoolExecutor(max_workers=3)


def pose(arm):
    v = arm["pose"]
    return np.array(v[:3], dtype=float), Rotation.from_euler("xyz", v[3:], degrees=True)


def jpeg(image, preview):
    if isinstance(image, str):
        return image
    quality = 68 if preview else 85
    arr = np.asarray(image)
    if cv2 is not None and arr.dtype == np.uint8 and arr.shape == (480, 640, 3):
        bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
        ok, buf = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, quality])
        if ok:
            return base64.b64encode(buf).decode("ascii")
    frame = Image.fromarray(arr)
    if frame.size != (640, 480):
        frame = ImageOps.pad(frame, (640, 480))
    stream = io.BytesIO()
    frame.convert("RGB").save(stream, format="JPEG", quality=quality)
    return base64.b64encode(stream.getvalue()).decode("ascii")


def encode_frames(images, preview):
    if len(images) <= 1 or all(isinstance(x, str) for x in images):
        return [jpeg(x, preview) for x in images]
    return list(_JPEG_POOL.map(lambda img: jpeg(img, preview), images))


class PauseMotion(Exception):
    """An interrupt was received inside a native control step."""


class Session:
    def __init__(self, platform, create, output):
        self.platform, self.create, self.output = platform, create, output
        self.scene = self.episode = self.id = None
        self.running = False
        self.rtc = False
        self.pending = b""

    def send(self, kind, **data):
        event = dict(type=kind, id=self.id, episode=self.episode, **data)
        print(
            "RDW " + json.dumps(event, allow_nan=False, separators=(",", ":")),
            file=self.output,
            flush=True,
        )

    def read(self, wait):
        while b"\n" not in self.pending:
            if not wait and not select.select([0], [], [], 0)[0]:
                return None
            chunk = os.read(0, 16384)
            if not chunk:
                raise EOFError
            self.pending += chunk
        line, self.pending = self.pending.split(b"\n", 1)
        return json.loads(line)

    def close(self):
        self.running = False
        self.rtc = False
        scene, self.scene = self.scene, None
        if scene is not None:
            scene.close()

    def open(self, d):
        start = time.monotonic()
        self.episode = d["episode"]
        self.send("loading", stage="scene")
        self.close()
        self.task, self.standard = d["task"], d["standard"]
        options = {"case": d.get("proCase", "BASE")} if self.platform == "liberopro" else {}
        self.scene = self.create(self.task, d["seed"], self.standard, **options)
        self.commands = 0
        self.send("loading", stage="camera")
        self.home = {s: list(a["pose"]) for s, a in self.scene.states().items()}
        require(set(self.home) in ({"left"}, {"left", "right"}), "无效机械臂配置")
        self.frame()
        self.send(
            "done",
            op="open",
            step=self.scene.step,
            seconds=round(time.monotonic() - start, 3),
            message="已加载初始画面",
        )

    @property
    def end(self):
        native = self.scene.end
        if native:
            return "failed" if native == "failure" else native
        if self.standard and self.scene.limit and self.scene.step >= self.scene.limit:
            return "limit"
        return None

    def frame(self, preview=False):
        scene = self.scene
        if self.end:
            self.running = False
        images, camera = scene.cameras(preview)
        require(1 <= len(images) <= 3 and len(images) == len(scene.views), "相机配置无效")
        if camera:
            require(
                all(isinstance(x, str) or x.shape[:2] == (480, 640) for x in images[:1]),
                "标定主相机应为 640 × 480",
            )
        self.send(
            "frame",
            platform=self.platform,
            task=self.task,
            seed=scene.seed,
            standard=self.standard,
            step=scene.step,
            limit=scene.limit,
            end=self.end,
            running=self.running,
            commands=self.commands,
            score=scene.score,
            judged=getattr(scene, "judged", True),
            phases=scene.phases,
            binaryGrip=getattr(scene, "binary_grip", False),
            arms=scene.states(),
            home=self.home,
            camera=camera,
            views=scene.views,
            images=encode_frames(images, preview),
            instruction=scene.instruction,
            detail=scene.detail,
        )
        self.next_frame = time.monotonic() + (0.016 if self.rtc else 0.065)

    def plan(self, d):
        arms = self.scene.states()
        if len(arms) == 1:
            require(
                d.get("mode", "single") == "single"
                and all(
                    isinstance(m, dict) and set(m) <= set(arms)
                    for m in (d.get("poses", {}), d.get("grips", {}))
                ),
                "单臂任务只支持一个机械臂",
            )
        path = Path({s: pose(a) for s, a in arms.items()}, d)
        targets, grips = path.goal, path.grips
        home = d.get("home", False)
        require(type(home) is bool, "复位参数无效")
        if home:
            require(d.get("absolute") and len(targets) == 1 and not grips, "复位仅支持单臂绝对位姿")
            targets = {s: pose({"pose": self.home[s]}) for s in targets}
        self.scene.set_target(targets, grips, home=home)
        return targets, grips

    def execute(self, d):
        op, scene = d["op"], self.scene
        if op in ("pause", "run"):
            self.running = op == "run"
            self.rtc = self.running and bool(d.get("rtc"))
            self.frame()
            self.send(
                "done", op=op, step=scene.step, message="连续运行中" if self.running else "已暂停"
            )
            return

        targets, grips = {}, {}
        try:
            if op == "advance":
                count = d.get("steps")
                require(
                    type(count) is int and 1 <= count <= 10000, "推进步数应为 1 至 10000 的整数"
                )
            else:
                require(op == "move", "无效请求")
                targets, grips = self.plan(d)
                count = getattr(scene, "max_steps", 60)
                self.commands += 1
        except (ValueError, TypeError) as exc:
            self.send("error", step=scene.step, message=str(exc))
            return
        shown = {s: display(p) for s, p in targets.items()}
        if op == "move":
            self.send("target", target=shown, grips=grips)
        start = scene.step
        stopped = False

        def residuals():
            states = scene.states()
            errors = {s: error(pose(states[s]), p) for s, p in targets.items()}
            gap = max((abs(states[s]["opening"] - v) for s, v in grips.items()), default=0.0)
            return errors, gap

        def interrupt():
            cmd = self.read(wait=False)
            if cmd and cmd["op"] == "pause" and cmd["episode"] == self.episode:
                raise PauseMotion
            if time.monotonic() >= self.next_frame:
                self.frame(preview=True)

        # Long native trajectories can also yield inside an advance.
        callback = getattr(scene, "on_interrupt", None)
        if callback:
            callback(interrupt)
        try:
            for _ in range(count):
                interrupt()
                scene.advance()
                if self.end:
                    break
                if op == "move":
                    errors, gap = residuals()
                    if gap <= 1 and all(mm <= 0.5 and deg <= 0.2 for mm, deg in errors.values()):
                        break
        except PauseMotion:
            self.running = False
            stopped = True
        finally:
            if callback:
                callback(None)
        errors, gap = residuals()
        missed = any(mm > 3 or deg > 1.15 for mm, deg in errors.values())
        if not self.end and (stopped or (op == "move" and missed)):
            scene.hold()
        if hasattr(scene, "finish"):
            scene.finish()
        self.frame()
        message = (
            "动作已中止"
            if stopped
            else "回合结束"
            if self.end
            else "未到位，已停止追踪，请检查接触或姿态"
            if missed
            else "夹爪尚未到位或已接触物体"
            if gap > 2
            else "执行完成"
        )
        self.send(
            "done",
            op=op,
            step=scene.step,
            end=self.end,
            target=shown,
            grips=grips,
            errors=errors,
            stopped=stopped,
            missed=missed,
            used=scene.step - start,
            message=message,
        )

    def loop(self):
        self.send("warm")
        while True:
            d = self.read(wait=not self.running)
            try:
                if d is None:
                    self.scene.advance()
                    if self.end or time.monotonic() >= self.next_frame:
                        self.frame(preview=True)
                    continue
                self.id = d["id"]
                if d["op"] == "open":
                    self.open(d)
                elif self.scene is not None and d["episode"] == self.episode and not self.end:
                    self.execute(d)
                elif d["op"] != "pause":
                    self.send("error", message="当前回合不接受动作")
            except (EOFError, ConnectionError):
                raise
            except Exception as exc:
                traceback.print_exc()
                self.send(
                    "error", fatal=True, message="仿真异常，请重新启动任务 · " + str(exc)[:190]
                )
                self.close()


if __name__ == "__main__":
    # Native extensions also write to fd 1. Keep only RDW messages on the socket.
    output = os.fdopen(os.dup(1), "w", buffering=1)
    os.dup2(2, 1)
    platform = sys.argv.pop(1)
    from adapters.base import BENCHMARKS, SIMULATORS

    if platform not in (*BENCHMARKS, "twin"):
        raise SystemExit("Unknown benchmark")
    factory = SIMULATORS[platform].open
    session = Session(platform, factory, output)
    try:
        session.loop()
    except (EOFError, ConnectionError):
        pass
    finally:
        session.close()
