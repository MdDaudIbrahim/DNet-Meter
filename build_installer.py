"""Build standalone DNet_Meter_Setup.exe bundling dist/DNetMeter.exe."""

import os
import subprocess
import sys


def build_setup() -> int:
    payload_exe = os.path.abspath("dist/DNetMeter.exe")
    if not os.path.exists(payload_exe):
        print("dist/DNetMeter.exe not found. Run build_exe.py first.")
        return 1

    cmd = [
        sys.executable,
        "-m", "PyInstaller",
        "--name=DNet_Meter_Setup",
        "--noconsole",
        "--onefile",
        "--clean",
        f"--add-data={payload_exe};.",
    ]

    if os.path.exists("app_icon.ico"):
        cmd.append("--icon=app_icon.ico")
        cmd.append("--add-data=app_icon.ico;.")

    if os.path.exists(os.path.join("assets", "icon.png")):
        cmd.append("--add-data=assets/icon.png;assets")

    cmd.append("installer_gui.py")

    print("Running:", " ".join(cmd))
    res = subprocess.run(cmd)
    if res.returncode == 0:
        print("Built:", os.path.abspath("dist/DNet_Meter_Setup.exe"))
    else:
        print("Setup build failed with exit code:", res.returncode)
    return res.returncode


if __name__ == "__main__":
    sys.exit(build_setup())
