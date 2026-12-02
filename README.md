<p align="center">
  <img src="assets/icon.png" width="112" height="112" alt="DNet Meter icon" />
</p>

<h1 align="center">DNet Meter</h1>

<p align="center">
  A lightweight Windows 10/11 taskbar network speed monitor and traffic tracker built with Python, PyQt6, psutil, and Win32 APIs.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Platform-Windows%2010%20%7C%2011-0078D6?style=flat-square" alt="Windows 10/11" />
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/UI-PyQt6-41CD52?style=flat-square" alt="PyQt6" />
  <img src="https://img.shields.io/badge/License-MIT-blue?style=flat-square" alt="MIT License" />
</p>

---

## Why I Built This

Classic tools like NetSpeedMonitor stopped working reliably on modern Windows 10/11 builds, while many newer alternatives are either paid or heavy. DNet Meter is a small, offline desktop utility that docks a live download/upload readout directly onto the Windows taskbar and records daily, monthly, and all-time bandwidth usage locally.

## Screenshots

**Taskbar Widget — Transparent Mode (Docked Beside System Tray)**

![Taskbar widget transparent](assets/screenshot_taskbar_transparent.png)

**Taskbar Widget — Card Mode**

![Taskbar widget card](assets/screenshot_taskbar_widget.png)

**Live Monitor & 60-Second Traffic Graph**

![Live monitor](assets/screenshot_live_monitor.png)

**Traffic Analytics**

![Traffic analytics](assets/screenshot_analytics.png)

**Settings**

![Settings](assets/screenshot_settings.png)

## Features

- **Overlap-free taskbar docking**: On Windows 10, reserves space inside `ReBarWindow32` / `MSTaskSwWClass` so open taskbar buttons stop before the speed readout and never slide underneath it (restoring the full taskbar width on hide, undock, or exit). On Windows 11, docks cleanly to the left of `TrayNotifyWnd`.
- **DPI & multi-monitor aware**: Scales widget dimensions from `QFontMetrics` and converts physical Win32 screen rectangles using the primary display's device pixel ratio. Floating positions are validated across all connected monitors.
- **Fullscreen & auto-hide awareness**: Automatically hides the widget when a foreground application enters fullscreen on the same monitor, or when an auto-hide taskbar slides off-screen.
- **Light & dark taskbar adaptation**: Reads `SystemUsesLightTheme` from the Windows registry so transparent mode stays legible on both dark and light taskbars.
- **Live dashboard & traffic history**: 60-second area waveform chart with hover crosshair tooltips and rolling averages, 7-day daily usage bar chart, per-adapter filtering, Bytes/sec (`KB/s`, `MB/s`) vs Bits/sec (`kbps`, `Mbps`) toggle, theme switcher (`Dark Glass`, `Midnight Blue`, `AMOLED Black`, `Cyberpunk`), and optional monthly quota bar.
- **Local persistence**: Stores settings and daily/monthly/all-time traffic totals using atomic JSON writes, with optional `HKCU\...\Run` Windows startup integration.

## Download

Pre-built Windows x64 installer is available on the [Releases](https://github.com/MdDaudIbrahim/DNet-Meter/releases/latest) page:

- `DNet_Meter_Setup.exe` — Windows setup wizard with Start Menu/Desktop shortcuts and standard Apps & features uninstaller.

## Running from Source

Requires Windows 10 or 11 and Python 3.11+.

```bash
git clone https://github.com/MdDaudIbrahim/DNet-Meter.git
cd DNet-Meter
pip install -r requirements.txt
python main.py
```

### Running Tests

```bash
python -m unittest discover -s tests -v
```

### Building Executables

```bash
pip install pyinstaller Pillow
python build_exe.py        # produces dist/DNetMeter.exe
python build_installer.py  # produces dist/DNet_Meter_Setup.exe
```

## Project Structure

```text
├── main.py              # Single-instance mutex, Qt lifecycle, and background polling thread
├── win32_taskbar.py     # Win32 Shell_TrayWnd / ReBarWindow32 docking, fullscreen & theme checks
├── taskbar_widget.py    # Frameless PyQt6 taskbar readout, dragging, and context menu
├── dashboard.py         # Analytics dashboard, 60-second waveform graph, and settings UI
├── tray_icon.py         # Native QSystemTrayIcon with live speed tooltip
├── net_monitor.py       # Thread-safe psutil bandwidth sampler and atomic usage storage
├── config_manager.py    # Config persistence, theme palettes, and HKCU startup registration
├── paths.py             # Frozen/source resource lookup and writable data directory fallback
├── installer_gui.py     # PyQt6 Windows setup wizard and uninstaller generator
├── build_exe.py         # PyInstaller build script for standalone executable
├── build_installer.py   # PyInstaller build script for the setup wizard
└── tests/
    └── test_core.py     # Unit tests for docking math, traffic monitor, config, and UI smoke checks
```

## Controls

| Input | Action |
| :--- | :--- |
| **Double-click widget / tray icon** | Open the dashboard window |
| **Right-click widget** | Quick menu (Dock, Lock position, Units, Transparency, Monochrome, Startup, Exit) |
| **Left-click + drag** | Undock and move the widget anywhere on any monitor |

## License

MIT — see [LICENSE](LICENSE).
