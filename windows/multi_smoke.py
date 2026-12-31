"""Two simulated phones and hosts, SQLite-backed Worker, synthetic media only."""

import asyncio
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from devices import Devices, Hub
from playwright.async_api import async_playwright
from smoke import TestDesktop
from stream import install_encoder

ROOT = Path(__file__).resolve().parents[1]
URL = "https://directory.invalid"


async def run():
    install_encoder()
    process = await asyncio.create_subprocess_exec(
        os.environ.get("PB_NODE", "node"),
        str(ROOT / "directory/stdio.mjs"),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    lock = asyncio.Lock()

    async def call(op, params):
        async with lock:
            process.stdin.write((json.dumps([op, params]) + "\n").encode())
            await process.stdin.drain()
            return json.loads(await process.stdout.readline())

    class Local(Devices):
        async def request(self, op, **params):
            return await call(
                op, dict(uid=self.data["uid"], secret=self.data["secret"], **params)
            )

    async def api(route):
        if route.request.method == "OPTIONS":
            return await route.fulfill(
                status=204,
                headers={
                    "Access-Control-Allow-Origin": "*",
                    "Access-Control-Allow-Headers": "content-type",
                    "Access-Control-Allow-Methods": "POST",
                },
            )
        result = await call(
            route.request.url.split("/")[-1], route.request.post_data_json
        )
        await route.fulfill(
            status=result.pop("status"),
            json=result,
            headers={"Access-Control-Allow-Origin": "*"},
        )

    async def assets(route):
        if route.request.url.endswith("/vendor/directory-pin.json"):
            return await route.fulfill(json=await call("__pin", {}))
        await route.fulfill(
            path=ROOT
            / "android/app/src/main/assets"
            / route.request.url.split("palm.invalid/")[1]
        )

    async def login(page, name, expect_busy=False):
        await page.fill("#target", name)
        await page.click("#start")
        await page.fill("#password", "123456")
        await page.click("#login")
        if expect_busy:
            await page.get_by_text("电脑正在使用，请稍后连接").wait_for(timeout=25000)
        else:
            try:
                await page.locator("#desk").wait_for(state="visible", timeout=38000)
            except Exception:
                print(await page.locator("#status").text_content())
                raise

    async def leave(page, hub):
        await page.click("#more")
        await page.click("#leave")
        async with asyncio.timeout(12):
            while hub.pc:
                await asyncio.sleep(0.1)

    hubs = []
    try:
        with TemporaryDirectory() as tmp:
            for name in ("A", "B"):
                d = Local(Path(tmp) / name / "host.bin")
                await d.register(URL, name)
                d.change_password("123456", False)
                await d.request("beat")
                hubs.append(Hub(d, print, TestDesktop, lambda _: None, None))
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(channel="msedge")
                phones = []
                for name in ("甲", "乙"):
                    page = await browser.new_page(
                        viewport={"width": 390, "height": 760}, has_touch=True
                    )
                    phones.append(page)
                    await page.route("https://palm.invalid/**", assets)
                    await page.route(URL + "/**", api)
                    await page.add_init_script(
                        "window.Vault={model:()=>'Test Phone',read:()=>'{}',write:()=>true}"
                    )
                    await page.goto("https://palm.invalid/index.html")
                    assert not await page.locator("dialog[open]").count()
                    assert not await page.locator("#register").count()
                await login(phones[0], "A")
                await login(phones[1], "A", True)
                assert hubs[0].owner["uid"].startswith("local-")
                assert hubs[0].owner["name"].startswith("Test Phone · ")
                first_uid = hubs[0].owner["uid"]
                await leave(phones[0], hubs[0])
                for i, j in [(1, 0), (0, 1), (1, 1)]:
                    await login(phones[i], "AB"[j])
                    await leave(phones[i], hubs[j])
                assert all(len(h.devices.entries()) == 2 for h in hubs)
                for page in phones:
                    assert await page.locator("#computerList strong").count() == 2
                print("Four independent pairings and busy rejection passed")
                page = phones[0]
                await page.click("#identity")
                await page.fill("#phoneLabel", "  随身手机  ")
                await page.click("#saveDirectory")
                await page.route(URL + "/**", lambda route: route.abort())
                result = await page.evaluate("directory('status',{ids:book.list.map(p=>p.uid)})")
                assert len(result["devices"]) == 2
                await login(page, "A")
                assert hubs[0].owner["uid"] == first_uid
                assert hubs[0].owner["name"] == "随身手机 · " + first_uid[-6:]
                assert hubs[0].devices.data["phones"][first_uid]["name"] == hubs[0].owner["name"]
                await leave(page, hubs[0])
                print("Offline directory fallback passed")
                await browser.close()
    finally:
        await asyncio.gather(*(h.close() for h in hubs))
        process.stdin.close()
        await process.wait()


if __name__ == "__main__":
    asyncio.run(run())
