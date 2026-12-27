"""Host-side TURN controls. Network requests run in Guard.monitor, never in Tk."""

import tkinter as tk
from tkinter import messagebox, ttk

from budget import GB, MAX_GB
from cloudrelay import ENDPOINTS
from cloudrelay import validate as validate


def configure(parent, guard):
    window = tk.Toplevel(parent)
    window.title("PalmBridge · 中继设置与用量")
    window.transient(parent)
    window.grab_set()
    window.resizable(False, False)
    box = ttk.Frame(window, padding=(20, 14))
    box.pack(fill="both")
    cfg = guard.config
    backend = tk.StringVar(value=cfg.get("mode", "cloud"))
    enabled = tk.BooleanVar(value=cfg.get("enabled", False))
    limit = tk.StringVar(value=str(cfg.get("limit", MAX_GB)))
    route = tk.StringVar(value=cfg.get("route", "TLS 443"))
    summary = ttk.Label(
        box, font=("Microsoft YaHei UI", 12, "bold"), foreground="#00695f"
    )
    summary.pack(anchor="w")
    progress = ttk.Progressbar(box, length=490, maximum=100)
    progress.pack(fill="x", pady=6)
    remote = ttk.Label(box)
    remote.pack(anchor="w")
    state = ttk.Label(box, foreground="#805117")
    state.pack(anchor="w", pady=(4, 8))

    def update():
        ledger = guard.ledger
        if ledger:
            try:
                ledger.roll()
                used = ledger.rolling - ledger.credit
                summary.config(
                    text=f"本月 {(ledger.month - ledger.credit) / GB:.3f} GB    ·    近 32 日 {used / GB:.3f} / {guard.limit / GB:g} GB"
                )
                progress["value"] = min(100, 100 * used / guard.limit)
            except Exception:
                guard.stop("统计异常，仅使用直连")
        else:
            summary.config(text="本机计数不可用")
        stamp = f"{guard.remote_day} 数据，核对于本机时间 {guard.checked}"
        remote.config(
            text="账户 TURN 本月出站   "
            + (
                "尚未核对"
                if guard.remote is None
                else f"{guard.remote / GB:.3f} GB   ·   {stamp}"
            )
        )
        state.config(text=guard.note)
        window.after(1000, update)

    update()
    ttk.Separator(box).pack(fill="x", pady=4)
    choices = ttk.Frame(box)
    choices.pack(fill="x", pady=6)
    panels = {}
    fields = {}

    def switch():
        for panel in panels.values():
            panel.grid_remove()
        panels[backend.get()].grid(row=0, column=0, sticky="ew")

    body = ttk.Frame(box)
    body.pack(fill="x")
    body.columnconfigure(0, weight=1)
    for mode, title, labels in [
        (
            "cloud",
            "Cloudflare TURN",
            ["Account ID", "TURN Key ID", "TURN Key Secret", "Analytics 只读令牌"],
        ),
        ("manual", "其他 TURN", ["中继地址", "用户名", "密码"]),
    ]:
        ttk.Radiobutton(
            choices, text=title, value=mode, variable=backend, command=switch
        ).pack(side="left", padx=(0, 18))
        panel = panels[mode] = ttk.Frame(body)
        panel.columnconfigure(1, weight=1)
        fields[mode] = []
        for i, label in enumerate(labels):
            ttk.Label(panel, text=label).grid(
                row=i, column=0, sticky="w", padx=(0, 12), pady=4
            )
            secret = i >= 2
            field = ttk.Entry(panel, width=44, show="*" if secret else "")
            field.grid(row=i, column=1, sticky="ew")
            if cfg.get(mode):
                field.insert(0, cfg[mode][i])
            fields[mode].append(field)
    panel = panels["cloud"]
    ttk.Label(panel, text="中继传输").grid(row=4, column=0, sticky="w", pady=4)
    ttk.Combobox(
        panel, textvariable=route, values=list(ENDPOINTS), state="readonly"
    ).grid(row=4, column=1, sticky="ew")
    switch()
    line = ttk.Frame(box)
    line.pack(fill="x", pady=8)
    ttk.Label(line, text="本机近 32 日上限（1–300 GB）").pack(side="left")
    ttk.Entry(line, textvariable=limit, width=6).pack(side="left", padx=8)
    ttk.Checkbutton(line, text="启用备用中继", variable=enabled).pack(side="right")
    ttk.Label(
        box,
        text="本机统计双向流量并预留协议开销，按 UTC 日期计算。清除配置不清零。\nCloudflare 账户 TURN 达到 500 GB 或核对失败时停用中继。\n无法限制其他设备、SFU 或失窃密钥的用量，账户仍有超额计费风险。",
        foreground="#475b5a",
        justify="left",
    ).pack(anchor="w")
    actions = ttk.Frame(box)
    actions.pack(fill="x", pady=(12, 0))

    save_text = tk.StringVar()

    def label(*_):
        save_text.set(
            "保存并启用"
            if enabled.get()
            else ("保存并核对用量" if backend.get() == "cloud" else "仅保存")
        )

    label()
    backend.trace_add("write", label)
    enabled.trace_add("write", label)

    def apply(clear=False):
        mode = backend.get()
        if clear and not messagebox.askyesno(
            "清除中继配置", "停止中继并移除本机凭据？流量记录将保留。", parent=window
        ):
            return
        try:
            data = (
                {}
                if clear
                else dict(
                    mode=mode,
                    enabled=enabled.get(),
                    limit=int(limit.get()),
                    route=route.get(),
                )
            )
            if not clear:
                data[mode] = [e.get().strip() for e in fields[mode]]
                if enabled.get() and not messagebox.askyesno(
                    "确认启用备用中继",
                    "仅在确认有充足免费额度时启用。请将此账户专用于本机，勿与 SFU 或其他设备共享。\n本机无法强制云端零扣费，是否仍启用？",
                    parent=window,
                ):
                    return
            guard.save(data, preview=True)
            if clear:
                window.destroy()
        except Exception:
            messagebox.showerror(
                "未保存",
                "检查 ID、密钥、限额和本机存储。Cloudflare 必须使用专用配置页。",
                parent=window,
            )

    ttk.Button(actions, text="清除配置", command=lambda: apply(True)).pack(side="left")
    ttk.Button(actions, text="关闭", command=window.destroy).pack(side="right")
    ttk.Button(actions, textvariable=save_text, command=apply).pack(
        side="right", padx=6
    )

    def disable():
        enabled.set(False)
        try:
            guard.disable()
        except Exception:
            messagebox.showerror(
                "写入失败", "本次已禁用，重新启动前请修复存储。", parent=window
            )

    ttk.Button(actions, text="立即停用", command=disable).pack(side="left", padx=6)
