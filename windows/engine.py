"""Local Tauri child. Only framed JSON travels on inherited stdin/stdout."""

import asyncio
import base64
import io
import json
import socket
import sys
import time
from pathlib import Path

import qrcode
import win32api
import win32event

from budget import GB, install
from cloudrelay import ENDPOINTS, RELAY
from devices import Devices, Hub
from input_control import control, power
from providers import Pool
from stream import Desktop, install_encoder


class Engine:
    def __init__(self, devices, pool, session, prevent=power):
        self.devices, self.pool, self.session = devices, pool, session
        self.prevent = prevent
        self.message = "正在连接协调服务"
        self.qr = None
        self.image = ""
        self.sleep(True)

    def sleep(self, stay):
        self.stay = stay
        self.prevent(0x80000001 if stay else 0x80000000)

    def rotate(self):
        self.devices.rotate()
        self.session.subscribe()

    def state(self):
        d, pool, hub = self.devices, self.pool, self.session
        if time.monotonic() >= d.expiry:
            self.rotate()
        if self.qr != d.qr and d.data["name"]:
            buf = io.BytesIO()
            qrcode.make(
                json.dumps(d.qr_data(), ensure_ascii=False, separators=(",", ":"))
            ).save(buf, format="PNG")
            self.image = (
                "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
            )
            self.qr = d.qr
        owner = hub.owner if hub.pc else None
        connected = owner and getattr(hub, "ready_pc", None) is hub.pc
        services = []
        for key, p in pool.items.items():
            cfg = p.config
            services.append(
                dict(
                    id=key,
                    name=pool.settings["names"][key],
                    note=p.note,
                    enabled=bool(cfg.get("enabled")),
                    configured=bool(cfg),
                    address=cfg.get("manual", [""])[0] if key != "cloud" else "",
                    monitor=p.monitored,
                    limit=None if cfg.get("uncapped") else cfg.get("limit", 300),
                    route=cfg.get("route", "TLS 443"),
                    ready=bool(p.current()),
                    month=p.ledger.month / GB if p.monitored and p.ledger else None,
                    rolling=p.ledger.rolling / GB if p.monitored and p.ledger else None,
                    remote=p.remote / GB if p.remote is not None else None,
                    checked=p.checked,
                    shared=p.shared / GB if p.shared is not None else None,
                    reachable=p.reachable if p.current() else None,
                )
            )
        return dict(
            host=socket.gethostname(),
            name=d.data["name"],
            uid=d.data["uid"],
            url=d.data["url"],
            directory=d.directory_status,
            password="digest" in d.data,
            qr=self.image,
            expires=max(0, int(d.expiry - time.monotonic())),
            stay=self.stay,
            connection=(
                "已连接"
                if connected
                else "正在重新连接"
                if hub.attempt
                else "正在连接手机"
            )
            if owner
            else self.message,
            active=owner["name"] if owner else "",
            flow=hub.flow if owner else "",
            busy=bool(owner and not connected),
            phones=[
                dict(
                    uid=p["uid"],
                    name=p["name"],
                    qr=bool(p.get("source")),
                    temporary="flow" in p,
                    active=bool(owner and owner["uid"] == p["uid"]),
                )
                for p in d.entries()
            ],
            mode=pool.settings["mode"],
            services=services,
            routes=list(ENDPOINTS),
        )

    async def execute(self, op, data):
        d, pool, hub = self.devices, self.pool, self.session
        key = data.get("id")
        if op == "state":
            return self.state()
        if op == "rotate":
            self.rotate()
        elif op == "stay":
            self.sleep(data["value"] is True)
        elif op == "disconnect":
            if hub.pc and hub.flow == data["flow"]:
                await hub.disconnect()
        elif op == "register":
            await d.register(data["url"], data["name"])
            hub.subscribe()
            if d.data["url"]:
                await d.request("beat")
                d.directory_status = "目录在线"
                pool.changed.set()
        elif op == "password":
            revoke = data.get("revoke") is True
            d.change_password(data["value"], revoke)
            hub.invites.clear()
            hub.subscribe()
            if revoke:
                await hub.disconnect()
        elif op == "revoke":
            d.revoke(key)
            hub.subscribe()
            if hub.owner and hub.owner["uid"] == key:
                await hub.disconnect()
        elif op == "mode" and key in ("auto", "off", *pool.items):
            pool.choose(key)
        elif op == "remove" and key in pool.items:
            pool.remove(key)
        elif op == "check":
            if key not in pool.items or pool.settings["mode"] not in ("auto", key):
                raise ValueError("请先在连接策略中选用该服务")
            await pool.refresh(True, target=key)
            provider = pool.items[key]
            if not provider.current() or provider.reachable is None:
                raise ValueError("服务尚未就绪，请检查配置及额度")
            return "服务可达" if provider.reachable else "未能连通"
        elif op == "service" and (key in pool.items or key == "new"):
            cloud = key == "cloud"
            mode = "cloud" if cloud else "manual"
            old = pool.items[key].config.get(mode, []) if key != "new" else []
            if (
                not cloud
                and old
                and data["fields"][0].strip()
                and data["fields"][0].strip() != old[0]
            ):
                # Do not forward saved credentials to a different relay.
                if any(old[1:]) and not all(v.strip() for v in data["fields"][1:]):
                    raise ValueError("请填写新中继的用户名与密码")
                old = []
            fields = [
                v.strip() or (old[i] if i < len(old) else "")
                for i, v in enumerate(data["fields"])
            ]
            if len(fields) != (4 if cloud else 3):
                raise ValueError("凭据格式错误")
            preview = data.get("preview") is True and cloud
            cfg = dict(
                mode=mode,
                limit=int(data["limit"] or 300),
                enabled=data["enabled"] is True and not preview,
            )
            cfg[mode] = fields
            if cloud:
                cfg["route"] = data["route"]
            else:
                cfg.update(monitor=data["monitor"] is True, uncapped=not data["limit"])
            return pool.put(None if key == "new" else key, data["name"], cfg, preview)
        else:
            raise ValueError("操作无效")
        return True


async def run(root, demo=False):
    install()
    install_encoder()
    devices = Devices(root / "devices.bin")
    pool = Pool(devices, root)
    if demo:
        from unittest.mock import Mock

        devices.update(name="Studio-PC")
        session = Mock(pc=None, owner=None)
        engine = Engine(devices, pool, session, lambda _: None)
        engine.message = "预览模式"
        tasks = []
    else:

        def status(text):
            engine.message = text

        session = Hub(devices, status, Desktop, control, pool)
        engine = Engine(devices, pool, session)
        tasks = [
            asyncio.create_task(pool.monitor()),
            asyncio.create_task(devices.heartbeat(session)),
        ]
    try:
        while True:
            try:
                line = await asyncio.to_thread(sys.stdin.buffer.readline)
            except (OSError, ValueError):
                break
            if not line:
                break
            try:
                request = json.loads(line)
                op = request["op"]
                result = await engine.execute(op, request.get("data", {}))
                reply = {"result": result}
            except Exception as exc:
                message = "操作失败，请检查网络、权限及配置"
                if isinstance(exc, ValueError) and str(exc).startswith(
                    ("密码长度", "已登记", "请填写", "请先启用", "ID ")
                ):
                    message = str(exc)[:100]
                reply = {"error": message}
            sys.stdout.buffer.write(json.dumps(reply, allow_nan=False).encode() + b"\n")
            sys.stdout.buffer.flush()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if not demo:
            await session.close()
            power(0x80000000)
        pool.close()


if __name__ == "__main__":
    if "--demo" in sys.argv:
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            asyncio.run(run(Path(folder), True))
    else:
        mutex = win32event.CreateMutex(None, False, "Local\\PalmBridgeHost")
        if win32api.GetLastError() == 183:
            sys.stdout.buffer.write(b'{"error":"PalmBridge already running"}\n')
            sys.stdout.buffer.flush()
        else:
            asyncio.run(run(RELAY.parent))
