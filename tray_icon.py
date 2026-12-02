"""System tray icon with live speed tooltip and quick actions."""

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QMenu, QSystemTrayIcon

from paths import find_app_icon


class TrayIconManager:
    def __init__(self, net_monitor, config_mgr, on_open_dashboard, on_toggle_widget, on_exit):
        self.monitor = net_monitor
        self.config = config_mgr
        self.on_open_dashboard = on_open_dashboard
        self.on_toggle_widget = on_toggle_widget
        self.on_exit = on_exit

        self.tray = QSystemTrayIcon()
        icon_path = find_app_icon()
        if icon_path:
            self.tray.setIcon(QIcon(icon_path))

        self._build_menu()
        self.tray.activated.connect(self._on_activated)

        self._timer = QTimer()
        self._timer.timeout.connect(self._update_tooltip)
        self._timer.start(1200)

    def _build_menu(self) -> None:
        self.menu = QMenu()
        self.menu.setStyleSheet("""
            QMenu {
                background-color: #12141A;
                color: #E2E8F0;
                border: 1px solid #2E384D;
                border-radius: 8px;
                padding: 6px;
                font-family: 'Segoe UI', sans-serif;
                font-size: 12px;
            }
            QMenu::item {
                padding: 6px 24px 6px 14px;
                border-radius: 4px;
            }
            QMenu::item:selected {
                background-color: #0078D4;
                color: #FFFFFF;
            }
            QMenu::separator {
                height: 1px;
                background-color: #2E384D;
                margin: 4px 8px;
            }
        """)

        act_dash = self.menu.addAction("Open Dashboard")
        font = act_dash.font()
        font.setBold(True)
        act_dash.setFont(font)
        act_dash.triggered.connect(self._trigger_dashboard)

        self.menu.addAction("Toggle Taskbar Widget", self._trigger_toggle_widget)
        self.menu.addAction("Reset Today's Stats", self.monitor.reset_today_usage)
        self.menu.addSeparator()
        self.menu.addAction("Exit DNet Meter", self._trigger_exit)

        self.tray.setContextMenu(self.menu)

    def _on_activated(self, reason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._trigger_dashboard()

    def _trigger_dashboard(self) -> None:
        if self.on_open_dashboard:
            self.on_open_dashboard()

    def _trigger_toggle_widget(self) -> None:
        if self.on_toggle_widget:
            self.on_toggle_widget()

    def _trigger_exit(self) -> None:
        if self.on_exit:
            self.on_exit()

    def _update_tooltip(self) -> None:
        try:
            snap = self.monitor.get_snapshot()
            unit = self.config.get("unit_mode", "bytes")
            dl_s = self.monitor.format_speed(snap.download_speed, unit)
            ul_s = self.monitor.format_speed(snap.upload_speed, unit)
            self.tray.setToolTip(f"DNet Meter\n↓ {dl_s}  |  ↑ {ul_s}")
        except Exception:
            pass

    def start(self) -> None:
        self.tray.show()
        self._update_tooltip()

    def stop(self) -> None:
        if self._timer.isActive():
            self._timer.stop()
        self.tray.hide()
