"""Taskbar speed widget rendered with PyQt6 and docked via Win32 taskbar APIs."""

from PyQt6.QtCore import QPoint, QRect, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import QApplication, QMenu, QWidget

from win32_taskbar import (
    TaskbarDocker,
    apply_overlay_styles,
    is_fullscreen_on_same_monitor,
    is_light_taskbar,
    keep_window_topmost,
)


class TaskbarWidget(QWidget):
    MIN_WIDTH = 96
    MIN_HEIGHT = 36

    def __init__(
        self,
        net_monitor,
        config_mgr,
        on_open_dashboard=None,
        on_exit=None,
        parent=None,
    ):
        super().__init__(parent)

        self.monitor = net_monitor
        self.config = config_mgr
        self.on_open_dashboard = on_open_dashboard
        self.on_exit = on_exit

        self._dragging = False
        self._drag_start_pos = QPoint()
        self._win_orig_pos = QPoint()
        self._is_hovered = False
        self._hwnd: int = 0
        self._hidden_by_fullscreen = False
        self._hidden_by_autohide = False
        self._light_taskbar = is_light_taskbar()
        self._docker = TaskbarDocker()

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._font_arrow = QFont("Segoe UI", 9, QFont.Weight.Bold)
        self._font_speed = QFont("Segoe UI", 9, QFont.Weight.Bold)
        self._recalculate_size()

        if self.config.get("show_taskbar_widget", True):
            self.show()
        else:
            self.hide()

        self._hwnd = int(self.winId())
        apply_overlay_styles(self._hwnd)
        self.reposition()

        # Refresh displayed speeds every second
        self._display_timer = QTimer(self)
        self._display_timer.timeout.connect(self.update)
        self._display_timer.start(1000)

        # Keep above Explorer taskbar and detect fullscreen apps
        self._topmost_timer = QTimer(self)
        self._topmost_timer.timeout.connect(self._tick_topmost)
        self._topmost_timer.start(250)

        # Re-check taskbar layout so new app buttons or tray icons never overlap
        self._dock_timer = QTimer(self)
        self._dock_timer.timeout.connect(self._tick_dock)
        self._dock_timer.start(400)

    def _recalculate_size(self) -> None:
        """Size the widget from actual font metrics so speed text never clips or overlaps."""
        fm = QFontMetrics(self._font_speed)
        sample_w = max(
            fm.horizontalAdvance("1023.9 KB/s"),
            fm.horizontalAdvance("999.9 MB/s"),
            fm.horizontalAdvance("999.9 kbps"),
        )
        width = max(self.MIN_WIDTH, 22 + sample_w + 7)
        height = max(self.MIN_HEIGHT, fm.height() * 2 + 4)
        # Cap height so we stay cleanly inside a standard 40px taskbar
        height = min(height, 38)
        self.setFixedSize(width, height)

    def _tick_topmost(self) -> None:
        if not self._hwnd:
            return

        if self.config.get("hide_on_fullscreen", True):
            if is_fullscreen_on_same_monitor(self._hwnd):
                if not self._hidden_by_fullscreen:
                    self._hidden_by_fullscreen = True
                    self._docker.release_space()
                    self.hide()
                return
            if self._hidden_by_fullscreen:
                self._hidden_by_fullscreen = False
                if self.config.get("show_taskbar_widget", True):
                    self.show()
                    self.reposition()

        if not self.isVisible():
            return

        keep_window_topmost(self._hwnd)

    def _tick_dock(self) -> None:
        self._light_taskbar = is_light_taskbar()
        if self._dragging or self._hidden_by_fullscreen:
            return
        if not self.config.get("show_taskbar_widget", True):
            return
        if self.config.get("docked_to_taskbar", True):
            self.reposition()

    @staticmethod
    def _is_point_on_any_screen(x: int, y: int, w: int, h: int) -> bool:
        target = QRect(x, y, w, h)
        for screen in QApplication.screens():
            if screen.geometry().intersects(target):
                return True
        return False

    def _calc_fallback_position(self) -> tuple[int, int]:
        screen = QApplication.primaryScreen()
        if not screen:
            return 800, 600
        geom = screen.geometry()
        avail = screen.availableGeometry()
        tb_h = max(self.height(), geom.height() - avail.height())
        tb_top = avail.bottom() + 1 if avail.bottom() < geom.bottom() else (geom.bottom() - tb_h + 1)
        y = int(tb_top + max(0, (tb_h - self.height()) // 2))
        x = int(max(geom.x() + 10, geom.right() - self.width() - 250))
        return x, y

    def reposition(self, initial: bool = False) -> None:
        """Apply docked taskbar coordinates or restore a saved floating position."""
        del initial  # Retained for caller compatibility

        if not self.config.get("docked_to_taskbar", True):
            self._docker.release_space()
            saved_x = int(self.config.get("widget_x", -1))
            saved_y = int(self.config.get("widget_y", -1))
            if self._is_point_on_any_screen(saved_x, saved_y, self.width(), self.height()):
                if (self.x(), self.y()) != (saved_x, saved_y):
                    self.move(saved_x, saved_y)
                self.raise_()
                keep_window_topmost(self._hwnd)
                return
            # Saved position is off-screen (e.g. monitor disconnected); re-dock cleanly.
            self.config.set("docked_to_taskbar", True)

        primary = QApplication.primaryScreen()
        dpr = primary.devicePixelRatio() if primary else 1.0
        phys_w = int(round(self.width() * dpr))
        phys_h = int(round(self.height() * dpr))

        placement = self._docker.dock(phys_w, phys_h, dpr)
        if placement is not None:
            if placement.taskbar_hidden:
                if not self._hidden_by_autohide:
                    self._hidden_by_autohide = True
                    self.hide()
                return
            if self._hidden_by_autohide:
                self._hidden_by_autohide = False
                if self.config.get("show_taskbar_widget", True) and not self._hidden_by_fullscreen:
                    self.show()

            x = int(round(placement.x / dpr))
            y = int(round(placement.y / dpr))
            if primary:
                geom = primary.geometry()
                x = max(geom.x() + 4, min(x, geom.right() - self.width() - 4))
                y = max(geom.y(), min(y, geom.bottom() - self.height() + 1))
        else:
            x, y = self._calc_fallback_position()

        if (self.x(), self.y()) != (x, y):
            self.move(x, y)
        self.raise_()
        keep_window_topmost(self._hwnd)

    def show_widget(self) -> None:
        self.config.set("show_taskbar_widget", True)
        self._hidden_by_fullscreen = False
        self._hidden_by_autohide = False
        self.show()
        self.reposition()

    def hide_widget(self) -> None:
        self.config.set("show_taskbar_widget", False)
        self._docker.release_space()
        self.hide()

    def cleanup(self) -> None:
        """Stop timers and restore taskbar layout before exiting."""
        self._display_timer.stop()
        self._topmost_timer.stop()
        self._dock_timer.stop()
        self._docker.release_space()
        self.hide()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        use_transparent = self.config.get("transparent_bg", True)
        is_mono = self.config.get("monochrome_text", False)
        theme = self.config.get_theme_colors()

        w = self.width()
        h = self.height()

        if use_transparent:
            if self._is_hovered:
                hl = QColor(0, 0, 0, 22) if self._light_taskbar else QColor(255, 255, 255, 22)
                border = QColor(0, 0, 0, 50) if self._light_taskbar else QColor(255, 255, 255, 50)
                painter.setBrush(hl)
                painter.setPen(QPen(border, 1))
                painter.drawRoundedRect(0, 0, w - 1, h - 1, 4, 4)
            else:
                # Near-zero alpha keeps hit-testing active without drawing a visible box
                painter.setBrush(QColor(0, 0, 0, 1))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRect(0, 0, w, h)
        else:
            bg = QColor(theme["card_bg"])
            bg.setAlpha(240)
            border = QColor(theme["accent"] if self._is_hovered else theme["card_border"])
            painter.setBrush(bg)
            painter.setPen(QPen(border, 1.2 if self._is_hovered else 1.0))
            painter.drawRoundedRect(1, 1, w - 2, h - 2, 6, 6)

        if use_transparent and self._light_taskbar:
            text_col = QColor("#111827")
            dl_col = text_col if is_mono else QColor("#047857")
            ul_col = text_col if is_mono else QColor("#DC2626")
        else:
            text_col = QColor("#FFFFFF") if use_transparent else QColor(theme["text_primary"])
            dl_col = text_col if is_mono else QColor(theme["dl_color"])
            ul_col = text_col if is_mono else QColor(theme["ul_color"])

        snap = self.monitor.get_snapshot()
        unit_mode = self.config.get("unit_mode", "bytes")
        dl_str = self.monitor.format_speed(snap.download_speed, unit_mode)
        ul_str = self.monitor.format_speed(snap.upload_speed, unit_mode)

        half_h = h // 2
        row_flags = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft

        # Top row: download
        painter.setFont(self._font_arrow)
        painter.setPen(dl_col)
        painter.drawText(QRect(4, 1, 14, half_h - 1), Qt.AlignmentFlag.AlignCenter, "↓")

        painter.setFont(self._font_speed)
        painter.setPen(text_col)
        painter.drawText(QRect(20, 1, w - 24, half_h - 1), row_flags, dl_str)

        # Bottom row: upload
        painter.setFont(self._font_arrow)
        painter.setPen(ul_col)
        painter.drawText(QRect(4, half_h, 14, half_h - 1), Qt.AlignmentFlag.AlignCenter, "↑")

        painter.setFont(self._font_speed)
        painter.setPen(text_col)
        painter.drawText(QRect(20, half_h, w - 24, half_h - 1), row_flags, ul_str)

        painter.end()

    def enterEvent(self, event) -> None:
        self._is_hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._is_hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if not self.config.get("lock_position", False):
                self._dragging = True
                self._drag_start_pos = event.globalPosition().toPoint()
                self._win_orig_pos = self.pos()

    def mouseMoveEvent(self, event) -> None:
        if self._dragging:
            delta = event.globalPosition().toPoint() - self._drag_start_pos
            self.move(self._win_orig_pos + delta)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            if (self.pos() - self._win_orig_pos).manhattanLength() > 5:
                self._docker.release_space()
                self.config.set("docked_to_taskbar", False)
                self.config.set("widget_x", self.x())
                self.config.set("widget_y", self.y())

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.on_open_dashboard:
            self.on_open_dashboard()

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        menu.setStyleSheet("""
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

        act_dash = menu.addAction("Open Dashboard")
        font = act_dash.font()
        font.setBold(True)
        act_dash.setFont(font)
        act_dash.triggered.connect(self._open_dashboard)

        menu.addSeparator()
        menu.addAction("Dock to Taskbar", self._dock_to_taskbar)

        act_lock = menu.addAction("Lock Position")
        act_lock.setCheckable(True)
        act_lock.setChecked(self.config.get("lock_position", False))
        act_lock.triggered.connect(self._toggle_lock)

        act_mono = menu.addAction("Monochrome Arrows")
        act_mono.setCheckable(True)
        act_mono.setChecked(self.config.get("monochrome_text", False))
        act_mono.triggered.connect(self._toggle_monochrome)

        is_bytes = self.config.get("unit_mode", "bytes") == "bytes"
        unit_label = "Switch to Bits (kbps / Mbps)" if is_bytes else "Switch to Bytes (KB/s / MB/s)"
        menu.addAction(unit_label, self._toggle_unit)

        act_trans = menu.addAction("Transparent Background")
        act_trans.setCheckable(True)
        act_trans.setChecked(self.config.get("transparent_bg", True))
        act_trans.triggered.connect(self._toggle_transparent)

        act_fs = menu.addAction("Auto-Hide on Fullscreen")
        act_fs.setCheckable(True)
        act_fs.setChecked(self.config.get("hide_on_fullscreen", True))
        act_fs.triggered.connect(self._toggle_hide_fullscreen)

        menu.addSeparator()
        menu.addAction("Reset Today's Stats", self.monitor.reset_today_usage)

        act_startup = menu.addAction("Start with Windows")
        act_startup.setCheckable(True)
        act_startup.setChecked(self.config.get("run_on_startup", False))
        act_startup.triggered.connect(self._toggle_startup)

        menu.addSeparator()
        menu.addAction("Exit DNet Meter", self._do_exit)

        menu.exec(event.globalPos())

    def _open_dashboard(self) -> None:
        if self.on_open_dashboard:
            self.on_open_dashboard()

    def _dock_to_taskbar(self) -> None:
        self.config.set("docked_to_taskbar", True)
        self.config.set("widget_x", -1)
        self.config.set("widget_y", -1)
        self.reposition()

    def _toggle_lock(self, checked: bool) -> None:
        self.config.set("lock_position", checked)

    def _toggle_monochrome(self, checked: bool) -> None:
        self.config.set("monochrome_text", checked)
        self.update()

    def _toggle_unit(self) -> None:
        cur = self.config.get("unit_mode", "bytes")
        self.config.set("unit_mode", "bits" if cur == "bytes" else "bytes")
        self.update()

    def _toggle_transparent(self, checked: bool) -> None:
        self.config.set("transparent_bg", checked)
        self.update()

    def _toggle_hide_fullscreen(self, checked: bool) -> None:
        self.config.set("hide_on_fullscreen", checked)
        if not checked and self._hidden_by_fullscreen:
            self._hidden_by_fullscreen = False
            if self.config.get("show_taskbar_widget", True):
                self.show()
                self.reposition()

    def _toggle_startup(self, checked: bool) -> None:
        self.config.set_startup(checked)

    def _do_exit(self) -> None:
        if self.on_exit:
            self.on_exit()
