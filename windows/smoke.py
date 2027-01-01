"""Run with built Android assets and Edge. Uses synthetic video and no OS input."""

import asyncio
import base64
import io
import time
import os
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import av
import qrcode
from aiortc import VideoStreamTrack
from devices import Devices, Hub
from playwright.async_api import async_playwright
from stream import Quality, install_encoder


class TestDesktop(VideoStreamTrack):
    def __init__(self):
        super().__init__()
        self.quality = Quality()

    bright = False

    async def recv(self):
        pts, base = await self.next_timestamp()
        w, h = (1280, 720) if self.quality.mode == "720p" else (1920, 1080)
        frame = av.VideoFrame(w, h, "nv12")
        for plane, value in zip(frame.planes, (210 if TestDesktop.bright else 48, 128)):
            plane.update(bytes([value]) * plane.buffer_size)
        frame.opaque = (0, False, self.quality, time.monotonic())
        frame.pts, frame.time_base = pts, base
        return frame


async def run():
    install_encoder()
    events = []
    folder = TemporaryDirectory()
    devices = Devices(Path(folder.name) / "phones.bin")
    devices.update(name="测试电脑")
    t = devices.qr_data()

    def record(event):
        if event[0] == "pointer":
            return ["position", 0.5, 0.5, event[-1], 1920, 1080]
        if event[0] == "left":
            TestDesktop.bright = not TestDesktop.bright
        events.append(event)

    local = os.getenv("PB_LOCAL_SIGNAL")
    if local:
        from unittest.mock import patch
        with patch("session.mqtt.Client"):
            s = Hub(devices, print, TestDesktop, record, None)
    else:
        s = Hub(devices, print, TestDesktop, record, None)
    try:
        async with async_playwright() as driver:
            browser = await driver.chromium.launch(channel="msedge")
            page = await browser.new_page(
                viewport={"width": 800, "height": 360}, has_touch=True
            )

            async def wait_for(expression, timeout):
                async with asyncio.timeout(timeout / 1000):
                    while not await page.evaluate(expression):
                        await asyncio.sleep(0.1)

            page.on("pageerror", lambda e: print("JS", e))
            page.on(
                "console", lambda m: print(m.text[:150]) if m.type == "error" else None
            )
            assets = Path(__file__).resolve().parents[1] / "android/app/src/main/assets"

            async def serve(route):
                await route.fulfill(
                    path=assets / route.request.url.split("palm.invalid/")[1]
                )

            await page.route("https://palm.invalid/**", serve)
            await page.add_init_script(
                "localStorage.preparePairing=localStorage.coalesceMoves=localStorage.parallelIce=localStorage.fastFeedback=localStorage.earlyOffer="
                + ("'0'" if os.getenv("PB_BASELINE") else "'1'")
                + ";localStorage.sessionMetrics='1';window.Vault={read:()=>'{}',write:()=>true};window.LocalNetwork={landscape:flag=>window.isLandscape=flag}"
            )
            if local:
                def offer(topic, data):
                    asyncio.create_task(s.offer(data.encode(), topic))

                def answer(topic, data, **kwargs):
                    asyncio.create_task(page.evaluate(
                        "args=>window.deliver(...args)", [topic, data.decode()]))

                s.client.publish.side_effect = answer
                await page.expose_function("testOffer", offer)
                await page.route("**/vendor/mqtt.min.js", lambda r: r.fulfill(
                    content_type="application/javascript", body="""
                    window.mqtt={connect:()=>({
                      connected:true,once(){},on(k,fn){if(k==='message')window.deliver=fn},
                      subscribe(t,o,cb){queueMicrotask(()=>cb(null))},
                      publish(t,d){window.testOffer(t,d)},end(){}
                    })};
                    """))
            await page.goto("https://palm.invalid/index.html")
            assert not await page.locator("dialog[open]").count()
            await asyncio.sleep(2)
            buf = io.BytesIO()
            qrcode.make(json.dumps(t)).save(buf, format="PNG")
            await page.evaluate(
                """async s=>{
                const blob=Uint8Array.from(atob(s), c=>c.charCodeAt(0))
                const bitmap=await createImageBitmap(new Blob([blob],{type:"image/png"}))
                const c=document.createElement("canvas");c.width=c.height=560
                const ctx=c.getContext('2d')
                ctx.drawImage(bitmap,0,0,560,560)
                navigator.mediaDevices.getUserMedia=async()=>{
                    const stream=c.captureStream(10)
                    setTimeout(()=>ctx.drawImage(bitmap,0,0,560,560),150)
                    return stream
                }
            }""",
                base64.b64encode(buf.getvalue()).decode(),
            )
            assert not await page.evaluate("window.isLandscape")
            await page.click("#start")
            try:
                await page.locator("#screenVideo").wait_for(
                    state="visible", timeout=39000
                )
                await asyncio.sleep(3)
            except Exception:
                print(await page.locator("#status").text_content())
                raise
            assert devices.entries() and devices.entries()[0]["token"] != t
            assert await page.evaluate(
                "window.isLandscape && screenVideo.videoWidth===1920 && screenVideo.videoHeight===1080"
            )
            print(
                await page.evaluate(
                    """async ()=>{const stats=await pc.getStats();return [...stats.values()].filter(s=>s.type==="inbound-rtp").map(s=>[stats.get(s.codecId)?.mimeType,s.framesDecoded])}"""
                )
            )
            assert await page.evaluate(
                "!marker.hidden && surface.clientHeight===innerHeight"
            )
            if os.getenv("PB_PERF") and not events.count(["left"]):
                times = await page.evaluate("""async () => {
                  const canvas = document.createElement("canvas");
                  canvas.width = canvas.height = 1;
                  const ctx = canvas.getContext("2d", {willReadFrequently:true});
                  const bright = () => {
                    ctx.drawImage(screenVideo,0,0,1,1,0,0,1,1);
                    return ctx.getImageData(0,0,1,1).data[0] > 128;
                  };
                  const times = [];
                  for (let i=0; i<100; i++) {
                    const old = bright(), start = performance.now();
                    for (let j=0;j<20;j++) send(["point", j/20, .5, ++serial]);
                    send(["left"]);
                    do {
                      await new Promise((resolve,reject) => {
                        const timer=setTimeout(()=>reject(Error("frame timeout")),3000);
                        screenVideo.requestVideoFrameCallback(()=>{clearTimeout(timer);resolve()});
                      });
                      if (performance.now()-start>3000) throw Error("no remote change");
                    } while (bright()===old);
                    times.push(Math.round(performance.now()-start));
                  }
                  return times.sort((a,b)=>a-b);
                }""")
                clicks = [i for i,e in enumerate(events) if e == ["left"]]
                assert len(clicks) == 100
                assert all(events[i-1][:3] == ["point", .95, .5] for i in clicks)
                print("synthetic click-to-video ms P50/P95", times[49], times[94])
                events.clear()
            await page.click("#more")
            for mode, height in (("720p", 720), ("1080p", 1080), ("auto", 1080)):
                await page.click(f'[data-mode="{mode}"]')
                await wait_for(f"screenVideo.videoHeight==={height}", timeout=8000)
            await page.click("#switchSide")
            assert await page.evaluate("surface.getBoundingClientRect().left>0")
            await page.click("#fold")
            assert await page.evaluate("surface.clientWidth===innerWidth")
            await page.click("#expand")
            await page.evaluate("zoom=4;layout();moveBy(2,0);moveBy(2,0);moveBy(2,0)")
            assert await page.evaluate("Math.abs((pointer.u-.5)*1919-1)<.01")
            await page.click("#fit")
            await page.tap("#mode")
            await page.touchscreen.tap(400, 152)
            await page.click("#keyboard")
            await page.wait_for_selector('#keyboard.active[aria-pressed="true"]')
            await page.click("#keyboard")
            await page.wait_for_selector('#keyboard:not(.active)[aria-pressed="false"]')
            await page.click("#keyboard")
            await page.fill("#entry", "测试")
            await page.press("#entry", "Enter")
            await asyncio.sleep(0.5)
            print(events)
            assert ["left"] in events and ["text", "测试"] in events
            await page.click("#more")
            await page.click("#leave")
            assert not await page.evaluate("window.isLandscape")
            await page.click("#computerList button:last-child")
            assert not await page.locator("#wake, #macForm").count()
            for selector in ("#saveAlias", "#forget", "#done"):
                assert await page.locator(selector).is_visible()
                assert await page.locator(selector).evaluate(
                    "b => getComputedStyle(b).backgroundColor !== 'rgba(0, 0, 0, 0)'"
                )
            await page.click("#done")
            await asyncio.sleep(1)
            started = asyncio.get_running_loop().time()
            await page.click("#computerList button:first-child")
            await page.locator("#desk").wait_for(state="visible", timeout=39000)
            await page.locator("#screenVideo").wait_for(state="visible", timeout=39000)
            print("reconnect visible s", asyncio.get_running_loop().time() - started)
            await page.evaluate(
                "new Promise(r=>screenVideo.requestVideoFrameCallback(()=>r(true)))"
            )
            print("reconnect decoded s", asyncio.get_running_loop().time() - started)
            await wait_for("trace?.usable != null && trace.host", timeout=8000)
            print("session metrics", await page.evaluate("trace"))
            await page.evaluate("zoom=2;layout();window.networkChanged()")
            await asyncio.sleep(1)
            assert await page.evaluate("attempt===0 && !recovery.open")
            await page.evaluate("screenVideo.pause();window.networkChanged()")
            await page.locator("#recovery").wait_for(state="visible", timeout=5000)
            assert await page.evaluate(
                "window.isLandscape && !desk.hidden && !still.hidden && still.width>0 && zoom===2"
            )
            await wait_for(
                "attempt > 0 && !recovery.open && !desk.hidden && screenVideo.videoWidth > 0 && zoom===2",
                timeout=45000,
            )
            print("network change recovered")
            await s.disconnect()
            await wait_for("!busy && !connectedOnce", timeout=5000)
            await page.click("#computerList button:first-child")
            await wait_for("connectedOnce && !desk.hidden", timeout=39000)
            await page.evaluate("""() => {
                Object.defineProperty(navigator, 'onLine', {configurable:true, value:false});

                recover("offline");
            }""")
            await asyncio.sleep(1)
            assert await page.evaluate("busy && !pc && retries === 1")
            await page.click("#cancelRetry")
            await page.evaluate("delete navigator.onLine")
            await asyncio.sleep(1.2)
            assert await page.evaluate("!busy && !pc && !connectedOnce")
            print("offline retry cancelled")
            await browser.close()
    finally:
        await s.close()
        folder.cleanup()


if __name__ == "__main__":
    asyncio.run(run())
