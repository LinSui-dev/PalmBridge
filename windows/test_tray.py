import asyncio
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, Mock

from desktop import DesktopWindow
from devices import Devices
from providers import Pool
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QMessageBox
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest


class TrayTest(unittest.IsolatedAsyncioTestCase):
    async def test_menu_does_not_block_or_dispatch_on_cancel(self):
        app = QApplication.instance() or QApplication([])
        app.setQuitOnLastWindowClosed(False)
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            devices = Devices(path / "devices.bin")
            devices.update(name="测试电脑")
            pool = Pool(devices, path)
            session = Mock(pc=None, owner=None, disconnect=AsyncMock())
            win = DesktopWindow(devices, pool, session, lambda _: None)
            try:
                for n in range(3):
                    win.pages.setCurrentIndex(n)
                    app.processEvents()
                phone = dict(uid="test", name="Android")
                devices.grant(phone, {"room":"test"}, True, "flow")
                win.navigate(1)
                old = win.authorized.itemAt(0).widget()
                self.assertEqual(old.objectName(), "phoneRow")
                devices.revoke("test")
                win.navigation[1].click()
                self.assertTrue(old.isHidden())
                self.assertIsNone(old.parent())
                self.assertEqual(win.phone_count.text(), "暂无授权手机")
                session.pc, session.owner, session.attempt = object(), phone, 0
                win.tick()
                self.assertTrue(win.spinner.timer.isActive())
                self.assertEqual(win.connection.text(), "正在连接手机")
                session.attempt = 1
                win.tick()
                self.assertEqual(win.connection.text(), "正在重新连接")
                session.ready_pc = session.pc
                win.tick()
                self.assertFalse(win.spinner.timer.isActive())
                session.pc = session.owner = None
                win.activate(QSystemTrayIcon.ActivationReason.Context)
                for _ in range(4):
                    await asyncio.sleep(0.015)
                    app.processEvents()
                session.pc = object()
                exit_pos = win.menu.actionGeometry(win.menu.actions()[-1]).center()
                QTest.mouseClick(win.menu, Qt.MouseButton.RightButton, pos=exit_pos)
                QTest.mouseRelease(win.menu, Qt.MouseButton.LeftButton, pos=exit_pos)
                self.assertTrue(win.menu.isVisible())
                action = win.menu.actions()[1]
                QTest.mouseClick(
                    win.menu,
                    Qt.MouseButton.RightButton,
                    pos=win.menu.actionGeometry(action).center(),
                )
                app.processEvents()
                self.assertFalse(
                    any(b.isVisible() for b in win.findChildren(QMessageBox))
                )
                win.menu.hide()
                self.assertFalse(win.done)
                session.disconnect.assert_not_called()
                win.menu.actions()[1].trigger()
                await asyncio.sleep(0)
                session.disconnect.assert_not_called()

                def reply(choice):
                    dialog = next(
                        b for b in win.findChildren(QMessageBox) if b.isVisible()
                    )
                    dialog.button(choice).click()
                    app.processEvents()

                reply(QMessageBox.StandardButton.No)
                session.disconnect.assert_not_called()
                action.trigger()
                session.pc = object()
                reply(QMessageBox.StandardButton.Yes)
                session.disconnect.assert_not_called()
                action.trigger()
                reply(QMessageBox.StandardButton.Yes)
                await asyncio.sleep(0)
                session.disconnect.assert_awaited_once()
                win.menu.actions()[3].trigger()
                self.assertFalse(win.stay.isChecked())
                win.menu.actions()[-1].trigger()
                self.assertFalse(win.done)
                reply(QMessageBox.StandardButton.Yes)
                self.assertTrue(win.done)
            finally:
                win.tray.hide()
                win.deleteLater()
                app.processEvents()
                pool.close()
