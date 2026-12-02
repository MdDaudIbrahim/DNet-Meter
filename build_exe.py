"""Build standalone DNetMeter.exe via PyInstaller."""

import os
import subprocess
import sys


def build() -> int:
    cmd = [
        sys.executable,
        "-m", "PyInstaller",
        "--name=DNetMeter",
        "--noconsole",
        "--onefile",
        "--clean",
    ]

    if os.path.exists("app_icon.ico"):
        cmd.append("--icon=app_icon.ico")
        cmd.append("--add-data=app_icon.ico;.")

    if os.path.exists(os.path.join("assets", "icon.png")):
        cmd.append("--add-data=assets/icon.png;assets")

    cmd.append("main.py")

    print("Running:", " ".join(cmd))
    res = subprocess.run(cmd)
    if res.returncode == 0:
        print("Built:", os.path.abspath("dist/DNetMeter.exe"))
    else:
        print("Build failed with exit code:", res.returncode)
    return res.returncode


if __name__ == "__main__":
    sys.exit(build())
