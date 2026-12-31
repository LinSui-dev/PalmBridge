"""Per-provider budgets. Selection only affects new peer connections."""

import asyncio
import secrets
import socket
import time
from typing import Protocol

from aioice import stun, turn
from aiortc.rtcicetransport import parse_stun_turn_uri
from budget import ACTIVE, GB, today
from cloudrelay import RELAY, Guard, check
from devices import load, save


class UsageAdapter(Protocol):
    async def egress_bytes(self, config: dict) -> int: ...


def day_number():
    return today().toordinal() - 719163


class Managed(Guard):
    def __init__(self, path, devices):
        super().__init__(path)
        self.devices = devices
        self.available = 0
        self.day = None
        self.shared = None
        self.refill = None
        self.reachable = None
        self.checked_at = 0

    def stop(self, reason):
        super().stop(reason)
        self.reachable = None
        self.checked_at = 0

    @property
    def manual(self):
        return self.config.get("mode") == "manual"

    @property
    def monitored(self):
        return not self.manual or self.config.get("monitor", True)

    @property
    def limit(self):
        if self.manual and self.config.get("uncapped"):
            return 2**62
        return super().limit

    def save(self, settings, preview=False):
        super().save(settings, preview)
        self.available = 0
        self.shared = self.reachable = None
        self.checked_at = 0

    def current(self):
        if not self.monitored:
            return self.server if self.config.get("enabled") else None
        if not self.manual and (self.day != day_number() or not self.available):
            return None
        return super().current()

    async def reserve(self, epoch, amount):
        account, key, *_ = self.config["cloud"]
        day = day_number()
        request = secrets.token_hex(16)
        result = await self.devices.request(
            "reserve",
            account=account.lower(),
            key=key,
            day=day,
            amount=amount,
            request=request,
        )
        if epoch != self.epoch:
            return
        if (
            day != day_number()
            or result["request"] != request
            or result["amount"] != amount
            or result["day"] != day
            or not amount <= result["used"] <= 300 * GB
        ):
            raise ValueError("invalid reservation")
        if self.day != day:
            self.available = 0
        self.day = day
        self.shared = result["used"]
        self.available += amount

    async def top_up(self, epoch):
        try:
            await self.reserve(epoch, 128_000_000)
        except Exception:
            if self.epoch == epoch:
                self.invalidate()

    def invalidate(self):
        self.available = 0
        self.stop("共享额度申请失败，已停用中继")

    def charge(self, epoch, amount):
        if epoch != self.epoch or not self.current():
            return False
        if not self.monitored:
            return True
        if not self.manual:
            if self.available < amount:
                self.invalidate()
                return False
            self.available -= amount
            if self.available < 24_000_000 and (not self.refill or self.refill.done()):
                self.refill = asyncio.create_task(self.top_up(epoch))
        return super().charge(epoch, amount)

    async def refresh(self):
        epoch = self.epoch
        if self.manual and not self.monitored and self.config.get("enabled"):
            from cloudrelay import validate

            check(self.config)
            self.server = validate(*self.config["manual"])
            self.note = "未监控 · 中继可能产生费用，请留意用量"
            return
        if (
            not self.manual
            and not self.preview
            and self.config.get("enabled")
            and not self.devices.data["url"]
        ):
            self.stop("未配置共享目录，Cloudflare 已暂停")
            return
        await super().refresh()
        if epoch != self.epoch or self.manual or not self.server:
            return
        if not self.available or self.day != day_number():
            try:
                await self.reserve(epoch, 32_000_000)
            except Exception:
                if epoch == self.epoch:
                    self.stop("共享额度不可用，请核对目录和授权")
        if epoch == self.epoch:
            self.note = "Cloudflare 已就绪"


async def probe(provider) -> bool:
    server = provider.current()
    if not server:
        return False
    uri = parse_stun_turn_uri(server.urls)
    scope = ACTIVE.set((provider, provider.epoch))
    transport = None
    try:
        async with asyncio.timeout(6):
            loop = asyncio.get_running_loop()
            # Verify a relayed STUN response, not just the TCP handshake.
            target = (
                await loop.getaddrinfo(
                    "stun.cloudflare.com",
                    3478,
                    family=socket.AF_INET,
                    type=socket.SOCK_DGRAM,
                )
            )[0][4]
            response = loop.create_future()
            msg = stun.Message(stun.Method.BINDING, stun.Class.REQUEST)

            class Receiver(asyncio.DatagramProtocol):
                def datagram_received(self, data, addr):
                    if (
                        addr != target
                        or response.done()
                        or data[8:20] != msg.transaction_id
                    ):
                        return
                    try:
                        reply = stun.parse_message(data)
                    except ValueError:
                        return
                    if reply.message_method == stun.Method.BINDING:
                        response.set_result(reply.message_class == stun.Class.RESPONSE)

            transport, _ = await turn.create_turn_endpoint(
                Receiver,
                (uri["host"], uri["port"]),
                server.username,
                server.credential,
                lifetime=60,
                ssl=uri["scheme"] == "turns",
                transport=uri["transport"],
            )
            transport.sendto(bytes(msg), target)
            return await response
    except Exception:
        return False
    finally:
        if transport:
            transport.close()
        ACTIVE.reset(scope)


class Pool:
    def __init__(self, devices, root=RELAY.parent):
        self.root = root
        self.devices = devices
        self.path = root / "services.bin"
        self.settings = load(
            self.path, dict(mode="cloud", names={"cloud": "Cloudflare"})
        )
        self.items = {}
        self.selected = None
        self.changed = asyncio.Event()
        self.testing = asyncio.Lock()
        for key in self.settings["names"]:
            self.open(key)

    def open(self, key):
        path = (
            self.root / "turn.bin" if key == "cloud" else self.root / key / "turn.bin"
        )
        self.items[key] = Managed(path, self.devices)
        return self.items[key]

    def put(self, key, name, config, preview=False):
        check(config)
        if not name.strip():
            raise ValueError("请填写名称")
        key = key or secrets.token_hex(12)
        provider = self.items.get(key) or self.open(key)
        provider.save(config, preview)
        self.settings["names"][key] = name.strip()
        self.choose(self.settings["mode"])
        return key

    def remove(self, key):
        p = self.items[key]
        p.save({})
        if key != "cloud":
            del self.settings["names"][key]
            del self.items[key]
            if p.ledger:
                p.ledger.db.close()
        self.choose("off" if self.settings["mode"] == key else self.settings["mode"])

    def choose(self, mode):
        self.settings["mode"] = mode
        save(self.path, self.settings)
        for key, item in self.items.items():
            if mode not in ("auto", key):
                item.stop("未选用")
        self.changed.set()

    def current(self):
        mode = self.settings["mode"]
        if mode == "auto":
            self.selected = next(
                (p for p in self.items.values() if p.reachable is True and p.current()),
                None,
            )
        else:
            self.selected = self.items.get(mode)
        return self.selected.current() if self.selected else None

    async def test(self, key):
        p = self.items[key]
        epoch = p.epoch
        result = await probe(p)
        if p.epoch == epoch:
            p.reachable = result
            p.checked_at = time.monotonic()
        return result

    async def refresh(self, force=False, target=None):
        async with self.testing:
            mode = self.settings["mode"]

            async def one(key, p):
                if target is not None and (key != target or mode not in ("auto", key)):
                    return
                if mode not in ("auto", key) and not p.preview:
                    return
                await p.refresh()
                if (
                    key in self.items
                    and p.current()
                    and (
                        force
                        or (
                            mode == "auto"
                            and (
                                not p.checked_at
                                or time.monotonic() - p.checked_at > 300
                            )
                        )
                    )
                ):
                    await self.test(key)

            await asyncio.gather(*(one(k, p) for k, p in list(self.items.items())))

    async def monitor(self):
        while True:
            self.changed.clear()
            try:
                await self.refresh()
            except Exception:
                for provider in self.items.values():
                    provider.stop("校验失败，仅直连")
            try:
                await asyncio.wait_for(self.changed.wait(), 120)
            except TimeoutError:
                pass

    def close(self):
        for p in self.items.values():
            p.stop("已关闭")
            if p.refill:
                p.refill.cancel()
            if p.ledger:
                p.ledger.db.close()
