import unittest
from unittest.mock import AsyncMock, Mock, patch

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

    async def test_retry_and_late_candidate(self):
        import time

        with patch("session.mqtt.Client"):
            s = Session(fresh(), True, print, None, None, None)
            s.warmer.cancel()
            topic = "palmbridge/" + s.token["room"] + "/offer"
            s.pc = Mock(
                connectionState="connecting",
                addIceCandidate=AsyncMock(),
                close=AsyncMock(),
            )
            s.control = Mock()
            s.active_nonce = "current"
            s.answer = b"cached"

            async def deliver(kind, nonce):
                await s.offer(
                    pack(
                        s.token,
                        {
                            "time": time.time(),
                            "nonce": nonce,
                            "type": kind,
                            "candidate": "candidate:1 1 udp 2130706431 192.0.2.1 55001 typ host",
                            "mid": "0",
                            "index": 0,
                        },
                    ),
                    topic,
                )

            await deliver("offer", "other")
            s.client.publish.assert_not_called()
            await deliver("offer", "current")
            s.client.publish.assert_called_once_with(
                topic[:-5] + "answer", b"cached", qos=1
            )
            s.remote_ready = True
            await deliver("candidate", "other")
            s.pc.addIceCandidate.assert_not_awaited()
            await deliver("candidate", "current")
            s.pc.addIceCandidate.assert_awaited_once()
            await s.close()
