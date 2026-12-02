"""Analytics dashboard, interactive traffic graphs, and settings window."""

import datetime

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListView,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from config_manager import THEMES
from paths import find_app_icon


class CleanComboBox(QComboBox):
    """QComboBox with an anti-aliased vector chevron instead of a blocky QSS arrow."""

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor("#94A3B8"), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        cx = self.width() - 14
        cy = self.height() / 2.0
        path = QPainterPath()
        path.moveTo(cx - 3.5, cy - 1.5)
        path.lineTo(cx, cy + 2.0)
        path.lineTo(cx + 3.5, cy - 1.5)
        painter.drawPath(path)
        painter.end()


class CleanCheckBox(QCheckBox):
    """QCheckBox that draws a crisp vector checkmark inside its checked indicator."""

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self.isChecked():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Match the 16x16 indicator positioned vertically centered at x=1
        cy = self.height() / 2.0
        pen = QPen(QColor("#0B1120"), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        path = QPainterPath()
        path.moveTo(4.5, cy + 0.2)
        path.lineTo(7.4, cy + 3.2)
        path.lineTo(13.0, cy - 3.2)
        painter.drawPath(path)
        painter.end()


class WaveformGraphWidget(QWidget):
    """Rolling 60-second download/upload area chart with hover crosshair tooltip."""

    LEFT_GUTTER = 68
    RIGHT_PAD = 14
    TOP_PAD = 14
    BOTTOM_GUTTER = 24

    def __init__(self, net_monitor, config_mgr, parent=None):
        super().__init__(parent)
        self.monitor = net_monitor
        self.config = config_mgr
        self._hover_x: float | None = None
        self.setMouseTracking(True)
        self.setMinimumHeight(205)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def mouseMoveEvent(self, event) -> None:
        self._hover_x = event.position().x()
        self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover_x = None
        self.update()
        super().leaveEvent(event)

    def _build_series_paths(
        self,
        values: tuple[float, ...],
        plot: QRectF,
        max_speed: float,
    ) -> tuple[QPainterPath, QPainterPath, list[QPointF]]:
        n_pts = len(values)
        dx = plot.width() / max(1, n_pts - 1)
        points: list[QPointF] = []
        for i, val in enumerate(values):
            x = plot.left() + i * dx
            ratio = min(1.0, max(0.0, val / max_speed))
            y = plot.bottom() - ratio * plot.height()
            points.append(QPointF(x, y))

        line_path = QPainterPath()
        area_path = QPainterPath()
        if not points:
            return line_path, area_path, points

        line_path.moveTo(points[0])
        for pt in points[1:]:
            line_path.lineTo(pt)

        area_path.moveTo(points[0].x(), plot.bottom())
        for pt in points:
            area_path.lineTo(pt)
        area_path.lineTo(points[-1].x(), plot.bottom())
        area_path.closeSubpath()

        return line_path, area_path, points

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        w = self.width()
        h = self.height()
        if w < 120 or h < 80:
            painter.end()
            return

        theme = self.config.get_theme_colors()
        bg_col = QColor(theme.get("graph_bg", "#0A0D14"))
        grid_col = QColor(theme.get("card_border", "#1E2633"))
        muted_col = QColor(theme.get("text_secondary", "#64748B"))
        text_col = QColor(theme.get("text_primary", "#F1F5F9"))
        dl_color = QColor(theme.get("dl_color", "#00E676"))
        ul_color = QColor(theme.get("ul_color", "#FF5252"))

        # Rounded plot container background
        painter.setBrush(bg_col)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(0, 0, w, h, 6, 6)

        plot = QRectF(
            self.LEFT_GUTTER,
            self.TOP_PAD,
            w - self.LEFT_GUTTER - self.RIGHT_PAD,
            h - self.TOP_PAD - self.BOTTOM_GUTTER,
        )
        if plot.width() < 20 or plot.height() < 20:
            painter.end()
            return

        snap = self.monitor.get_snapshot()
        dl_hist = snap.download_history
        ul_hist = snap.upload_history
        n_pts = len(dl_hist)

        peak_val = max(max(dl_hist, default=0.0), max(ul_hist, default=0.0))
        max_speed = max(peak_val * 1.18, 1024.0)
        unit_mode = self.config.get("unit_mode", "bytes")

        # Horizontal grid lines & Y-axis labels inside dedicated left gutter
        axis_font = QFont("Segoe UI", 8)
        painter.setFont(axis_font)
        grid_pen = QPen(grid_col, 1, Qt.PenStyle.DashLine)
        base_pen = QPen(grid_col, 1)

        for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
            gy = plot.bottom() - frac * plot.height()
            painter.setPen(base_pen if frac == 0.0 else grid_pen)
            painter.drawLine(QPointF(plot.left(), gy), QPointF(plot.right(), gy))

            if frac in (0.0, 0.5, 1.0):
                label = self.monitor.format_speed(max_speed * frac, unit_mode)
                painter.setPen(muted_col)
                label_rect = QRectF(4, gy - 8, self.LEFT_GUTTER - 12, 16)
                painter.drawText(label_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, label)

        # Vertical guide ticks & X-axis time labels
        ticks = (
            (0.0, "-60s"),
            (0.25, "-45s"),
            (0.5, "-30s"),
            (0.75, "-15s"),
            (1.0, "Now"),
        )
        v_pen = QPen(QColor(grid_col.red(), grid_col.green(), grid_col.blue(), 110), 1, Qt.PenStyle.DotLine)
        for frac, text in ticks:
            gx = plot.left() + frac * plot.width()
            if 0.0 < frac < 1.0:
                painter.setPen(v_pen)
                painter.drawLine(QPointF(gx, plot.top()), QPointF(gx, plot.bottom()))

            painter.setPen(muted_col)
            if frac == 0.0:
                t_rect = QRectF(gx, plot.bottom() + 4, 36, 16)
                align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            elif frac == 1.0:
                t_rect = QRectF(gx - 36, plot.bottom() + 4, 36, 16)
                align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            else:
                t_rect = QRectF(gx - 20, plot.bottom() + 4, 40, 16)
                align = Qt.AlignmentFlag.AlignCenter
            painter.drawText(t_rect, align, text)

        if n_pts < 2:
            painter.end()
            return

        dl_line, dl_area, dl_pts = self._build_series_paths(dl_hist, plot, max_speed)
        ul_line, ul_area, ul_pts = self._build_series_paths(ul_hist, plot, max_speed)

        # Clip area & strokes strictly inside the plot box
        painter.save()
        painter.setClipRect(plot.adjusted(-1, -2, 1, 1))

        # Download gradient fill + stroke
        dl_grad = QLinearGradient(0, plot.top(), 0, plot.bottom())
        dl_grad.setColorAt(0.0, QColor(dl_color.red(), dl_color.green(), dl_color.blue(), 75))
        dl_grad.setColorAt(1.0, QColor(dl_color.red(), dl_color.green(), dl_color.blue(), 4))
        painter.fillPath(dl_area, dl_grad)

        # Upload gradient fill
        ul_grad = QLinearGradient(0, plot.top(), 0, plot.bottom())
        ul_grad.setColorAt(0.0, QColor(ul_color.red(), ul_color.green(), ul_color.blue(), 42))
        ul_grad.setColorAt(1.0, QColor(ul_color.red(), ul_color.green(), ul_color.blue(), 2))
        painter.fillPath(ul_area, ul_grad)

        # Clear active brush before stroking open line paths so Qt doesn't fill over the gradient
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(dl_color, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(dl_line)

        painter.setPen(QPen(ul_color, 1.8, Qt.PenStyle.DashLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(ul_line)
        painter.restore()

        # Live indicator dot on the right-most point when not hovering
        if self._hover_x is None and dl_pts:
            painter.setPen(QPen(bg_col, 1.5))
            painter.setBrush(dl_color)
            painter.drawEllipse(dl_pts[-1], 3.2, 3.2)

        # Interactive hover crosshair & tooltip
        if self._hover_x is not None and plot.left() <= self._hover_x <= plot.right():
            dx = plot.width() / (n_pts - 1)
            idx = int(round((self._hover_x - plot.left()) / dx))
            idx = max(0, min(n_pts - 1, idx))
            sx = dl_pts[idx].x()

            cross_pen = QPen(QColor(text_col.red(), text_col.green(), text_col.blue(), 110), 1, Qt.PenStyle.DashLine)
            painter.setPen(cross_pen)
            painter.drawLine(QPointF(sx, plot.top()), QPointF(sx, plot.bottom()))

            # Highlight sample markers
            painter.setPen(QPen(bg_col, 1.8))
            painter.setBrush(dl_color)
            painter.drawEllipse(dl_pts[idx], 4.2, 4.2)
            painter.setBrush(ul_color)
            painter.drawEllipse(ul_pts[idx], 3.8, 3.8)

            # Tooltip box
            secs_ago = (n_pts - 1) - idx
            hdr = "Now" if secs_ago == 0 else f"-{secs_ago}s"
            dl_txt = f"↓ {self.monitor.format_speed(dl_hist[idx], unit_mode)}"
            ul_txt = f"↑ {self.monitor.format_speed(ul_hist[idx], unit_mode)}"

            tip_font = QFont("Segoe UI", 8)
            tip_bold = QFont("Segoe UI", 8, QFont.Weight.Bold)
            fm = QFontMetrics(tip_bold)
            tip_w = max(fm.horizontalAdvance(dl_txt), fm.horizontalAdvance(ul_txt), 76) + 20
            tip_h = 54

            tip_x = sx + 12
            if tip_x + tip_w > plot.right():
                tip_x = sx - tip_w - 12
            tip_y = plot.top() + 6

            tip_rect = QRectF(tip_x, tip_y, tip_w, tip_h)
            tip_bg = QColor(theme.get("card_bg", "#161B26"))
            tip_bg.setAlpha(242)
            painter.setBrush(tip_bg)
            painter.setPen(QPen(grid_col, 1))
            painter.drawRoundedRect(tip_rect, 6, 6)

            painter.setFont(tip_font)
            painter.setPen(muted_col)
            painter.drawText(QRectF(tip_x + 9, tip_y + 4, tip_w - 18, 14), Qt.AlignmentFlag.AlignLeft, hdr)

            painter.setFont(tip_bold)
            painter.setPen(dl_color)
            painter.drawText(QRectF(tip_x + 9, tip_y + 19, tip_w - 18, 15), Qt.AlignmentFlag.AlignLeft, dl_txt)

            painter.setPen(ul_color)
            painter.drawText(QRectF(tip_x + 9, tip_y + 35, tip_w - 18, 15), Qt.AlignmentFlag.AlignLeft, ul_txt)

        painter.end()


class DailyBarChartWidget(QWidget):
    """7-day grouped download/upload bar chart with interactive day tooltips."""

    LEFT_GUTTER = 68
    RIGHT_PAD = 14
    TOP_PAD = 14
    BOTTOM_GUTTER = 26

    def __init__(self, net_monitor, config_mgr, parent=None):
        super().__init__(parent)
        self.monitor = net_monitor
        self.config = config_mgr
        self._days_data: list[tuple[str, int, int]] = []
        self._hover_idx: int | None = None
        self.setMouseTracking(True)
        self.setMinimumHeight(185)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def refresh_data(self) -> None:
        self._days_data = self.monitor.get_recent_daily_usage(7)
        self.update()

    def _plot_rect(self) -> QRectF:
        return QRectF(
            self.LEFT_GUTTER,
            self.TOP_PAD,
            self.width() - self.LEFT_GUTTER - self.RIGHT_PAD,
            self.height() - self.TOP_PAD - self.BOTTOM_GUTTER,
        )

    def mouseMoveEvent(self, event) -> None:
        plot = self._plot_rect()
        x = event.position().x()
        y = event.position().y()
        if self._days_data and plot.left() <= x <= plot.right() and plot.top() <= y <= plot.bottom() + 20:
            slot_w = plot.width() / len(self._days_data)
            idx = int((x - plot.left()) / slot_w)
            idx = max(0, min(len(self._days_data) - 1, idx))
            if idx != self._hover_idx:
                self._hover_idx = idx
                self.update()
        elif self._hover_idx is not None:
            self._hover_idx = None
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        if self._hover_idx is not None:
            self._hover_idx = None
            self.update()
        super().leaveEvent(event)

    @staticmethod
    def _day_label(iso_date: str, is_today: bool) -> str:
        if is_today:
            return "Today"
        try:
            dt = datetime.date.fromisoformat(iso_date)
            return dt.strftime("%a")
        except ValueError:
            return iso_date[-5:]

    @staticmethod
    def _format_tooltip_date(iso_date: str, is_today: bool) -> str:
        try:
            dt = datetime.date.fromisoformat(iso_date)
            pretty = dt.strftime("%b %d")
            return f"{pretty} (Today)" if is_today else f"{pretty} ({dt.strftime('%a')})"
        except ValueError:
            return iso_date

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        w = self.width()
        h = self.height()
        if w < 140 or h < 90:
            painter.end()
            return

        theme = self.config.get_theme_colors()
        bg_col = QColor(theme.get("graph_bg", "#0A0D14"))
        grid_col = QColor(theme.get("card_border", "#1E2633"))
        muted_col = QColor(theme.get("text_secondary", "#64748B"))
        text_col = QColor(theme.get("text_primary", "#F1F5F9"))
        dl_color = QColor(theme.get("dl_color", "#00E676"))
        ul_color = QColor(theme.get("ul_color", "#FF5252"))

        painter.setBrush(bg_col)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(0, 0, w, h, 6, 6)

        plot = self._plot_rect()
        if plot.width() < 40 or plot.height() < 30:
            painter.end()
            return

        if not self._days_data:
            self._days_data = self.monitor.get_recent_daily_usage(7)

        max_bar = max((max(dl, ul) for _, dl, ul in self._days_data), default=0)
        has_data = max_bar > 0
        scale_max = max(max_bar * 1.18, 1024 * 1024)

        # Horizontal grid lines & Y-axis labels
        axis_font = QFont("Segoe UI", 8)
        painter.setFont(axis_font)
        grid_pen = QPen(grid_col, 1, Qt.PenStyle.DashLine)
        base_pen = QPen(grid_col, 1)

        for frac in (0.0, 0.5, 1.0):
            gy = plot.bottom() - frac * plot.height()
            painter.setPen(base_pen if frac == 0.0 else grid_pen)
            painter.drawLine(QPointF(plot.left(), gy), QPointF(plot.right(), gy))

            label = "0 B" if frac == 0.0 else self.monitor.format_bytes(scale_max * frac)
            painter.setPen(muted_col)
            painter.drawText(
                QRectF(4, gy - 8, self.LEFT_GUTTER - 12, 16),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                label,
            )

        n_days = len(self._days_data)
        slot_w = plot.width() / max(1, n_days)
        bar_w = max(8.0, min(20.0, (slot_w - 18.0) / 2.0))
        bar_gap = 4.0

        for i, (iso_date, dl_bytes, ul_bytes) in enumerate(self._days_data):
            is_today = i == n_days - 1
            slot_left = plot.left() + i * slot_w
            cx = slot_left + slot_w / 2.0

            # Hover column highlight
            if self._hover_idx == i:
                hl = QColor(text_col.red(), text_col.green(), text_col.blue(), 16)
                painter.setBrush(hl)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(QRectF(slot_left + 4, plot.top(), slot_w - 8, plot.height()), 5, 5)

            # Download bar (left) and Upload bar (right)
            dl_h = (dl_bytes / scale_max) * plot.height() if dl_bytes > 0 else 0.0
            ul_h = (ul_bytes / scale_max) * plot.height() if ul_bytes > 0 else 0.0
            if dl_bytes > 0:
                dl_h = max(3.0, dl_h)
            if ul_bytes > 0:
                ul_h = max(3.0, ul_h)

            dl_x = cx - bar_gap / 2.0 - bar_w
            ul_x = cx + bar_gap / 2.0

            if dl_h > 0:
                painter.setBrush(dl_color)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(QRectF(dl_x, plot.bottom() - dl_h, bar_w, dl_h), 3, 3)

            if ul_h > 0:
                painter.setBrush(ul_color)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(QRectF(ul_x, plot.bottom() - ul_h, bar_w, ul_h), 3, 3)

            # X-axis day label
            label_font = QFont("Segoe UI", 8, QFont.Weight.DemiBold if is_today else QFont.Weight.Normal)
            painter.setFont(label_font)
            painter.setPen(text_col if (is_today or self._hover_idx == i) else muted_col)
            painter.drawText(
                QRectF(slot_left, plot.bottom() + 5, slot_w, 18),
                Qt.AlignmentFlag.AlignCenter,
                self._day_label(iso_date, is_today),
            )

        if not has_data:
            painter.setFont(QFont("Segoe UI", 9))
            painter.setPen(muted_col)
            painter.drawText(plot, Qt.AlignmentFlag.AlignCenter, "No recorded traffic in the last 7 days")

        # Hover tooltip
        if self._hover_idx is not None and 0 <= self._hover_idx < n_days:
            iso_date, dl_bytes, ul_bytes = self._days_data[self._hover_idx]
            is_today = self._hover_idx == n_days - 1

            hdr = self._format_tooltip_date(iso_date, is_today)
            tot_txt = f"Total: {self.monitor.format_bytes(dl_bytes + ul_bytes)}"
            dl_txt = f"↓ {self.monitor.format_bytes(dl_bytes)}"
            ul_txt = f"↑ {self.monitor.format_bytes(ul_bytes)}"

            tip_font = QFont("Segoe UI", 8)
            tip_bold = QFont("Segoe UI", 8, QFont.Weight.Bold)
            fm = QFontMetrics(tip_bold)
            tip_w = max(
                fm.horizontalAdvance(hdr),
                fm.horizontalAdvance(tot_txt),
                fm.horizontalAdvance(dl_txt),
                fm.horizontalAdvance(ul_txt),
                110,
            ) + 20
            tip_h = 70

            cx = plot.left() + (self._hover_idx + 0.5) * slot_w
            tip_x = cx + 14
            if tip_x + tip_w > plot.right():
                tip_x = cx - tip_w - 14
            tip_x = max(plot.left() + 4, tip_x)
            tip_y = plot.top() + 6

            tip_bg = QColor(theme.get("card_bg", "#161B26"))
            tip_bg.setAlpha(244)
            painter.setBrush(tip_bg)
            painter.setPen(QPen(grid_col, 1))
            painter.drawRoundedRect(QRectF(tip_x, tip_y, tip_w, tip_h), 6, 6)

            painter.setFont(tip_font)
            painter.setPen(muted_col)
            painter.drawText(QRectF(tip_x + 10, tip_y + 5, tip_w - 20, 14), Qt.AlignmentFlag.AlignLeft, hdr)

            painter.setFont(tip_bold)
            painter.setPen(text_col)
            painter.drawText(QRectF(tip_x + 10, tip_y + 20, tip_w - 20, 15), Qt.AlignmentFlag.AlignLeft, tot_txt)

            painter.setPen(dl_color)
            painter.drawText(QRectF(tip_x + 10, tip_y + 36, tip_w - 20, 14), Qt.AlignmentFlag.AlignLeft, dl_txt)

            painter.setPen(ul_color)
            painter.drawText(QRectF(tip_x + 10, tip_y + 51, tip_w - 20, 14), Qt.AlignmentFlag.AlignLeft, ul_txt)

        painter.end()


class DashboardWindow(QMainWindow):
    def __init__(
        self,
        net_monitor,
        config_mgr,
        on_toggle_widget=None,
        on_reset_widget=None,
        on_update_widget=None,
        parent=None,
    ):
        super().__init__(parent)
        self.monitor = net_monitor
        self.config = config_mgr
        self.on_toggle_widget = on_toggle_widget
        self.on_reset_widget = on_reset_widget
        self.on_update_widget = on_update_widget

        self.setWindowTitle("DNet Meter — Dashboard")
        self.resize(800, 620)
        self.setMinimumSize(720, 560)

        icon_path = find_app_icon()
        if icon_path:
            self.setWindowIcon(QIcon(icon_path))

        self._build_ui()
        self._apply_theme()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_update_tick)
        self._timer.start(1000)

    def _apply_theme(self) -> None:
        t = self.config.get_theme_colors()
        self.setStyleSheet(f"""
            QMainWindow {{
                background-color: {t['bg']};
            }}
            QWidget {{
                color: {t['text_primary']};
                font-family: 'Segoe UI', sans-serif;
            }}
            QFrame#Card {{
                background-color: {t['card_bg']};
                border: 1px solid {t['card_border']};
                border-radius: 8px;
            }}
            QPushButton.TabBtn {{
                background-color: transparent;
                color: {t['text_secondary']};
                border: none;
                padding: 10px 18px;
                font-size: 13px;
                font-weight: 600;
                border-bottom: 2px solid transparent;
            }}
            QPushButton.TabBtn:hover {{
                color: {t['text_primary']};
            }}
            QPushButton.TabBtn[active="true"] {{
                color: {t['accent']};
                border-bottom: 2px solid {t['accent']};
            }}
            QPushButton.ActionBtn {{
                background-color: {t['card_bg']};
                color: {t['text_primary']};
                border: 1px solid {t['card_border']};
                border-radius: 6px;
                padding: 6px 14px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton.ActionBtn:hover {{
                background-color: {t.get('select_bg', '#0078D4')};
                border-color: {t['accent']};
                color: #FFFFFF;
            }}
            QComboBox, QSpinBox {{
                background-color: {t['card_bg']};
                border: 1px solid {t['card_border']};
                border-radius: 6px;
                padding: 5px 26px 5px 10px;
                color: {t['text_primary']};
                font-size: 12px;
            }}
            QSpinBox {{
                padding: 5px 8px;
            }}
            QComboBox:hover, QSpinBox:hover {{
                border-color: {t['accent']};
            }}
            QComboBox::drop-down {{
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 24px;
                border: none;
                background: transparent;
            }}
            QComboBox::down-arrow {{
                image: none;
                width: 0px;
                height: 0px;
            }}
            QComboBox QAbstractItemView {{
                background-color: {t['card_bg']};
                color: {t['text_primary']};
                border: 1px solid {t['card_border']};
                border-radius: 6px;
                selection-background-color: {t.get('select_bg', '#0078D4')};
                selection-color: #FFFFFF;
                padding: 4px;
                outline: none;
            }}
            QComboBox QAbstractItemView::item {{
                min-height: 28px;
                padding: 4px 10px;
                border-radius: 4px;
                color: {t['text_primary']};
                background-color: {t['card_bg']};
            }}
            QComboBox QAbstractItemView::item:hover {{
                background-color: {t['card_border']};
                color: #FFFFFF;
            }}
            QComboBox QAbstractItemView::item:selected,
            QComboBox QAbstractItemView::item:selected:active,
            QComboBox QAbstractItemView::item:selected:!active {{
                background-color: {t.get('select_bg', '#0078D4')};
                color: #FFFFFF;
            }}
            QScrollBar:vertical {{
                background: {t['card_bg']};
                width: 8px;
                margin: 2px;
                border-radius: 4px;
            }}
            QScrollBar::handle:vertical {{
                background: {t['card_border']};
                min-height: 24px;
                border-radius: 4px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
            QCheckBox, QRadioButton {{
                color: {t['text_primary']};
                font-size: 13px;
                spacing: 8px;
            }}
            QCheckBox::indicator {{
                width: 16px;
                height: 16px;
                border: 1.5px solid {t['card_border']};
                border-radius: 4px;
                background-color: {t['bg']};
            }}
            QCheckBox::indicator:checked {{
                background-color: {t['accent']};
                border: 1.5px solid {t['accent']};
            }}
            QRadioButton::indicator {{
                width: 14px;
                height: 14px;
                border: 1.5px solid {t['card_border']};
                border-radius: 8px;
                background-color: {t['bg']};
            }}
            QRadioButton::indicator:checked {{
                width: 8px;
                height: 8px;
                background-color: {t['text_primary']};
                border: 4.5px solid {t['accent']};
                border-radius: 8px;
            }}
            QProgressBar {{
                border: 1px solid {t['card_border']};
                border-radius: 5px;
                background-color: {t['bg']};
                height: 14px;
                text-align: center;
                font-size: 10px;
                color: {t['text_primary']};
            }}
            QProgressBar::chunk {{
                background-color: {t['accent']};
                border-radius: 4px;
            }}
        """)

        self.lbl_dl_h.setStyleSheet(f"color: {t['dl_color']}; font-size: 11px; font-weight: bold;")
        self.lbl_ul_h.setStyleSheet(f"color: {t['ul_color']}; font-size: 11px; font-weight: bold;")
        self.lbl_dl_legend.setStyleSheet(f"color: {t['dl_color']}; font-size: 11px; font-weight: bold; margin-right: 10px;")
        self.lbl_ul_legend.setStyleSheet(f"color: {t['ul_color']}; font-size: 11px; font-weight: bold;")
        self.lbl_bar_dl_legend.setStyleSheet(f"color: {t['dl_color']}; font-size: 11px; font-weight: bold; margin-right: 10px;")
        self.lbl_bar_ul_legend.setStyleSheet(f"color: {t['ul_color']}; font-size: 11px; font-weight: bold;")
        self.lbl_badge.setStyleSheet(
            f"background-color: {t['card_bg']}; color: {t['dl_color']}; "
            f"border: 1px solid {t['card_border']}; font-size: 10px; font-weight: bold; "
            "border-radius: 4px; padding: 2px 7px;"
        )
        self.lbl_about_title.setStyleSheet(f"font-size: 12px; font-weight: bold; color: {t['accent']};")

        for _, (_, lbl_dl, lbl_ul) in self.analytics_labels.items():
            lbl_dl.setStyleSheet(f"font-size: 11px; color: {t['dl_color']};")
            lbl_ul.setStyleSheet(f"font-size: 11px; color: {t['ul_color']};")

        self.graph.update()
        self.daily_chart.update()

    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(24, 16, 24, 20)
        main_layout.setSpacing(12)

        # Header
        header = QHBoxLayout()
        header.setSpacing(12)

        title_box = QVBoxLayout()
        t_row = QHBoxLayout()
        lbl_title = QLabel("DNet Meter")
        lbl_title.setStyleSheet("font-size: 18px; font-weight: bold;")
        t_row.addWidget(lbl_title)

        self.lbl_badge = QLabel("LIVE")
        t_row.addWidget(self.lbl_badge)
        t_row.addStretch()
        title_box.addLayout(t_row)

        lbl_sub = QLabel("Real-time Network Traffic & Bandwidth Monitor")
        lbl_sub.setStyleSheet("font-size: 11px; color: #8A94A6;")
        title_box.addWidget(lbl_sub)
        header.addLayout(title_box)
        header.addStretch()

        ad_layout = QHBoxLayout()
        lbl_ad = QLabel("Adapter:")
        lbl_ad.setStyleSheet("font-size: 12px; color: #94A3B8;")
        ad_layout.addWidget(lbl_ad)

        self.combo_adapter = CleanComboBox()
        self.combo_adapter.setView(QListView())
        self.combo_adapter.setFixedWidth(210)
        self._populate_adapters()
        self.combo_adapter.currentTextChanged.connect(self._on_adapter_changed)
        ad_layout.addWidget(self.combo_adapter)
        header.addLayout(ad_layout)

        main_layout.addLayout(header)

        # Tab bar
        tab_bar = QHBoxLayout()
        tab_bar.setSpacing(8)

        self.btn_tab_monitor = QPushButton("Live Monitor")
        self.btn_tab_monitor.setProperty("class", "TabBtn")
        self.btn_tab_monitor.setProperty("active", "true")
        self.btn_tab_monitor.clicked.connect(lambda: self._switch_tab(0))
        tab_bar.addWidget(self.btn_tab_monitor)

        self.btn_tab_analytics = QPushButton("Traffic Analytics")
        self.btn_tab_analytics.setProperty("class", "TabBtn")
        self.btn_tab_analytics.setProperty("active", "false")
        self.btn_tab_analytics.clicked.connect(lambda: self._switch_tab(1))
        tab_bar.addWidget(self.btn_tab_analytics)

        self.btn_tab_settings = QPushButton("Settings")
        self.btn_tab_settings.setProperty("class", "TabBtn")
        self.btn_tab_settings.setProperty("active", "false")
        self.btn_tab_settings.clicked.connect(lambda: self._switch_tab(2))
        tab_bar.addWidget(self.btn_tab_settings)

        tab_bar.addStretch()
        main_layout.addLayout(tab_bar)

        self.container_monitor = self._build_monitor_tab()
        self.container_analytics = self._build_analytics_tab()
        self.container_settings = self._build_settings_tab()

        main_layout.addWidget(self.container_monitor, 1)
        main_layout.addWidget(self.container_analytics, 1)
        main_layout.addWidget(self.container_settings, 1)

        self.container_analytics.hide()
        self.container_settings.hide()

    def _switch_tab(self, idx: int) -> None:
        self.container_monitor.setVisible(idx == 0)
        self.container_analytics.setVisible(idx == 1)
        self.container_settings.setVisible(idx == 2)

        buttons = (self.btn_tab_monitor, self.btn_tab_analytics, self.btn_tab_settings)
        for i, btn in enumerate(buttons):
            btn.setProperty("active", "true" if i == idx else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        if idx == 1:
            self._update_analytics_cards()
        elif idx == 2:
            self._sync_settings_controls()

    def _build_monitor_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.setSpacing(12)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(14)

        dl_card = QFrame()
        dl_card.setObjectName("Card")
        dl_layout = QVBoxLayout(dl_card)
        dl_layout.setContentsMargins(18, 14, 18, 14)

        self.lbl_dl_h = QLabel("↓ DOWNLOAD SPEED")
        dl_layout.addWidget(self.lbl_dl_h)

        self.lbl_cur_dl = QLabel("0.0 KB/s")
        self.lbl_cur_dl.setStyleSheet("font-size: 26px; font-weight: bold;")
        dl_layout.addWidget(self.lbl_cur_dl)

        self.lbl_sub_dl = QLabel("Avg: 0.0 KB/s  |  Peak: 0.0 KB/s  |  Session: 0 B")
        self.lbl_sub_dl.setStyleSheet("font-size: 11px; color: #8A94A6;")
        dl_layout.addWidget(self.lbl_sub_dl)
        cards_row.addWidget(dl_card, 1)

        ul_card = QFrame()
        ul_card.setObjectName("Card")
        ul_layout = QVBoxLayout(ul_card)
        ul_layout.setContentsMargins(18, 14, 18, 14)

        self.lbl_ul_h = QLabel("↑ UPLOAD SPEED")
        ul_layout.addWidget(self.lbl_ul_h)

        self.lbl_cur_ul = QLabel("0.0 KB/s")
        self.lbl_cur_ul.setStyleSheet("font-size: 26px; font-weight: bold;")
        ul_layout.addWidget(self.lbl_cur_ul)

        self.lbl_sub_ul = QLabel("Avg: 0.0 KB/s  |  Peak: 0.0 KB/s  |  Session: 0 B")
        self.lbl_sub_ul.setStyleSheet("font-size: 11px; color: #8A94A6;")
        ul_layout.addWidget(self.lbl_sub_ul)
        cards_row.addWidget(ul_card, 1)

        layout.addLayout(cards_row)

        graph_card = QFrame()
        graph_card.setObjectName("Card")
        graph_layout = QVBoxLayout(graph_card)
        graph_layout.setContentsMargins(14, 10, 14, 12)
        graph_layout.setSpacing(8)

        gh = QHBoxLayout()
        lbl_gh = QLabel("TRAFFIC HISTORY (LAST 60 SECONDS — HOVER TO INSPECT)")
        lbl_gh.setStyleSheet("font-size: 10px; font-weight: bold; color: #8A94A6;")
        gh.addWidget(lbl_gh)
        gh.addStretch()

        self.lbl_dl_legend = QLabel("— Download")
        self.lbl_ul_legend = QLabel("-- Upload")
        gh.addWidget(self.lbl_dl_legend)
        gh.addWidget(self.lbl_ul_legend)
        graph_layout.addLayout(gh)

        self.graph = WaveformGraphWidget(self.monitor, self.config)
        graph_layout.addWidget(self.graph, 1)

        layout.addWidget(graph_card, 1)
        return w

    def _build_analytics_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.setSpacing(12)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(10)

        self.analytics_labels = {}
        periods = [
            ("Today", "#00E676"),
            ("Yesterday", "#00B0FF"),
            ("This Month", "#FFD600"),
            ("All-Time", "#B388FF"),
        ]

        for name, color in periods:
            card = QFrame()
            card.setObjectName("Card")
            c_layout = QVBoxLayout(card)
            c_layout.setContentsMargins(14, 10, 14, 10)
            c_layout.setSpacing(3)

            title = QLabel(name)
            title.setStyleSheet(f"color: {color}; font-size: 11px; font-weight: bold;")
            c_layout.addWidget(title)

            lbl_tot = QLabel("0 B")
            lbl_tot.setStyleSheet("font-size: 18px; font-weight: bold;")
            c_layout.addWidget(lbl_tot)

            lbl_dl = QLabel("↓ 0 B")
            c_layout.addWidget(lbl_dl)

            lbl_ul = QLabel("↑ 0 B")
            c_layout.addWidget(lbl_ul)

            self.analytics_labels[name] = (lbl_tot, lbl_dl, lbl_ul)
            cards_row.addWidget(card, 1)

        layout.addLayout(cards_row)

        # Monthly quota bar (shown when user configures a non-zero monthly limit)
        self.quota_card = QFrame()
        self.quota_card.setObjectName("Card")
        q_layout = QVBoxLayout(self.quota_card)
        q_layout.setContentsMargins(16, 8, 16, 10)
        q_layout.setSpacing(5)

        self.lbl_quota = QLabel("Monthly Quota")
        self.lbl_quota.setStyleSheet("font-size: 12px; font-weight: 600;")
        q_layout.addWidget(self.lbl_quota)

        self.quota_bar = QProgressBar()
        self.quota_bar.setRange(0, 100)
        q_layout.addWidget(self.quota_bar)
        layout.addWidget(self.quota_card)
        self.quota_card.hide()

        # Last 7-day grouped bar chart card
        chart_card = QFrame()
        chart_card.setObjectName("Card")
        ch_layout = QVBoxLayout(chart_card)
        ch_layout.setContentsMargins(14, 10, 14, 12)
        ch_layout.setSpacing(8)

        ch_hdr = QHBoxLayout()
        lbl_ch = QLabel("DAILY USAGE (LAST 7 DAYS — HOVER FOR DETAILS)")
        lbl_ch.setStyleSheet("font-size: 10px; font-weight: bold; color: #8A94A6;")
        ch_hdr.addWidget(lbl_ch)
        ch_hdr.addStretch()

        self.lbl_bar_dl_legend = QLabel("■ Download")
        self.lbl_bar_ul_legend = QLabel("■ Upload")
        ch_hdr.addWidget(self.lbl_bar_dl_legend)
        ch_hdr.addWidget(self.lbl_bar_ul_legend)
        ch_layout.addLayout(ch_hdr)

        self.daily_chart = DailyBarChartWidget(self.monitor, self.config)
        ch_layout.addWidget(self.daily_chart, 1)
        layout.addWidget(chart_card, 1)

        btn_box = QHBoxLayout()
        btn_box.addStretch()
        btn_reset = QPushButton("Reset Today's Stats")
        btn_reset.setProperty("class", "ActionBtn")
        btn_reset.clicked.connect(self._reset_today_stats)
        btn_box.addWidget(btn_reset)
        layout.addLayout(btn_box)

        return w

    def _update_analytics_cards(self) -> None:
        try:
            stats = self.monitor.get_traffic_summary()
            for name, (l_tot, l_dl, l_ul) in self.analytics_labels.items():
                data = stats.get(name, {"dl": 0, "ul": 0})
                dl = data.get("dl", 0)
                ul = data.get("ul", 0)
                tot = dl + ul
                l_tot.setText(self.monitor.format_bytes(tot))
                l_dl.setText(f"↓ {self.monitor.format_bytes(dl)}")
                l_ul.setText(f"↑ {self.monitor.format_bytes(ul)}")

            quota_gb = int(self.config.get("monthly_quota_gb", 0) or 0)
            if quota_gb > 0:
                month_data = stats.get("This Month", {"dl": 0, "ul": 0})
                month_bytes = month_data["dl"] + month_data["ul"]
                quota_bytes = quota_gb * (1024 ** 3)
                pct = min(100, int(round((month_bytes / quota_bytes) * 100)))
                self.lbl_quota.setText(
                    f"Monthly Quota: {self.monitor.format_bytes(month_bytes)} / {quota_gb} GB ({pct}%)"
                )
                self.quota_bar.setValue(pct)
                self.quota_card.show()
            else:
                self.quota_card.hide()

            self.daily_chart.refresh_data()
        except Exception:
            pass

    def _reset_today_stats(self) -> None:
        self.monitor.reset_today_usage()
        self._update_analytics_cards()

    def _build_settings_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(10, 10, 10, 0)
        layout.setSpacing(12)

        row_tb = QHBoxLayout()
        self.cb_show_taskbar = CleanCheckBox("Show speed meter docked on taskbar")
        self.cb_show_taskbar.toggled.connect(self._on_toggle_taskbar)
        row_tb.addWidget(self.cb_show_taskbar)
        row_tb.addStretch()

        btn_snap = QPushButton("Dock / Reset Position")
        btn_snap.setProperty("class", "ActionBtn")
        btn_snap.clicked.connect(self._on_snap_position)
        row_tb.addWidget(btn_snap)
        layout.addLayout(row_tb)

        self.cb_startup = CleanCheckBox("Start DNet Meter automatically with Windows")
        self.cb_startup.toggled.connect(self._on_toggle_startup)
        layout.addWidget(self.cb_startup)

        u_box = QHBoxLayout()
        u_box.addWidget(QLabel("Speed Unit:"))
        self.rb_bytes = QRadioButton("Bytes (KB/s, MB/s)")
        self.rb_bits = QRadioButton("Bits (kbps, Mbps)")
        self.rb_bytes.toggled.connect(self._on_unit_bytes)
        self.rb_bits.toggled.connect(self._on_unit_bits)
        u_box.addWidget(self.rb_bytes)
        u_box.addWidget(self.rb_bits)
        u_box.addStretch()
        layout.addLayout(u_box)

        appearance_row = QHBoxLayout()
        appearance_row.addWidget(QLabel("Theme:"))
        self.combo_theme = CleanComboBox()
        self.combo_theme.setView(QListView())
        self.combo_theme.setFixedWidth(160)
        for theme_name in THEMES:
            self.combo_theme.addItem(theme_name)
        self.combo_theme.currentTextChanged.connect(self._on_theme_changed)
        appearance_row.addWidget(self.combo_theme)

        appearance_row.addSpacing(20)
        appearance_row.addWidget(QLabel("Monthly Quota (GB):"))
        self.spin_quota = QSpinBox()
        self.spin_quota.setRange(0, 10000)
        self.spin_quota.setSpecialValueText("Off")
        self.spin_quota.setFixedWidth(90)
        self.spin_quota.valueChanged.connect(self._on_quota_changed)
        appearance_row.addWidget(self.spin_quota)
        appearance_row.addStretch()
        layout.addLayout(appearance_row)

        self.cb_trans = CleanCheckBox("Transparent taskbar background")
        self.cb_trans.toggled.connect(self._on_toggle_transparent)
        layout.addWidget(self.cb_trans)

        self.cb_mono = CleanCheckBox("Monochrome arrows (single-color instead of green/red)")
        self.cb_mono.toggled.connect(self._on_toggle_monochrome)
        layout.addWidget(self.cb_mono)

        self.cb_fullscreen = CleanCheckBox("Auto-hide widget during fullscreen apps, videos, and games")
        self.cb_fullscreen.toggled.connect(self._on_toggle_fullscreen)
        layout.addWidget(self.cb_fullscreen)

        about = QFrame()
        about.setObjectName("Card")
        a_layout = QVBoxLayout(about)
        a_layout.setContentsMargins(14, 12, 14, 12)

        self.lbl_about_title = QLabel("DNet Meter v2.6")
        a_layout.addWidget(self.lbl_about_title)

        lbl_ab_d = QLabel(
            "Lightweight Windows 10/11 network speed monitor built with PyQt6, psutil, and Win32 taskbar docking.\n"
            "Runs locally with no telemetry or background cloud calls."
        )
        lbl_ab_d.setStyleSheet("font-size: 11px; color: #94A3B8;")
        a_layout.addWidget(lbl_ab_d)

        layout.addWidget(about)
        layout.addStretch()

        self._sync_settings_controls()
        return w

    def _sync_settings_controls(self) -> None:
        """Refresh UI controls from config so changes made via context menu stay in sync."""
        widgets = (
            self.cb_show_taskbar,
            self.cb_startup,
            self.rb_bytes,
            self.rb_bits,
            self.combo_theme,
            self.spin_quota,
            self.cb_trans,
            self.cb_mono,
            self.cb_fullscreen,
        )
        for widget in widgets:
            widget.blockSignals(True)

        self.cb_show_taskbar.setChecked(self.config.get("show_taskbar_widget", True))
        self.cb_startup.setChecked(self.config.get("run_on_startup", False))

        if self.config.get("unit_mode", "bytes") == "bytes":
            self.rb_bytes.setChecked(True)
        else:
            self.rb_bits.setChecked(True)

        theme_idx = self.combo_theme.findText(self.config.get("theme", "Dark Glass"))
        if theme_idx >= 0:
            self.combo_theme.setCurrentIndex(theme_idx)

        self.spin_quota.setValue(int(self.config.get("monthly_quota_gb", 0) or 0))
        self.cb_trans.setChecked(self.config.get("transparent_bg", True))
        self.cb_mono.setChecked(self.config.get("monochrome_text", False))
        self.cb_fullscreen.setChecked(self.config.get("hide_on_fullscreen", True))

        for widget in widgets:
            widget.blockSignals(False)

    def _on_toggle_taskbar(self, checked: bool) -> None:
        self.config.set("show_taskbar_widget", checked)
        if self.on_toggle_widget:
            self.on_toggle_widget(checked)

    def _on_snap_position(self) -> None:
        self.config.set("docked_to_taskbar", True)
        self.config.set("widget_x", -1)
        self.config.set("widget_y", -1)
        if self.on_reset_widget:
            self.on_reset_widget()

    def _on_toggle_startup(self, checked: bool) -> None:
        self.config.set_startup(checked)

    def _on_unit_bytes(self, checked: bool) -> None:
        if checked:
            self.config.set("unit_mode", "bytes")
            if self.on_update_widget:
                self.on_update_widget()

    def _on_unit_bits(self, checked: bool) -> None:
        if checked:
            self.config.set("unit_mode", "bits")
            if self.on_update_widget:
                self.on_update_widget()

    def _on_theme_changed(self, theme_name: str) -> None:
        if theme_name in THEMES:
            self.config.set("theme", theme_name)
            self._apply_theme()
            if self.on_update_widget:
                self.on_update_widget()

    def _on_quota_changed(self, value: int) -> None:
        self.config.set("monthly_quota_gb", int(value))
        self._update_analytics_cards()

    def _on_toggle_transparent(self, checked: bool) -> None:
        self.config.set("transparent_bg", checked)
        if self.on_update_widget:
            self.on_update_widget()

    def _on_toggle_monochrome(self, checked: bool) -> None:
        self.config.set("monochrome_text", checked)
        if self.on_update_widget:
            self.on_update_widget()

    def _on_toggle_fullscreen(self, checked: bool) -> None:
        self.config.set("hide_on_fullscreen", checked)
        if self.on_update_widget:
            self.on_update_widget()

    def _populate_adapters(self) -> None:
        self.combo_adapter.blockSignals(True)
        self.combo_adapter.clear()
        for name in self.monitor.get_adapters():
            self.combo_adapter.addItem(name)

        saved = self.config.get("selected_adapter", "All Networks")
        idx = self.combo_adapter.findText(saved)
        self.combo_adapter.setCurrentIndex(idx if idx >= 0 else 0)
        self.combo_adapter.blockSignals(False)

    def _on_adapter_changed(self, adapter_name: str) -> None:
        if adapter_name:
            self.config.set("selected_adapter", adapter_name)
            self.monitor.set_adapter(adapter_name)

    def _refresh_live_metrics(self) -> None:
        snap = self.monitor.get_snapshot()
        unit = self.config.get("unit_mode", "bytes")

        self.lbl_cur_dl.setText(self.monitor.format_speed(snap.download_speed, unit))
        self.lbl_cur_ul.setText(self.monitor.format_speed(snap.upload_speed, unit))

        avg_dl = self.monitor.format_speed(snap.avg_download, unit)
        avg_ul = self.monitor.format_speed(snap.avg_upload, unit)
        pk_dl = self.monitor.format_speed(snap.peak_download, unit)
        pk_ul = self.monitor.format_speed(snap.peak_upload, unit)
        s_dl = self.monitor.format_bytes(snap.session_download)
        s_ul = self.monitor.format_bytes(snap.session_upload)

        self.lbl_sub_dl.setText(f"Avg: {avg_dl}  |  Peak: {pk_dl}  |  Session: {s_dl}")
        self.lbl_sub_ul.setText(f"Avg: {avg_ul}  |  Peak: {pk_ul}  |  Session: {s_ul}")
        self.graph.update()

    def _on_update_tick(self) -> None:
        if not self.isVisible():
            return
        self._refresh_live_metrics()
        if self.container_analytics.isVisible():
            self._update_analytics_cards()

    def show_dashboard(self) -> None:
        self._populate_adapters()
        self._sync_settings_controls()
        self._apply_theme()
        self._refresh_live_metrics()
        self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event) -> None:
        event.accept()
