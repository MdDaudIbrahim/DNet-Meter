"""Win32 helpers for docking onto the Windows taskbar without overlapping items."""

from dataclasses import dataclass
import ctypes
from ctypes import wintypes
import winreg


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", wintypes.DWORD),
    ]


_user32 = ctypes.windll.user32

_user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
_user32.FindWindowW.restype = ctypes.c_void_p

_user32.FindWindowExW.argtypes = [
    ctypes.c_void_p, ctypes.c_void_p, wintypes.LPCWSTR, wintypes.LPCWSTR
]
_user32.FindWindowExW.restype = ctypes.c_void_p

_user32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(RECT)]
_user32.GetWindowRect.restype = ctypes.c_int

_user32.MoveWindow.argtypes = [
    ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_bool
]
_user32.MoveWindow.restype = ctypes.c_int

_user32.SetWindowPos.argtypes = [
    ctypes.c_void_p, ctypes.c_void_p,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    ctypes.c_uint,
]
_user32.SetWindowPos.restype = ctypes.c_int

_user32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
_user32.GetWindowLongW.restype = ctypes.c_long

_user32.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
_user32.SetWindowLongW.restype = ctypes.c_long

_user32.IsWindow.argtypes = [ctypes.c_void_p]
_user32.IsWindow.restype = ctypes.c_int

_user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
_user32.IsWindowVisible.restype = ctypes.c_int

_user32.GetForegroundWindow.argtypes = []
_user32.GetForegroundWindow.restype = ctypes.c_void_p

_user32.GetClassNameW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR, ctypes.c_int]
_user32.GetClassNameW.restype = ctypes.c_int

_user32.MonitorFromWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
_user32.MonitorFromWindow.restype = ctypes.c_void_p

_user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(MONITORINFO)]
_user32.GetMonitorInfoW.restype = ctypes.c_int


GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_TOPMOST = 0x00000008
WS_EX_NOACTIVATE = 0x08000000
HWND_TOPMOST = ctypes.c_void_p(-1)

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040

MONITOR_DEFAULTTONEAREST = 2

_SHELL_CLASSES = frozenset({
    "Progman",
    "WorkerW",
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
})

# Minimum width (in physical px) left for running taskbar buttons so we never crush them.
MIN_TASKLIST_PX = 140


@dataclass(frozen=True)
class DockPlacement:
    """Target placement in physical screen pixels."""
    x: int
    y: int
    taskbar_hidden: bool = False
    reserved_space: bool = False


def apply_overlay_styles(hwnd: int) -> None:
    """Mark a window as a non-activating topmost tool window."""
    if not hwnd:
        return
    try:
        current = _user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        flags = current | WS_EX_NOACTIVATE | WS_EX_TOPMOST | WS_EX_TOOLWINDOW
        _user32.SetWindowLongW(hwnd, GWL_EXSTYLE, flags)
    except Exception:
        pass


def keep_window_topmost(hwnd: int) -> None:
    """Re-assert topmost Z-order without taking input focus."""
    if not hwnd:
        return
    try:
        _user32.SetWindowPos(
            hwnd,
            HWND_TOPMOST,
            0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW,
        )
    except Exception:
        pass


def is_light_taskbar() -> bool:
    """Check whether Windows is currently using the light taskbar theme."""
    try:
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, "SystemUsesLightTheme")
            return int(val) == 1
    except OSError:
        return False


def is_fullscreen_on_same_monitor(widget_hwnd: int) -> bool:
    """Return True when a foreground app covers the entire monitor hosting the widget."""
    try:
        fg = _user32.GetForegroundWindow()
        if not fg or not _user32.IsWindow(fg):
            return False
        if widget_hwnd and int(fg) == int(widget_hwnd):
            return False

        buf = ctypes.create_unicode_buffer(256)
        _user32.GetClassNameW(fg, buf, 256)
        if buf.value in _SHELL_CLASSES:
            return False

        fg_mon = _user32.MonitorFromWindow(fg, MONITOR_DEFAULTTONEAREST)
        if not fg_mon:
            return False

        if widget_hwnd:
            widget_mon = _user32.MonitorFromWindow(widget_hwnd, MONITOR_DEFAULTTONEAREST)
            if widget_mon and int(fg_mon) != int(widget_mon):
                return False

        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if not _user32.GetMonitorInfoW(fg_mon, ctypes.byref(mi)):
            return False

        rc = RECT()
        if not _user32.GetWindowRect(fg, ctypes.byref(rc)):
            return False

        mon = mi.rcMonitor
        # Skip if taskbar is auto-hidden and this is only a standard window;
        # true fullscreen covers all four edges of the monitor.
        return (
            rc.left <= mon.left + 2
            and rc.top <= mon.top + 2
            and rc.right >= mon.right - 2
            and rc.bottom >= mon.bottom - 2
        )
    except Exception:
        return False


def compute_horizontal_slot(
    rebar_left: int,
    rebar_right: int,
    mstask_left: int,
    mstask_right: int,
    widget_w: int,
    pad_left: int = 6,
    pad_right: int = 6,
    min_tasklist_px: int = MIN_TASKLIST_PX,
) -> tuple[int, int | None]:
    """Calculate widget X and target MSTaskSwWClass width to prevent taskbar overlap.

    Returns (widget_x, target_mstask_width). If target_mstask_width is None,
    there isn't enough room to safely shrink the task list without crushing icons.
    """
    slot_w = widget_w + pad_left + pad_right
    avail_for_tasklist = rebar_right - mstask_left
    widget_x = rebar_right - widget_w - pad_right

    if avail_for_tasklist - slot_w >= min_tasklist_px:
        target_w = avail_for_tasklist - slot_w
        return widget_x, target_w

    return max(rebar_left + 4, widget_x), None


class TaskbarDocker:
    """Manages taskbar geometry lookup and space reservation on Windows 10/11.

    On Windows 10, running application buttons live inside:
      Shell_TrayWnd -> ReBarWindow32 -> MSTaskSwWClass -> MSTaskListWClass
    By shrinking MSTaskSwWClass by the widget's width at the right edge of
    ReBarWindow32, Windows stops drawing app buttons before our widget and
    keeps both app buttons and system tray icons from overlapping the readout.
    On Windows 11 (XAML taskbar), MSTaskSwWClass is absent and we fall back to
    docking cleanly beside TrayNotifyWnd.
    """

    def __init__(self) -> None:
        self._space_reserved = False
        self._last_mstask_hwnd: int | None = None

    def _get_rect(self, hwnd: int | None) -> RECT | None:
        if not hwnd or not _user32.IsWindow(hwnd):
            return None
        rc = RECT()
        if not _user32.GetWindowRect(hwnd, ctypes.byref(rc)):
            return None
        return rc

    def _is_taskbar_autohidden(self, taskbar_hwnd: int, tb_rect: RECT) -> bool:
        if not _user32.IsWindowVisible(taskbar_hwnd):
            return True
        hmon = _user32.MonitorFromWindow(taskbar_hwnd, MONITOR_DEFAULTTONEAREST)
        if not hmon:
            return False
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if not _user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            return False

        mon = mi.rcMonitor
        # Horizontal taskbar slid off bottom or top edge
        if tb_rect.width >= tb_rect.height:
            if tb_rect.top >= mon.bottom - 4 or tb_rect.bottom <= mon.top + 4:
                return True
        else:
            if tb_rect.left >= mon.right - 4 or tb_rect.right <= mon.left + 4:
                return True
        return False

    def dock(self, widget_phys_w: int, widget_phys_h: int, dpr: float = 1.0) -> DockPlacement | None:
        """Compute physical dock coordinates and reserve taskbar space when supported."""
        taskbar = _user32.FindWindowW("Shell_TrayWnd", None)
        tb_rect = self._get_rect(taskbar)
        if not taskbar or tb_rect is None or tb_rect.width <= 0 or tb_rect.height <= 0:
            return None

        if self._is_taskbar_autohidden(taskbar, tb_rect):
            return DockPlacement(x=tb_rect.left, y=tb_rect.top, taskbar_hidden=True)

        pad = max(4, int(round(6 * dpr)))
        is_horizontal = tb_rect.width >= tb_rect.height

        if not is_horizontal:
            # Vertical taskbar (left/right edge): place above TrayNotifyWnd
            notify = _user32.FindWindowExW(taskbar, None, "TrayNotifyWnd", None)
            n_rect = self._get_rect(notify)
            x = tb_rect.left + max(0, (tb_rect.width - widget_phys_w) // 2)
            if n_rect and n_rect.top > tb_rect.top + widget_phys_h:
                y = n_rect.top - widget_phys_h - pad
            else:
                y = tb_rect.bottom - widget_phys_h - int(round(120 * dpr))
            return DockPlacement(x=x, y=y)

        y = tb_rect.top + max(0, (tb_rect.height - widget_phys_h) // 2)

        # Windows 10 path: anchor to ReBarWindow32 right edge (bounded by TrayNotifyWnd)
        # and reserve space in MSTaskSwWClass so running app buttons stop before our widget.
        rebar = _user32.FindWindowExW(taskbar, None, "ReBarWindow32", None)
        rebar_rect = self._get_rect(rebar)
        mstask = _user32.FindWindowExW(rebar, None, "MSTaskSwWClass", None) if rebar else None
        ms_rect = self._get_rect(mstask)
        notify = _user32.FindWindowExW(taskbar, None, "TrayNotifyWnd", None)
        n_rect = self._get_rect(notify)

        if (
            rebar_rect is not None
            and ms_rect is not None
            and rebar_rect.width > widget_phys_w + pad * 2
            and ms_rect.height > 0
        ):
            right_bound = rebar_rect.right
            if n_rect is not None and rebar_rect.left < n_rect.left < right_bound:
                right_bound = n_rect.left

            min_list = int(round(MIN_TASKLIST_PX * dpr))
            widget_x, target_w = compute_horizontal_slot(
                rebar_left=rebar_rect.left,
                rebar_right=right_bound,
                mstask_left=ms_rect.left,
                mstask_right=ms_rect.right,
                widget_w=widget_phys_w,
                pad_left=pad,
                pad_right=pad,
                min_tasklist_px=min_list,
            )

            reserved = False
            if target_w is not None:
                if abs(ms_rect.width - target_w) > 2:
                    rel_x = ms_rect.left - rebar_rect.left
                    rel_y = ms_rect.top - rebar_rect.top
                    _user32.MoveWindow(mstask, rel_x, rel_y, target_w, ms_rect.height, True)
                self._space_reserved = True
                self._last_mstask_hwnd = int(mstask)
                reserved = True

            return DockPlacement(x=widget_x, y=y, reserved_space=reserved)

        # Windows 11 / fallback path: dock directly to the left of TrayNotifyWnd
        if n_rect and tb_rect.left + widget_phys_w < n_rect.left < tb_rect.right:
            x = n_rect.left - widget_phys_w - pad
            return DockPlacement(x=x, y=y)

        x = tb_rect.right - widget_phys_w - int(round(250 * dpr))
        return DockPlacement(x=x, y=y)

    def release_space(self) -> None:
        """Restore MSTaskSwWClass back to the full ReBarWindow32 width."""
        if not self._space_reserved:
            return
        try:
            taskbar = _user32.FindWindowW("Shell_TrayWnd", None)
            rebar = _user32.FindWindowExW(taskbar, None, "ReBarWindow32", None) if taskbar else None
            mstask = _user32.FindWindowExW(rebar, None, "MSTaskSwWClass", None) if rebar else None
            rebar_rect = self._get_rect(rebar)
            ms_rect = self._get_rect(mstask)
            if rebar_rect is not None and ms_rect is not None:
                full_w = rebar_rect.right - ms_rect.left
                if full_w > 0 and ms_rect.width != full_w:
                    rel_x = ms_rect.left - rebar_rect.left
                    rel_y = ms_rect.top - rebar_rect.top
                    _user32.MoveWindow(mstask, rel_x, rel_y, full_w, ms_rect.height, True)
        except Exception:
            pass
        finally:
            self._space_reserved = False
            self._last_mstask_hwnd = None
