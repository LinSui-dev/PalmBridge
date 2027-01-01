import asyncio
import base64
import json
import os
import time

import paho.mqtt.client as mqtt
from aiortc import (
    RTCBundlePolicy,
    RTCConfiguration,
    RTCIceServer,
    RTCPeerConnection,
    RTCRtpSender,
    RTCSessionDescription,
)
from aiortc.sdp import candidate_from_sdp
from budget import ACTIVE
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def fresh():
    return dict(
        room=os.urandom(16).hex(), key=base64.b64encode(os.urandom(32)).decode()
    )


def pack(token, data):
    iv = os.urandom(12)
    aes = AESGCM(base64.b64decode(token["key"]))
    return base64.b64encode(iv + aes.encrypt(iv, json.dumps(data).encode(), None))


def unpack(token, payload):
    raw = base64.b64decode(payload)
    aes = AESGCM(base64.b64decode(token["key"]))
    return json.loads(aes.decrypt(raw[:12], raw[12:], None))


def split_mdns(sdp):
    """Keep credentials and numeric candidates in SDP. Defer only local names."""
    kept, delayed = [], []
    index, mid, complete = -1, None, False
    for line in sdp.splitlines():
        if line.startswith("m="):
            index += 1
            mid = None
        if line.startswith("a=mid:"):
            mid = line[6:]
        if line == "a=end-of-candidates":
            complete = True
            continue
        if line.startswith("a=candidate:") and index >= 0:
            c = candidate_from_sdp(line[12:])
            if c.ip.lower().endswith(".local"):
                c.sdpMLineIndex, c.sdpMid = index, mid
                delayed.append(c)
                continue
        kept.append(line)
    if not delayed or len(delayed) > 64:
        return sdp, []
    if complete:
        delayed.append(None)
    return "\r\n".join(kept) + "\r\n", delayed


async def add_batch(pc, candidates):
    await asyncio.gather(*(pc.addIceCandidate(c) for c in candidates if c is not None))
    if None in candidates:
        await pc.addIceCandidate(None)


class Session:
    def __init__(self, token, paired, ui, track, control, save, guard=None):
        self.attempt = 0
        self.flow = None
        self.blocked_flow = None
        self.channel = None
        self.guard = guard
        self.token, self.paired, self.ui = token, paired, ui
        self.track, self.control, self.save = track, control, save
        self.seen = {}
        self.pc = None
        self.closed = False
        self.loop = asyncio.get_running_loop()
        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, transport="websockets"
        )
        self.client.tls_set()
        self.client.ws_set_options(path="/mqtt")
        self.client.on_connect = self.online
        self.client.on_disconnect = lambda *_: (
            None if self.closed else self.ui("协调服务离线，正在重试")
        )
        self.client.on_message = self.message
        self.client.connect_async("broker.emqx.io", 8084)
        self.client.loop_start()
        self.spare = None
        self.active_nonce = None
        self.answer = None
        self.pending = []
        self.remote_ready = False
        self.consumed = asyncio.Event()
        self.warmer = self.loop.create_task(self.warm_idle())

    @staticmethod
    def peer(servers):
        return RTCPeerConnection(
            RTCConfiguration(
                iceServers=servers, bundlePolicy=RTCBundlePolicy.MAX_BUNDLE
            )
        )

    async def warm_idle(self):
        # Only gather addresses. Never capture, encode or reserve TURN quota in standby.
        while not self.closed:
            self.consumed.clear()
            if not self.guard or not self.guard.current():
                pc = self.peer([RTCIceServer("stun:stun.cloudflare.com:3478")])
                try:
                    video = pc.addTransceiver("video", direction="sendonly")
                    ice = video.sender.transport.transport.iceGatherer
                    await ice.gather()
                    if ice.getLocalCandidates() and not self.closed:
                        old, self.spare = self.spare, (pc, time.monotonic())
                        pc = None
                        if old:
                            await old[0].close()
                except (OSError, ValueError):
                    pass
                finally:
                    if pc is not None:
                        await pc.close()
            try:
                await asyncio.wait_for(self.consumed.wait(), timeout=20)
            except asyncio.TimeoutError:
                pass

    async def trickle(self, data):
        pc = self.pc
        if (
            not pc
            or data["nonce"] != self.active_nonce
            or pc.connectionState == "connected"
        ):
            return
        raw = data.get("candidate")
        if raw is not None:
            if not raw.startswith("candidate:") or len(raw) > 2048:
                return
            candidate = candidate_from_sdp(raw[10:])
            candidate.sdpMid = data.get("mid")
            candidate.sdpMLineIndex = data.get("index")
        else:
            candidate = None
        if self.remote_ready:
            await pc.addIceCandidate(candidate)
        elif len(self.pending) < 64:
            self.pending.append(candidate)

    def online(self, client, *args):
        client.subscribe("palmbridge/" + self.token["room"] + "/offer", qos=1)
        self.ui("等待手机连接")

    def message(self, client, userdata, msg):
        if len(msg.payload) < 100000 and not self.closed:
            asyncio.run_coroutine_threadsafe(
                self.offer(msg.payload, msg.topic), self.loop
            )

    async def offer(self, payload, topic):
        if self.closed or topic != "palmbridge/" + self.token["room"] + "/offer":
            return
        try:
            data = unpack(self.token, payload)
            now = time.time()
            self.seen = {k: v for k, v in self.seen.items() if v > now}
            nonce = data["nonce"]
            if data["type"] == "candidate" and abs(now - data["time"]) <= 60:
                await self.trickle(data)
                return
            flow = data.get("flow")
            if flow is not None and (not isinstance(flow, str) or len(flow) != 36):
                return
            if flow and flow == self.blocked_flow:
                return
            if (
                self.pc
                and self.paired
                and flow
                and flow == self.flow
                and data["type"] == "offer"
                and nonce not in self.seen
                and abs(now - data["time"]) <= 60
                and type(data.get("attempt")) is int
                and data["attempt"] > self.attempt
            ):
                # Detach synchronously. Late callbacks cannot close the replacement.
                old, self.pc = self.pc, None
                self.control(["release"])
                self.loop.create_task(old.close())
            if self.pc:
                if (
                    data["type"] == "offer"
                    and abs(now - data["time"]) <= 60
                    and nonce == self.active_nonce
                    and self.answer
                    and self.pc.connectionState != "connected"
                ):
                    self.client.publish(topic[:-5] + "answer", self.answer, qos=1)
                return
            if (
                nonce in self.seen
                or abs(now - data["time"]) > 60
                or data["type"] != "offer"
            ):
                return
            if flow and flow == self.flow and data.get("attempt", 0) <= self.attempt:
                return
            self.seen[nonce] = now + 125
        except Exception:
            return
        servers = [RTCIceServer("stun:stun.cloudflare.com:3478")]
        relay_state = "off"
        relay = self.guard.current() if self.guard else None
        lease = None
        if relay:
            provider = getattr(self.guard,"selected",self.guard)
            lease = (provider, provider.epoch)
            servers.append(relay)
            relay_state = "unavailable"
        elif self.guard and getattr(self.guard,"config",{}).get("enabled"):
            relay_state = "invalid"
        spare, self.spare = self.spare, None
        if spare:
            self.consumed.set()
        if spare and relay_state == "off" and time.monotonic() - spare[1] < 32:
            pc = spare[0]
        else:
            if spare:
                self.loop.create_task(spare[0].close())
            pc = self.peer(servers)
        self.flow = flow
        self.attempt = data.get("attempt") if type(data.get("attempt")) is int else 0
        self.channel = None
        self.pc = pc
        self.answer = None
        self.active_nonce = nonce
        self.pending = []
        self.remote_ready = False
        self.ready_pc = None
        self.ui("正在重新连接" if self.attempt else "正在连接手机")
        answering = time.monotonic()
        stages = {}
        authorized = self.paired
        replacement = fresh()
        if hasattr(self, "devices"):
            replacement.update(
                uid=self.devices.data["uid"], name=self.devices.data["name"]
            )
            remember = data.get("remember") is True
            if authorized and "until" in self.owner:
                self.owner["until"] = float("inf")

        @pc.on("connectionstatechange")
        async def state():
            if pc.connectionState in ("failed", "closed"):
                await self.drop(pc)

        @pc.on("datachannel")
        def channel(dc):
            if self.pc is not pc:
                return
            self.channel = dc

            @dc.on("close")
            def end():
                asyncio.create_task(self.drop(pc))

            @dc.on("message")
            def receive(raw):
                nonlocal authorized
                if self.closed or self.pc is not pc or len(raw) > 16384:
                    return
                try:
                    event = json.loads(raw)
                    if not authorized:
                        if event == ["bind"]:
                            dc.send(json.dumps(["token", replacement]))
                        elif event == ["accept", replacement["room"]]:
                            if hasattr(self, "accept"):
                                self.accept(self.owner, replacement, remember, flow)
                            else:
                                self.save(replacement)
                                self.client.unsubscribe(topic)
                                self.token = replacement
                                self.online(self.client)
                            self.paired = authorized = True
                            dc.send('["saved"]')
                        return
                    if event == ["perf-v1"]:
                        dc.send(json.dumps(["perf-v1", {**stages, **getattr(
                            getattr(track, "quality", None), "timings", {})}]))
                        return
                    if event[0] == "quality" and len(event) == 3:
                        track.quality.feedback(event[1], event[2])
                        return
                    if event == ["bye"]:
                        if (
                            hasattr(self, "devices")
                            and self.owner
                            and data.get("flow") == self.flow
                        ):
                            self.devices.temp.pop(self.owner["uid"], None)
                        asyncio.create_task(self.drop(pc))
                    else:
                        if event[0] == "pointer":
                            track.local_cursor = True
                        elif event[0] != "ready" and hasattr(track, "interact"):
                            track.interact()
                        cursor = self.control(event)
                        if cursor:
                            dc.send(json.dumps(cursor))
                        if event == ["ready"]:
                            self.ready_pc = pc
                            self.ui("手机已连接")
                except Exception:
                    self.ui("输入失败，请检查窗口权限")

        try:
            sdp, delayed = data["sdp"], []
            if data.get("parallelIce") is True:
                sdp, delayed = split_mdns(sdp)
            await pc.setRemoteDescription(RTCSessionDescription(sdp, "offer"))
            stages["remote"] = round((time.monotonic()-answering)*1000)
            if self.pc is not pc:
                return
            if data.get("parallelIce") is True:
                async def resolve():
                    batch = delayed
                    try:
                        while self.pc is pc and (batch or self.pending):
                            batch.extend(self.pending)
                            self.pending.clear()
                            await add_batch(pc, batch)
                            batch = []
                    except Exception:
                        if self.pc is pc:
                            await self.drop(pc)
                    if self.pc is pc:
                        self.remote_ready = True
                        stages["resolved"] = round((time.monotonic()-answering)*1000)
                self.loop.create_task(resolve())
            else:
                self.remote_ready = True
                if self.pending:
                    await add_batch(pc, self.pending)
                self.pending.clear()
            track = self.track()
            pc.addTrack(track)
            codecs = RTCRtpSender.getCapabilities("video").codecs
            codecs.sort(key=lambda c: c.mimeType.lower() != "video/h264")
            for transceiver in pc.getTransceivers():
                if transceiver.kind == "video":
                    transceiver.setCodecPreferences(codecs)
            gathering = time.monotonic()
            stages["prepare"] = round((gathering-answering)*1000)
            scope = ACTIVE.set(lease)
            try:
                await pc.setLocalDescription(await pc.createAnswer())
            finally:
                ACTIVE.reset(scope)
            stages["answer"] = round((time.monotonic()-gathering)*1000)
            if " typ relay" in pc.localDescription.sdp:
                relay_state = "ready"
            if self.pc is pc and not self.closed:
                self.answer = pack(
                    self.token,
                    dict(
                        nonce=nonce,
                        type="answer",
                        sdp=pc.localDescription.sdp,
                        relay=relay_state,
                    ),
                )
                self.client.publish(topic[:-5] + "answer", self.answer, qos=1)
            await asyncio.sleep(20)
            if pc.connectionState != "connected" or not authorized:
                await self.drop(pc)
        except Exception:
            await self.drop(pc)

    async def disconnect(self):
        pc = self.pc
        if not pc:
            return
        self.blocked_flow = self.flow
        if self.channel and self.channel.readyState == "open":
            try:
                self.channel.send('["stop"]')
                await asyncio.sleep(0.15)
            finally:
                await self.drop(pc)
            return
        await self.drop(pc)

    async def drop(self, pc):
        if self.pc is pc:
            self.control(["release"])
            self.pc = None
            self.ready_pc = None
            self.ui("会话已结束")
            await pc.close()

    async def close(self):
        self.closed = True
        self.client.disconnect()
        self.warmer.cancel()
        await asyncio.gather(self.warmer, return_exceptions=True)
        if self.spare:
            await self.spare[0].close()
            self.spare = None
        if self.pc:
            await self.drop(self.pc)
        await asyncio.to_thread(self.client.loop_stop)
