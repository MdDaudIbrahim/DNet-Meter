"""Windows setup wizard for installing and registering DNet Meter."""

import os
import shutil
import subprocess
import sys
import time
import winreg

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

APP_NAME = "DNet Meter"
APP_ID = "DNetMeter"
APP_VERSION = "2.6.0"
PUBLISHER = "Md Daud Ibrahim"

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def get_base_dir() -> str:
    if hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))


def get_default_install_dir() -> str:
    local_app_data = os.environ.get("LOCALAPPDATA", os.path.expanduser(r"~\AppData\Local"))
    return os.path.join(local_app_data, "Programs", APP_NAME)


def _find_bundled_file(filename: str) -> str | None:
    base_dir = get_base_dir()
    candidates = [
        os.path.join(base_dir, filename),
        os.path.join(base_dir, "assets", filename),
        os.path.join(os.path.dirname(base_dir), filename),
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return None


class InstallWorker(QThread):
    progress_signal = pyqtSignal(int, str)
    finished_signal = pyqtSignal(bool, str)

    def __init__(self, target_dir: str, create_desktop_icon: bool, create_start_icon: bool, run_on_startup: bool):
        super().__init__()
        self.target_dir = target_dir
        self.create_desktop_icon = create_desktop_icon
        self.create_start_icon = create_start_icon
        self.run_on_startup = run_on_startup

    def run(self) -> None:
        try:
            self.progress_signal.emit(10, "Closing running instances of DNet Meter...")
            subprocess.run(
                ["taskkill", "/F", "/IM", "DNetMeter.exe"],
                capture_output=True,
                creationflags=CREATE_NO_WINDOW,
            )
            time.sleep(0.5)

            self.progress_signal.emit(25, "Creating installation directory...")
            os.makedirs(self.target_dir, exist_ok=True)

            self.progress_signal.emit(40, "Copying application files...")
            exe_src = self._locate_payload()
            target_exe = os.path.join(self.target_dir, "DNetMeter.exe")
            shutil.copy2(exe_src, target_exe)

            for icon_name in ("app_icon.ico", "icon.png"):
                src = _find_bundled_file(icon_name)
                if src:
                    dest_name = "app_icon.png" if icon_name == "icon.png" else icon_name
                    shutil.copy2(src, os.path.join(self.target_dir, dest_name))

            self.progress_signal.emit(65, "Creating uninstaller...")
            self._create_uninstaller()

            self.progress_signal.emit(80, "Creating shortcuts...")
            if self.create_desktop_icon:
                self._create_desktop_shortcut(target_exe)
            if self.create_start_icon:
                self._create_start_menu_shortcut(target_exe)

            if self.run_on_startup:
                self._set_auto_startup(target_exe)

            self.progress_signal.emit(92, "Registering in Windows Apps & features...")
            self._register_uninstall(target_exe)

            self.progress_signal.emit(100, "Installation complete.")
            time.sleep(0.3)
            self.finished_signal.emit(True, "Installation succeeded")
        except Exception as exc:
            self.finished_signal.emit(False, str(exc))

    @staticmethod
    def _locate_payload() -> str:
        base_dir = get_base_dir()
        for candidate in (
            os.path.join(base_dir, "DNetMeter.exe"),
            os.path.join(base_dir, "dist", "DNetMeter.exe"),
            os.path.join(os.path.dirname(base_dir), "dist", "DNetMeter.exe"),
        ):
            if os.path.exists(candidate):
                return candidate
        raise FileNotFoundError("DNetMeter.exe payload not found. Build DNetMeter.exe first.")

    def _create_uninstaller(self) -> None:
        uninstall_ps1 = os.path.join(self.target_dir, "uninstall.ps1")
        uninstall_bat = os.path.join(self.target_dir, "uninstall.bat")

        ps1_content = f'''param([switch]$Quiet)
Get-Process -Name "DNetMeter" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 600

Remove-Item -Path "HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\{APP_ID}" -Recurse -Force -ErrorAction SilentlyContinue
Remove-ItemProperty -Path "HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run" -Name "{APP_ID}" -ErrorAction SilentlyContinue

$StartMenu = Join-Path "$env:APPDATA\\Microsoft\\Windows\\Start Menu\\Programs" "{APP_NAME}.lnk"
$Desktop = Join-Path "$env:USERPROFILE\\Desktop" "{APP_NAME}.lnk"
Remove-Item -Path $StartMenu -Force -ErrorAction SilentlyContinue
Remove-Item -Path $Desktop -Force -ErrorAction SilentlyContinue

Start-Process cmd.exe -ArgumentList "/c timeout /t 1 /nobreak >nul & rmdir /s /q `"$PSScriptRoot`"" -WindowStyle Hidden
if (-not $Quiet) {{
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.MessageBox]::Show(
        "{APP_NAME} has been uninstalled.",
        "Uninstall Complete",
        [System.Windows.Forms.MessageBoxButtons]::OK,
        [System.Windows.Forms.MessageBoxIcon]::Information
    ) | Out-Null
}}
'''
        with open(uninstall_ps1, "w", encoding="utf-8") as fh:
            fh.write(ps1_content)

        bat_content = (
            "@echo off\n"
            "set QUIET_ARG=\n"
            'if /i "%~1"=="/quiet" set QUIET_ARG=-Quiet\n'
            'if /i "%~1"=="-Quiet" set QUIET_ARG=-Quiet\n'
            'powershell.exe -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0uninstall.ps1" %QUIET_ARG%\n'
        )
        with open(uninstall_bat, "w", encoding="ascii") as fh:
            fh.write(bat_content)

    def _create_desktop_shortcut(self, target_exe: str) -> None:
        desktop = os.path.join(os.environ["USERPROFILE"], "Desktop")
        self._make_shortcut(target_exe, os.path.join(desktop, f"{APP_NAME}.lnk"))

    def _create_start_menu_shortcut(self, target_exe: str) -> None:
        programs = os.path.join(os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs")
        self._make_shortcut(target_exe, os.path.join(programs, f"{APP_NAME}.lnk"))

    def _make_shortcut(self, target_exe: str, shortcut_path: str) -> None:
        icon_path = os.path.join(self.target_dir, "app_icon.ico")
        ps_cmd = (
            "$WshShell = New-Object -ComObject WScript.Shell; "
            f'$Shortcut = $WshShell.CreateShortcut("{shortcut_path}"); '
            f'$Shortcut.TargetPath = "{target_exe}"; '
            f'$Shortcut.WorkingDirectory = "{self.target_dir}"; '
            f'$Shortcut.IconLocation = "{icon_path},0"; '
            '$Shortcut.Description = "Real-time taskbar network speed meter"; '
            "$Shortcut.Save()"
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            creationflags=CREATE_NO_WINDOW,
        )

    @staticmethod
    def _set_auto_startup(target_exe: str) -> None:
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                0,
                winreg.KEY_SET_VALUE,
            ) as key:
                winreg.SetValueEx(key, APP_ID, 0, winreg.REG_SZ, f'"{target_exe}"')
        except OSError:
            pass

    def _register_uninstall(self, target_exe: str) -> None:
        uninstall_key = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_ID}"
        icon_path = os.path.join(self.target_dir, "app_icon.ico")
        uninstall_bat = os.path.join(self.target_dir, "uninstall.bat")

        try:
            exe_size_kb = int(os.path.getsize(target_exe) / 1024)
        except OSError:
            exe_size_kb = 60000

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, uninstall_key) as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
            winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
            winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, PUBLISHER)
            winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, f"{icon_path},0")
            winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, self.target_dir)
            winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, f'"{uninstall_bat}"')
            winreg.SetValueEx(key, "QuietUninstallString", 0, winreg.REG_SZ, f'"{uninstall_bat}" /quiet')
            winreg.SetValueEx(key, "EstimatedSize", 0, winreg.REG_DWORD, exe_size_kb)
            winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)


class SetupWizard(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"Setup — {APP_NAME}")
        self.setFixedSize(540, 420)

        icon_path = _find_bundled_file("app_icon.ico")
        if icon_path:
            self.setWindowIcon(QIcon(icon_path))

        self._apply_style()
        self._build_ui()

    def _apply_style(self) -> None:
        self.setStyleSheet("""
            QMainWindow { background-color: #12141A; }
            QLabel { color: #E2E8F0; font-family: 'Segoe UI', sans-serif; }
            QPushButton {
                background-color: #1E293B;
                color: #FFFFFF;
                border: 1px solid #334155;
                border-radius: 6px;
                padding: 7px 18px;
                font-weight: 600;
                font-size: 13px;
                font-family: 'Segoe UI', sans-serif;
            }
            QPushButton:hover { background-color: #334155; border-color: #00B0FF; }
            QPushButton#PrimaryBtn { background-color: #0078D4; border: 1px solid #0098FF; }
            QPushButton#PrimaryBtn:hover { background-color: #0086F0; }
            QPushButton#PrimaryBtn:pressed { background-color: #0060B0; }
            QLineEdit {
                background-color: #1A1F2C;
                border: 1px solid #334155;
                border-radius: 5px;
                padding: 6px 10px;
                color: #F8FAFC;
                font-size: 12px;
            }
            QLineEdit:focus { border: 1px solid #00B0FF; }
            QCheckBox { color: #CBD5E1; font-size: 13px; spacing: 8px; }
            QCheckBox::indicator {
                width: 17px;
                height: 17px;
                border: 1px solid #475569;
                border-radius: 4px;
                background-color: #1E293B;
            }
            QCheckBox::indicator:checked { background-color: #0078D4; border-color: #0078D4; }
            QProgressBar {
                border: 1px solid #334155;
                border-radius: 6px;
                background-color: #1E293B;
                height: 18px;
                text-align: center;
                color: #FFFFFF;
                font-size: 11px;
                font-weight: bold;
            }
            QProgressBar::chunk {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0078D4, stop:1 #00E676);
                border-radius: 5px;
            }
        """)

    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        banner = QFrame()
        banner.setFixedHeight(75)
        banner.setStyleSheet("background-color: #0A0D14; border-bottom: 1px solid #1E293B;")
        b_layout = QHBoxLayout(banner)
        b_layout.setContentsMargins(20, 10, 20, 10)

        title_vbox = QVBoxLayout()
        banner_title = QLabel(f"<b>{APP_NAME}</b> Setup")
        banner_title.setStyleSheet("font-size: 16px; color: #FFFFFF;")
        banner_sub = QLabel(f"Version {APP_VERSION} • Taskbar Network Speed Monitor")
        banner_sub.setStyleSheet("font-size: 12px; color: #8A94A6;")
        title_vbox.addWidget(banner_title)
        title_vbox.addWidget(banner_sub)
        b_layout.addLayout(title_vbox)
        b_layout.addStretch()

        logo_lbl = QLabel()
        for candidate in ("icon.png", "app_icon.png"):
            path = _find_bundled_file(candidate)
            if path:
                pix = QPixmap(path).scaled(
                    50, 50, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
                logo_lbl.setPixmap(pix)
                break
        b_layout.addWidget(logo_lbl)
        main_layout.addWidget(banner)

        self.stack = QStackedWidget()
        main_layout.addWidget(self.stack, 1)

        self.stack.addWidget(self._create_page_welcome())
        self.stack.addWidget(self._create_page_options())
        self.stack.addWidget(self._create_page_installing())
        self.stack.addWidget(self._create_page_completed())

        bottom_bar = QFrame()
        bottom_bar.setFixedHeight(60)
        bottom_bar.setStyleSheet("background-color: #0F131C; border-top: 1px solid #1E293B;")
        nav_layout = QHBoxLayout(bottom_bar)
        nav_layout.setContentsMargins(20, 12, 20, 12)

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self.close)
        nav_layout.addWidget(self.btn_cancel)
        nav_layout.addStretch()

        self.btn_back = QPushButton("< Back")
        self.btn_back.clicked.connect(self._go_back)
        self.btn_back.setEnabled(False)
        nav_layout.addWidget(self.btn_back)

        self.btn_next = QPushButton("Next >")
        self.btn_next.setObjectName("PrimaryBtn")
        self.btn_next.clicked.connect(self._go_next)
        nav_layout.addWidget(self.btn_next)

        main_layout.addWidget(bottom_bar)

    def _create_page_welcome(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(35, 25, 35, 25)
        layout.setSpacing(14)

        w_title = QLabel(f"Install {APP_NAME}")
        w_title.setStyleSheet("font-size: 17px; font-weight: bold; color: #00E676;")
        layout.addWidget(w_title)

        desc = QLabel(
            f"This setup will install <b>{APP_NAME}</b> on your Windows account.<br><br>"
            "<b>Included:</b><br>"
            "• Live download and upload speed readout docked on the taskbar<br>"
            "• 60-second traffic graph and daily/monthly usage tracking<br>"
            "• Fullscreen auto-hide and light/dark taskbar awareness<br>"
            "• Standard Windows Apps & features uninstall registration<br><br>"
            "Click <b>Next</b> to choose the install folder and shortcuts."
        )
        desc.setWordWrap(True)
        desc.setStyleSheet("font-size: 13px; color: #CBD5E1; line-height: 1.5;")
        layout.addWidget(desc)
        layout.addStretch()
        return page

    def _create_page_options(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(35, 20, 35, 20)
        layout.setSpacing(12)

        layout.addWidget(QLabel("<b>Destination Folder:</b>"))

        dir_box = QHBoxLayout()
        self.edit_dir = QLineEdit(get_default_install_dir())
        dir_box.addWidget(self.edit_dir)

        btn_browse = QPushButton("Browse...")
        btn_browse.clicked.connect(self._browse_dir)
        dir_box.addWidget(btn_browse)
        layout.addLayout(dir_box)

        layout.addSpacing(10)
        layout.addWidget(QLabel("<b>Options:</b>"))

        self.cb_desktop = QCheckBox("Create a Desktop shortcut")
        self.cb_desktop.setChecked(True)
        layout.addWidget(self.cb_desktop)

        self.cb_startmenu = QCheckBox("Create a Start Menu shortcut")
        self.cb_startmenu.setChecked(True)
        layout.addWidget(self.cb_startmenu)

        self.cb_startup = QCheckBox("Start DNet Meter automatically with Windows")
        self.cb_startup.setChecked(True)
        layout.addWidget(self.cb_startup)

        layout.addStretch()
        return page

    def _browse_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Installation Folder", self.edit_dir.text())
        if folder:
            if os.path.basename(os.path.normpath(folder)).lower() != APP_NAME.lower():
                folder = os.path.join(folder, APP_NAME)
            self.edit_dir.setText(folder)

    def _create_page_installing(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(35, 40, 35, 40)
        layout.setSpacing(16)

        self.lbl_status = QLabel("Installing DNet Meter...")
        self.lbl_status.setStyleSheet("font-size: 15px; font-weight: bold; color: #00B0FF;")
        layout.addWidget(self.lbl_status)

        self.progress = QProgressBar()
        self.progress.setValue(0)
        layout.addWidget(self.progress)

        self.lbl_detail = QLabel("Preparing installation...")
        self.lbl_detail.setStyleSheet("color: #94A3B8; font-size: 12px;")
        layout.addWidget(self.lbl_detail)

        layout.addStretch()
        return page

    def _create_page_completed(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(35, 30, 35, 30)
        layout.setSpacing(16)

        c_title = QLabel("Installation Complete")
        c_title.setStyleSheet("font-size: 18px; font-weight: bold; color: #00E676;")
        layout.addWidget(c_title)

        desc = QLabel(
            f"<b>{APP_NAME}</b> has been installed.<br><br>"
            "Double-click the taskbar widget or tray icon at any time to open the dashboard."
        )
        desc.setWordWrap(True)
        desc.setStyleSheet("font-size: 13px; color: #CBD5E1;")
        layout.addWidget(desc)

        layout.addSpacing(10)
        self.cb_launch = QCheckBox(f"Launch {APP_NAME} now")
        self.cb_launch.setChecked(True)
        layout.addWidget(self.cb_launch)

        layout.addStretch()
        return page

    def _go_next(self) -> None:
        idx = self.stack.currentIndex()
        if idx == 0:
            self.stack.setCurrentIndex(1)
            self.btn_back.setEnabled(True)
            self.btn_next.setText("Install")
        elif idx == 1:
            self.stack.setCurrentIndex(2)
            self.btn_back.setEnabled(False)
            self.btn_next.setEnabled(False)
            self.btn_cancel.setEnabled(False)
            self._start_installation()
        elif idx == 3:
            if self.cb_launch.isChecked():
                install_dir = self.edit_dir.text().strip()
                target_exe = os.path.join(install_dir, "DNetMeter.exe")
                if os.path.exists(target_exe):
                    subprocess.Popen([target_exe], cwd=install_dir)
            self.close()

    def _go_back(self) -> None:
        if self.stack.currentIndex() == 1:
            self.stack.setCurrentIndex(0)
            self.btn_back.setEnabled(False)
            self.btn_next.setText("Next >")

    def _start_installation(self) -> None:
        self.worker = InstallWorker(
            target_dir=self.edit_dir.text().strip(),
            create_desktop_icon=self.cb_desktop.isChecked(),
            create_start_icon=self.cb_startmenu.isChecked(),
            run_on_startup=self.cb_startup.isChecked(),
        )
        self.worker.progress_signal.connect(self._on_progress)
        self.worker.finished_signal.connect(self._on_finished)
        self.worker.start()

    def _on_progress(self, val: int, msg: str) -> None:
        self.progress.setValue(val)
        self.lbl_detail.setText(msg)

    def _on_finished(self, success: bool, msg: str) -> None:
        if success:
            self.stack.setCurrentIndex(3)
            self.btn_back.setEnabled(False)
            self.btn_next.setEnabled(True)
            self.btn_next.setText("Finish")
            self.btn_cancel.setVisible(False)
        else:
            self.lbl_status.setText("Installation Failed")
            self.lbl_status.setStyleSheet("font-size: 15px; font-weight: bold; color: #FF5252;")
            self.lbl_detail.setText(f"Error: {msg}")
            self.btn_cancel.setEnabled(True)
            self.btn_cancel.setText("Close")


def main() -> None:
    app = QApplication(sys.argv)
    wizard = SetupWizard()
    wizard.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
