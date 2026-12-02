"""User configuration persistence and Windows startup registry integration."""

import json
import os
import sys
import winreg

from paths import get_app_dir, get_data_dir

REG_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_NAME = "DNetMeter"
CONFIG_FILE = os.path.join(get_data_dir(), "config.json")

DEFAULT_CONFIG: dict = {
    "show_taskbar_widget": True,
    "docked_to_taskbar": True,
    "widget_x": -1,
    "widget_y": -1,
    "lock_position": False,
    "unit_mode": "bytes",       # "bytes" (KB/s, MB/s) or "bits" (kbps, Mbps)
    "transparent_bg": True,
    "monochrome_text": False,
    "theme": "Dark Glass",
    "selected_adapter": "All Networks",
    "run_on_startup": False,
    "monthly_quota_gb": 0,      # 0 disables quota tracking
    "hide_on_fullscreen": True,
}

THEMES: dict[str, dict[str, str]] = {
    "Dark Glass": {
        "bg": "#0E121A",
        "card_bg": "#161B26",
        "card_border": "#232B3B",
        "graph_bg": "#0A0D14",
        "text_primary": "#F1F5F9",
        "text_secondary": "#8A94A6",
        "dl_color": "#00E676",
        "ul_color": "#FF5252",
        "accent": "#00B0FF",
        "select_bg": "#0078D4",
    },
    "Midnight Blue": {
        "bg": "#0B1120",
        "card_bg": "#131C31",
        "card_border": "#1E2C4B",
        "graph_bg": "#080D1A",
        "text_primary": "#F1F5F9",
        "text_secondary": "#94A3B8",
        "dl_color": "#38BDF8",
        "ul_color": "#F472B6",
        "accent": "#6366F1",
        "select_bg": "#4F46E5",
    },
    "AMOLED Black": {
        "bg": "#000000",
        "card_bg": "#0C0C0E",
        "card_border": "#222226",
        "graph_bg": "#050507",
        "text_primary": "#FFFFFF",
        "text_secondary": "#888888",
        "dl_color": "#10B981",
        "ul_color": "#EF4444",
        "accent": "#3B82F6",
        "select_bg": "#2563EB",
    },
    "Cyberpunk": {
        "bg": "#0D0221",
        "card_bg": "#19053B",
        "card_border": "#3A1175",
        "graph_bg": "#080116",
        "text_primary": "#E0FAFF",
        "text_secondary": "#C084FC",
        "dl_color": "#00FF66",
        "ul_color": "#FF2A6D",
        "accent": "#FFE600",
        "select_bg": "#6D28D9",
    },
}


class ConfigManager:
    def __init__(self, filepath: str = CONFIG_FILE, sync_registry: bool = True):
        self.filepath = filepath
        self._sync_registry = sync_registry
        self.config = dict(DEFAULT_CONFIG)
        self.load()

    def load(self) -> None:
        if os.path.exists(self.filepath):
            try:
                with open(self.filepath, "r", encoding="utf-8") as fh:
                    saved = json.load(fh)
                if isinstance(saved, dict):
                    self.config.update(saved)
            except (OSError, json.JSONDecodeError):
                pass
        if self._sync_registry:
            self._sync_startup_from_registry()

    def save(self) -> None:
        parent = os.path.dirname(self.filepath)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp_path = f"{self.filepath}.tmp"
        try:
            with open(tmp_path, "w", encoding="utf-8") as fh:
                json.dump(self.config, fh, indent=2)
            os.replace(tmp_path, self.filepath)
        except OSError:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

    def get(self, key: str, default=None):
        return self.config.get(key, default)

    def set(self, key: str, value) -> None:
        self.config[key] = value
        self.save()

    def get_theme_colors(self) -> dict[str, str]:
        theme_name = self.config.get("theme", "Dark Glass")
        return THEMES.get(theme_name, THEMES["Dark Glass"])

    def _sync_startup_from_registry(self) -> None:
        """Align run_on_startup with the actual HKCU Run registry state."""
        found = False
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, REG_RUN_KEY, 0, winreg.KEY_READ
            ) as key:
                try:
                    val, _ = winreg.QueryValueEx(key, APP_NAME)
                    found = bool(val)
                except FileNotFoundError:
                    found = False
        except OSError:
            return
        self.config["run_on_startup"] = found

    def set_startup(self, enable: bool) -> bool:
        """Add or remove the HKCU Run entry and persist the preference."""
        self.config["run_on_startup"] = bool(enable)
        self.save()
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, REG_RUN_KEY, 0, winreg.KEY_SET_VALUE
            ) as key:
                if enable:
                    winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, self._build_launch_command())
                else:
                    try:
                        winreg.DeleteValue(key, APP_NAME)
                    except FileNotFoundError:
                        pass
            return True
        except OSError:
            return False

    @staticmethod
    def _build_launch_command() -> str:
        if getattr(sys, "frozen", False):
            return f'"{sys.executable}"'
        main_py = os.path.join(get_app_dir(), "main.py")
        pythonw = sys.executable.replace("python.exe", "pythonw.exe")
        interpreter = pythonw if os.path.exists(pythonw) else sys.executable
        return f'"{interpreter}" "{main_py}"'
