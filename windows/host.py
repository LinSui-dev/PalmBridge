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

from input_control import control, power, user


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
