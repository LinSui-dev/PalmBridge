import asyncio
import base64
import json
import os
import time

import paho.mqtt.client as mqtt
from aiortc import (
    RTCConfiguration,
    RTCIceServer,
    RTCPeerConnection,
    RTCRtpSender,
    RTCSessionDescription,
)
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from network import read_relay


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


class Session:
    def __init__(self, token, paired, ui, track, control, save):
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

    def online(self, client, *args):
        client.subscribe("palmbridge/" + self.token["room"] + "/offer")
        self.ui("等待手机连接")

    def message(self, client, userdata, msg):
        if len(msg.payload) < 100000 and not self.closed:
            asyncio.run_coroutine_threadsafe(
                self.offer(msg.payload, msg.topic), self.loop
            )

    async def offer(self, payload, topic):
        if (
            self.closed
            or self.pc
            or topic != "palmbridge/" + self.token["room"] + "/offer"
        ):
            return
        try:
            data = unpack(self.token, payload)
            now = time.time()
            self.seen = {k: v for k, v in self.seen.items() if v > now}
            nonce = data["nonce"]
            if (
                nonce in self.seen
                or abs(now - data["time"]) > 60
                or data["type"] != "offer"
            ):
                return
            self.seen[nonce] = now + 125
        except Exception:
            return
        servers = [RTCIceServer("stun:stun.cloudflare.com:3478")]
        relay_state = "off"
        try:
            relay = read_relay()
            if relay:
                servers.append(relay)
                relay_state = "unavailable"
        except Exception:
            relay_state = "invalid"
        pc = self.pc = RTCPeerConnection(RTCConfiguration(servers))
        self.ui("正在建立直连")
        authorized = self.paired
        replacement = fresh()

        @pc.on("connectionstatechange")
        async def state():
            if pc.connectionState in ("failed", "closed"):
                await self.drop(pc)

        @pc.on("datachannel")
        def channel(dc):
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
                            self.save(replacement)
                            self.client.unsubscribe(topic)
                            self.token = replacement
                            self.paired = authorized = True
                            self.online(self.client)
                            dc.send('["saved"]')
                        return
                    if event == ["bye"]:
                        asyncio.create_task(self.drop(pc))
                    else:
                        if event[0] == "pointer":
                            track.local_cursor = True
                        cursor = self.control(event)
                        if cursor:
                            dc.send(json.dumps(cursor))
                        if event == ["ready"]:
                            self.ui("手机已连接")
                except Exception:
                    self.ui("输入失败，请检查窗口权限")

        try:
            await pc.setRemoteDescription(RTCSessionDescription(data["sdp"], "offer"))
            track = self.track()
            pc.addTrack(track)
            codecs = RTCRtpSender.getCapabilities("video").codecs
            codecs.sort(key=lambda c: c.mimeType.lower() != "video/h264")
            for transceiver in pc.getTransceivers():
                if transceiver.kind == "video":
                    transceiver.setCodecPreferences(codecs)
            await pc.setLocalDescription(await pc.createAnswer())
            if " typ relay" in pc.localDescription.sdp:
                relay_state = "ready"
            if self.pc is pc and not self.closed:
                self.client.publish(
                    topic[:-5] + "answer",
                    pack(
                        self.token,
                        dict(
                            nonce=nonce,
                            type="answer",
                            sdp=pc.localDescription.sdp,
                            relay=relay_state,
                        ),
                    ),
                )
            await asyncio.sleep(20)
            if pc.connectionState != "connected" or not authorized:
                await self.drop(pc)
        except Exception:
            await self.drop(pc)

    async def drop(self, pc):
        if self.pc is pc:
            self.control(["release"])
            self.pc = None
            self.ui("会话已结束")
            await pc.close()

    async def close(self):
        self.closed = True
        self.client.disconnect()
        if self.pc:
            await self.drop(self.pc)
        await asyncio.to_thread(self.client.loop_stop)
