import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

from budget import install
from cloudrelay import ENDPOINTS, validate
from devices import Devices, Hub, normalize
from providers import Pool
from session import fresh, pack
from test_budget import settings


class TestDevices(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        install()
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.d = Devices(root / "phones.bin")
        self.pool = Pool(self.d, root)
        self.addCleanup(self.pool.close)

    async def test_normalize_password_revoke(self):
        self.assertEqual(normalize(" e\u0301 "), "é")
        for bad in [" ", "abc\u202e", "a" * 65]:
            with self.assertRaises(ValueError):
                normalize(bad)
        with self.assertRaises(ValueError):
            self.d.change_password("12345", False)
        self.d.change_password("123456", False)
        self.assertTrue(await self.d.verify("123456"))
        t = fresh()
        self.d.grant(dict(uid="a", name="甲"), t, True, "x")
        self.d.grant(dict(uid="b", name="乙"), fresh(), True, "y")
        self.d.change_password("654321", False)
        self.assertEqual(len(Devices(self.d.path).entries()), 2)
        self.assertNotIn(t["key"].encode(), self.d.path.read_bytes())
        self.d.revoke("a")
        self.assertEqual([e["uid"] for e in self.d.entries()], ["b"])
        self.d.change_password("123456", True)
        self.assertFalse(self.d.entries())
        for _ in range(5):
            self.assertFalse(await self.d.verify("wrong!"))
        self.assertFalse(await self.d.verify("123456"))

    async def test_temporary_grant(self):
        t = fresh()
        self.d.grant(dict(uid="a"), t, False, "x")
        hub = object.__new__(Hub)
        hub.devices = self.d
        self.assertTrue(await hub.identify(t["room"], pack(t, dict(flow="x"))))
        self.assertFalse(await hub.identify(t["room"], pack(t, dict(flow="y"))))
        self.assertFalse(Devices(self.d.path).entries())
        self.d.revoke("a")
        self.assertFalse(await hub.identify(t["room"], pack(t, dict(flow="x"))))

    async def test_provider_policy(self):
        p = self.pool
        cfg = dict(
            mode="manual",
            manual=["turn:example.org:3478?transport=udp", "abc", "test-only"],
            limit=1,
            enabled=True,
        )
        a = p.put(None, "A", cfg)
        b = p.put(None, "B", dict(cfg, monitor=False))
        p.choose("auto")
        with patch("providers.probe", side_effect=[False, True]):
            await p.refresh()
        self.assertTrue(p.current())
        self.assertIs(p.selected, p.items[b])
        with patch("providers.probe", return_value=True) as check:
            await p.refresh(True, target=b)
            check.assert_awaited_once_with(p.items[b])
        self.assertIs(p.items[a].reachable, False)
        self.assertTrue(p.selected.charge(p.selected.epoch, 400))
        self.assertEqual(p.selected.ledger.month, 0)
        with patch("providers.probe", return_value=True):
            await p.refresh(True)
        self.assertIs(p.current(), p.items[a].server)
        p.items[b].reachable = False
        self.assertIs(p.current(), p.items[a].server)
        p.choose(a)
        p.items[a].stop("failed")
        self.assertIsNone(p.current())
        p.remove(a)
        self.assertNotIn(a, p.items)
        self.assertEqual(p.settings["mode"], "off")

    async def test_probe_timeout(self):
        from providers import probe

        cfg = dict(
            mode="manual",
            manual=["turn:example.org:3478?transport=udp", "abc", "test-only"],
            limit=1,
            enabled=True,
        )
        key = self.pool.put(None, "超时", cfg)
        self.pool.choose(key)
        await self.pool.refresh()
        import asyncio

        with patch.object(
            asyncio.get_running_loop(), "getaddrinfo", side_effect=TimeoutError()
        ):
            self.assertFalse(await probe(self.pool.items[key]))

    async def test_shared_meter(self):
        p = self.pool.items["cloud"]
        p.save(settings())
        with (
            patch("cloudrelay.usage", return_value=0),
            patch(
                "cloudrelay.issue",
                return_value=validate(ENDPOINTS["TLS 443"], "a", "b"),
            ),
        ):
            await p.refresh()
            self.assertIsNone(p.current())
            self.d.data["url"] = "https://directory.invalid"
            self.d.request = AsyncMock(
                side_effect=lambda op, **b: dict(b, used=b["amount"])
            )
            await p.refresh()
            self.assertIsNotNone(p.current())
            self.assertTrue(p.charge(p.epoch, 100))
            self.assertEqual(p.available, 31999900)
            self.assertFalse(p.charge(p.epoch, 32000000))
            self.assertIsNone(p.current())
            self.d.request.side_effect = TimeoutError()
            await p.refresh()
            self.assertIsNone(p.current())
