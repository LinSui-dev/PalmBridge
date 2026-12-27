"""Cloudflare-specific configuration and short-lived credentials stay on Windows."""

import asyncio
import json
import os
import re
import time
import urllib.request
import weakref
from pathlib import Path

import win32crypt
from aiortc import RTCIceServer
from aiortc.rtcicetransport import parse_stun_turn_uri
from budget import GB, MAX_GB, Ledger, installed, today

RELAY = Path(os.environ["LOCALAPPDATA"]) / "PalmBridge" / "turn.bin"
ENDPOINTS = {
    "UDP 3478": "turn:turn.cloudflare.com:3478?transport=udp",
    "UDP 443": "turn:turn.cloudflare.com:443?transport=udp",
    "TCP 3478": "turn:turn.cloudflare.com:3478?transport=tcp",
    "TLS 443": "turns:turn.cloudflare.com:443?transport=tcp",
}
CLOUD_STOP = 500 * GB
TTL = 8 * 3600


def validate(url, user, password):
    parsed = parse_stun_turn_uri(url)
    if (
        parsed["scheme"] not in ("turn", "turns")
        or bool(user) != bool(password)
        or not 0 < parsed["port"] < 65536
        or parsed["transport"] not in ("tcp", "udp")
        or (parsed["scheme"] == "turns" and parsed["transport"] != "tcp")
    ):
        raise ValueError("Invalid TURN configuration")
    return RTCIceServer(url, username=user, credential=password)


def check(settings):
    if type(settings["limit"]) is not int or not 1 <= settings["limit"] <= (
        100000 if settings["mode"] == "manual" else MAX_GB
    ):
        raise ValueError("invalid budget")
    if settings["mode"] == "manual":
        server = validate(*settings["manual"])
        if "cloudflare" in server.urls.lower():
            raise ValueError("use Cloudflare mode")
    elif settings["mode"] == "cloud":
        account, key, secret, analytics = settings["cloud"]
        if not (
            re.fullmatch("[0-9a-fA-F]{32}", account)
            and re.fullmatch("[a-zA-Z0-9_-]{8,128}", key)
            and secret
            and analytics
            and settings["route"] in ENDPOINTS
        ):
            raise ValueError("invalid cloud configuration")
    else:
        raise ValueError("unknown service")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("redirect denied")


def post(url, token, body):
    request = urllib.request.Request(
        url,
        json.dumps(body).encode(),
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
            "User-Agent": "PalmBridge",
        },
    )
    with urllib.request.build_opener(NoRedirect).open(request, timeout=8) as response:
        result = json.loads(response.read(128 * 1024))
    if result.get("errors") or result.get("success") is False:
        raise ValueError("Cloudflare error")
    return result


def usage(settings, day):
    account, _, _, token = settings["cloud"]
    # Only validated hex and ISO calendar dates are interpolated.
    check(settings)
    query = """{viewer{accounts(filter:{accountTag:"ACCOUNT"}){
    callsTurnUsageAdaptiveGroups(limit:1,filter:{date_geq:"FROM",date_leq:"TO"}){
    sum{egressBytes}}}}}"""
    query = (
        query.replace("ACCOUNT", account)
        .replace("FROM", day.replace(day=1).isoformat())
        .replace("TO", day.isoformat())
    )
    data = post("https://api.cloudflare.com/client/v4/graphql", token, {"query": query})
    (account_data,) = data["data"]["viewer"]["accounts"]
    groups = account_data["callsTurnUsageAdaptiveGroups"]
    if groups == []:
        return 0
    (entry,) = groups
    n = entry["sum"]["egressBytes"]
    if type(n) is not int or n < 0:
        raise ValueError("invalid counter")
    return n


def issue(settings):
    check(settings)
    _, key, secret, _ = settings["cloud"]
    response = post(
        f"https://rtc.live.cloudflare.com/v1/turn/keys/{key}/credentials/generate-ice-servers",
        secret,
        {"ttl": TTL},
    )
    url = ENDPOINTS[settings["route"]]
    for entry in response["iceServers"]:
        if url in entry["urls"]:
            return validate(url, entry["username"], entry["credential"])
    raise ValueError("missing relay URL")


class Guard:
    def __init__(self, path=RELAY, clock=time.monotonic):
        self.path = path
        self.clock = clock
        self.protocols = weakref.WeakSet()
        self.epoch = 0
        self.config = {}
        self.ledger = None
        self.remote = None
        self.remote_day = None
        self.checked = None
        self.server = None
        self.until = 0
        self.fresh = 0
        self.note = "中继未启用，仅使用直连"
        self.preview = False
        self.wake = asyncio.Event()
        try:
            self.ledger = Ledger(path.with_name("relay-usage.sqlite3"))
            if path.exists():
                stored = json.loads(
                    win32crypt.CryptUnprotectData(
                        path.read_bytes(), None, None, None, 0
                    )[1]
                )
                if isinstance(stored, list):
                    stored = dict(
                        mode="manual", manual=stored, limit=MAX_GB, enabled=False
                    )
                    self.note = "旧配置已暂停，请核对限额后重新启用"
                self.config = stored
        except Exception:
            self.stop("统计或配置读取失败，已停用中继")
            self.config = {}

    @property
    def limit(self):
        return self.config.get("limit", MAX_GB) * GB

    def stop(self, reason):
        self.epoch += 1
        for protocol in list(self.protocols):
            if hasattr(protocol, "transport"):
                protocol.transport.abort()
        self.server = None
        self.note = reason

    def disable(self):
        self.stop("中继已停用，仅使用直连")
        if self.config:
            self.config = dict(self.config, enabled=False)
            self.save(self.config)

    def save(self, settings, preview=False):
        if settings:
            check(settings)
            if self.ledger is None:
                raise ValueError("missing ledger")
            blob = win32crypt.CryptProtectData(
                json.dumps(settings).encode(), None, None, None, None, 0
            )
            tmp = self.path.with_suffix(".tmp")
            tmp.write_bytes(blob)
            tmp.replace(self.path)
        else:
            self.path.unlink(missing_ok=True)
        self.stop("等待校验" if settings.get("enabled") else "中继未启用，仅使用直连")
        self.config = settings
        self.preview = (
            preview and settings.get("mode") == "cloud" and not settings.get("enabled")
        )
        if self.preview:
            self.note = "只核对账户用量，不申请中继凭据"
        self.remote = self.remote_day = self.checked = None
        self.wake.set()

    def allowed(self):
        if not self.config.get("enabled") or not self.ledger or not installed():
            return False
        try:
            self.ledger.roll()
            if self.ledger.rolling - self.ledger.credit >= self.limit:
                self.stop("本机预算已用完，仅直连")
                return False
            if self.config["mode"] == "cloud":
                if (
                    self.remote is not None
                    and self.remote_day == today()
                    and self.remote >= CLOUD_STOP
                ):
                    self.stop("账户 TURN 达到保护线，仅直连")
                    return False
                if self.server and (
                    self.remote_day is None
                    or self.remote_day.replace(day=1) != today().replace(day=1)
                    or self.clock() >= self.fresh
                    or self.clock() >= self.until
                ):
                    self.stop("云端统计或临时凭据已过期，仅直连")
                    return False
            return True
        except Exception:
            self.stop("本机统计失败，仅直连")
            return False

    def current(self):
        return self.server if self.allowed() else None

    def charge(self, epoch, amount):
        if epoch != self.epoch or not self.current():
            return False
        try:
            if self.ledger.charge(
                amount, self.limit, external=self.config["mode"] == "manual"
            ):
                return True
            self.stop("本机预算不足，仅直连")
        except Exception:
            self.stop("流量未能写入，已停止中继")
        return False

    async def refresh(self):
        cfg = self.config
        preview, self.preview = self.preview, False
        if (not cfg.get("enabled") and not preview) or not self.ledger:
            return
        epoch = self.epoch
        step = "配置"
        try:
            check(cfg)
            self.ledger.roll()
            if self.ledger.rolling - self.ledger.credit >= self.limit:
                self.stop("本机预算已用完，仅直连")
                return
            if cfg["mode"] == "manual":
                self.server = validate(*cfg["manual"])
                self.note = "手动中继可用，仅本机计数"
                return
            day = today()
            step = "账户 TURN 统计"
            used = await asyncio.wait_for(asyncio.to_thread(usage, cfg, day), 15)
            if epoch != self.epoch:
                return
            if day != today():
                raise ValueError("day changed")
            self.remote = (
                max(used, self.remote or 0)
                if self.remote_day
                and self.remote_day.replace(day=1) == day.replace(day=1)
                else used
            )
            self.remote_day = day
            self.checked = time.strftime("%H:%M:%S")
            self.fresh = self.clock() + 300
            if self.remote >= CLOUD_STOP:
                self.stop("账户 TURN 达到 500 GB 保护线，仅直连")
                return
            if preview:
                self.note = "用量核对成功，中继未启用"
                return
            if not self.server or self.until - self.clock() < 3600:
                step = "TURN 临时凭据"
                start = self.clock()
                server = await asyncio.wait_for(asyncio.to_thread(issue, cfg), 15)
                if epoch != self.epoch:
                    return
                self.server = server
                self.until = start + TTL - 60
            self.note = "Cloudflare 已就绪，连接时优先直连"
        except Exception:
            if epoch == self.epoch:
                self.stop(step + "校验失败，仅直连")

    async def monitor(self):
        while True:
            self.wake.clear()
            await self.refresh()
            try:
                await asyncio.wait_for(self.wake.wait(), 120)
            except asyncio.TimeoutError:
                pass
