"""Local, per-phone authorization. Only the public directory uses HTTP."""

import asyncio
import hashlib
import hmac
import json
import re
import secrets
import time
import unicodedata
from urllib.error import HTTPError
from urllib.request import Request, build_opener

import win32crypt
from cloudrelay import RELAY, NoRedirect
from session import Session, fresh, pack, unpack


def normalize(name):
    if not isinstance(name, str):
        raise ValueError("ID 无效")
    name = unicodedata.normalize("NFC", name).strip()
    if not 1 <= len(name) <= 64 or any(
        unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in name
    ):
        raise ValueError("ID 需为 1–64 个可见字符")
    return name


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(
        win32crypt.CryptProtectData(
            json.dumps(data).encode(), None, None, None, None, 0
        )
    )
    tmp.replace(path)


def load(path, default):
    if not path.exists():
        return default
    return json.loads(
        win32crypt.CryptUnprotectData(path.read_bytes(), None, None, None, 0)[1]
    )


def password_hash(value, salt):
    return hashlib.scrypt(
        value.encode(), salt=bytes.fromhex(salt), n=2**15, r=8, p=1, maxmem=64 * 1024**2
    ).hex()


class Devices:
    def __init__(self, path=RELAY.with_name("devices.bin")):
        self.path = path
        path.parent.mkdir(exist_ok=True, parents=True)
        self.data = load(
            path,
            dict(
                name="",
                uid=secrets.token_hex(16),
                secret=secrets.token_hex(32),
                url="",
                phones={},
            ),
        )
        self.temp = {}
        self.rotate()
        self.directory_status = "未配置目录 · 可扫码"
        self.failures = []
        self.lock = asyncio.Lock()

    def rotate(self):
        self.qr = fresh()
        self.expiry = time.monotonic() + 180

    def qr_data(self):
        return dict(
            self.qr, uid=self.data["uid"], name=self.data["name"], url=self.data["url"]
        )

    def update(self, **changes):
        updated = {**self.data, **changes}
        save(self.path, updated)
        self.data = updated

    def change_password(self, password, revoke):
        if len(password) < 6 or len(password) > 256:
            raise ValueError("密码长度需为 6–256 位")
        salt = secrets.token_hex(16)
        self.update(
            salt=salt,
            digest=password_hash(password, salt),
            phones={} if revoke else self.data["phones"],
        )
        if revoke:
            self.temp.clear()
        self.rotate()

    def grant(self, phone, token, remember, flow):
        uid = phone["uid"]
        if remember:
            self.temp.pop(uid, None)
            self.update(phones={**self.data["phones"], uid: dict(phone, token=token)})
        else:
            self.temp[uid] = dict(phone, token=token, flow=flow, until=float("inf"))

    def revoke(self, uid):
        phones = self.data["phones"].copy()
        phones.pop(uid, None)
        self.update(phones=phones)
        self.temp.pop(uid, None)

    def entries(self):
        return [
            *self.data["phones"].values(),
            *(x for x in self.temp.values() if x["until"] > time.monotonic()),
        ]

    async def request(self, op, **fields):
        url = fields.pop("endpoint", self.data["url"]).rstrip("/")
        if not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]+)?", url):
            raise ValueError("请填写 HTTPS 目录地址")
        body = json.dumps(
            dict(uid=self.data["uid"], secret=self.data["secret"], **fields)
        ).encode()

        def send():
            req = Request(
                url + "/" + op,
                body,
                {
                    "Content-Type": "application/json",
                    "User-Agent": "PalmBridge/2.0 (Windows)",
                },
            )
            try:
                with build_opener(NoRedirect).open(req, timeout=7) as response:
                    return json.loads(response.read(32768))
            except HTTPError as e:
                raise ValueError(
                    json.loads(e.read(4096)).get("error", "目录错误")
                ) from None

        return await asyncio.to_thread(send)

    async def register(self, url, name):
        name = normalize(name)
        url = url.strip().rstrip("/")
        if self.data["url"] and url != self.data["url"]:
            raise ValueError("已登记的电脑不能更换身份目录")
        if not url:
            self.update(name=name)
        elif not self.data["url"]:
            r = await self.request(
                "register",
                endpoint=url,
                kind="pc",
                name=name,
                recovery=secrets.token_hex(32),
            )
            self.update(uid=r["uid"], name=r["name"], url=url)
        else:
            r = await self.request("rename", name=name)
            self.update(name=r["name"])
        self.rotate()

    async def heartbeat(self, session):
        while True:
            if self.data["url"] and session.client.is_connected():
                try:
                    ids = [p["uid"] for p in self.entries() if "version" in p]
                    for offset in range(0, max(len(ids), 1), 95):
                        answer = await self.request(
                            "beat", phones=ids[offset : offset + 95]
                        )
                        versions = {r["uid"]: r["version"] for r in answer["versions"]}
                        for p in self.entries():
                            uid = p["uid"]
                            if uid in versions and p.get("version", 0) < versions[uid]:
                                self.revoke(uid)
                                session.subscribe()
                                if session.owner and session.owner["uid"] == uid:
                                    await session.disconnect()
                    self.directory_status = "目录在线"
                except Exception:
                    self.directory_status = "目录不可用 · 已授权设备可尝试连接"
            await asyncio.sleep(30)

    async def verify(self, password):
        now = time.monotonic()
        self.failures = [t for t in self.failures if now - t < 60]
        if len(self.failures) >= 5:
            return False
        if (
            not isinstance(password, str)
            or not 6 <= len(password) <= 256
            or "digest" not in self.data
        ):
            return False
        self.failures.append(now)
        digest = await asyncio.to_thread(password_hash, password, self.data["salt"])
        if hmac.compare_digest(self.data["digest"], digest):
            self.failures.pop()
            return True
        return False


class Hub(Session):
    def __init__(self, devices, ui, track, control, guard):
        self.devices = devices
        self.owner = None
        self.invites = {}
        self.subscribed = set()
        self.last_lookup = []
        self.bridge_seen = {}
        super().__init__(devices.qr, True, ui, track, control, None, guard)

    def online(self, client, *args):
        self.loop.call_soon_threadsafe(self.subscribe, True)

    def subscribe(self, reset=False):
        if self.closed:
            return
        if reset:
            self.subscribed.clear()
        rooms = {
            self.devices.qr["room"],
            *(r["token"]["room"] for r in self.devices.entries()),
        }
        if self.devices.data["url"]:
            rooms.add("join/" + self.devices.data["uid"] + "/+")
        for room in self.subscribed - rooms:
            self.client.unsubscribe("palmbridge/" + room + "/offer")
        for room in rooms - self.subscribed:
            self.client.subscribe("palmbridge/" + room + "/offer", qos=1)
        self.subscribed = rooms
        if reset:
            self.ui("等待手机连接")

    def accept(self, phone, token, remember, flow):
        self.devices.grant(phone, token, remember, flow)
        self.devices.rotate()
        self.invites.clear()
        self.subscribe()

    async def identify(self, room, payload):
        d = self.devices
        now = time.monotonic()
        known = next((x for x in d.entries() if x["token"]["room"] == room), None)
        if known:
            auth = known["token"]
            data = unpack(auth, payload)
            if "flow" in known and data.get("flow") != known["flow"]:
                return
            return auth, data, known, True
        if d.data["name"] and room == d.qr["room"] and now < d.expiry:
            data = unpack(d.qr, payload)
            if data.get("type") == "assist":
                return d.qr, data, {}, False
            phone = data.get("phone", {})
            if not re.fullmatch("[a-f0-9]{32}", phone.get("uid", "")):
                return
            # An offline QR label cannot impersonate a directory-authenticated identity.
            return (
                d.qr,
                data,
                dict(
                    uid="qr-" + phone["uid"],
                    name=normalize(phone["name"]),
                    source="扫码",
                ),
                False,
            )
        prefix = "join/" + d.data["uid"] + "/"
        if (
            not d.data["url"]
            or not room.startswith(prefix)
            or not re.fullmatch("[a-f0-9]{32}", room[len(prefix) :])
        ):
            return
        self.invites = {k: v for k, v in self.invites.items() if v[0] > now}
        if room not in self.invites:
            self.last_lookup = [x for x in self.last_lookup if now - x < 60]
            if len(self.last_lookup) >= 20:
                return
            self.last_lookup.append(now)
            reply = await d.request("redeem", ticket=room[len(prefix) :])
            self.invites[room] = (
                now + 60,
                dict(room=room, key=reply["key"]),
                reply["phone"],
            )
        _, auth, phone = self.invites[room]
        data = unpack(auth, payload)
        if data.get("type") == "offer" and abs(time.time() - data["time"]) > 60:
            return
        if data.get("type") == "offer" and not await d.verify(data.get("password")):
            self.reject(auth, data, "密码错误或尝试过多，请稍后再试")
            return
        return auth, data, phone, False

    def reject(self, auth, data, message):
        self.client.publish(
            "palmbridge/" + auth["room"] + "/answer",
            pack(auth, dict(nonce=data["nonce"], type="error", message=message)),
            qos=1,
        )

    async def assist(self, auth, data):
        now = time.time()
        nonce = data.get("nonce")
        if (
            not self.devices.data["url"]
            or not isinstance(nonce, str)
            or not re.fullmatch("[a-f0-9-]{36}", nonce)
            or abs(now - data["time"]) > 60
        ):
            return
        self.bridge_seen = {n: t for n, t in self.bridge_seen.items() if t > now}
        if nonce in self.bridge_seen or len(self.bridge_seen) >= 48:
            return
        self.bridge_seen[nonce] = now + 125
        try:
            packet = data["packet"]
            if not isinstance(packet, dict) or len(json.dumps(packet)) > 12500:
                return
            result = await self.devices.request("bridge", packet=packet)
        except Exception:
            result = None
        if not self.closed:
            self.client.publish(
                "palmbridge/" + auth["room"] + "/answer",
                pack(auth, dict(type="assisted", nonce=nonce, result=result)),
                qos=1,
            )

    async def offer(self, payload, topic):
        if (
            self.closed
            or not topic.startswith("palmbridge/")
            or not topic.endswith("/offer")
        ):
            return
        try:
            async with self.devices.lock:
                result = await self.identify(topic[11:-6], payload)
                if not result or self.closed:
                    return
                auth, data, phone, known = result
                if data["type"] == "assist":
                    if known or auth is self.devices.qr:
                        self.loop.create_task(self.assist(auth, data))
                    return
                if data["type"] == "candidate":
                    if auth["room"] != self.token["room"]:
                        return
                elif data["type"] == "offer" and abs(time.time() - data["time"]) <= 60:
                    if self.pc and (
                        self.owner["uid"] != phone["uid"]
                        or self.flow != data["flow"]
                        or (self.token["room"] != auth["room"] and not known)
                    ):
                        self.reject(auth, data, "电脑正在使用，请稍后连接")
                        return
                    if not self.pc:
                        if data["nonce"] in self.seen:
                            return
                        self.token = auth
                        self.paired = known
                        # Display metadata never selects the authenticated identity.
                        model = data.get("model")
                        uid = phone["uid"]
                        if model and uid.startswith(("local-", "qr-")):
                            try:
                                title = normalize(model)[:48] + " · " + uid[-6:]
                            except ValueError:
                                pass
                            else:
                                if phone["name"] != title:
                                    phone = dict(phone, name=title)
                                    if known and uid in self.devices.data["phones"]:
                                        self.devices.update(phones={**self.devices.data["phones"], uid: phone})
                                    elif known and uid in self.devices.temp:
                                        self.devices.temp[uid] = phone
                        self.owner = phone
                else:
                    return
        except Exception:
            return
        await super().offer(payload, topic)

    async def drop(self, pc):
        if self.pc is pc and self.owner:
            temporary = self.devices.temp.get(self.owner["uid"])
            if temporary:
                temporary["until"] = time.monotonic() + 180
        await super().drop(pc)
