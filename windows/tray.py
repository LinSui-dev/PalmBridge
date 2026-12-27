"""Tk pumps Win32 messages on the UI thread; no secondary event loop."""

import tkinter as tk
from pathlib import Path

import win32api
import win32con as wc
import win32gui as gui

ICON_PATH = str(Path(__file__).resolve().parent / "assets" / "palmbridge.ico")


class Tray:
    def __init__(self, root, status, stay, toggle, disconnect, quit_app):
        self.root, self.status, self.stay = root, status, stay
        self.actions = {1: self.show, 2: disconnect, 3: toggle, 4: quit_app}
        self.pending = self.popup = None
        self.taskbar = gui.RegisterWindowMessage("TaskbarCreated")
        self.message = wc.WM_APP + 17
        cls = gui.WNDCLASS()
        cls.lpszClassName = "PalmBridgeStatus"
        cls.hInstance = win32api.GetModuleHandle(None)
        cls.lpfnWndProc = {self.message: self.notify, self.taskbar: self.restore_icon}
        atom = gui.RegisterClass(cls)
        self.hwnd = gui.CreateWindow(atom, "", 0, 0, 0, 0, 0, 0, 0, cls.hInstance, None)
        self.icon = gui.LoadImage(
            0,
            ICON_PATH,
            wc.IMAGE_ICON,
            win32api.GetSystemMetrics(wc.SM_CXSMICON),
            win32api.GetSystemMetrics(wc.SM_CYSMICON),
            wc.LR_LOADFROMFILE,
        )
        self.restore_icon()

    def restore_icon(self, *_):
        flags = gui.NIF_ICON | gui.NIF_MESSAGE | gui.NIF_TIP
        try:
            gui.Shell_NotifyIcon(
                gui.NIM_ADD,
                (self.hwnd, 1, flags, self.message, self.icon, "PalmBridge • 远程控制"),
            )
            self.root.protocol("WM_DELETE_WINDOW", self.root.withdraw)
        except gui.error:
            self.root.protocol("WM_DELETE_WINDOW", self.actions[4])
            self.show()
            self.status.config(text="无法注册托盘，关闭窗口将退出")
        return 0

    def show(self):
        self.root.deiconify()
        self.root.lift()

    def notify(self, hwnd, msg, wp, event):
        # Never enter Tk or a modal Win32 menu inside a shell callback.
        if event in (wc.WM_LBUTTONDBLCLK, wc.WM_RBUTTONUP):
            self.pending = (event, gui.GetCursorPos())
        return 0

    def dismiss(self):
        if self.popup is not None:
            popup, self.popup = self.popup, None
            popup.destroy()

    def select(self, item):
        self.dismiss()
        self.actions[item]()

    def pump(self):
        if not self.pending:
            return
        (event, position), self.pending = self.pending, None
        self.dismiss()
        if event == wc.WM_LBUTTONDBLCLK:
            self.show()
            return

        # A modeless window lets asyncio keep encoding and handling remote clicks.
        popup = self.popup = tk.Toplevel(self.root, relief="solid", borderwidth=1)
        popup.withdraw()
        popup.overrideredirect(True)
        popup.attributes("-topmost", True)
        tk.Label(
            popup,
            text="PalmBridge · " + self.status.cget("text"),
            padx=12,
            pady=8,
            wraplength=280,
        ).pack(fill="x")
        for i, label in enumerate(
            ("打开主界面", "断开当前连接", "防止自动睡眠", "退出程序"), 1
        ):
            prefix = "✓ " if i == 3 and self.stay.get() else "   "
            button = tk.Button(
                popup,
                text=prefix + label,
                anchor="w",
                relief="flat",
                padx=10,
                pady=6,
                command=lambda n=i: self.select(n),
            )
            button.pack(fill="x")
            button.bind("<Return>", lambda e: e.widget.invoke())
        popup.update_idletasks()
        left, top, right, bottom = win32api.GetMonitorInfo(
            win32api.MonitorFromPoint(position, wc.MONITOR_DEFAULTTONEAREST)
        )["Work"]
        x = max(left, min(position[0], right - popup.winfo_reqwidth()))
        y = max(top, min(position[1], bottom - popup.winfo_reqheight()))
        popup.geometry(f"+{x}+{y}")
        popup.bind("<Escape>", lambda _: self.dismiss())
        popup.bind("<FocusOut>", lambda _: popup.after_idle(self.check_focus, popup))
        popup.deiconify()
        popup.focus_force()

    def check_focus(self, popup):
        if self.popup is not popup:
            return
        focus = popup.focus_get()
        if focus is None or focus.winfo_toplevel() != popup:
            self.dismiss()

    def close(self):
        self.dismiss()
        try:
            gui.Shell_NotifyIcon(gui.NIM_DELETE, (self.hwnd, 1))
        finally:
            gui.DestroyIcon(self.icon)
            gui.DestroyWindow(self.hwnd)
