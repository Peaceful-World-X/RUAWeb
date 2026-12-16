"""Optional WebRTC media + telemetry session for high-rate continuous mode."""

import asyncio
import base64
from fractions import Fraction
import io
import json
import time

try:
    from aiortc import (
        MediaStreamTrack,
        RTCIceCandidate,
        RTCPeerConnection,
        RTCSessionDescription,
    )
    from av import VideoFrame
    import numpy as np
    from PIL import Image

    AVAILABLE = True
except ImportError:
    AVAILABLE = False
    MediaStreamTrack = object


class CameraTrack(MediaStreamTrack):
    """Latest-frame-wins video track; JPEG decoding runs only when aiortc pulls a frame."""

    kind = "video"

    def __init__(self):
        super().__init__()
        self._latest_b64 = None
        self._cached_b64 = None
        self._cached_frame = None
        self._blank = None
        self._start = None
        self._pts = 0

    def push(self, jpeg_b64):
        if isinstance(jpeg_b64, str) and jpeg_b64:
            self._latest_b64 = jpeg_b64

    def _blank_frame(self):
        if self._blank is None:
            self._blank = VideoFrame.from_ndarray(
                np.zeros((480, 640, 3), dtype=np.uint8), format="rgb24"
            )
        return self._blank

    def _decode(self):
        raw = self._latest_b64
        if raw is None:
            return self._blank_frame()
        if raw == self._cached_b64 and self._cached_frame is not None:
            return self._cached_frame
        img = Image.open(io.BytesIO(base64.b64decode(raw))).convert("RGB")
        if img.size != (640, 480):
            img = img.resize((640, 480))
        frame = VideoFrame.from_ndarray(np.asarray(img), format="rgb24")
        self._cached_b64 = raw
        self._cached_frame = frame
        return frame

    async def recv(self):
        # Pace to ~30 Hz when idle or consuming at encoder speed without queueing stale frames.
        if self._start is None:
            self._start = time.monotonic()
        else:
            target = self._start + self._pts / 90000.0
            delay = target - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
        self._pts += 3000  # 30 fps at 90 kHz RTP clock
        frame = self._decode()
        frame.pts = self._pts
        frame.time_base = Fraction(1, 90000)
        return frame


class RtcSession:
    def __init__(self, service):
        self.service = service
        self.pc = RTCPeerConnection()
        self.tracks = [CameraTrack(), CameraTrack(), CameraTrack()]
        self.channel = None
        self.connected = False

        @self.pc.on("connectionstatechange")
        async def _on_conn_state():
            state = self.pc.connectionState
            self.connected = (
                state == "connected"
                and self.channel is not None
                and self.channel.readyState == "open"
            )
            if state in ("failed", "closed"):
                self.service.rtc_streaming = False

        @self.pc.on("datachannel")
        def _on_datachannel(channel):
            self.channel = channel

            @channel.on("open")
            def _on_open():
                self.connected = self.pc.connectionState in ("connected", "connecting")

            @channel.on("close")
            def _on_close():
                self.connected = False
                self.service.rtc_streaming = False

            @channel.on("message")
            def _on_message(message):
                if not isinstance(message, str):
                    return
                try:
                    cmd = json.loads(message)
                    if isinstance(cmd, dict):
                        asyncio.create_task(self.service.handle_rtc_command(cmd))
                except ValueError:
                    pass

    async def accept_offer(self, sdp, sdp_type):
        offer = RTCSessionDescription(sdp=sdp, type=sdp_type)
        await self.pc.setRemoteDescription(offer)
        transceivers = [t for t in self.pc.getTransceivers() if t.kind == "video"]
        for i, transceiver in enumerate(transceivers[:3]):
            transceiver.direction = "sendonly"
            transceiver.sender.replaceTrack(self.tracks[i])
        for i in range(len(transceivers), 3):
            self.pc.addTrack(self.tracks[i])
        answer = await self.pc.createAnswer()
        await self.pc.setLocalDescription(answer)
        # Wait briefly for ICE gathering so loopback/LAN works without extra trickle roundtrips.
        for _ in range(30):
            if self.pc.iceGatheringState == "complete":
                break
            await asyncio.sleep(0.05)
        return self.pc.localDescription.sdp, self.pc.localDescription.type

    async def add_ice(self, cand):
        if not isinstance(cand, dict) or not cand.get("candidate"):
            return
        await self.pc.addIceCandidate(
            RTCIceCandidate(
                candidate=cand["candidate"],
                sdpMid=cand.get("sdpMid"),
                sdpMLineIndex=cand.get("sdpMLineIndex"),
            )
        )

    def push_frame(self, event):
        images = event.get("images") or ()
        for i, img in enumerate(images[:3]):
            self.tracks[i].push(img)
        telemetry = {k: v for k, v in event.items() if k != "images"}
        telemetry["type"] = "telemetry"
        self.send_telemetry(telemetry)

    def send_telemetry(self, payload):
        if self.channel is not None and self.channel.readyState == "open":
            try:
                self.channel.send(json.dumps(payload, separators=(",", ":")))
            except Exception:
                pass

    async def close(self):
        self.connected = False
        for track in self.tracks:
            track.stop()
        await self.pc.close()
