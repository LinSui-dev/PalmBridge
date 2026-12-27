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


class Desktop(VideoStreamTrack):
    def __init__(self):
        super().__init__()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="capture")
        self.screen = None
        self.local_cursor = False
        self.next_frame = 0
        self.contentHint = "detail"

    def capture(self):
        if self.screen is None:
            self.screen = mss.MSS()
            self.converter = av.video.reformatter.VideoReformatter()
            self.monitor = next(
                m for m in self.screen.monitors[1:] if m["left"] == m["top"] == 0
            )
        shot = self.screen.grab(self.monitor)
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
        scale = min(1, 1920 / width, 1080 / height)
        frame = self.converter.reformat(
            frame,
            width=int(width * scale) // 2 * 2,
            height=int(height * scale) // 2 * 2,
            format="nv12",
        )
        frame.pts = int(time.monotonic() * 90000)
        frame.time_base = VIDEO_TIME_BASE
        return frame

    async def recv(self):
        # One capture per encoder request. A slow frame never creates a backlog.
        await asyncio.sleep(max(0, self.next_frame - time.monotonic()))
        self.next_frame = time.monotonic() + 1 / 30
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
                "x264-params": "scenecut=0",
            }
        )
        codec.open()
        self.codec = codec
        self.rate = rate
        self.changed = time.monotonic()

    def encode(self, frame, *, config, force_keyframe=False):
        rate = max(450_000, min(10_000_000, config.target_bitrate or 6_000_000))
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
                raise
            self.hardware = False
            self.reset()
            return self.encode(frame, config=config, force_keyframe=True)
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
