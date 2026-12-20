# -*- coding: utf-8 -*-
"""
Ohr HaKsav - Modern Windows Installation Wizard GUI (v1.6)
Features the 3D logo banner, high-contrast typography, folder selection,
multi-path domain/OneDrive shortcut creation & cleanup, and automatic launch.
"""

import csv
import glob
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

from PyQt6.QtWidgets import (
    QApplication, QWizard, QWizardPage, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QCheckBox, QProgressBar,
    QFileDialog, QMessageBox
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QPixmap, QIcon, QColor, QPalette

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
APP_ROOT = os.path.dirname(BASE_DIR)


def get_resource_path(rel_path: str) -> str:
    """
    Resolve absolute path to resource files.
    Works for PyInstaller onefile/onedir and development source trees.
    """
    if hasattr(sys, "_MEIPASS"):
        candidate = os.path.join(sys._MEIPASS, rel_path)
        if os.path.exists(candidate):
            return candidate
        candidate_bare = os.path.join(sys._MEIPASS, os.path.basename(rel_path))
        if os.path.exists(candidate_bare):
            return candidate_bare

    if getattr(sys, "frozen", False):
        candidate = os.path.join(os.path.dirname(sys.executable), rel_path)
        if os.path.exists(candidate):
            return candidate

    candidate = os.path.join(APP_ROOT, rel_path)
    if os.path.exists(candidate):
        return candidate

    candidate = os.path.join(BASE_DIR, rel_path)
    if os.path.exists(candidate):
        return candidate

    return rel_path


def _bat_escape_value(path: str) -> str:
    """Safely escapes a filesystem path for use inside double quotes in a .bat file."""
    return str(path or "").replace("\r", "").replace("\n", "").replace('"', "").replace("%", "%%")


def _extract_zip_safely(zip_path: str, dest_dir: str, progress_cb=None):
    """Extracts a payload zip into `dest_dir` rejecting symlinks and Zip-Slip traversal paths."""
    real_dest = os.path.realpath(dest_dir)
    os.makedirs(real_dest, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        infolist = zf.infolist()
        total = len(infolist)
        for idx, info in enumerate(infolist):
            member_name = info.filename
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise ValueError(f"Unsafe symlink in installer payload: {member_name}")
            norm_member = member_name.replace("\\", "/")
            if norm_member.startswith("/") or re.match(r"^[A-Za-z]:", norm_member) or ".." in norm_member.split("/"):
                raise ValueError(f"Unsafe path in installer payload: {member_name}")
            target_path = os.path.realpath(os.path.join(real_dest, *norm_member.split("/")))
            if os.path.commonpath([real_dest, target_path]) != real_dest:
                raise ValueError(f"Payload entry escapes staging folder: {member_name}")
            if info.is_dir():
                os.makedirs(target_path, exist_ok=True)
            else:
                os.makedirs(os.path.dirname(target_path), exist_ok=True)
                with zf.open(info, "r") as src, open(target_path, "wb") as dst:
                    shutil.copyfileobj(src, dst, length=1024 * 64)
            if progress_cb:
                pct = 10 + int((idx / max(1, total)) * 60)
                progress_cb(pct, f"Extracting: {os.path.basename(member_name)}")


def get_app_version() -> str:
    for vpath in (get_resource_path("version.json"), os.path.join(APP_ROOT, "version.json")):
        try:
            with open(vpath, "r", encoding="utf-8") as f:
                ver = str(json.load(f).get("version", "")).strip()
                if ver:
                    return ver
        except Exception:
            continue
    return "1.6.0"


def get_windows_desktop_dirs() -> list:
    r"""
    Get all active desktop directory paths for the current user.
    Robust against Windows Server domain environments, Roaming Profiles,
    Folder Redirection (e.g. \\fileserver\userdata$\<user>\Desktop), and OneDrive.
    """
    candidates = []

    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf) == 0:
            val = buf.value.strip()
            if val and os.path.exists(val):
                candidates.append(val)
    except Exception:
        pass

    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            val, _ = winreg.QueryValueEx(k, "Desktop")
            expanded = os.path.expandvars(val).strip()
            if expanded and os.path.exists(expanded):
                candidates.append(expanded)
    except Exception:
        pass

    onedrive = os.environ.get("OneDrive", "").strip()
    if onedrive:
        od_desktop = os.path.join(onedrive, "Desktop")
        if os.path.exists(od_desktop):
            candidates.append(od_desktop)

    local_desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    if os.path.exists(local_desktop):
        candidates.append(local_desktop)

    seen = set()
    result = []
    for c in candidates:
        norm = os.path.normpath(c).lower()
        if norm not in seen:
            seen.add(norm)
            result.append(c)

    return result or [local_desktop]


def get_windows_start_menu_dirs() -> list:
    r"""
    Get all active Start Menu Programs directories.
    Handles Folder Redirection (\\server\userdata$\...\Start Menu\Programs),
    Roaming Profiles, and local AppData.
    """
    candidates = []

    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x0002, None, 0, buf) == 0:
            val = buf.value.strip()
            if val and os.path.exists(val):
                candidates.append(val)
    except Exception:
        pass

    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            val, _ = winreg.QueryValueEx(k, "Programs")
            expanded = os.path.expandvars(val).strip()
            if expanded and os.path.exists(expanded):
                candidates.append(expanded)
    except Exception:
        pass

    local_sm = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs")
    if os.path.exists(local_sm):
        candidates.append(local_sm)

    seen = set()
    result = []
    for c in candidates:
        norm = os.path.normpath(c).lower()
        if norm not in seen:
            seen.add(norm)
            result.append(c)

    return result or [local_sm]


def create_windows_shortcut(lnk_path: str, target_exe: str, icon_path: str, description: str) -> bool:
    """
    Create Windows .lnk shortcut using native Windows Script Host (cscript) first,
    falling back to PowerShell.
    """
    target_dir = os.path.dirname(lnk_path)
    os.makedirs(target_dir, exist_ok=True)
    exe_dir = os.path.dirname(target_exe)

    # Method 1: Windows Script Host (VBScript via cscript)
    vbs_file = ""
    try:
        vbs_lnk = lnk_path.replace('"', '""')
        vbs_target = target_exe.replace('"', '""')
        vbs_dir = exe_dir.replace('"', '""')
        vbs_ico = icon_path.replace('"', '""')
        vbs_desc = description.replace('"', '""')
        vbs_script = (
            'Set oWS = WScript.CreateObject("WScript.Shell")\n'
            f'sLinkFile = "{vbs_lnk}"\n'
            'Set oLink = oWS.CreateShortcut(sLinkFile)\n'
            f'oLink.TargetPath = "{vbs_target}"\n'
            f'oLink.WorkingDirectory = "{vbs_dir}"\n'
            f'oLink.IconLocation = "{vbs_ico}"\n'
            f'oLink.Description = "{vbs_desc}"\n'
            'oLink.Save\n'
        )
        fd, vbs_file = tempfile.mkstemp(suffix=".vbs", prefix="ohr_haksav_sc_")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(vbs_script)

        res = subprocess.run(
            ["cscript", "//nologo", vbs_file],
            capture_output=True,
            text=True,
            creationflags=0x08000000,
        )
        if res.returncode == 0 and os.path.exists(lnk_path):
            return True
    except Exception:
        pass
    finally:
        if vbs_file and os.path.exists(vbs_file):
            try:
                os.remove(vbs_file)
            except Exception:
                pass

    # Method 2: PowerShell fallback
    try:
        lnk_esc = lnk_path.replace("'", "''")
        target_esc = target_exe.replace("'", "''")
        dir_esc = exe_dir.replace("'", "''")
        ico_esc = icon_path.replace("'", "''")
        desc_esc = description.replace("'", "''")
        ps_cmd = (
            "$ws = New-Object -ComObject WScript.Shell; "
            f"$s = $ws.CreateShortcut('{lnk_esc}'); "
            f"$s.TargetPath = '{target_esc}'; "
            f"$s.WorkingDirectory = '{dir_esc}'; "
            f"$s.IconLocation = '{ico_esc}'; "
            f"$s.Description = '{desc_esc}'; "
            "$s.Save();"
        )
        res = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd],
            capture_output=True,
            creationflags=0x08000000,
        )
        if res.returncode == 0 and os.path.exists(lnk_path):
            return True
    except Exception:
        pass

    return False


def create_common_start_menu_shortcut(target_exe: str, icon_path: str, description: str, allow_uac: bool = True) -> bool:
    """
    Creates Ohr HaKsav.lnk in the local All-Users Start Menu (C:\\ProgramData\\Microsoft\\Windows\\Start Menu\\Programs).
    On Windows 11 domain PCs with Folder Redirection, Windows ignores UNC Start Menu shortcuts.
    Uses a unique temp script with properly escaped paths if UAC elevation is requested.
    """
    common_sm = os.path.join(
        os.environ.get("PROGRAMDATA", r"C:\ProgramData"),
        r"Microsoft\Windows\Start Menu\Programs",
    )
    lnk_path = os.path.join(common_sm, "Ohr HaKsav.lnk")
    if create_windows_shortcut(lnk_path, target_exe, icon_path, description):
        return True

    if not allow_uac:
        return False

    ps_script = ""
    try:
        import ctypes
        fd, ps_script = tempfile.mkstemp(suffix=".ps1", prefix="ohr_haksav_sm_")
        lnk_esc = lnk_path.replace("'", "''")
        target_esc = target_exe.replace("'", "''")
        dir_esc = os.path.dirname(target_exe).replace("'", "''")
        ico_esc = icon_path.replace("'", "''")
        desc_esc = description.replace("'", "''")
        ps_esc = ps_script.replace("'", "''")

        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(
                "$ws = New-Object -ComObject WScript.Shell\n"
                f"$s = $ws.CreateShortcut('{lnk_esc}')\n"
                f"$s.TargetPath = '{target_esc}'\n"
                f"$s.WorkingDirectory = '{dir_esc}'\n"
                f"$s.IconLocation = '{ico_esc}'\n"
                f"$s.Description = '{desc_esc}'\n"
                "$s.Save()\n"
                f"Remove-Item -Path '{ps_esc}' -Force -ErrorAction SilentlyContinue\n"
            )
        ret = ctypes.windll.shell32.ShellExecuteW(
            None,
            "runas",
            "powershell.exe",
            f'-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "{ps_script}"',
            None,
            0,
        )
        if ret > 32:
            for _ in range(25):
                if os.path.exists(lnk_path):
                    return True
                time.sleep(0.2)
        elif ps_script and os.path.exists(ps_script):
            try:
                os.remove(ps_script)
            except Exception:
                pass
    except Exception:
        if ps_script and os.path.exists(ps_script):
            try:
                os.remove(ps_script)
            except Exception:
                pass
    return os.path.exists(lnk_path)


def register_app_paths(exe_path: str):
    """Registers HKCU App Paths so Windows Run (Win+R -> OhrHaKsav) and shell lookup always resolve."""
    try:
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\App Paths\OhrHaKsav.exe"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, exe_path)
            winreg.SetValueEx(key, "Path", 0, winreg.REG_SZ, os.path.dirname(exe_path))
    except Exception:
        pass


def _kill_running_ohr_haksav_instances() -> bool:
    """Terminates running OhrHaKsav.exe and any legacy versioned OhrHaKsav_v*.exe processes."""
    killed_any = False
    try:
        chk = subprocess.run(
            ["tasklist", "/fo", "csv", "/nh"],
            capture_output=True,
            text=True,
            creationflags=0x08000000,
        )
        targets = set()
        for row in csv.reader(io.StringIO(chk.stdout)):
            if not row:
                continue
            img_name = row[0].strip()
            low = img_name.lower()
            if low == "ohrhaksav.exe" or (low.startswith("ohrhaksav_v") and low.endswith(".exe")):
                targets.add(img_name)

        for img_name in targets:
            subprocess.run(
                ["taskkill", "/f", "/im", img_name],
                capture_output=True,
                creationflags=0x08000000,
            )
            killed_any = True
    except Exception:
        pass
    return killed_any


class InstallWorker(QThread):
    progress = pyqtSignal(int, str)
    finished = pyqtSignal(bool, str)

    def __init__(self, source_dir: str, target_dir: str, create_desktop: bool, create_startmenu: bool, version: str):
        super().__init__()
        self.source_dir = source_dir
        self.target_dir = target_dir
        self.create_desktop = create_desktop
        self.create_startmenu = create_startmenu
        self.version = version

    def run(self):
        staging_dir = ""
        try:
            self.progress.emit(3, "Validating installation payload...")

            # 1. Validate source payload BEFORE touching any existing installation files!
            base_dir = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
            payload_candidates = [
                os.path.join(base_dir, "payload.zip"),
                os.path.join(os.path.dirname(sys.executable), "payload.zip") if getattr(sys, "frozen", False) else "",
                os.path.join(APP_ROOT, "dist", "payload.zip"),
                get_resource_path("payload.zip"),
            ]
            embedded_zip = next((p for p in payload_candidates if p and os.path.isfile(p)), None)

            if not embedded_zip and (not self.source_dir or not os.path.isdir(self.source_dir)):
                raise FileNotFoundError(
                    "Installation payload (payload.zip or source directory) was not found. "
                    "Existing files were left untouched."
                )

            staging_dir = tempfile.mkdtemp(prefix="ohr_haksav_stage_")
            if embedded_zip:
                _extract_zip_safely(
                    embedded_zip,
                    staging_dir,
                    progress_cb=lambda pct, msg: self.progress.emit(pct, msg),
                )
            else:
                all_files = []
                for root, _dirs, files in os.walk(self.source_dir):
                    for f in files:
                        src_f = os.path.join(root, f)
                        rel_f = os.path.relpath(src_f, self.source_dir)
                        all_files.append((src_f, rel_f))

                if not all_files:
                    raise FileNotFoundError("Source installation directory is empty. Existing files were left untouched.")

                total_files = len(all_files)
                for idx, (src_f, rel_f) in enumerate(all_files):
                    dst_f = os.path.join(staging_dir, rel_f)
                    os.makedirs(os.path.dirname(dst_f), exist_ok=True)
                    shutil.copy2(src_f, dst_f)

                    pct = 10 + int((idx / max(1, total_files)) * 60)
                    self.progress.emit(pct, f"Staging: {os.path.basename(rel_f)}")

            staged_exe = os.path.join(staging_dir, "OhrHaKsav.exe")
            if not os.path.isfile(staged_exe):
                raise ValueError("Installer payload is missing OhrHaKsav.exe. Existing installation was not modified.")

            os.makedirs(self.target_dir, exist_ok=True)
            self.progress.emit(72, "Checking running processes...")

            # 2. Close any running OhrHaKsav.exe or legacy OhrHaKsav_v*.exe to prevent lock conflicts
            if _kill_running_ohr_haksav_instances():
                self.progress.emit(74, "Closed active Ohr HaKsav instance for upgrade...")
                time.sleep(1.0)

            # 3. Cleanly replace old application binaries & orphaned OhrHaKsav_v*.exe copies
            # Note: User data (%APPDATA%\OhrHaKsav) is completely isolated and never touched!
            self.progress.emit(76, "Refreshing application directory...")
            for item in ["_internal", "model_assets", "assets"]:
                p = os.path.join(self.target_dir, item)
                if os.path.exists(p):
                    shutil.rmtree(p, ignore_errors=True)

            for exe_candidate in [os.path.join(self.target_dir, "OhrHaKsav.exe")] + glob.glob(
                os.path.join(self.target_dir, "OhrHaKsav_v*.exe")
            ):
                if os.path.exists(exe_candidate):
                    try:
                        os.remove(exe_candidate)
                    except Exception:
                        pass

            self.progress.emit(80, "Installing verified files...")
            for entry in os.listdir(staging_dir):
                src_entry = os.path.join(staging_dir, entry)
                dst_entry = os.path.join(self.target_dir, entry)
                if os.path.isdir(src_entry):
                    shutil.copytree(src_entry, dst_entry, dirs_exist_ok=True)
                else:
                    shutil.copy2(src_entry, dst_entry)

            self.progress.emit(90, "Creating shortcuts...")
            exe_path = os.path.join(self.target_dir, "OhrHaKsav.exe")
            ico_path = os.path.join(self.target_dir, "assets", "ohr_haksav.ico")
            if not os.path.exists(ico_path):
                ico_path = os.path.join(self.target_dir, "_internal", "assets", "ohr_haksav.ico")
            if not os.path.exists(ico_path):
                ico_path = exe_path

            desktop_dirs = get_windows_desktop_dirs()
            sm_dirs = get_windows_start_menu_dirs()

            if self.create_desktop:
                for d_dir in desktop_dirs:
                    lnk = os.path.join(d_dir, "Ohr HaKsav.lnk")
                    create_windows_shortcut(
                        lnk,
                        exe_path,
                        ico_path,
                        "Ohr HaKsav - Offline Torah Notes OCR Studio",
                    )

            if self.create_startmenu:
                has_unc_redirect = any(d.startswith("\\\\") for d in sm_dirs)
                for sm_dir in sm_dirs:
                    top_lnk = os.path.join(sm_dir, "Ohr HaKsav.lnk")
                    create_windows_shortcut(
                        top_lnk,
                        exe_path,
                        ico_path,
                        "Ohr HaKsav - Offline Torah Notes OCR Studio",
                    )
                    legacy_sub = os.path.join(sm_dir, "Ohr HaKsav")
                    if os.path.isdir(legacy_sub):
                        shutil.rmtree(legacy_sub, ignore_errors=True)

                create_common_start_menu_shortcut(
                    exe_path,
                    ico_path,
                    "Ohr HaKsav - Offline Torah Notes OCR Studio",
                    allow_uac=has_unc_redirect,
                )

            register_app_paths(exe_path)
            self._register_uninstall(self.target_dir, exe_path, ico_path, desktop_dirs, sm_dirs)

            self.progress.emit(100, "Installation completed successfully!")
            self.finished.emit(True, exe_path)
        except Exception as e:
            self.finished.emit(False, str(e))
        finally:
            if staging_dir and os.path.isdir(staging_dir):
                shutil.rmtree(staging_dir, ignore_errors=True)

    def _register_uninstall(
        self,
        target_dir: str,
        exe_path: str,
        ico_path: str,
        desktop_dirs: list,
        sm_dirs: list,
    ):
        """Registers the application in Windows Installed Apps and writes a UTF-8 domain-aware uninstall.bat."""
        import winreg
        try:
            uninstaller_bat = os.path.join(target_dir, "uninstall.bat")

            del_lines = []
            seen_lnks = set()
            for d_dir in desktop_dirs:
                lnk = os.path.join(d_dir, "Ohr HaKsav.lnk")
                norm = os.path.normpath(lnk).lower()
                if norm not in seen_lnks:
                    seen_lnks.add(norm)
                    esc_lnk = _bat_escape_value(lnk)
                    del_lines.append(f'if exist "{esc_lnk}" del /f /q "{esc_lnk}" >nul 2>&1')

            for sm_dir in sm_dirs:
                top_lnk = os.path.join(sm_dir, "Ohr HaKsav.lnk")
                sub_dir = os.path.join(sm_dir, "Ohr HaKsav")
                norm_lnk = os.path.normpath(top_lnk).lower()
                if norm_lnk not in seen_lnks:
                    seen_lnks.add(norm_lnk)
                    esc_top = _bat_escape_value(top_lnk)
                    esc_sub = _bat_escape_value(sub_dir)
                    del_lines.append(f'if exist "{esc_top}" del /f /q "{esc_top}" >nul 2>&1')
                    del_lines.append(f'if exist "{esc_sub}" rmdir /s /q "{esc_sub}" >nul 2>&1')

            del_lines.append(
                'if exist "%PROGRAMDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\Ohr HaKsav.lnk" '
                'del /f /q "%PROGRAMDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\Ohr HaKsav.lnk" >nul 2>&1'
            )
            shortcut_cleanup_block = "\n".join(del_lines)
            esc_target_dir = _bat_escape_value(target_dir)

            bat_content = (
                "@echo off\n"
                "setlocal DisableDelayedExpansion\n"
                "chcp 65001 >nul\n"
                "title Uninstalling Ohr HaKsav...\n"
                "echo ===================================================\n"
                "echo Uninstalling Ohr HaKsav (אור הכתב)...\n"
                "echo ===================================================\n"
                "\n"
                "echo [1/3] Removing desktop and start menu shortcuts...\n"
                f"{shortcut_cleanup_block}\n"
                "\n"
                "echo [2/3] Removing Windows registry entry...\n"
                'reg delete "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\OhrHaKsav" /f >nul 2>&1\n'
                'reg delete "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\KsavKooker" /f >nul 2>&1\n'
                'reg delete "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\App Paths\\OhrHaKsav.exe" /f >nul 2>&1\n'
                "\n"
                "echo [3/3] Removing application files...\n"
                f'set "OHR_TARGET_DIR={esc_target_dir}"\n'
                'cd /d "%TEMP%"\n'
                'start /b "" powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 2; Remove-Item -LiteralPath $env:OHR_TARGET_DIR -Recurse -Force -ErrorAction SilentlyContinue"\n'
                "\n"
                "echo.\n"
                "echo Ohr HaKsav has been removed from your computer.\n"
                "echo.\n"
                "timeout /t 3\n"
            )
            with open(uninstaller_bat, "w", encoding="utf-8") as f:
                f.write(bat_content)

            key_path = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\OhrHaKsav"
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, "Ohr HaKsav (אור הכתב)")
                winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, self.version)
                winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, "Torah u'Mesorah Lakewood Teachers Center")
                winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, ico_path)
                winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, target_dir)
                winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, f'"{uninstaller_bat}"')
                winreg.SetValueEx(key, "QuietUninstallString", 0, winreg.REG_SZ, f'cmd /c "{uninstaller_bat}"')
                winreg.SetValueEx(key, "EstimatedSize", 0, winreg.REG_DWORD, 1180000)
                winreg.SetValueEx(key, "URLInfoAbout", 0, winreg.REG_SZ, "https://github.com/aharonhakohen/ohr-haksav")
                winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
                winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)
        except Exception as err:
            print(f"Notice: Windows uninstall registration: {err}")


class _TermsWelcomePage(QWizardPage):
    """Welcome page whose Next button strictly mirrors the license acceptance checkbox.

    Qt's `registerField("name*", checkbox)` captures the widget's initial checked state
    and treats *unchanged* as incomplete — inverting Next when the box starts checked.
    Overriding `isComplete()` explicitly guarantees Next is enabled iff checked.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._terms_checkbox: QCheckBox | None = None

    def set_terms_checkbox(self, checkbox: QCheckBox) -> None:
        self._terms_checkbox = checkbox
        checkbox.toggled.connect(lambda _checked: self.completeChanged.emit())

    def isComplete(self) -> bool:
        if self._terms_checkbox is None:
            return super().isComplete()
        return bool(self._terms_checkbox.isChecked())

    def validatePage(self) -> bool:
        if self._terms_checkbox is None:
            return super().validatePage()
        return bool(self._terms_checkbox.isChecked())


class ModernSetupWizard(QWizard):
    def __init__(self, source_app_dir: str):
        super().__init__()
        self.source_app_dir = source_app_dir
        self.installed_exe_path = ""
        self.version = get_app_version()
        self.setWindowTitle(f"Ohr HaKsav Setup — Installation Wizard (v{self.version})")
        self.resize(720, 520)
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.setButtonText(QWizard.WizardButton.BackButton, "< Back")
        self.setButtonText(QWizard.WizardButton.NextButton, "Next >")
        self.setButtonText(QWizard.WizardButton.FinishButton, "Finish")
        self.setButtonText(QWizard.WizardButton.CancelButton, "Cancel")

        icon_path = get_resource_path(os.path.join("assets", "ohr_haksav.ico"))
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor("#ffffff"))
        pal.setColor(QPalette.ColorRole.WindowText, QColor("#0f172a"))
        pal.setColor(QPalette.ColorRole.Base, QColor("#ffffff"))
        pal.setColor(QPalette.ColorRole.Text, QColor("#0f172a"))
        pal.setColor(QPalette.ColorRole.Button, QColor("#f8fafc"))
        pal.setColor(QPalette.ColorRole.ButtonText, QColor("#0f172a"))
        self.setPalette(pal)

        self.setStyleSheet("""
            QWizard {
                background-color: #f8fafc;
                color: #0f172a;
                font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, 'David', sans-serif;
            }
            QWizardPage {
                background-color: #ffffff;
                color: #0f172a;
            }
            QLabel {
                color: #1e293b;
                font-size: 13px;
            }
            QLineEdit {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 7px 12px;
                color: #0f172a;
                font-size: 13px;
                selection-background-color: #2563eb;
                selection-color: #ffffff;
            }
            QLineEdit:focus {
                border: 1.5px solid #2563eb;
            }
            QPushButton {
                background-color: #ffffff;
                color: #1e293b;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 6px 16px;
                font-weight: 500;
                font-size: 13px;
                min-width: 65px;
            }
            QPushButton:hover {
                background-color: #f1f5f9;
                border-color: #94a3b8;
            }
            QPushButton:pressed {
                background-color: #e2e8f0;
            }
            QCheckBox {
                color: #1e293b;
                font-size: 13px;
                spacing: 10px;
            }
            QProgressBar {
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                background-color: #f1f5f9;
                color: #0f172a;
                text-align: center;
                font-weight: bold;
                font-size: 12px;
                height: 22px;
            }
            QProgressBar::chunk {
                background-color: #2563eb;
                border-radius: 5px;
            }
        """)

        self.setPage(0, self._create_welcome_page())
        self.setPage(1, self._create_destination_page())
        self.setPage(2, self._create_options_page())
        self.setPage(3, self._create_installing_page())
        self.setPage(4, self._create_finished_page())

        # Unify Page 2 and Page 4 launch checkboxes so user's choice is always respected
        self.chk_launch.toggled.connect(self._sync_launch_to_finish)
        self.chk_finish_launch.toggled.connect(self._sync_finish_to_launch)
        self._style_buttons()

    def _sync_launch_to_finish(self, checked: bool):
        if self.chk_finish_launch.isChecked() != checked:
            self.chk_finish_launch.blockSignals(True)
            self.chk_finish_launch.setChecked(checked)
            self.chk_finish_launch.blockSignals(False)

    def _sync_finish_to_launch(self, checked: bool):
        if self.chk_launch.isChecked() != checked:
            self.chk_launch.blockSignals(True)
            self.chk_launch.setChecked(checked)
            self.chk_launch.blockSignals(False)

    def _style_buttons(self):
        b_next = self.button(QWizard.WizardButton.NextButton)
        if b_next:
            b_next.setStyleSheet("""
                QPushButton {
                    background-color: #2563eb;
                    color: #ffffff;
                    font-weight: 600;
                    border: 1px solid #1d4ed8;
                    border-radius: 6px;
                    padding: 6px 18px;
                    min-width: 65px;
                }
                QPushButton:hover { background-color: #1d4ed8; }
                QPushButton:pressed { background-color: #1e40af; }
                QPushButton:disabled { background-color: #94a3b8; border-color: #94a3b8; color: #e2e8f0; }
            """)
        b_finish = self.button(QWizard.WizardButton.FinishButton)
        if b_finish:
            b_finish.setStyleSheet("""
                QPushButton {
                    background-color: #16a34a;
                    color: #ffffff;
                    font-weight: 600;
                    border: 1px solid #15803d;
                    border-radius: 6px;
                    padding: 6px 18px;
                    min-width: 65px;
                }
                QPushButton:hover { background-color: #15803d; }
                QPushButton:pressed { background-color: #166534; }
                QPushButton:disabled { background-color: #94a3b8; border-color: #94a3b8; color: #e2e8f0; }
            """)

    def _create_welcome_page(self) -> QWizardPage:
        page = _TermsWelcomePage()
        page.setTitle("")
        page.setSubTitle("")
        layout = QHBoxLayout(page)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(20)

        logo_path = get_resource_path(os.path.join("assets", "ohr_haksav.png"))
        if os.path.exists(logo_path):
            lbl_banner = QLabel()
            pix = QPixmap(logo_path).scaled(
                220, 220,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            lbl_banner.setPixmap(pix)
            lbl_banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_banner.setStyleSheet("background: transparent; border: none;")
            layout.addWidget(lbl_banner)

        right_box = QVBoxLayout()
        right_box.setSpacing(10)

        lbl_hdr = QLabel("Welcome to Ohr HaKsav Setup")
        lbl_hdr.setStyleSheet("font-size: 20px; font-weight: bold; color: #0f172a;")
        right_box.addWidget(lbl_hdr)

        lbl_ver = QLabel(f"Version {self.version} (100% Offline Edition)")
        lbl_ver.setStyleSheet("font-size: 12px; font-weight: 600; color: #047857;")
        right_box.addWidget(lbl_ver)

        lbl_desc = QLabel(
            "This wizard will install <b>Ohr HaKsav (אור הכתב)</b> on your computer.<br><br>"
            "Ohr HaKsav operates <b>100% offline with zero internet connection required</b>, providing:<br>"
            "• Automatic offline neural OCR for Hebrew &amp; English handwriting and print<br>"
            "• Multi-page PDF import, two-page spread splitting &amp; margin-note region scan<br>"
            "• Isolated handwriting profiles, History/Undo &amp; interactive Memory Studio<br>"
            "• BiDi Right-to-Left &amp; Two-Column Sefer Microsoft Word (.docx) export."
        )
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet("line-height: 1.45; color: #334155; font-size: 12.5px;")
        right_box.addWidget(lbl_desc)

        terms_box = QLabel(
            "<b>Free Use &amp; Chelek b'Torah Dedication (תנאי שימוש וזכות בתורה):</b><br>"
            "Ohr HaKsav is provided <b>100% free of charge</b> for personal, educational, and communal use "
            "and distribution (MIT License, provided as-is), on the condition and heartfelt request of the "
            "developer that he merit a small share (<i>chelek</i>) in the Torah learning, <i>chiddushim</i>, "
            "and <i>mitzvos</i> enhanced through the use of this software.<br>"
            "<span style='color:#0f172a;'>תוכנת אור הכתב ניתנת לשימוש והפצה בחינם לכל לומדי התורה, "
            "על מנת ולתנאי שלמפתח התוכנה יהיה חלק קטן וזכות בכל לימוד התורה, החידושים והשיעורים "
            "הנכתבים והנערכים באמצעותה.</span>"
        )
        terms_box.setWordWrap(True)
        terms_box.setStyleSheet(
            "background-color: #f8fafc; border: 1px solid #cbd5e1; border-radius: 8px; "
            "padding: 9px 11px; color: #334155; font-size: 11.5px; line-height: 1.4;"
        )
        right_box.addWidget(terms_box)

        self.chk_accept_terms = QCheckBox(
            "I accept the Free Use Terms & Chelek b'Torah Dedication"
        )
        self.chk_accept_terms.setChecked(True)
        self.chk_accept_terms.setStyleSheet("font-weight: 600; color: #0f172a; font-size: 12px;")
        page.registerField("accept_terms", self.chk_accept_terms)
        page.set_terms_checkbox(self.chk_accept_terms)
        right_box.addWidget(self.chk_accept_terms)

        right_box.addStretch()
        layout.addLayout(right_box)
        return page

    def _create_destination_page(self) -> QWizardPage:
        page = QWizardPage()
        page.setTitle("Destination Location")
        page.setSubTitle("Select the destination folder where Setup will install Ohr HaKsav:")

        layout = QVBoxLayout(page)
        layout.setSpacing(14)
        layout.setContentsMargins(24, 20, 24, 20)

        default_dir = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Programs", "Ohr HaKsav")

        lbl_prompt = QLabel("Destination Folder:")
        lbl_prompt.setStyleSheet("font-weight: 600; color: #0f172a; font-size: 13px;")
        layout.addWidget(lbl_prompt)

        dir_box = QHBoxLayout()
        dir_box.setSpacing(10)
        self.txt_dest = QLineEdit(default_dir)
        dir_box.addWidget(self.txt_dest)

        btn_browse = QPushButton("Browse...")
        btn_browse.clicked.connect(self._browse_destination)
        dir_box.addWidget(btn_browse)
        layout.addLayout(dir_box)

        lbl_space = QLabel("Required free space: ~1.15 GB  |  Standalone installation with bundled offline AI models.")
        lbl_space.setStyleSheet("color: #475569; font-size: 12px;")
        layout.addWidget(lbl_space)

        existing_exe = os.path.join(default_dir, "OhrHaKsav.exe")
        if os.path.exists(existing_exe):
            lbl_upgrade = QLabel(
                "<b>Upgrade Mode Detected:</b> Setup will refresh all application binaries while fully preserving your personal handwriting profiles, mistake memory bank, and custom settings in %APPDATA%."
            )
            lbl_upgrade.setWordWrap(True)
            lbl_upgrade.setStyleSheet("""
                background-color: #ecfdf5;
                color: #065f46;
                border: 1px solid #a7f3d0;
                border-radius: 6px;
                padding: 8px 12px;
                font-size: 12px;
            """)
            layout.addWidget(lbl_upgrade)

        layout.addStretch()
        return page

    def _browse_destination(self):
        chosen = QFileDialog.getExistingDirectory(self, "Select Installation Folder", self.txt_dest.text())
        if chosen:
            norm = os.path.normpath(chosen)
            if os.path.basename(norm).lower() == "ohr haksav":
                self.txt_dest.setText(norm)
            else:
                self.txt_dest.setText(os.path.join(norm, "Ohr HaKsav"))

    def _create_options_page(self) -> QWizardPage:
        page = QWizardPage()
        page.setTitle("Select Additional Tasks")
        page.setSubTitle("Select which shortcuts you want Setup to create:")

        layout = QVBoxLayout(page)
        layout.setSpacing(16)
        layout.setContentsMargins(24, 20, 24, 20)

        self.chk_desktop = QCheckBox("Create Desktop Shortcut")
        self.chk_desktop.setChecked(True)
        layout.addWidget(self.chk_desktop)

        self.chk_startmenu = QCheckBox("Create Start Menu Shortcut")
        self.chk_startmenu.setChecked(True)
        layout.addWidget(self.chk_startmenu)

        self.chk_launch = QCheckBox("Launch Ohr HaKsav when Setup exits")
        self.chk_launch.setChecked(True)
        layout.addWidget(self.chk_launch)

        layout.addStretch()
        return page

    def _create_installing_page(self) -> QWizardPage:
        self.page_installing = QWizardPage()
        self.page_installing.setTitle("Installing Ohr HaKsav...")
        self.page_installing.setSubTitle("Please wait while Setup installs Ohr HaKsav on your computer:")

        layout = QVBoxLayout(self.page_installing)
        layout.setSpacing(16)
        layout.setContentsMargins(24, 30, 24, 20)

        self.lbl_install_status = QLabel("Preparing installation...")
        self.lbl_install_status.setStyleSheet("font-weight: 600; color: #1e293b; font-size: 13px;")
        layout.addWidget(self.lbl_install_status)

        self.install_progress = QProgressBar()
        self.install_progress.setRange(0, 100)
        self.install_progress.setValue(0)
        layout.addWidget(self.install_progress)

        layout.addStretch()
        return self.page_installing

    def _create_finished_page(self) -> QWizardPage:
        page = QWizardPage()
        page.setTitle("")
        page.setSubTitle("")

        layout = QHBoxLayout(page)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(20)

        logo_path = get_resource_path(os.path.join("assets", "ohr_haksav.png"))
        if os.path.exists(logo_path):
            lbl_banner = QLabel()
            pix = QPixmap(logo_path).scaled(
                220, 220,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            lbl_banner.setPixmap(pix)
            lbl_banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_banner.setStyleSheet("background: transparent; border: none;")
            layout.addWidget(lbl_banner)

        right_box = QVBoxLayout()
        right_box.setSpacing(12)

        lbl_hdr = QLabel("Installation Complete! ✓")
        lbl_hdr.setStyleSheet("font-size: 20px; font-weight: bold; color: #047857;")
        right_box.addWidget(lbl_hdr)

        lbl_msg = QLabel(
            "<b>Ohr HaKsav (אור הכתב)</b> has been successfully installed on your computer.<br><br>"
            "Desktop and Start Menu shortcuts have been created.<br>"
            "The software is ready for 100% offline use with zero internet connection.<br><br>"
            "Click <b>Finish</b> to exit Setup."
        )
        lbl_msg.setWordWrap(True)
        lbl_msg.setStyleSheet("color: #334155; font-size: 13px; line-height: 1.5;")
        right_box.addWidget(lbl_msg)

        self.chk_finish_launch = QCheckBox("Launch Ohr HaKsav now")
        self.chk_finish_launch.setChecked(True)
        self.chk_finish_launch.setStyleSheet("font-weight: 600; color: #0f172a; font-size: 13px; margin-top: 10px;")
        right_box.addWidget(self.chk_finish_launch)

        right_box.addStretch()
        layout.addLayout(right_box)
        return page

    def initializePage(self, page_id: int):
        super().initializePage(page_id)
        self._style_buttons()
        if page_id == 3:
            for btn_role in (
                QWizard.WizardButton.BackButton,
                QWizard.WizardButton.NextButton,
                QWizard.WizardButton.CancelButton,
            ):
                btn = self.button(btn_role)
                if btn:
                    btn.setEnabled(False)
            self._start_installation()
        elif page_id == 4:
            self._sync_launch_to_finish(self.chk_launch.isChecked())

    def _start_installation(self):
        target_dir = self.txt_dest.text().strip()
        self.worker = InstallWorker(
            self.source_app_dir,
            target_dir,
            self.chk_desktop.isChecked(),
            self.chk_startmenu.isChecked(),
            self.version,
        )
        self.worker.progress.connect(self._on_install_progress)
        self.worker.finished.connect(self._on_install_finished)
        self.worker.start()

    def _on_install_progress(self, val: int, msg: str):
        self.install_progress.setValue(val)
        self.lbl_install_status.setText(msg)

    def _on_install_finished(self, success: bool, res: str):
        if success:
            self.installed_exe_path = res
            self.next()
            finish_btn = self.button(QWizard.WizardButton.FinishButton)
            if finish_btn:
                finish_btn.setEnabled(True)
        else:
            QMessageBox.critical(
                self,
                "Installation Error",
                f"An error occurred during installation:\n{res}\n\n"
                "Need help? Email support@torahdesk.org (attaching a screenshot of this error is always helpful).",
            )
            for btn_role in (QWizard.WizardButton.BackButton, QWizard.WizardButton.CancelButton):
                btn = self.button(btn_role)
                if btn:
                    btn.setEnabled(True)

    def accept(self):
        should_launch = self.chk_finish_launch.isChecked()
        if should_launch and self.installed_exe_path and os.path.exists(self.installed_exe_path):
            try:
                exe_dir = os.path.dirname(self.installed_exe_path)
                DETACHED_PROCESS = 0x00000008
                CREATE_NEW_PROCESS_GROUP = 0x00000200
                subprocess.Popen(
                    [self.installed_exe_path],
                    cwd=exe_dir,
                    shell=False,
                    creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
                    close_fds=True,
                )
            except Exception:
                try:
                    os.startfile(self.installed_exe_path)
                except Exception:
                    pass
        super().accept()


def main():
    app = QApplication(sys.argv)
    dist_dir = os.path.join(APP_ROOT, "dist", "OhrHaKsav")
    wizard = ModernSetupWizard(dist_dir)
    wizard.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
