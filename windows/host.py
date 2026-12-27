import asyncio
import ctypes
import json
import os
import queue
import socket
import sys
import time
import tkinter as tk
from pathlib import Path

import mss
import qrcode
import win32api as api
import win32crypt
from aiortc import VideoStreamTrack
from av import VideoFrame
from PIL import Image, ImageTk
from session import Session, fresh
from tray import Tray

user = ctypes.windll.user32
user.SetProcessDPIAware()
power = ctypes.windll.kernel32.SetThreadExecutionState
path = Path(os.environ["LOCALAPPDATA"]) / "PalmBridge" / "device.bin"


def save(token):
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(
        win32crypt.CryptProtectData(
            json.dumps(token).encode(), None, None, None, None, 0
        )
    )
    tmp.replace(path)


class Desktop(VideoStreamTrack):
    def __init__(self):
        super().__init__()
        self.screen = mss.MSS()
        self.monitor = next(
            m for m in self.screen.monitors[1:] if m["left"] == m["top"] == 0
        )

    def stop(self):
        super().stop()
        self.screen.close()

    async def recv(self):
        from fractions import Fraction

        pts, base = int(time.monotonic() * 90000), Fraction(1, 90000)
        shot = self.screen.grab(self.monitor)
        image = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        x, y = api.GetCursorPos()
        from PIL import ImageDraw

        ImageDraw.Draw(image).ellipse(
            (x - 6, y - 6, x + 6, y + 6), outline="white", fill="#00796b", width=2
        )
        image.thumbnail((1600, 1000), Image.Resampling.BILINEAR)
        frame = VideoFrame.from_image(image)
        frame.pts, frame.time_base = pts, base
        await asyncio.sleep(0.045)
        return frame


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


async def main():
    root = tk.Tk()
    bg, ink, green = "#f3f6f2", "#102f30", "#00675c"
    root.configure(bg=bg)
    root.title("PalmBridge")
    root.minsize(460, 590)

    def label(value, size, color=ink):
        item = tk.Label(
            root, text=value, bg=bg, fg=color, font=("Microsoft YaHei UI", size)
        )
        item.pack(pady=6)
        return item

    label("PalmBridge    /    " + socket.gethostname(), 12, green)
    heading = label("", 22)
    area = tk.Frame(root, width=290, height=290, bg="white")
    area.pack()
    area.pack_propagate(False)
    code = tk.Label(area, bg="white", fg=green, font=("Microsoft YaHei UI", 16))
    code.pack(expand=True)
    status = label("", 11)
    stay = tk.BooleanVar(value=True)

    def update_power():
        power(0x80000001 if stay.get() else 0x80000000)

    tk.Checkbutton(
        root,
        text="运行时阻止自动睡眠，允许关闭显示器",
        variable=stay,
        command=update_power,
        bg=bg,
        font=("Microsoft YaHei UI", 10),
    ).pack(pady=8)
    update_power()
    reset = tk.BooleanVar()
    tk.Button(
        root,
        text="断开并重置配对",
        command=lambda: reset.set(True),
        bg=green,
        fg="white",
        relief="flat",
        padx=32,
        pady=9,
        font=("Microsoft YaHei UI", 11),
    ).pack()
    quit_now = tk.BooleanVar()

    def toggle():
        stay.set(not stay.get())
        update_power()

    def disconnect():
        if session and session.pc:
            asyncio.create_task(session.drop(session.pc))

    label("关闭窗口后留在托盘，右键托盘图标可退出", 9)
    tray = Tray(root, status, stay, toggle, disconnect, lambda: quit_now.set(True))
    expires = 0
    session = None
    while not quit_now.get():
        if not session or reset.get() or (not session.paired and time.time() > expires):
            if session:
                await session.close()
            if reset.get():
                path.unlink(missing_ok=True)
                reset.set(False)
            token = (
                json.loads(
                    win32crypt.CryptUnprotectData(
                        path.read_bytes(), None, None, None, 0
                    )[1]
                )
                if path.exists()
                else fresh()
            )
            expires = time.time() + 180
            messages = queue.SimpleQueue()
            status.config(text="正在连接协调服务")
            session = Session(
                token, path.exists(), messages.put, Desktop, control, save
            )
            displayed = None
        if displayed != session.paired:
            displayed = session.paired
            if displayed:
                heading.config(text="已绑定一台手机")
                code.config(image="", text="已启用远程访问\n\n退出程序即可停止")
                code.photo = None
            else:
                heading.config(text="用手机扫码绑定")
                qr = qrcode.make(json.dumps(token)).convert("RGB")
                code.photo = ImageTk.PhotoImage(
                    qr.resize((280, 280), Image.Resampling.NEAREST)
                )
                code.config(image=code.photo, text="")
        while not messages.empty():
            status.config(text=messages.get())
        root.update()
        await asyncio.sleep(0.012)
    await session.close()
    tray.close()
    power(0x80000000)
    root.destroy()


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        root = tk.Tk()
        root.withdraw()
        image = ImageTk.PhotoImage(qrcode.make("PalmBridge").convert("RGB"))
        track = Desktop()
        assert asyncio.run(track.recv()).width > 0
        track.stop()
        root.destroy()
    else:
        import win32event

        mutex = win32event.CreateMutex(None, False, "Local\\PalmBridgeHost")
        if api.GetLastError() == 183:
            user.MessageBoxW(None, "已有电脑端正在运行。", "PalmBridge", 0)
        else:
            asyncio.run(main())
