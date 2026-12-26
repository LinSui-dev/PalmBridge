"""Run with built Android assets and Edge. Uses synthetic video and no OS input."""

import asyncio
import base64
import io
import json
from pathlib import Path

import qrcode
from aiortc import VideoStreamTrack
from playwright.async_api import async_playwright
from session import Session, fresh


async def run():
    events = []
    device = []
    t = fresh()
    s = Session(t, False, print, VideoStreamTrack, events.append, device.append)
    try:
        async with async_playwright() as driver:
            browser = await driver.chromium.launch(channel="msedge")
            page = await browser.new_page(
                viewport={"width": 800, "height": 360}, has_touch=True
            )
            page.on("pageerror", lambda e: print("JS", e))
            page.on(
                "console", lambda m: print(m.text[:150]) if m.type == "error" else None
            )
            assets = Path(__file__).resolve().parents[1] / "android/app/src/main/assets"

            async def serve(route):
                await route.fulfill(
                    path=assets / route.request.url.split("/")[-1]
                    if "/vendor/" not in route.request.url
                    else assets / "vendor" / route.request.url.split("/")[-1]
                )

            await page.route("https://palm.invalid/**", serve)
            await page.goto("https://palm.invalid/index.html")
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
            await page.click("#start")
            try:
                await page.locator("#screenVideo").wait_for(
                    state="visible", timeout=39000
                )
                await asyncio.sleep(1)
            except Exception:
                print(await page.locator("#status").text_content())
                raise
            assert device and device[0] != t
            assert await page.evaluate("screenVideo.videoWidth>0")
            await page.tap("#mode")
            await page.touchscreen.tap(400, 152)
            await page.click("#keyboard")
            await page.fill("#entry", "测试")
            await page.press("#entry", "Enter")
            await asyncio.sleep(0.5)
            print(events)
            assert ["left"] in events and ["text", "测试"] in events
            await page.click("#leave")
            await asyncio.sleep(1)
            await page.click("#start")
            await page.locator("#desk").wait_for(state="visible", timeout=39000)
            print("reconnect OK")
            await browser.close()
    finally:
        await s.close()


asyncio.run(run())
