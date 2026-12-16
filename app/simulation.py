"""RoboDojo session orchestration. Native SDK calls live in adapters/."""

import gc
import json
import os
import select
import sys
import time
import traceback

from adapters.base import SIMULATORS
from bench_worker import encode_frames
from bootstrap import say, ROOT
from motion import Path, display, error, require


class Session:
    def __init__(self, app):
        self.app = app
        self.scene = self.prepared = None
        self.running = False
        self.rtc = False
        self.started = 0.0
        self.audit = os.environ.get("RD_AUDIT") == "1"
        self.log = ROOT / "runtime" / (os.environ.get("PORT", "local") + ".audit")

    def send(self, kind, **data):
        event = dict(type=kind, episode=self.episode, id=self.id, **data)
        say(json.dumps(event, ensure_ascii=False, allow_nan=False, separators=(",", ":")))

    def stage(self, name):
        self.send("loading", stage=name, elapsed=time.monotonic() - self.started)

    def open(self, d):
        self.started = time.monotonic()
        self.running = False
        self.rtc = False
        self.commands = 0
        self.episode = d["episode"]
        task, seed, standard = key = (d["task"], d["seed"], d["standard"])
        hit = self.prepared == key and d["op"] == "open" and self.scene and not self.scene.step
        self.prepared = None
        if not hit:
            self.stage("prepare")
            reuse = self.scene and self.scene.reusable(task, seed)
            if reuse:
                try:
                    self.scene.reset(standard)
                except Exception:
                    traceback.print_exc()
                    reuse = False
            if not reuse:
                if self.scene:
                    self.scene.close()
                    self.scene = None
                    gc.collect()
                self.scene = SIMULATORS["dojo"].open(
                    task, seed, standard, app=self.app, stage=self.stage
                )
        if d["op"] == "prepare":
            require(not self.scene.step and not self.scene.end, "预加载回合无效")
            self.prepared = key
        else:
            self.frame()
        self.send(
            "done",
            op=d["op"],
            message="已加载初始画面",
            step=self.scene.step,
            seconds=time.monotonic() - self.started,
            prepared=bool(hit),
        )

    def frame(self, preview=False):
        scene = self.scene
        if scene.end:
            self.running = False
        images, _ = scene.cameras(preview)
        require(
            len(images) == 3 and all(img.shape == (480, 640, 3) for img in images),
            "三路画面不完整，请重启场景",
        )
        arms = scene.states()
        if self.audit:
            try:
                with self.log.open("a") as stream:
                    print(
                        json.dumps(
                            dict(
                                ep=self.episode,
                                task=scene.task,
                                step=scene.step,
                                arms=arms,
                                objects=scene.diagnostics(),
                            )
                        ),
                        file=stream,
                    )
            except Exception:
                traceback.print_exc()
        self.send(
            "frame",
            step=scene.step,
            limit=scene.limit,
            standard=scene.standard,
            commands=self.commands,
            end=scene.end,
            running=self.running,
            images=encode_frames(images, preview),
            arms=arms,
            score=scene.score,
            phases=scene.phases,
            task=scene.task,
            seed=scene.seed,
            instruction=scene.instruction,
            detail=scene.detail,
        )

    def interrupt(self):
        if select.select([sys.stdin], [], [], 0)[0]:
            line = sys.stdin.readline()
            if not line:
                raise EOFError
            cmd = json.loads(line)
            if cmd["op"] == "pause" and cmd.get("episode") == self.episode:
                self.running = False
                return True
        return False

    def execute(self, d):
        scene, op = self.scene, d["op"]
        if op in ("pause", "run"):
            self.running = op == "run" and not scene.end
            self.rtc = self.running and bool(d.get("rtc"))
            self.frame()
            self.send(
                "done", op=op, message="连续运行中" if self.running else "已暂停", step=scene.step
            )
            return
        targets, grips = {}, {}
        if op == "advance":
            steps = d.get("steps")
            require(type(steps) is int and 1 <= steps <= 10000, "推进步数应为 1 至 10000 的整数")
        else:
            require(op == "move", "无效请求")
            path = Path(scene.poses(), d)
            home = d.get("home") is True
            if home:
                require(
                    d.get("absolute") and len(path.goal) == 1 and not path.grips,
                    "复位仅支持单臂绝对位姿",
                )
            targets, grips = path.goal, path.grips
            scene.set_target(targets, grips, home=home)
            steps = scene.max_steps
            self.send("target", target={s: display(p) for s, p in targets.items()}, grips=grips)

        start = scene.step
        stopped, best, stalled = False, float("inf"), 0
        for i in range(steps):
            if self.interrupt():
                stopped = True
                break
            if i == 0:
                self.commands += 1
            scene.advance()
            done = scene.end or i == steps - 1
            if targets and not done:
                remaining, arrived = scene.convergence(targets)
                stalled = 0 if remaining < best - 0.03 else stalled + 1
                best = min(remaining, best)
                done = (arrived and i + 1 >= scene.grip_steps) or stalled >= 4
            if done:
                break
            if i % 2 == 0 or scene.home or i < scene.grip_steps:
                self.frame(preview=True)
        actual = scene.poses()
        errors = {s: error(actual[s], p) for s, p in targets.items()}
        missed = any(mm > 3 or deg > 1.15 for mm, deg in errors.values())
        if (stopped or missed) and not scene.end:
            scene.hold()
        scene.finish()
        gap = any(abs(scene.states()[s]["opening"] - g) > 2 for s, g in grips.items())
        self.frame()
        message = (
            "动作已中止"
            if stopped
            else "回合结束"
            if scene.end
            else "未到位，已停止追踪，请检查接触或姿态"
            if missed
            else "夹爪尚未到位或已接触物体"
            if gap
            else "执行完成"
        )
        self.send(
            "done",
            op=op,
            step=scene.step,
            message=message,
            errors=errors,
            target={s: display(p) for s, p in targets.items()},
            grips=grips,
            stopped=stopped,
            missed=missed,
            end=scene.end,
            used=scene.step - start,
        )

    def loop(self):
        try:
            for line in sys.stdin:
                cmd = json.loads(line)
                self.id = cmd["id"]
                if cmd["op"] in ("open", "prepare"):
                    self.open(cmd)
                elif self.scene and self.episode == cmd["episode"] and not self.scene.end:
                    try:
                        self.execute(cmd)
                    except ValueError as exc:
                        self.send("error", message=str(exc), step=self.scene.step)
                while self.running and not select.select([sys.stdin], [], [], 0)[0]:
                    self.scene.advance()
                    self.frame(preview=True)
        except EOFError:
            pass
        except Exception as exc:
            traceback.print_exc()
            self.send("error", fatal=True, message="仿真异常，请重新启动任务 · " + str(exc)[:190])
            raise
        finally:
            if self.scene:
                self.scene.close()
