import asyncio
import tkinter as tk
import unittest

import win32con as wc
import win32gui as gui
from tray import Tray


class TrayTest(unittest.IsolatedAsyncioTestCase):
    async def test_menu_does_not_block_or_dispatch_on_cancel(self):
        root = tk.Tk()
        root.withdraw()
        calls = []
        tray = Tray(
            root,
            tk.Label(root, text="测试"),
            tk.BooleanVar(),
            lambda: calls.append(3),
            lambda: calls.append(2),
            lambda: calls.append(4),
        )
        try:
            for item in (0, 3, 2, 4, 1):
                gui.PostMessage(tray.hwnd, tray.message, 1, wc.WM_RBUTTONUP)
                root.update()
                tray.pump()
                for _ in range(4):
                    await asyncio.sleep(0.015)
                    root.update()
                    self.assertTrue(tray.popup.winfo_viewable())
                if item:
                    tray.popup.winfo_children()[item].invoke()
                else:
                    tray.popup.event_generate("<Escape>")
                root.update()
                self.assertIsNone(tray.popup)
            self.assertEqual(calls, [3, 2, 4])
            self.assertTrue(root.winfo_viewable())
        finally:
            tray.close()
            root.destroy()
