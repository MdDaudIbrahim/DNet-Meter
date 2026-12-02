"""Application entry point for DNet Meter."""

import atexit
import ctypes
import sys
import threading

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from config_manager import ConfigManager
from net_monitor import NetworkMonitor
from paths import find_app_icon
from taskbar_widget import TaskbarWidget
from tray_icon import TrayIconManager

MUTEX_NAME = "Global\\DNetMeter_SingleInstance_Mutex"
ERROR_ALREADY_EXISTS = 183


class SingleInstanceLock:
    """Named Windows mutex guard preventing duplicate instances."""

    def __init__(self, name: str = MUTEX_NAME):
        self._kernel32 = ctypes.windll.kernel32
        self._handle = self._kernel32.CreateMutexW(None, True, name)
        self.acquired = bool(self._handle) and self._kernel32.GetLastError() != ERROR_ALREADY_EXISTS
        if not self.acquired and self._handle:
            self._kernel32.CloseHandle(self._handle)
            self._handle = None

    def release(self) -> None:
        if self._handle:
            try:
                self._kernel32.ReleaseMutex(self._handle)
                self._kernel32.CloseHandle(self._handle)
            except Exception:
                pass
            self._handle = None


def enable_dpi_awareness() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


class DNetMeterApp:
    def __init__(self, qt_app: QApplication, instance_lock: SingleInstanceLock):
        self.qt_app = qt_app
        self._lock = instance_lock
        self._stop_event = threading.Event()
        self._exiting = False

        self.config = ConfigManager()
        self.monitor = NetworkMonitor()
        self.monitor.set_adapter(self.config.get("selected_adapter", "All Networks"))

        self.widget = TaskbarWidget(
            net_monitor=self.monitor,
            config_mgr=self.config,
            on_open_dashboard=self.open_dashboard,
            on_exit=self.exit_app,
        )

        self.tray = TrayIconManager(
            net_monitor=self.monitor,
            config_mgr=self.config,
            on_open_dashboard=self.open_dashboard,
            on_toggle_widget=self.toggle_widget,
            on_exit=self.exit_app,
        )
        self.tray.start()

        self.dashboard = None
        self._worker = threading.Thread(
            target=self._poll_loop,
            name="NetworkPollThread",
            daemon=True,
        )
        self._worker.start()

        self.qt_app.aboutToQuit.connect(self._cleanup)
        atexit.register(self._cleanup)

    def _poll_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.monitor.update()
            except Exception:
                pass
            self._stop_event.wait(1.0)

    def open_dashboard(self) -> None:
        from dashboard import DashboardWindow

        if self.dashboard is None:
            self.dashboard = DashboardWindow(
                self.monitor,
                self.config,
                on_toggle_widget=self.toggle_widget,
                on_reset_widget=self.reset_widget_pos,
                on_update_widget=self.widget.update,
            )
        self.dashboard.show_dashboard()

    def toggle_widget(self, explicit_val=None) -> None:
        show = explicit_val if explicit_val is not None else not self.config.get("show_taskbar_widget", True)
        if show:
            self.widget.show_widget()
        else:
            self.widget.hide_widget()

    def reset_widget_pos(self) -> None:
        self.widget.show_widget()
        self.widget.reposition()

    def _cleanup(self) -> None:
        if self._exiting:
            return
        self._exiting = True
        self._stop_event.set()

        if self._worker.is_alive():
            self._worker.join(timeout=1.5)

        for action in (
            self.widget.cleanup,
            self.tray.stop,
            self.monitor.close,
            self._lock.release,
        ):
            try:
                action()
            except Exception:
                pass

    def exit_app(self) -> None:
        self._cleanup()
        if self.dashboard is not None:
            self.dashboard.close()
        self.qt_app.quit()

    def run(self) -> int:
        return self.qt_app.exec()


def main() -> None:
    enable_dpi_awareness()

    lock = SingleInstanceLock()
    if not lock.acquired:
        sys.exit(0)

    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName("DNet Meter")
    qt_app.setQuitOnLastWindowClosed(False)

    icon_path = find_app_icon()
    if icon_path:
        qt_app.setWindowIcon(QIcon(icon_path))

    app = DNetMeterApp(qt_app, lock)
    sys.exit(app.run())


if __name__ == "__main__":
    main()
