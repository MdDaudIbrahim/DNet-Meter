import os
import sys


APP_DIR_NAME = "DNetMeter"


def get_app_dir() -> str:
    """Return the directory containing the executable (frozen) or source files."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def get_data_dir() -> str:
    """Return a writable directory for config and usage logs.

    Prefers the application directory so portable builds keep their state next
    to the executable, falling back to %APPDATA%\\DNetMeter when installed in a
    read-only location such as Program Files.
    """
    app_dir = get_app_dir()
    if _is_writable_dir(app_dir):
        return app_dir

    appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
    fallback = os.path.join(appdata, APP_DIR_NAME)
    os.makedirs(fallback, exist_ok=True)
    return fallback


def get_resource_path(relative_path: str) -> str:
    """Resolve bundled asset paths for both PyInstaller and source runs."""
    base = getattr(sys, "_MEIPASS", None) or get_app_dir()
    candidate = os.path.join(base, relative_path)
    if os.path.exists(candidate):
        return candidate
    return os.path.join(get_app_dir(), relative_path)


def find_app_icon() -> str | None:
    """Return the first available icon asset path, or None."""
    for name in (
        "app_icon.ico",
        "dnetmeter_icon.ico",
        "app_icon.png",
        "dnetmeter_icon.png",
        os.path.join("assets", "icon.png"),
    ):
        path = get_resource_path(name)
        if os.path.exists(path):
            return path
    return None


def _is_writable_dir(path: str) -> bool:
    if not os.path.isdir(path):
        return False
    probe = os.path.join(path, ".dnet_write_test")
    try:
        with open(probe, "w", encoding="utf-8") as fh:
            fh.write("")
        os.remove(probe)
        return True
    except OSError:
        return False
