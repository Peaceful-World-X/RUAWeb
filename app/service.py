"""One WebSocket writer, an optional standby scene and one outstanding image per browser."""

import asyncio
import json
import os
import uuid
import time
import sys
from pathlib import Path
from aiohttp import web, WSMsgType

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))
from adapters._catalog import PLATFORMS, platform_rows  # noqa: E402
from adapters.base import BENCHMARKS  # noqa: E402
from app.rtc import AVAILABLE as RTC_AVAILABLE, RtcSession  # noqa: E402
from app.workers import Worker, TwinWorker, BenchmarkWorker, configuration  # noqa: E402

STATIC = ROOT / "web"
TASKS = {t["id"]: t["layouts"] for t in platform_rows("dojo")}
TWIN_TASKS = {t["id"]: 50 for t in platform_rows("twin")}
host = os.environ.get("HOST", "0.0.0.0")
port = int(os.environ.get("PORT", "8621"))


class Service:
    def __init__(self):
        self.client = None
        self.front = None
        self.pool = (
            []
            if os.getenv("RUA_BENCH_ONLY") == "1"
            else [Worker(self, i) for i in range(2 if os.getenv("RD_STANDBY") == "1" else 1)]
        )
        self.twin = TwinWorker(self, port)
        self.benchmarks = {k: BenchmarkWorker(self, port, k) for k in BENCHMARKS}
        self.closing = False
        self.return_scene = None
        self.watching = None
        self.episode = None
        self.last = self.frame = None
        self.active = None
        self.ids = set()
        self.sent = 0
        self.opening = False
        self.seq = 0
        self.paused = True
        self.ended = False
        self.busy = False
        self.rtc = None
        self.rtc_streaming = False

    async def send(self, data):
        if self.client is not None and not self.client.closed:
            try:
                await self.client.send_str(json.dumps(data, separators=(",", ":")))
            except (ConnectionError, RuntimeError):
                pass

    async def stop_rtc(self):
        self.rtc_streaming = False
        rtc, self.rtc = self.rtc, None
        if rtc is not None:
            await rtc.close()

    async def handle_rtc_command(self, d):
        try:
            await self.request(d)
        except (ValueError, TypeError, KeyError) as exc:
            await self.send(dict(type="reject", message=str(exc)))

    async def flush(self):
        if self.frame and not self.sent and self.client is not None and not self.client.closed:
            self.sent = self.seq
            await self.send(self.frame)

    def write(self, cmd):
        if self.front:
            self.front.write(cmd)

    async def receive(self, event):
        kind = event["type"]
        if kind == "frame":
            self.seq += 1
            self.frame = {**event, "seq": self.seq}
            if (
                event.get("platform") in ("twin", *self.benchmarks)
                and event["seed"] != self.config["seed"]
            ):
                self.config = dict(self.config, seed=event["seed"])
            self.paused = not event["running"]
            self.ended = bool(event["end"])
            if (
                self.rtc_streaming
                and self.rtc
                and self.rtc.connected
                and not self.ended
                and not self.paused
            ):
                self.rtc.push_frame(self.frame)
                return
            if self.ended or self.paused:
                self.rtc_streaming = False
            await self.flush()
        else:
            if kind in ["done", "error"]:
                print(time.strftime("%T"), kind, event.get("id"), event.get("message", ""))
                if event.get("fatal") or event.get("end") or event.get("op") == "pause":
                    self.rtc_streaming = False
                if event.get("fatal"):
                    self.ended = self.paused = True
                if self.opening and self.return_scene:
                    slot, cfg = self.return_scene
                    self.return_scene = None
                    slot.prepare(cfg)
                # A final frame may be queued behind a preview with the same
                # physics step. Give the web player an exact display barrier.
                if kind == "done" and event.get("op") == "move":
                    event = dict(event, frameSeq=self.seq)
                self.last = event
                self.active = None
                self.busy = self.opening = False
            elif kind in ("target", "loading"):
                self.active = event
            await self.send(event)

    async def exited(self, worker):
        if self.closing:
            return
        if self.front is worker:
            self.busy = self.opening = False
            self.ended = self.paused = True
            self.active = None
            self.last = dict(
                type="error",
                episode=self.episode,
                message="仿真进程已退出，请重新启动任务",
                fatal=True,
            )
            await self.send(self.last)
        print("Worker ended", worker.index)

    async def availability(self):
        if self.watching is None:
            return
        spares = [w for w in self.pool if w is not self.front and w.alive]
        slot = next((w for w in spares if w.prepared == self.watching), None)
        if not slot:
            slot = next((w for w in spares if not w.loading), None)
            if slot:
                slot.prepare(self.watching)
        if slot:
            await self.send(dict(type="preload", config=self.watching, ready=slot.ready))

    async def select(self, cfg):
        # An unfinished matching preload is already ahead. Otherwise avoid
        # queuing behind unrelated work, preferring a warm spare to a rebuild.
        platform = cfg.get("platform", "dojo")
        if platform != "dojo":
            worker = self.twin if platform == "twin" else self.benchmarks[platform]
            if not worker.alive:
                await worker.start()
            self.front = worker
            self.watching = self.return_scene = None
            return
        old = self.front
        candidates = [w for w in self.pool if w.alive]
        if not candidates:
            await self.pool[0].start()
            candidates = [self.pool[0]]
        reset = old and cfg == self.config
        worker = min(
            candidates,
            key=lambda w: (
                w.prepared != cfg,
                bool(w.loading),
                not w.warm,
                w is not old if reset else w is old,
            ),
        )
        self.front = worker
        self.watching = None
        worker.claimed = bool(worker.loading and worker.prepared == cfg)
        worker.prepared = None
        worker.ready = False
        # Keep the GPU free for the requested scene until it has a first frame.
        self.return_scene = (
            (old, self.config) if old in self.pool and old is not worker and old.alive else None
        )

    async def request(self, d):
        op = d.get("op")
        if op == "ack":
            if self.sent and d.get("seq") == self.sent:
                self.sent = 0
                if self.seq > d.get("seq"):
                    await self.flush()
            return
        key = d.get("id")
        if not isinstance(key, str) or not 0 < len(key) < 90:
            raise ValueError("指令编号无效")
        if key in self.ids:
            raise ValueError("重复指令已忽略")
        if d.get("episode") != self.episode:
            raise ValueError("回合已切换，请刷新")
        if op == "cancel_preload":
            self.watching = None
            return
        if op == "rtc_offer":
            if not RTC_AVAILABLE:
                raise ValueError("WebRTC 不可用，请使用 WebSocket")
            sdp = d.get("sdp")
            if not isinstance(sdp, str) or not sdp:
                raise ValueError("无效 WebRTC Offer")
            await self.stop_rtc()
            rtc = RtcSession(self)
            self.rtc = rtc
            answer_sdp, answer_type = await rtc.accept_offer(sdp, d.get("sdpType", "offer"))
            await self.send(
                dict(
                    type="rtc_answer",
                    id=key,
                    episode=self.episode,
                    sdp=answer_sdp,
                    sdpType=answer_type,
                )
            )
            return
        if op == "rtc_ice":
            if self.rtc is not None:
                await self.rtc.add_ice(d.get("candidate"))
            return
        if op == "rtc_close":
            await self.stop_rtc()
            return
        if op in ("open", "preload"):
            if self.busy or not self.paused:
                raise ValueError("请等待当前操作结束并暂停")
            platform = d.get("platform", "dojo")
            if platform in self.benchmarks:
                caps = self.benchmarks[platform].capabilities()
                if d.get("standard") and not caps["standard"]:
                    raise ValueError("此平台仅支持自由练习")
                tasks = caps["tasks"]
            else:
                tasks = {
                    "dojo": TASKS if self.pool else {},
                    "twin": TWIN_TASKS if self.twin.alive or self.twin.socket.is_socket() else {},
                }.get(platform, {})
            if (
                d.get("task") not in tasks
                or type(d.get("seed")) is not int
                or not 0 <= d["seed"] < tasks[d["task"]]
                or type(d.get("standard")) is not bool
            ):
                raise ValueError("配置或布局编号无效")
            if "proCase" in d and (
                platform != "liberopro"
                or not isinstance(d["proCase"], str)
                or d["proCase"] not in caps.get("cases", {}).get(d["task"], ["BASE"])
            ):
                raise ValueError("无效扰动配置")
            cfg = configuration(d)
            if op == "preload":
                if platform != "dojo":
                    return
                self.watching = cfg
                await self.availability()
                return
            await self.stop_rtc()
            await self.select(cfg)
            self.episode = uuid.uuid4().hex
            self.opening = True
            self.frame = self.last = None
            self.sent = 0
            self.ended = False
            self.ids.clear()
            self.config = cfg
        elif op == "pause":
            self.rtc_streaming = False
            if self.front and not self.opening:
                self.write(dict(op="pause", id=key, episode=self.episode))
            return
        elif (
            op not in ["advance", "move", "run"]
            or not self.frame
            or not self.front
            or not self.front.alive
            or self.ended
            or self.busy
        ):
            raise ValueError("当前回合不接受动作")
        elif op in ["run", "advance"] and not self.paused:
            raise ValueError("请先暂停连续运行")
        if op == "run":
            self.rtc_streaming = bool(d.get("rtc") and self.rtc and self.rtc.connected)
        self.ids.add(key)
        self.busy = True
        self.active = dict(type="accepted", op=op, config=self.config, id=key, episode=self.episode)
        await self.send(self.active)
        payload = dict(d, episode=self.episode)
        if op == "run":
            payload["rtc"] = self.rtc_streaming
        self.write(payload)
        if self.opening and self.front.claimed and self.front.stage:
            await self.receive(
                dict(type="loading", stage=self.front.stage, episode=self.episode, id=key)
            )

    async def connect(self, request):
        origin = request.headers.get("Origin")
        if origin and origin not in ("http://" + request.host, "https://" + request.host):
            raise web.HTTPForbidden()
        ws = web.WebSocketResponse(max_msg_size=16384, heartbeat=6, compress=False)
        await ws.prepare(request)
        if self.client is not None:
            if os.getenv("RUA_TAKEOVER", "1") == "1":
                await self.stop_rtc()
                old = self.client
                self.client = None
                try:
                    await old.send_json({"type": "replaced"})
                    await old.close()
                except (ConnectionError, RuntimeError):
                    pass
            else:
                await ws.send_json({"type": "occupied"})
                await ws.close()
                return ws
        self.client = ws
        self.sent = 0
        try:
            await self.send(
                dict(
                    type="sync",
                    dojo=bool(self.pool),
                    benchmarks={k: w.capabilities() for k, w in self.benchmarks.items()},
                    twin=self.twin.alive or self.twin.socket.is_socket(),
                    rtc=RTC_AVAILABLE,
                    preload=len(self.pool) > 1,
                    episode=self.episode,
                    active=self.active,
                    last=self.last,
                    config=getattr(self, "config", None),
                )
            )
            await self.flush()
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    break
                try:
                    d = msg.json()
                    if not isinstance(d, dict):
                        raise ValueError("无效请求")
                    await self.request(d)
                except (ValueError, TypeError, KeyError) as e:
                    await self.send(dict(type="reject", message=str(e)))
        finally:
            if self.client is ws:
                await self.stop_rtc()
                self.client = None
                self.watching = None
                if (
                    self.episode
                    and self.front
                    and not self.opening
                    and (self.busy or not self.paused)
                ):
                    self.write(dict(op="pause", episode=self.episode, id="disconnect"))
        return ws


svc = Service()


@web.middleware
async def local(request, handler):
    if os.getenv("RUA_LOCAL_ONLY") == "1" and request.host.split(":")[0] not in (
        "localhost",
        "127.0.0.1",
    ):
        raise web.HTTPForbidden()
    return await handler(request)


async def health(req):
    return web.json_response(
        dict(
            name="RUAWeb",
            configs=len(TASKS) if svc.pool else 0,
            warm=any(w.warm for w in (svc.pool or svc.benchmarks.values())),
            workers=sum(w.alive for w in svc.pool),
            prepared=sum(w.ready for w in svc.pool),
            twin=dict(
                configs=len(TWIN_TASKS) if svc.twin.alive or svc.twin.socket.is_socket() else 0,
                catalog=len(TWIN_TASKS),
                connected=svc.twin.alive,
                warm=svc.twin.warm,
            ),
            benchmarks={
                k: dict(
                    configs=len(w.capabilities()["tasks"]),
                    catalog=len(w.ids),
                    connected=w.alive,
                    warm=w.warm,
                )
                for k, w in svc.benchmarks.items()
            },
            busy=svc.busy,
            connected=svc.client is not None,
            rtc=RTC_AVAILABLE,
            rtcActive=bool(svc.rtc and svc.rtc.connected),
        )
    )


NO_STORE = {"Cache-Control": "no-store", "X-Frame-Options": "DENY"}


async def dojo_catalog(req):
    return web.json_response(list(platform_rows("dojo")), headers=NO_STORE)


async def platform_catalog(req):
    name = req.match_info.get("name", "")
    if name not in PLATFORMS or name == "dojo":
        raise web.HTTPNotFound()
    return web.json_response(list(platform_rows(name)), headers=NO_STORE)


async def twin_groups(req):
    return web.FileResponse(ROOT / "RoboSim/scripts/robotwin_groups.json", headers=NO_STORE)


async def static(req):
    name = req.match_info.get("name", "index.html")
    if name not in (
        "index.html",
        "ui.js",
        "style.css",
        "icon.svg",
        "commands.js",
        "wrist.js",
        "wrist.css",
    ):
        raise web.HTTPNotFound()
    return web.FileResponse(STATIC / name, headers=NO_STORE)


async def startup(app):
    (ROOT / "runtime").mkdir(exist_ok=True)
    (ROOT / "runtime" / f"{port}.pid").write_text(str(os.getpid()))
    await asyncio.gather(*(w.start() for w in svc.pool))
    if svc.twin.socket.is_socket():
        try:
            await svc.twin.start()
        except ValueError as exc:
            print(exc)


async def cleanup(app):
    svc.closing = True
    await asyncio.gather(*(w.stop() for w in [*svc.pool, svc.twin, *svc.benchmarks.values()]))
    pidfile = ROOT / "runtime" / f"{port}.pid"
    if pidfile.exists() and pidfile.read_text().strip() == str(os.getpid()):
        pidfile.unlink(missing_ok=True)


app = web.Application(middlewares=[local])
app.add_routes(
    [
        web.get("/health", health),
        web.get("/ws", svc.connect),
        web.get("/tasks.json", dojo_catalog),
        web.get("/catalog/robosim/robotwin_groups.json", twin_groups),
        web.get("/catalog/{name}.json", platform_catalog),
        web.get("/", static),
        web.get("/{name}", static),
    ]
)
app.router.add_static("/catalog/robosim/", ROOT / "RoboSim/docs")
app.router.add_static("/preview/", STATIC / "preview")
app.on_startup.append(startup)
app.on_shutdown.append(cleanup)
if __name__ == "__main__":
    web.run_app(app, host=host, port=port, access_log=None, shutdown_timeout=2)
