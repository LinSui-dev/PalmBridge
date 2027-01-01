"""Desktop capture and the aiortc 1.18 encoder adapter."""

import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction

import av
import mss
import win32api
from aiortc import VideoStreamTrack, rtcrtpsender
from aiortc.codecs import get_encoder, vpx
from aiortc.codecs.h264 import H264Encoder
from aiortc.mediastreams import VIDEO_TIME_BASE, convert_timebase


class Quality:
    def __init__(self):
        self.mode = "auto"
        self.pressure = 0
        self.changed = time.monotonic()
        self.preview = False
        self.refined = None
        self.timings = {}
        self.sample = None

    def feedback(self, mode, congested):
        if mode not in ("auto", "720p", "1080p") or type(congested) is not bool:
            return
        self.mode = mode
        self.pressure = max(0, min(6, self.pressure + (2 if congested else -1)))

    def profile(self, raw, now):
        # Sample different rows cheaply, without copying an entire desktop.
        sample = raw[::1009]
        if sample != self.sample:
            self.sample = sample
            self.changed = now
        idle = now - self.changed
        if self.pressure >= 4:
            self.preview = True
        elif self.pressure <= 1:
            self.preview = False
        low = self.mode == "720p" or (
            self.mode == "auto" and self.preview and idle < 1.5
        )
        still = idle >= 0.8
        if not still:
            self.refined = None
        target = 720 if self.mode == "720p" else 1080
        refresh = (still and self.refined != target and self.pressure < 4
                   and (not low or target == 720))
        if refresh:
            self.refined = target
        fps = 12 if still else (20 if self.pressure >= 4 else 30)
        return (720 if low else 1080), fps, refresh


class Desktop(VideoStreamTrack):
    def __init__(self):
        super().__init__()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="capture")
        self.screen = None
        self.local_cursor = False
        self.quality = Quality()
        self.fps = 30
        self.interaction = asyncio.Event()
        self.active_until = 0
        self.next_frame = 0
        self.contentHint = "detail"

    def capture(self):
        if self.screen is None:
            self.screen = mss.MSS()
            self.converter = av.video.reformatter.VideoReformatter()
            self.monitor = next(
                m for m in self.screen.monitors[1:] if m["left"] == m["top"] == 0
            )
        started = time.monotonic()
        shot = self.screen.grab(self.monitor)
        grabbed = time.monotonic()
        width, height = shot.size
        raw = shot.raw
        if not self.local_cursor:
            x, y = win32api.GetCursorPos()
            for dy in range(-6, 7):
                for dx in range(-6, 7):
                    r = dx * dx + dy * dy
                    if r <= 36 and 0 <= x + dx < width and 0 <= y + dy < height:
                        offset = 4 * ((y + dy) * width + x + dx)
                        raw[offset : offset + 4] = (
                            b"\xff" * 4 if r > 16 else b"\x6b\x79\x00\xff"
                        )
        height_cap, self.fps, refresh = self.quality.profile(raw, time.monotonic())
        frame = av.VideoFrame(width, height, "bgra")
        plane = frame.planes[0]
        if plane.line_size == 4 * width:
            plane.update(raw)
        else:
            padded = bytearray(plane.buffer_size)
            for row in range(height):
                start = row * plane.line_size
                padded[start : start + 4 * width] = raw[
                    row * 4 * width : (row + 1) * 4 * width
                ]
            plane.update(padded)
        scale = min(1, height_cap * 16 / 9 / width, height_cap / height)
        frame = self.converter.reformat(
            frame,
            width=int(width * scale) // 2 * 2,
            height=int(height * scale) // 2 * 2,
            format="nv12",
        )
        converted = time.monotonic()
        self.quality.timings.update(grab=round((grabbed-started)*1000, 2),
                                    convert=round((converted-grabbed)*1000, 2))
        frame.opaque = (self.quality.pressure, refresh, self.quality, converted)
        frame.pts = int(time.monotonic() * 90000)
        frame.time_base = VIDEO_TIME_BASE
        return frame

    def interact(self):
        self.active_until = time.monotonic() + 0.65
        self.interaction.set()

    async def recv(self):
        # One capture per encoder request. A slow frame never creates a backlog.
        now = time.monotonic()
        delay = self.next_frame - now
        if delay > 0.034 and self.fps == 12:
            try:
                await asyncio.wait_for(self.interaction.wait(), delay)
            except TimeoutError:
                pass
        elif delay > 0:
            await asyncio.sleep(delay)
        self.interaction.clear()
        now = time.monotonic()
        fps = 30 if now < self.active_until and self.fps == 12 else self.fps
        self.next_frame = now + 1 / fps
        return await asyncio.get_running_loop().run_in_executor(
            self.executor, self.capture
        )

    def stop(self):
        if self.readyState == "ended":
            return
        super().stop()
        self.executor.submit(lambda: self.screen and self.screen.close())
        self.executor.shutdown(wait=False)


class DesktopEncoder(H264Encoder):
    hardware = True

    def open_codec(self, frame, rate):
        codec = av.CodecContext.create("h264_qsv" if self.hardware else "libx264", "w")
        codec.width, codec.height = frame.width, frame.height
        codec.framerate = Fraction(30, 1)
        codec.time_base = VIDEO_TIME_BASE
        codec.pix_fmt = "nv12" if self.hardware else "yuv420p"
        codec.bit_rate = rate
        codec.max_b_frames = 0
        codec.gop_size = 60
        codec.options = (
            {
                "async_depth": "1",
                "look_ahead": "0",
                "preset": "veryfast",
                "profile": "baseline",
                "forced_idr": "1",
            }
            if self.hardware
            else {
                "preset": "ultrafast",
                "tune": "zerolatency",
                "profile": "baseline",
                "x264-params": "scenecut=0:aq-mode=1:aq-strength=0.9",
            }
        )
        codec.open()
        self.codec = codec
        self.rate = rate
        self.changed = time.monotonic()

    def encode(self, frame, *, config, force_keyframe=False):
        started = time.monotonic()
        pressure, refresh, *meta = frame.opaque or (0, False)
        quality = meta[0] if meta else None
        force_keyframe |= refresh
        ceiling = 6_000_000 if frame.height <= 720 else 12_000_000
        if pressure >= 4:
            ceiling //= 2
        rate = max(450_000, min(ceiling, config.target_bitrate or ceiling * 3 // 4))
        try:
            resize = self.codec and (self.codec.width, self.codec.height) != (
                frame.width,
                frame.height,
            )
            adjust = (
                self.codec
                and abs(rate - self.rate) > self.rate * 0.35
                and time.monotonic() - self.changed > 3
            )
            if not self.codec or resize or adjust:
                self.open_codec(frame, rate)
                if quality:
                    quality.timings["opens"] = quality.timings.get("opens", 0) + 1
            frame.pict_type = (
                av.video.frame.PictureType.I
                if force_keyframe
                else av.video.frame.PictureType.NONE
            )
            encoded = b"".join(bytes(p) for p in self.codec.encode(frame))
            if self.hardware and not encoded:
                raise RuntimeError("encoder queued frame")
        except (av.FFmpegError, ValueError, RuntimeError):
            if not self.hardware:
                if refresh and quality:
                    quality.refined = None
                raise
            self.hardware = False
            self.reset()
            return self.encode(frame, config=config, force_keyframe=True)
        if quality:
            if refresh and not encoded:
                quality.refined = None
            quality.timings.update(backend="qsv" if self.hardware else "x264",
                                   queue=round((started-meta[1])*1000, 2),
                                   encode=round((time.monotonic()-started)*1000, 2),
                                   frameBytes=len(encoded), rate=self.rate)
        return self._packetize(
            self._split_bitstream(encoded), max_payload_size=config.max_payload_size
        ), convert_timebase(frame.pts, frame.time_base, VIDEO_TIME_BASE)


def install_encoder():
    # aiortc 1.18 has no public encoder registry. Keep its RTX, feedback and RTP packetization.
    def create(codec):
        if codec.mimeType.lower() == "video/h264":
            return DesktopEncoder()
        return get_encoder(codec)

    rtcrtpsender.get_encoder = create
    vpx.DEFAULT_BITRATE = 4_000_000
    vpx.MAX_BITRATE = 8_000_000
