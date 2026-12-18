# -*- coding: utf-8 -*-
"""
Shared resource & version path utilities for Ohr HaKsav.
Decouples runtime UI/core modules from installer/setup_gui.py.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def get_project_root() -> str:
    if hasattr(sys, "_MEIPASS"):
        return str(sys._MEIPASS)
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def get_resource_path(rel_path: str) -> str:
    """Resolve path to a bundled or development asset."""
    candidates = []
    if hasattr(sys, "_MEIPASS"):
        candidates.append(os.path.join(sys._MEIPASS, rel_path))
        candidates.append(os.path.join(sys._MEIPASS, os.path.basename(rel_path)))
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(sys.executable)
        candidates.append(os.path.join(exe_dir, rel_path))
        candidates.append(os.path.join(exe_dir, "_internal", rel_path))
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidates.append(os.path.join(base_dir, rel_path))

    for cand in candidates:
        if os.path.exists(cand):
            return cand
    return candidates[-1]


def get_app_version(default: str = "1.6.0") -> str:
    """Read current application version from version.json."""
    try:
        vpath = get_resource_path("version.json")
        if os.path.isfile(vpath):
            data = json.loads(Path(vpath).read_text(encoding="utf-8"))
            ver = str(data.get("version", "")).strip()
            if ver:
                return ver
    except Exception:
        pass
    return default


def get_app_data_dir() -> str:
    """Resolves persistent roaming data directory (honoring OHR_HAKSAV_DATA_DIR & legacy KsavKooker migration)."""
    env_dir = os.environ.get("OHR_HAKSAV_DATA_DIR") or os.environ.get("KSAV_KOOKER_DATA_DIR")
    if env_dir:
        os.makedirs(env_dir, exist_ok=True)
        return env_dir

    roaming = os.environ.get("APPDATA")
    if roaming:
        base_dir = os.path.join(roaming, "OhrHaKsav")
        old_dir = os.path.join(roaming, "KsavKooker")
    else:
        base_dir = os.path.join(os.path.expanduser("~"), ".ohr_haksav")
        old_dir = os.path.join(os.path.expanduser("~"), ".ksav_kooker")

    # Seamlessly migrate profiles, backups, and settings if upgrading from legacy Ksav Kooker
    if os.path.isdir(old_dir):
        try:
            import shutil
            if not os.path.exists(base_dir):
                shutil.copytree(old_dir, base_dir)
            else:
                cfg_dst = os.path.join(base_dir, "profiles_config.json")
                cfg_src = os.path.join(old_dir, "profiles_config.json")
                if not os.path.exists(cfg_dst) and os.path.exists(cfg_src):
                    for sub in ("profiles", "backups"):
                        src_sub = os.path.join(old_dir, sub)
                        dst_sub = os.path.join(base_dir, sub)
                        if os.path.isdir(src_sub) and not os.path.exists(dst_sub):
                            shutil.copytree(src_sub, dst_sub)
                    for fname in (
                        "profiles_config.json",
                        "ui_settings.json",
                        "learned_corrections.db",
                        "learned_corrections.db-wal",
                        "learned_corrections.db-shm",
                    ):
                        s_f = os.path.join(old_dir, fname)
                        d_f = os.path.join(base_dir, fname)
                        if os.path.isfile(s_f) and not os.path.exists(d_f):
                            shutil.copy2(s_f, d_f)
        except Exception:
            pass

    settings_path = os.path.join(base_dir, "ui_settings.json")
    if os.path.isfile(settings_path):
        try:
            with open(settings_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            custom = cfg.get("custom_data_dir")
            if custom and os.path.isdir(custom):
                return custom
        except Exception:
            pass
    return base_dir
