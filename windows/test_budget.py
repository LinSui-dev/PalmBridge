from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import Mock, patch

from budget import ACTIVE, GB, Ledger, MeteredTCP, MeteredUDP, install
from cloudrelay import CLOUD_STOP, ENDPOINTS, Guard, issue, usage, validate


def settings():
    return dict(
        mode="cloud",
        cloud=["a" * 32, "b" * 32, "test-turn-only", "test-read-only"],
        enabled=True,
        limit=1,
        route="TLS 443",
    )


class CounterTests(TestCase):
    def test_midnight_restart_and_month_boundary(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "counter"
            day = date(2026, 12, 31)
            ledger = Ledger(path, lambda: day)
            self.assertTrue(ledger.charge(1, 1000))
            self.assertEqual(ledger.month - ledger.credit, 1)
            ledger.db.close()
            day += timedelta(days=1)
            ledger = Ledger(path, lambda: day)
            self.assertEqual(ledger.month, 0)
            self.assertFalse(ledger.charge(1, 1000))
            day += timedelta(days=31)
            self.assertTrue(ledger.charge(1000, 1000))
            self.assertFalse(ledger.charge(1, 1000))
            day -= timedelta(days=1)
            with self.assertRaises(ValueError):
                ledger.charge(1, 1000)
            ledger.db.close()
            path.unlink()
            with self.assertRaises(ValueError):
                Ledger(path)

    def test_api_shapes(self):
        with patch("cloudrelay.post") as request:
            request.return_value = {
                "data": {
                    "viewer": {
                        "accounts": [
                            {
                                "callsTurnUsageAdaptiveGroups": [
                                    {"sum": {"egressBytes": 233}}
                                ]
                            }
                        ]
                    }
                }
            }
            self.assertEqual(usage(settings(), date(2026, 12, 23)), 233)
            self.assertNotIn("test-turn-only", str(request.call_args))
            request.return_value = {
                "iceServers": [
                    {
                        "urls": list(ENDPOINTS.values()),
                        "username": "temp",
                        "credential": "temp-token",
                    }
                ]
            }
            self.assertEqual(issue(settings()).urls, ENDPOINTS["TLS 443"])
            self.assertNotIn("test-read-only", str(request.call_args))


class Protection(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        install()
        self.tmp = TemporaryDirectory()
        self.now = 10
        self.guard = Guard(Path(self.tmp.name) / "turn.bin", lambda: self.now)
        self.guard.save(settings())
        self.usage = patch("cloudrelay.usage", return_value=11)
        self.issue = patch(
            "cloudrelay.issue",
            return_value=validate(ENDPOINTS["TLS 443"], "temp", "temp-token"),
        )
        self.remote = self.usage.start()
        self.key = self.issue.start()
        self.addCleanup(self.usage.stop)
        self.addCleanup(self.issue.stop)

    async def asyncTearDown(self):
        self.guard.ledger.db.close()
        self.tmp.cleanup()

    def protocol(self, cls):
        t = ACTIVE.set((self.guard, self.guard.epoch))
        try:
            proto = cls(("127.0.0.1", 3478), "test", "test", 600, 500)
            proto.transport = Mock()
            return proto
        finally:
            ACTIVE.reset(t)

    async def test_egress_over_threshold_blocks_before_issue(self):
        self.remote.return_value = CLOUD_STOP
        await self.guard.refresh()
        self.key.assert_not_called()
        self.assertIsNone(self.guard.current())

    async def test_stale_or_failed_query_aborts(self):
        g = self.guard
        await g.refresh()
        p = self.protocol(MeteredTCP)
        p._send(b"abc")
        p.transport.write.assert_called_once()
        self.now += 301
        p._send(b"abc")
        p.transport.abort.assert_called()
        p.transport.write.assert_called_once()
        await g.refresh()
        self.assertIsNotNone(g.current())
        self.remote.side_effect = TimeoutError()
        await g.refresh()
        self.assertIsNone(g.current())

    async def test_udp_quota_and_clear(self):
        g = self.guard
        self.assertNotIn(b"test-turn-only", g.path.read_bytes())
        await g.refresh()
        p = self.protocol(MeteredUDP)
        self.assertTrue(g.charge(g.epoch, GB - 161))
        p._send(b"a")
        p._send(b"b")
        p.transport.sendto.assert_called_once()
        p.transport.abort.assert_called()
        g.save({})
        g.save(settings())
        await g.refresh()
        self.assertIsNone(g.current())

    async def test_disk_failure(self):
        g = self.guard
        await g.refresh()
        p = self.protocol(MeteredUDP)
        g.ledger.db.close()
        p._send(b"disk")
        p.transport.sendto.assert_not_called()
        self.assertIsNone(g.current())

    async def test_user_disable(self):
        g = self.guard
        await g.refresh()
        p = self.protocol(MeteredTCP)
        g.disable()
        p.transport.abort.assert_called()
        p._send(b"blocked")
        p.transport.write.assert_not_called()
        loaded = Guard(g.path)
        try:
            self.assertFalse(loaded.config["enabled"])
        finally:
            loaded.ledger.db.close()

    async def test_preview_does_not_mint(self):
        cfg = settings()
        cfg["enabled"] = False
        self.guard.save(cfg, preview=True)
        await self.guard.refresh()
        self.assertEqual(self.guard.remote, 11)
        self.assertIsNone(self.guard.current())
        await self.guard.refresh()
        self.remote.assert_called_once()
        self.key.assert_not_called()

    async def test_disabled_during_refresh(self):
        g = self.guard
        self.remote.side_effect = lambda *_: (g.disable(), 20)[1]
        await g.refresh()
        self.assertIsNone(g.current())
        self.key.assert_not_called()
