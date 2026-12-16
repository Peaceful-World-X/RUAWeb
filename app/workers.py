"""A worker owns one live simulation scene. Only the foreground worker can send frames."""

import asyncio
import json
import os
import signal
import uuid
from pathlib import Path

from adapters._catalog import platform_rows
from adapters.base import SIMULATORS

ROOT = Path(__file__).resolve().parents[1]


def configuration(d):
    cfg = {k: d[k] for k in ("task", "seed", "standard")}
    if d.get("platform", "dojo") != "dojo":
        cfg["platform"] = d["platform"]
    if d.get("platform") == "liberopro" and d.get("proCase", "BASE") != "BASE":
        cfg["proCase"] = d["proCase"]
    return cfg


class Worker:
    def __init__(self, service, index):
        self.service = service
        self.index = index
        self.proc = None
        self.warm = self.ready = self.claimed = False
        self.prepared = self.loading = None
        self.stage = None

    @property
    def alive(self):
        return self.proc is not None and self.proc.returncode is None

    async def start(self):
        env = os.environ.copy()
        if self.index:
            run_dir = Path(env["RD_RUN"]) / "standby"
            # Keep Kit logs, USD state and generated files separate. run.sh sets
            # CUDA, Warp, XDG and texture cache paths from RD_CACHE.
            env.update(RD_RUN=str(run_dir), RD_CACHE=str(run_dir / "cache"))
        self.proc = await asyncio.create_subprocess_exec(
            "bash",
            "scripts/run.sh",
            "app/worker.py",
            env=env,
            cwd=ROOT,
            start_new_session=True,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            limit=8 * 1024**2,
        )
        self.reader = asyncio.create_task(self.read(self.proc, self.proc.stdout))

    def write(self, d):
        if self.alive:
            self.proc.stdin.write((json.dumps(d) + "\n").encode())

    def prepare(self, cfg):
        if not self.alive or self.loading or self.prepared == cfg:
            return
        self.prepared = cfg
        self.ready = False
        self.stage = None
        self.loading = uuid.uuid4().hex
        self.write(dict(cfg, op="prepare", id=self.loading, episode=self.loading))

    async def read(self, proc, stream):
        try:
            while line := await stream.readline():
                if not line.startswith(b"RDW "):
                    continue
                try:
                    event = json.loads(line[4:])
                except ValueError:
                    print(line[:1600])
                    continue
                kind = event["type"]
                if kind == "warm":
                    self.warm = True
                    if isinstance(self, SocketWorker):
                        print(self.index, "ready")
                        continue
                    print("Isaac ready", self.index)
                    if (
                        len(self.service.pool) > 1
                        and self.service.front is not self
                        and self.prepared is None
                    ):
                        initial = ("stack_blocks", "stack_bowls")[self.index]
                        self.prepare(dict(task=initial, seed=0, standard=False))
                    continue
                if self.loading and event.get("episode") == self.loading:
                    if kind == "loading":
                        self.stage = event["stage"]
                        if self.claimed and self.service.front is self and self.service.opening:
                            await self.service.receive(
                                dict(
                                    event,
                                    episode=self.service.episode,
                                    id=self.service.active["id"],
                                )
                            )
                    elif kind in ("done", "error"):
                        self.loading = None
                        self.ready = kind == "done" and self.prepared is not None
                        if kind == "error":
                            self.prepared = None
                            print("Preparation failed", self.index, event.get("message"))
                        else:
                            print("Prepared", self.index, event.get("seconds"))
                        self.claimed = False
                        if kind == "done":
                            await self.service.availability()
                    # Preparation is private, never pass its frames or IDs to the UI.
                    continue
                if self.service.front is self and event.get("episode") == self.service.episode:
                    await self.service.receive(event)
        except ConnectionError:
            pass
        finally:
            if isinstance(self, SocketWorker):
                proc.close()
            if self.proc is proc:
                self.proc = self.loading = self.prepared = None
                self.warm = self.ready = self.claimed = False
                await self.service.exited(self)

    async def stop(self):
        proc = self.proc
        if proc is not None and proc.returncode is None:
            # Isaac's python.sh execs a shell that owns the SDK process. Stopping
            # only the shell leaves Kit holding the output pipe and GPU context.
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                await asyncio.wait_for(proc.wait(), timeout=5)
            except asyncio.TimeoutError:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                await proc.wait()
            except ProcessLookupError:
                pass
        if hasattr(self, "reader"):
            await self.reader


class SocketWorker(Worker):
    """Socket to a simulator with its own runtime, outside the console process."""

    def __init__(self, service, name, socket):
        super().__init__(service, name)
        self.socket = socket

    @property
    def alive(self):
        return self.proc is not None and not self.proc.is_closing()

    async def start(self):
        try:
            stream, self.proc = await asyncio.open_unix_connection(
                str(self.socket), limit=8 * 1024**2
            )
        except OSError as exc:
            label = {
                "lab": "RoboLab",
                "robocoliseum": "RoboColiseum",
                "twin": "RoboTwin 2.0",
                "libero": "LIBERO",
                "liberopro": "LIBERO-Pro 2.0",
            }[self.index]
            raise ValueError(label + " 服务暂不可用") from exc
        self.reader = asyncio.create_task(self.read(self.proc, stream))

    def write(self, d):
        if self.alive:
            self.proc.write((json.dumps(d) + "\n").encode())

    async def stop(self):
        if self.proc is not None:
            self.proc.close()
        if hasattr(self, "reader"):
            await self.reader


class TwinWorker(SocketWorker):
    def __init__(self, service, port):
        super().__init__(service, "twin", ROOT / "runtime" / f"twin-{port}" / "worker.sock")


class BenchmarkWorker(SocketWorker):
    def __init__(self, service, port, name):
        super().__init__(service, name, ROOT / "runtime" / f"bench-{port}" / (name + ".sock"))
        self.install = ROOT / "runtime" / name
        self.ids = {t["id"] for t in platform_rows(name)}

    def capabilities(self):
        # An entry in the public gallery alone never makes a task runnable.
        tasks = {}
        if self.socket.is_socket() and (self.install / "python").is_file():
            try:
                data = json.loads((self.install / "tasks.json").read_text())
                if isinstance(data, dict):
                    tasks = {
                        k: v
                        for k, v in data.items()
                        if k in self.ids and type(v) is int and 0 < v <= 1000000
                    }
            except (OSError, ValueError):
                pass
        caps = dict(
            tasks=tasks,
            catalog=len(self.ids),
            standard=bool(tasks)
            and SIMULATORS[self.index].evaluation != "practice"
            and (self.install / "standard.flag").is_file(),
        )
        if self.index == "liberopro" and tasks:
            try:
                cases = json.loads((self.install / "cases.json").read_text())
                caps["cases"] = (
                    {k: v for k, v in cases.items() if k in tasks}
                    if isinstance(cases, dict)
                    else {}
                )
            except (OSError, ValueError):
                pass
        return caps
