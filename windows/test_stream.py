import unittest
from unittest.mock import patch

import av
from aiortc.codecs.base import EncoderConfig
from aiortc.mediastreams import VIDEO_TIME_BASE
from network import validate
from stream import DesktopEncoder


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
