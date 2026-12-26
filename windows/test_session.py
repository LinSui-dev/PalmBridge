import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidTag
from session import Session, fresh, pack, unpack


class Checks(unittest.IsolatedAsyncioTestCase):
    def test_integrity(self):
        token = fresh()
        data = pack(token, {"text": "办公"})
        self.assertEqual(unpack(token, data), {"text": "办公"})
        with self.assertRaises(InvalidTag):
            unpack(fresh(), data)

    async def test_rejected(self):
        with patch("session.mqtt.Client"), patch("session.RTCPeerConnection") as rtc:
            s = Session(fresh(), True, print, None, None, None)
            topic = "palmbridge/" + s.token["room"] + "/offer"
            import time

            for key, stamp, nonce in [
                (fresh(), time.time(), "new"),
                (s.token, 0, "old"),
                (s.token, time.time(), "seen"),
            ]:
                s.seen["seen"] = time.time() + 125
                await s.offer(
                    pack(key, dict(time=stamp, nonce=nonce, type="offer")), topic
                )
            rtc.assert_not_called()
            await s.close()
