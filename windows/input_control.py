import ctypes

import win32api as api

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
