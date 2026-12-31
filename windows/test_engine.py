import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock

from devices import Devices
from engine import Engine
from providers import Pool


class EngineTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.devices = Devices(self.path / "devices.bin")
        self.pool = Pool(self.devices, self.path)
        self.addCleanup(self.pool.close)
        self.hub = Mock(pc=None, owner=None, disconnect=AsyncMock(), invites={})
        self.engine = Engine(self.devices, self.pool, self.hub, Mock())

    async def test_pairing_and_revoke(self):
        call = self.engine.execute
        await call("register", {"url": "", "name": "书房"})
        before = await call("state", {})
        self.assertTrue(before["qr"].startswith("data:image/png;base64,"))
        await call("rotate", {})
        self.assertNotEqual(before["qr"], self.engine.state()["qr"])
        await call("password", {"value": "demo123456"})
        phone = {"uid": "one", "name": "Android"}
        self.devices.grant(phone, {"room": "private-example-room"}, True, "flow")
        self.hub.pc = self.hub.ready_pc = object()
        self.hub.flow = "new-flow"
        self.hub.owner = phone
        snapshot = self.engine.state()
        self.assertEqual(snapshot["phones"][0]["name"], phone["name"])
        for sensitive in (
            "private-example-room",
            self.devices.data["secret"],
            "demo123456",
        ):
            self.assertNotIn(sensitive, json.dumps(snapshot))
        await call("disconnect", {"flow": "old-flow"})
        self.hub.disconnect.assert_not_called()
        await call("revoke", {"id": "one"})
        self.hub.disconnect.assert_awaited_once()
        self.assertFalse(self.engine.state()["phones"])
        self.assertIsNotNone(Devices(self.path / "devices.bin").data["digest"])

    async def test_relay_edits_are_scoped(self):
        data = dict(
            name="测试",
            id="new",
            monitor=True,
            limit=2,
            enabled=False,
            fields=["turn:example.org:3478", "tester", "private-demo-value"],
        )
        key = await self.engine.execute("service", data)
        self.assertNotIn("private-demo-value", json.dumps(self.engine.state()))
        data.update(id=key, fields=["", "", ""])
        await self.engine.execute("service", data)
        self.assertEqual(self.pool.items[key].config["manual"][2], "private-demo-value")
        data.update(fields=["turn:other.invalid:3478", "", ""])
        with self.assertRaises(ValueError):
            await self.engine.execute("service", data)
        await self.engine.execute("remove", {"id": key})
        self.assertNotIn(key, self.pool.items)
        with self.assertRaises(ValueError):
            await self.engine.execute("unknown", {})
