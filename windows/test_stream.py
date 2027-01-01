import unittest
from unittest.mock import patch

import av
from aiortc.codecs.base import EncoderConfig
from aiortc.mediastreams import VIDEO_TIME_BASE
from cloudrelay import validate
from stream import DesktopEncoder, Quality


class StreamTest(unittest.TestCase):
    def test_relay(self):
        self.assertEqual(
            validate("turns:example.org:443?transport=tcp", "user", "pass").username,
            "user",
        )
        for url in (
            "stun:example.org",
            "turns:example.org:443?transport=udp",
            "turn:invalid:99999",
        ):
            with self.assertRaises(ValueError):
                validate(url, "user", "pass")

    def test_software_fallback(self):
        encoder = DesktopEncoder()
        create = av.CodecContext.create

        def no_gpu(name, mode):
            if name == "h264_qsv":
                raise ValueError("No GPU")
            return create(name, mode)

        frame = av.VideoFrame(1920, 1080, "nv12")
        frame.pts = 12345
        frame.time_base = VIDEO_TIME_BASE
        with patch("stream.av.CodecContext", create=True) as context:
            context.create.side_effect = no_gpu
            payloads, ts = encoder.encode(
                frame, config=EncoderConfig(max_payload_size=1200)
            )
        self.assertTrue(payloads)
        self.assertFalse(encoder.hardware)
        self.assertEqual(ts, 12345)
        self.assertTrue(all(len(p) <= 1200 for p in payloads))


class QualityTest(unittest.TestCase):
    def test_sustained_congestion_and_recovery(self):
        q = Quality()
        q.feedback("auto", True)
        self.assertEqual(q.profile(b"a", 0)[0], 1080)
        q.feedback("auto", True)
        self.assertEqual(q.profile(b"b", 1)[:2], (720, 20))
        self.assertEqual(q.profile(b"b", 3)[:2], (1080, 12))
        q.feedback("auto", False)
        self.assertEqual(q.profile(b"c", 4)[0], 720)
        for _ in range(2):
            q.feedback("auto", False)
        self.assertEqual(q.profile(b"d", 5)[0], 1080)

    def test_fixed_and_static_refresh(self):
        q = Quality()
        q.feedback("720p", False)
        q.feedback("bad", True)
        self.assertEqual(q.profile(b"a", 0), (720, 30, False))
        self.assertTrue(q.profile(b"a", 1)[2])
        self.assertFalse(q.profile(b"a", 2)[2])
        for _ in range(4):
            q.feedback("1080p", True)
        self.assertEqual(q.profile(b"b", 3)[0], 1080)

    def test_deferred_refresh(self):
        q = Quality()
        for _ in range(2):
            q.feedback("auto", True)
        q.profile(b"x", 0)
        self.assertFalse(q.profile(b"x", 1)[2])
        q.feedback("auto", False)
        self.assertFalse(q.profile(b"x", 1.2)[2])
        self.assertEqual(q.profile(b"x", 2), (1080, 12, True))
        self.assertFalse(q.profile(b"x", 3)[2])
        q.feedback("720p", False)
        self.assertEqual(q.profile(b"x", 4), (720, 12, True))
        self.assertFalse(q.profile(b"y", 5)[2])
        self.assertTrue(q.profile(b"y", 6)[2])

    def test_encode_resize(self):
        encoder = DesktopEncoder()
        encoder.hardware = False
        for i, h in enumerate((1080, 720, 1080)):
            frame = av.VideoFrame(h * 16 // 9, h, "nv12")
            frame.pts, frame.time_base = i * 3000, VIDEO_TIME_BASE
            frame.opaque = (0, False)
            for plane in frame.planes:
                plane.update(bytes(plane.buffer_size))
            payloads, _ = encoder.encode(
                frame, config=EncoderConfig(max_payload_size=1200)
            )
            self.assertTrue(payloads)
            self.assertEqual(encoder.codec.height, h)
