"""Windows-only relay credentials, never included in signaling or APKs."""

import json
import os
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

import pywintypes
import win32crypt
from aiortc import RTCIceServer
from aiortc.rtcicetransport import parse_stun_turn_uri

RELAY = Path(os.environ["LOCALAPPDATA"]) / "PalmBridge" / "turn.bin"


def validate(url, user, password):
    parsed = parse_stun_turn_uri(url)
    if (
        parsed["scheme"] not in ("turn", "turns")
        or not user
        or not password
        or not 0 < parsed["port"] < 65536
        or parsed["transport"] not in ("tcp", "udp")
        or (parsed["scheme"] == "turns" and parsed["transport"] != "tcp")
    ):
        raise ValueError("Invalid TURN configuration")
    return RTCIceServer(url, username=user, credential=password)


def read_relay():
    if not RELAY.exists():
        return None
    raw = win32crypt.CryptUnprotectData(RELAY.read_bytes(), None, None, None, 0)[1]
    return validate(*json.loads(raw))


def configure(parent, status):
    dialog = tk.Toplevel(parent)
    dialog.title("备用中继")
    dialog.transient(parent)
    dialog.grab_set()
    tk.Label(
        dialog, text="仅在直连失败时使用，请填写服务商提供的 TURN 信息。", pady=12
    ).pack()
    fields = []
    for label in ("地址，例如 turns:example.org:443?transport=tcp", "用户名", "密码"):
        tk.Label(dialog, text=label).pack(anchor="w", padx=15)
        field = tk.Entry(dialog, width=54, show="*" if label == "密码" else "")
        field.pack(padx=15, pady=5)
        fields.append(field)
    try:
        existing = read_relay()
        if existing:
            for field, value in zip(
                fields, (existing.urls, existing.username, existing.credential)
            ):
                field.insert(0, value)
    except (ValueError, pywintypes.error):
        status.config(text="中继配置无法读取，请重新保存")

    def apply(clear=False):
        try:
            if clear:
                RELAY.unlink(missing_ok=True)
            else:
                values = [f.get() for f in fields]
                values[0] = values[0].strip()
                validate(*values)
                encrypted = win32crypt.CryptProtectData(
                    json.dumps(values).encode(), None, None, None, None, 0
                )
                RELAY.parent.mkdir(exist_ok=True)
                temp = RELAY.with_suffix(".tmp")
                temp.write_bytes(encrypted)
                temp.replace(RELAY)
        except (ValueError, OSError, pywintypes.error):
            messagebox.showerror(
                "保存失败", "请检查地址、用户名、密码和本地目录权限。", parent=dialog
            )
            return
        status.config(text="中继已关闭" if clear else "中继配置已保存，下次连接生效")
        dialog.destroy()

    tk.Button(dialog, text="保存", command=apply).pack(pady=6)
    tk.Button(dialog, text="清除配置", command=lambda: apply(True)).pack(pady=6)
