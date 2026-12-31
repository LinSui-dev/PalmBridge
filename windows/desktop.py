"""PalmBridge desktop. Keep all Qt callbacks short, pump Qt from asyncio."""

import asyncio
import io
import json
import socket
import time
from pathlib import Path

import qrcode
from budget import GB
from cloudrelay import ENDPOINTS
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QCursor, QIcon, QPixmap, QPainter, QPen, QColor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

ICON_PATH = str(Path(__file__).parent / "assets" / "palmbridge.ico")
STYLE = """
QWidget {font: 14px "Microsoft YaHei UI"; color:#133737; background:#f4f8f6}
QWidget#sidebar,QWidget#sidebar QLabel {background:#102f30;color:#ddf2ed}
QWidget#sidebar QPushButton {background:#183f40;color:#deefeb;text-align:left;padding:11px;border:1px solid #34605e}
QWidget#sidebar QPushButton:checked,QWidget#sidebar QPushButton:hover {background:#24605a;color:white;border:1px solid #6bb4a5}
QWidget#sidebar QPushButton#disconnect {color:#ffd8cc;border:1px solid #ce9787;text-align:center}
QWidget#phoneRow {background:white;border:1px solid #cfdfda;border-radius:10px}
QWidget#phoneRow QLabel {background:transparent}
QPushButton#revoke {background:white;color:#a23726;border:1px solid #dca89f}
QPushButton#revoke:hover {background:#fff0ed}
QLabel#brand {font-size:21px;font-weight:700}
QLabel#heading {font-size:24px;font-weight:700}
QLabel#deviceID {font-size:27px;font-weight:600;color:#006b60}
QLabel#muted {color:#496864;font-size:13px}
QLabel#warning {color:#914521;background:#fff1df;padding:10px;border-radius:7px}
QLabel#qr {background:white;border:1px solid #dae5e0;border-radius:14px;padding:8px}
QLineEdit,QComboBox {background:white;border:1px solid #bfd4cd;padding:9px;border-radius:7px;min-height:20px}
QPushButton {background:#e1ede8;color:#14594e;border:1px solid #abcfc3;border-radius:8px;padding:10px 14px}
QPushButton:hover {background:#cfe7de}
QPushButton#primary {background:#00695f;color:white;font-weight:600}
QPushButton#primary:hover {background:#00554a}
QPushButton:disabled {color:#778f8c;background:#deebe6}
QLineEdit:focus,QPushButton:focus,QComboBox:focus {border:2px solid #268b7c}
QMenu {background:white;border:1px solid #bfd4cd;padding:6px}
QMenu::item {padding:8px 20px}
QMenu::item:selected {background:#caf1e1}
QScrollArea {border:0}
"""


def label(text, kind=""):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setObjectName(kind)
    w.setWordWrap(True)
    return w


def line(hint, secret=False):
    w = QLineEdit()
    w.setPlaceholderText(hint)
    w.setAccessibleName(hint)
    if secret:
        w.setEchoMode(QLineEdit.EchoMode.Password)
    return w


def button(text, fn, primary=False):
    w = QPushButton(text)
    if primary:
        w.setObjectName("primary")
    w.clicked.connect(lambda checked=False: fn())
    return w


def row(layout, *items):
    box = QHBoxLayout()
    for w in items:
        box.addWidget(w)
    layout.addLayout(box)


class Spinner(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(20, 20)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update)

    def set_busy(self, busy):
        self.setVisible(busy)
        if busy and not self.timer.isActive():
            self.timer.start(40)
        elif not busy:
            self.timer.stop()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#86efce"), 2.5))
        painter.drawArc(3, 3, 14, 14, -int(time.monotonic() * 360 % 360) * 16, 256 * 16)
        painter.end()


class TrayMenu(QMenu):
    pressed_action = None

    def showEvent(self, event):
        self.pressed_action = None
        super().showEvent(event)

    def mousePressEvent(self, event):
        self.pressed_action = None
        if event.button() != Qt.MouseButton.LeftButton:
            event.accept()
            return
        self.pressed_action = self.actionAt(event.position().toPoint())
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        pressed, self.pressed_action = self.pressed_action, None
        if (event.button() != Qt.MouseButton.LeftButton or pressed is None
                or pressed != self.actionAt(event.position().toPoint())):
            event.accept()
            return
        super().mouseReleaseEvent(event)


class DesktopWindow(QWidget):
    def __init__(self, devices, pool, session, power):
        super().__init__()
        self.devices, self.pool, self.session, self.power = (
            devices,
            pool,
            session,
            power,
        )
        self.done = False
        self.key = None
        self.phones = []
        self.tasks = set()
        self.setWindowTitle("PalmBridge")
        self.setWindowIcon(QIcon(ICON_PATH))
        self.resize(892, 742)
        self.setMinimumSize(735, 540)
        self.setStyleSheet(STYLE)
        shell = QHBoxLayout(self)
        shell.setContentsMargins(0, 0, 0, 0)
        bar = QWidget()
        bar.setObjectName("sidebar")
        bar.setFixedWidth(196)
        nav = QVBoxLayout(bar)
        nav.setContentsMargins(18, 30, 18, 22)
        nav.setSpacing(9)
        nav.addWidget(label("PalmBridge", "brand"))
        nav.addWidget(label(socket.gethostname()))
        nav.addSpacing(28)
        shell.addWidget(bar)
        self.pages = QStackedWidget()
        body = QVBoxLayout()
        body.setContentsMargins(18, 10, 24, 15)
        shell.addLayout(body, 1)
        body.addWidget(self.pages)
        self.notice = label("", "muted")
        self.notice.setMinimumHeight(36)
        body.addWidget(self.notice)
        self.navigation = []
        for i, (name, create) in enumerate(
            [("本机", self.local), ("授权手机", self.access), ("中继服务", self.relays)]
        ):
            b = button(name, lambda n=i: self.navigate(n))
            self.navigation.append(b)
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setChecked(i == 0)
            nav.addWidget(b)
            area = QScrollArea()
            area.setWidgetResizable(True)
            panel = QWidget()
            layout = QVBoxLayout(panel)
            layout.setSpacing(9)
            panel.setMinimumHeight([650, 400, 760][i])
            layout.setContentsMargins(8, 20, 12, 14)
            layout.addWidget(label(name, "heading"))
            create(layout)
            layout.addStretch()
            area.setWidget(panel)
            self.pages.addWidget(area)
        self.pages.currentChanged.connect(self.page_changed)
        nav.addStretch()
        self.connection = label("正在连接协调服务")
        self.spinner = Spinner()
        row(nav, self.spinner, self.connection)
        self.relay_state = label("")
        nav.addWidget(self.relay_state)
        self.stop = button("断开当前连接", self.request_disconnect)
        self.stop.setObjectName("disconnect")
        nav.addWidget(self.stop)
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip("PalmBridge")
        self.menu = TrayMenu(self)
        self.menu.addAction("打开主界面", self.open)
        self.menu.addAction("断开当前连接", self.request_disconnect)
        self.menu.addSeparator()
        action = self.menu.addAction("防止自动睡眠")
        action.setCheckable(True)
        action.setChecked(True)
        action.toggled.connect(self.stay.setChecked)
        self.stay.toggled.connect(action.setChecked)
        self.menu.addAction("退出程序", self.request_exit)
        self.tray.activated.connect(self.activate)
        self.tray.show()
        self.tick()

    def request_disconnect(self):
        current = self.session.pc
        if not current:
            return

        def disconnect():
            if self.session.pc is current:
                self.run(self.session.disconnect())

        self.confirm("断开当前手机？远程操作将立即结束。", disconnect)

    def request_exit(self):
        if not self.session.pc:
            self.quit()
            return
        self.confirm("退出 PalmBridge 会结束远程控制，确认退出？", self.quit)

    def activate(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Context:
            if not self.menu.isVisible():
                self.menu.popup(QCursor.pos())
        elif reason in (
            QSystemTrayIcon.ActivationReason.DoubleClick,
            QSystemTrayIcon.ActivationReason.Trigger,
        ):
            self.open()

    def navigate(self, index):
        self.navigation[index].setChecked(True)
        if index != self.pages.currentIndex():
            self.pages.setCurrentIndex(index)
        elif index == 1:
            self.refresh_phones()

    def open(self):
        self.refresh_phones()
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit(self):
        self.done = True
        self.tray.hide()

    def closeEvent(self, e):
        if self.tray.isSystemTrayAvailable():
            e.ignore()
            self.hide()
        else:
            self.quit()

    def run(self, coro):
        async def handle():
            try:
                await coro
            except ValueError as e:
                self.notice.setText(str(e)[:120])
            except Exception:
                self.notice.setText("操作未完成，请检查网络、目录权限和本机存储")

        task = asyncio.create_task(handle())
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    def confirm(self, message, fn):
        alert = QMessageBox(self)
        alert.setWindowTitle("PalmBridge")
        alert.setTextFormat(Qt.TextFormat.PlainText)
        alert.setText(message)
        alert.setStandardButtons(
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        alert.setDefaultButton(QMessageBox.StandardButton.No)
        alert.finished.connect(
            lambda choice: fn() if choice == QMessageBox.StandardButton.Yes else None
        )
        alert.open()

    def local(self, l):
        d = self.devices.data
        self.public = label("", "deviceID")
        self.public.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.copy = button(
            "复制 ID",
            lambda: QApplication.clipboard().setText(self.devices.data["name"]),
        )
        self.copy.setFixedWidth(110)
        row(l, self.public, self.copy)
        self.info = label("", "muted")
        l.addWidget(self.info)
        if not d["name"] and self.devices.path.with_name("device.bin").exists():
            l.addWidget(
                label(
                    "升级多设备版后请重新绑定手机。原中继设置和流量记录保留。",
                    "warning",
                )
            )
        self.qr = label("请先设置电脑 ID", "qr")
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr.setFixedSize(240, 240)
        self.qr.setAccessibleName("一次性配对二维码")
        right = QVBoxLayout()
        right.addWidget(label("手机扫码配对", "brand"))
        right.addWidget(
            label("扫码即可控制电脑，请勿分享。", "muted")
        )
        self.expires = label("")
        right.addWidget(self.expires)
        right.addWidget(button("刷新二维码", self.new_qr))
        h = QHBoxLayout()
        h.addWidget(self.qr)
        h.addSpacing(14)
        h.addLayout(right, 1)
        l.addLayout(h)
        self.name = line("电脑 ID")
        self.name.setText(d["name"])
        self.endpoint = line("自建目录 HTTPS 地址 · 留空仅扫码，勿填陌生服务")
        self.endpoint.setText(d["url"])
        self.endpoint.setReadOnly(bool(d["url"]))
        l.addWidget(self.endpoint)
        self.register = button(
            "保存电脑 ID", lambda: self.run(self.register_pc()), True
        )
        row(l, self.name, self.register)
        self.password = line("设置或更改固定密码 · 至少 6 位", True)
        row(l, self.password, button("更新密码", self.password_change))
        self.revoke = QCheckBox("改密时同时撤销所有手机授权并断开连接")
        l.addWidget(self.revoke)
        self.stay = QCheckBox("运行时防止自动睡眠，允许关闭显示器")
        self.stay.toggled.connect(
            lambda on: self.power(0x80000001 if on else 0x80000000)
        )
        self.stay.setChecked(True)
        l.addWidget(self.stay)

    def new_qr(self):
        self.devices.rotate()
        self.session.subscribe()
        self.tick()

    async def register_pc(self):
        self.register.setEnabled(False)
        try:
            await self.devices.register(self.endpoint.text(), self.name.text())
            self.endpoint.setReadOnly(bool(self.devices.data["url"]))
            self.session.subscribe()
            if self.devices.data["url"]:
                await self.devices.request("beat")
                self.devices.directory_status = "目录在线"
                self.pool.changed.set()
            self.notice.setText("电脑 ID 已保存")
        finally:
            self.register.setEnabled(True)

    def password_change(self):
        async def apply():
            revoke = self.revoke.isChecked()
            self.devices.change_password(self.password.text(), revoke)
            self.password.clear()
            self.session.invites.clear()
            self.session.subscribe()
            if revoke:
                await self.session.disconnect()
            self.notice.setText("已更改密码")

        if self.revoke.isChecked():
            self.confirm("撤销全部授权并断开当前连接？", lambda: self.run(apply()))
        else:
            self.run(apply())

    def access(self, l):
        self.phone_count = label("", "muted")
        header = QHBoxLayout()
        header.addWidget(self.phone_count, 1)
        header.addWidget(button("刷新列表", self.refresh_phones))
        l.addLayout(header)

        self.authorized = QVBoxLayout()
        l.addLayout(self.authorized)

    def page_changed(self, index):
        self.navigation[index].setChecked(True)
        if index == 1:
            self.refresh_phones()

    def forget(self, uid, name):
        async def remove():
            self.devices.revoke(uid)
            self.refresh_phones()
            self.session.subscribe()
            if self.session.owner and self.session.owner["uid"] == uid:
                await self.session.disconnect()

        self.confirm("撤销「" + name + "」的授权？若正在控制，将立即断开。", lambda: self.run(remove()))

    def relays(self, l):
        self.strategy = QComboBox()
        self.strategy.setAccessibleName("连接策略")
        row(
            l,
            label("优先直连 · 备用服务"),
            self.strategy,
            button("应用策略", self.strategy_change),
        )
        self.service = QComboBox()
        self.service.setAccessibleName("编辑中继服务")
        self.service.currentIndexChanged.connect(self.load_service)
        l.addWidget(self.service)
        self.service_name = line("服务名称")
        l.addWidget(self.service_name)
        self.fields = [
            line(t, i >= 2)
            for i, t in enumerate(
                ["Account ID", "TURN Key ID", "TURN Key Secret", "Analytics 只读令牌"]
            )
        ]
        self.captions = []
        for w in self.fields:
            caption = label(w.placeholderText(), "muted")
            caption.setFixedWidth(140)
            self.captions.append(caption)
            row(l, caption, w)
        self.route = QComboBox()
        self.route.addItems(list(ENDPOINTS))
        self.route.setAccessibleName("中继协议")
        l.addWidget(self.route)
        self.manual = [
            line(t, i == 2)
            for i, t in enumerate(
                [
                    "turn:host:3478?transport=udp 或 turns:host:443?transport=tcp",
                    "用户名",
                    "密码",
                ]
            )
        ]
        for w in self.manual:
            l.addWidget(w)
        self.monitor = QCheckBox("本地统计流量")
        self.monitor.toggled.connect(lambda on: self.limit.setEnabled(on))
        self.limit = line("本机上限 GB · 外部服务留空不限")
        self.enable = QCheckBox("允许使用此服务")
        row(l, self.monitor, label("本机上限 GB"), self.limit, self.enable)
        self.warning = label("", "warning")
        l.addWidget(self.warning)
        self.preview = button("核对用量", lambda: self.save_service(True))
        row(
            l,
            button("保存服务", self.save_service, True),
            self.preview,
            button(
                "测速",
                lambda: self.confirm(
                    "测速会使用已选中继并消耗流量，继续？",
                    lambda: self.run(self.measure()),
                ),
            ),
            button("移除", self.remove),
        )
        self.meter = label("")
        l.addWidget(self.meter)
        self.uid = label("", "muted")
        self.uid.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        l.addWidget(self.uid)
        self.populate("cloud")

    def populate(self, key):
        self.service.blockSignals(True)
        self.service.clear()
        self.strategy.clear()
        self.strategy.addItem("仅直连", "off")
        self.strategy.addItem("自动测速选择", "auto")
        for k, name in self.pool.settings["names"].items():
            self.service.addItem(name, k)
            self.strategy.addItem(name, k)
        self.service.addItem("＋ 添加外部 TURN", "new")
        self.service.setCurrentIndex(self.service.findData(key))
        self.strategy.setCurrentIndex(
            self.strategy.findData(self.pool.settings["mode"])
        )
        self.service.blockSignals(False)
        self.load_service()

    def load_service(self, *args):
        key = self.service.currentData()
        cloud = key == "cloud"
        cfg = self.pool.items[key].config if key != "new" else {}
        self.service_name.setText(self.pool.settings["names"].get(key, ""))
        self.service_name.setReadOnly(cloud)
        for i, w in enumerate(self.fields):
            self.captions[i].setVisible(cloud)
            w.setVisible(cloud)
            w.setText(cfg.get("cloud", [""] * 4)[i])
        for i, w in enumerate(self.manual):
            w.setVisible(not cloud)
            w.setText(cfg.get("manual", [""] * 3)[i])
        self.monitor.setVisible(not cloud)
        self.monitor.setChecked(cloud or cfg.get("monitor", True))
        self.limit.setEnabled(self.monitor.isChecked())
        self.enable.setChecked(bool(cfg.get("enabled")))
        self.limit.setText(
            "" if cfg.get("uncapped") else str(cfg.get("limit", 300 if cloud else ""))
        )
        self.preview.setVisible(cloud)
        self.route.setVisible(cloud)
        self.route.setCurrentText(cfg.get("route", "TLS 443"))
        self.warning.setText(
            "同账户共享 300 GB，账户 TURN 到 500 GB 停用。需目录授权，无法保证账单零费用。"
            if cloud
            else "外部中继和测速可能产生费用。关闭统计后无法监控用量，请自行检查服务商账单。"
        )

    def strategy_change(self):
        mode = self.strategy.currentData()

        def change():
            self.pool.choose(mode)
            self.notice.setText("已应用策略 · 新连接生效")

        if mode == "auto":
            self.confirm("自动选择会定期测速全部已启用服务并消耗流量。继续？", change)
        else:
            change()

    def save_service(self, preview=False):
        key = self.service.currentData()
        cloud = key == "cloud"
        try:
            value = self.limit.text().strip()
            cfg = dict(
                mode="cloud" if cloud else "manual",
                limit=int(value or 300),
                enabled=self.enable.isChecked() and not preview,
            )
            if cloud:
                cfg.update(
                    cloud=[w.text().strip() for w in self.fields],
                    route=self.route.currentText(),
                )
            else:
                cfg.update(
                    manual=[w.text().strip() for w in self.manual],
                    monitor=self.monitor.isChecked(),
                    uncapped=not value,
                )

            def write():
                try:
                    k = self.pool.put(
                        None if key == "new" else key,
                        self.service_name.text(),
                        cfg,
                        preview,
                    )
                    self.populate(k)
                    self.notice.setText(
                        "已保存 · 请确认上方连接策略。修改服务会关闭原中继通道。"
                    )
                except Exception:
                    self.notice.setText("请检查服务名称、凭据、地址和流量限制。")

            if cfg["enabled"]:
                self.confirm(self.warning.text() + " 确认启用？", write)
            else:
                write()
        except ValueError:
            self.notice.setText("请输入整数 GB")

    def remove(self):
        key = self.service.currentData()
        if key == "new":
            return

        def apply():
            self.pool.remove(key)
            self.populate("cloud")

        self.confirm("删除该服务凭据？已记录用量保留。", apply)

    async def measure(self):
        self.notice.setText("正在测试已选服务…")
        await self.pool.refresh(True)
        self.notice.setText("测速完成 · 未启用或未选用的服务不会参与测速")

    def tick(self):
        d = self.devices
        name = d.data["name"]
        self.public.setText(name or "设置这台电脑")
        self.info.setText(
            d.directory_status
            + ("  ·  已设置固定密码" if "digest" in d.data else "  ·  未设置固定密码")
        )
        self.copy.setEnabled(bool(name))
        if time.monotonic() >= d.expiry:
            d.rotate()
            self.session.subscribe()
        if self.key != d.qr and name:
            self.key = d.qr
            buf = io.BytesIO()
            qrcode.make(
                json.dumps(d.qr_data(), ensure_ascii=False, separators=(",", ":"))
            ).save(buf, format="PNG")
            pm = QPixmap()
            pm.loadFromData(buf.getvalue())
            self.qr.setPixmap(pm.scaled(216, 216, Qt.AspectRatioMode.KeepAspectRatio))
        self.expires.setText(
            f"{max(0, int(d.expiry - time.monotonic()))} 秒后刷新"
            if name
            else "设置 ID 后可用"
        )
        active = self.session.owner if self.session.pc else None
        self.stop.setVisible(bool(active))
        mode = self.pool.settings["mode"]
        selected = self.pool.selected if mode == "auto" else self.pool.items.get(mode)
        if mode == "off":
            summary = "仅直连"
        elif selected and selected.current():
            summary = "中继备用 · " + next(
                (
                    self.pool.settings["names"][k]
                    for k, p in self.pool.items.items()
                    if p is selected
                ),
                "",
            )
            if not selected.monitored:
                summary += "\n未监控，注意流量费用"
        elif mode == "cloud" and self.pool.items["cloud"].config.get("enabled"):
            summary = "中继暂停 · 仅直连"
        else:
            summary = "仅直连"
        self.relay_state.setText(summary)
        connecting = self.session.pc is not None and getattr(self.session, "ready_pc", None) is not self.session.pc
        self.spinner.set_busy(connecting)
        if connecting:
            self.connection.setText("正在重新连接" if self.session.attempt else "正在连接手机")
        elif active:
            self.connection.setText("已连接 · " + active["name"])
        self.refresh_phones()
        self.uid.setText("电脑内部标识 · " + d.data["uid"])
        p = self.pool.items.get(self.service.currentData())
        if not p:
            self.meter.setText("")
        else:
            info = [p.note]
            if p.monitored and p.ledger:
                info.append(
                    f"本月 {p.ledger.month / GB:.3f} GB · 近 32 日 {p.ledger.rolling / GB:.3f} GB"
                )
            if p.remote is not None:
                info.append(f"账户 TURN {p.remote / GB:.3f} GB · {p.checked} 核对")
            if p.shared is not None:
                info.append(f"共享已预留 {p.shared / GB:.3f} / 300 GB")
            if p.measured:
                info.append(
                    f"测速 {p.score} ms" if p.score is not None else "测速未通过"
                )
            self.meter.setText("\n".join(info))

    def refresh_phones(self):
        d = self.devices
        active = self.session.owner if self.session.pc and getattr(self.session, "ready_pc", None) is self.session.pc else None
        phones = [
            (
                p["uid"],
                p["name"] + (" · 扫码" if p.get("source") else " · ID"),
                "flow" in p,
                bool(active and active["uid"] == p["uid"]),
            )
            for p in d.entries()
        ]
        if phones != self.phones or not self.authorized.count():
            self.phones = phones
            self.phone_count.setText(f"已授权 {len(phones)} 部手机" if phones else "暂无授权手机")
            while self.authorized.count():
                w = self.authorized.takeAt(0).widget()
                if w:
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()
            if not phones:
                self.authorized.addWidget(
                    label("扫码或使用电脑 ID 连接后，授权记录会显示在这里。", "muted")
                )
            for uid, n, temp, online in phones:
                linebox = QWidget()
                linebox.setObjectName("phoneRow")
                h = QHBoxLayout(linebox)
                h.addWidget(
                    label(
                        n
                        + (" · 临时" if temp else "")
                        + (" · 正在控制" if online else "")
                    ),
                    1,
                )
                revoke = button("撤销授权", lambda u=uid, v=n: self.forget(u, v))
                revoke.setObjectName("revoke")
                h.addWidget(revoke)
                self.authorized.addWidget(linebox)
