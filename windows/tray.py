"""Tk pumps Win32 messages on the UI thread; no secondary event loop."""

from pathlib import Path

import win32api
import win32con as wc
import win32gui as gui


ICON_PATH = str(Path(__file__).resolve().parent / "assets" / "palmbridge.ico")


class Tray:
    def __init__(self, root, status, stay, toggle, disconnect, quit_app):
        self.root, self.status, self.stay = root, status, stay
        self.actions = {1: self.show, 2: disconnect, 3: toggle, 4: quit_app}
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
        if event == wc.WM_LBUTTONDBLCLK:
            self.show()
        elif event == wc.WM_RBUTTONUP:
            menu = gui.CreatePopupMenu()
            try:
                gui.AppendMenu(
                    menu, wc.MF_GRAYED, 0, "PalmBridge · " + self.status.cget("text")
                )
                gui.AppendMenu(menu, wc.MF_SEPARATOR, 0, "")
                for i, label in enumerate(
                    ("打开主界面", "断开当前连接", "防止自动睡眠", "退出程序"), 1
                ):
                    flags = (
                        wc.MF_CHECKED if i == 3 and self.stay.get() else wc.MF_STRING
                    )
                    gui.AppendMenu(menu, flags, i, label)
                gui.SetForegroundWindow(hwnd)
                item = gui.TrackPopupMenu(
                    menu,
                    wc.TPM_RETURNCMD | wc.TPM_RIGHTBUTTON,
                    *gui.GetCursorPos(),
                    0,
                    hwnd,
                    None,
                )
                if item in self.actions:
                    self.actions[item]()
            finally:
                gui.DestroyMenu(menu)
        return 0

    def close(self):
        try:
            gui.Shell_NotifyIcon(gui.NIM_DELETE, (self.hwnd, 1))
        finally:
            gui.DestroyIcon(self.icon)
            gui.DestroyWindow(self.hwnd)
