import asyncio
import ctypes
from PySide6.QtCore import QEvent
import queue
import sys
import time
from pathlib import Path

import win32api as api
from budget import install
from desktop import DesktopWindow, QApplication
from devices import Devices, Hub
from providers import Pool
from stream import Desktop, install_encoder

user = ctypes.windll.user32

power = ctypes.windll.kernel32.SetThreadExecutionState


def text_input(text):
    # INPUT union size depends on the native pointer width.
    size = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
    buf = (ctypes.c_ushort * (size // 2))()
    buf[0] = 1
    i = 4 if size == 40 else 2
    raw = text.encode("utf-16-le")
    for j in range(0, len(raw), 2):
        buf[i + 1] = int.from_bytes(raw[j : j + 2], "little")
        for flags in (4, 6):
            buf[i + 2] = flags
            if not user.SendInput(1, ctypes.byref(buf), size):
                raise OSError()


def control(event):
    op, *args = event
    if op == "move":
        x, y = api.GetCursorPos()
        api.SetCursorPos((x + round(args[0]), y + round(args[1])))
        x, y = api.GetCursorPos()
        return ["cursor", x / api.GetSystemMetrics(0), y / api.GetSystemMetrics(1)]
    if op == "point":
        api.SetCursorPos(
            tuple(
                round(max(0, min(1, args[k])) * (api.GetSystemMetrics(k) - 1))
                for k in (0, 1)
            )
        )
    if op == "pointer" or (op == "point" and len(args) == 3):
        width, height = api.GetSystemMetrics(0), api.GetSystemMetrics(1)
        x, y = api.GetCursorPos()
        return ["position", x / (width - 1), y / (height - 1), args[-1], width, height]
    if op in ("left", "right", "down", "release", "wheel"):
        for flag in dict(
            left=[2, 4], right=[8, 16], down=[2], release=[4], wheel=[2048]
        )[op]:
            api.mouse_event(flag, 0, 0, int(args[0]) if op == "wheel" else 0, 0)
    if op == "text":
        text_input(args[0][:2048])
    if op == "keys":
        keys = [int(k) for k in args if 0 < int(k) < 255][:4]
        try:
            for key in keys:
                api.keybd_event(key, 0, 0, 0)
        finally:
            for key in reversed(keys):
                api.keybd_event(key, 0, 2, 0)


async def main(test=False):
    import tempfile

    from aiortc.codecs.base import EncoderConfig
    from cloudrelay import RELAY
    from stream import DesktopEncoder

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    install()
    install_encoder()
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) if test else RELAY.parent
        devices = Devices(base / "devices.bin")
        pool = Pool(devices, base)
        messages = queue.SimpleQueue()
        if test:
            from unittest.mock import Mock

            devices.update(name="PalmBridge")
            session = Mock(pc=None, owner=None)
        else:
            session = Hub(devices, messages.put, Desktop, control, pool)
        window = DesktopWindow(
            devices, pool, session, (lambda _: None) if test else power
        )
        if test:
            app.processEvents()
            for i in range(3):
                window.pages.setCurrentIndex(i)
                app.processEvents()
            track = Desktop()
            frame = await track.recv()
            assert DesktopEncoder().encode(
                frame, config=EncoderConfig(max_payload_size=1200)
            )[0]
            track.stop()
            window.quit()
            pool.close()
            return
        jobs = [
            asyncio.create_task(pool.monitor()),
            asyncio.create_task(devices.heartbeat(session)),
        ]
        window.show()
        next_tick = 0
        try:
            while not window.done:
                app.processEvents()
                # processEvents alone does not drain Qt deferred deletions.
                app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                while not messages.empty():
                    window.connection.setText(messages.get())
                if time.monotonic() >= next_tick:
                    window.tick()
                    next_tick = time.monotonic() + 0.5
                await asyncio.sleep(0.009)
        finally:
            pending = jobs + list(window.tasks)
            for job in pending:
                job.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            await session.close()
            pool.close()
            power(0x80000000)


if __name__ == "__main__":
    import win32event

    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
        "LinSui.PalmBridge.Desktop"
    )
    if "--self-test" in sys.argv:
        asyncio.run(main(True))
    else:
        mutex = win32event.CreateMutex(None, False, "Local\\PalmBridgeHost")
        if api.GetLastError() == 183:
            user.MessageBoxW(None, "已有电脑端正在运行。", "PalmBridge", 0)
        else:
            asyncio.run(main())
