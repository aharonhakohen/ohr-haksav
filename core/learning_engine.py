# -*- coding: utf-8 -*-
r"""
TorahNotesOCR - Learning and Memory Engine (v1.6)
Stores user corrections, common Talmudic abbreviations, and OCR error patterns.
Supports:
- Thread-safe SQLite access (RLock) with zero leaked secondary connections
- Multi-User / Handwriting Profiles with clean isolation and explicit multi-profile stacking
- Compiled single-pass rule caching (CompiledRuleApplier) with HebrewLexicon cursive-swap safety
- Learning history tracking & 1-click Undo (`get_history`, `undo_last_learn`)
- Inline rule editing & 1-click revert (`update_replacement`, `disable_rule_by_raw`)
- Automatic & On-Demand Backup & Restore (.ohrhaksav / .ksavbackup / .db / .json)
- Profile vocabulary export for beam-search WordLM fusion
"""

from __future__ import annotations

import contextlib
import difflib
import json
import os
import re
import shutil
import sqlite3
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from core.resources import get_app_data_dir
from core.rule_engine import (
    BUILTIN_CURSIVE_FIXES,
    CURSIVE_CHAR_SWAPS,
    DEFAULT_CORRECTIONS,
    DEFAULT_VOCABULARY,
    SAFE_COMMON_HEBREW,
    TORAH_CURSIVE_TARGETS,
    CompiledRuleApplier,
    extract_corrections,
    extract_corrections_with_context,
    resolve_cursive_swap,
    tokenize_for_diff,
)

__all__ = [
    "DEFAULT_CORRECTIONS",
    "BUILTIN_CURSIVE_FIXES",
    "TORAH_CURSIVE_TARGETS",
    "SAFE_COMMON_HEBREW",
    "CURSIVE_CHAR_SWAPS",
    "DEFAULT_VOCABULARY",
    "extract_corrections",
    "extract_corrections_with_context",
    "CompiledRuleApplier",
    "LearningEngine",
]

_DEFAULT_PAIR_SET = frozenset(DEFAULT_CORRECTIONS)
_CONTEXTUAL_ACRONYM_TARGETS: Dict[str, str] = {"ראש": 'רא"ש', "הנציב": 'הנצי"ב'}
_LEGACY_HARMFUL_RAWS = ("ראש", "פני", "הנציב", "תר", "יל", "צל", "מהו", "אונו")
_HEBREW_CHAR_ONLY_RE = re.compile(r"[\u0590-\u05FF]")
_WINDOWS_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)


def _sanitize_profile_slug(raw: str, fallback: str = "profile") -> str:
    """Produces a filesystem-safe slug avoiding Windows reserved device names."""
    clean = re.sub(r"[^a-zA-Z0-9_\u0590-\u05FF]", "_", raw or "").strip("_")
    slug = clean.lower() if clean else fallback
    if slug.split(".")[0].upper() in _WINDOWS_RESERVED_NAMES:
        slug = f"{slug}_prof"
    return slug


def _parse_json_active_flag(val: Any) -> int:
    if isinstance(val, str):
        return 0 if val.strip().lower() in ("false", "0", "no", "") else 1
    return 1 if bool(val) else 0


def _validate_json_rules(rules: Any) -> List[Tuple[str, str, int, int]]:
    """Validates a JSON rule list into (raw_text, corrected_text, count, is_active_int) tuples."""
    if not isinstance(rules, list):
        raise ValueError("קובץ ה-JSON אינו בפורמט רשימת תיקונים תקין")
    valid: List[Tuple[str, str, int, int]] = []
    for item in rules:
        if not isinstance(item, dict):
            continue
        raw = str(item.get("raw_text", "") or "").strip()
        corr = str(item.get("corrected_text", "") or "").strip()
        if not raw or not corr or raw == corr:
            continue
        try:
            count = max(1, int(item.get("count", 1)))
        except (TypeError, ValueError):
            count = 1
        is_active = _parse_json_active_flag(item.get("is_active", True))
        valid.append((raw, corr, count, is_active))
    return valid


class LearningEngine:
    def __init__(self, db_path: str = None, app_dir: str = None):
        """
        Initializes the Learning Engine.
        If db_path is provided, operates on that specific database file.
        Otherwise, manages multi-user profiles in app_dir (via core.resources.get_app_data_dir()).
        """
        self._lock = threading.RLock()
        self._cache_version = 0
        self._applier_cache: Optional[CompiledRuleApplier] = None
        self._applier_cache_version = -1
        self._hebrew_lexicon = None
        self._standalone_mode = bool(db_path)

        if app_dir is None:
            app_dir = get_app_data_dir()

        self.app_dir = app_dir
        self.profiles_dir = os.path.join(self.app_dir, "profiles")
        self.backups_dir = os.path.join(self.app_dir, "backups")
        self.config_path = os.path.join(self.app_dir, "profiles_config.json")
        os.makedirs(self.profiles_dir, exist_ok=True)
        os.makedirs(self.backups_dir, exist_ok=True)

        self._conn: Optional[sqlite3.Connection] = None
        self.active_profile_id = "default"
        self.enabled_profiles: List[str] = ["default"]
        self.profiles_metadata: Dict[str, Dict[str, Any]] = {}

        if db_path:
            # Standalone explicit DB mode
            parent = os.path.dirname(os.path.abspath(db_path))
            if parent:
                os.makedirs(parent, exist_ok=True)
            self.db_path = db_path
            self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
            self._init_db(self._conn, seed_defaults=True)
        else:
            # Multi-profile mode
            self._init_profiles_system()

    def close(self) -> None:
        """Closes the active SQLite connection cleanly."""
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None

    def _bump_cache(self) -> None:
        self._cache_version += 1
        self._applier_cache = None
        self._applier_cache_version = -1

    def _ensure_hebrew_lexicon(self):
        if self._hebrew_lexicon is None:
            try:
                from core.bilingual_ocr import HebrewLexicon
                self._hebrew_lexicon = HebrewLexicon()
            except Exception:
                return None
        return self._hebrew_lexicon

    def _is_common_hebrew(self, word: str) -> bool:
        """Lazy HebrewLexicon check (count >= 20) protecting real Hebrew words from cursive-swap."""
        lex = self._ensure_hebrew_lexicon()
        return lex.is_common_word(word, min_count=20) if lex is not None else False

    def _get_hebrew_word_freq(self, word: str) -> int:
        lex = self._ensure_hebrew_lexicon()
        return lex.word_freq(word) if lex is not None else 0

    # =========================================================================
    # Profile System Management
    # =========================================================================

    def _init_profiles_system(self):
        """Initializes profiles configuration, migrates legacy database if present."""
        with self._lock:
            legacy_db = os.path.join(self.app_dir, "learned_corrections.db")
            default_db = os.path.join(self.profiles_dir, "default.db")

            # Migrate legacy DB (including SQLite WAL/SHM sidecars) if default doesn't exist
            if not os.path.exists(default_db) and os.path.exists(legacy_db):
                try:
                    shutil.copy2(legacy_db, default_db)
                    for ext in ("-wal", "-shm"):
                        src_side = legacy_db + ext
                        dst_side = default_db + ext
                        if os.path.isfile(src_side) and not os.path.exists(dst_side):
                            shutil.copy2(src_side, dst_side)
                except Exception:
                    pass

            # Load or initialize profiles config
            if os.path.exists(self.config_path):
                try:
                    with open(self.config_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        self.active_profile_id = data.get("active_profile", "default")
                        self.enabled_profiles = list(data.get("enabled_profiles", [self.active_profile_id]))
                        self.profiles_metadata = data.get("profiles", {})
                except Exception:
                    self.profiles_metadata = {}

            if "default" not in self.profiles_metadata:
                self.profiles_metadata["default"] = {
                    "id": "default",
                    "name": "ברירת מחדל (כללי)",
                    "description": "מאגר כללי וראשי תיבות תורניים",
                    "filename": "default.db",
                    "created_at": datetime.now().isoformat(),
                }

            if self.active_profile_id not in self.profiles_metadata:
                self.active_profile_id = "default"

            # Keep only valid enabled profile IDs and ensure active profile is enabled
            cleaned_enabled = []
            for pid in self.enabled_profiles:
                if pid in self.profiles_metadata and pid not in cleaned_enabled:
                    cleaned_enabled.append(pid)
            if self.active_profile_id not in cleaned_enabled:
                cleaned_enabled.append(self.active_profile_id)
            self.enabled_profiles = cleaned_enabled

            self._save_profiles_config()
            self._switch_connection_to_profile(self.active_profile_id)

    def _save_profiles_config(self):
        tmp_path = self.config_path + ".tmp"
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "active_profile": self.active_profile_id,
                        "enabled_profiles": self.enabled_profiles,
                        "profiles": self.profiles_metadata,
                    },
                    f,
                    ensure_ascii=False,
                    indent=2,
                )
            os.replace(tmp_path, self.config_path)
        except Exception as e:
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except Exception:
                pass
            print(f"Warning: Failed to save profiles config: {e}")

    def _get_profile_path(self, profile_id: str) -> str:
        meta = self.profiles_metadata.get(profile_id)
        raw_name = meta.get("filename") if (meta and meta.get("filename")) else f"{profile_id}.db"
        base_name = os.path.basename(str(raw_name).replace("\\", "/"))
        if not base_name or base_name in (".", ".."):
            base_name = f"{_sanitize_profile_slug(profile_id)}.db"
        real_dir = os.path.realpath(self.profiles_dir)
        candidate = os.path.realpath(os.path.join(real_dir, base_name))
        if os.path.commonpath([real_dir, candidate]) != real_dir:
            raise ValueError(f"Unsafe profile database filename rejected: {raw_name}")
        return candidate

    def _switch_connection_to_profile(self, profile_id: str):
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None

            self.active_profile_id = profile_id
            self.db_path = self._get_profile_path(profile_id)
            self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
            self._init_db(self._conn, seed_defaults=True)
            self._bump_cache()

    def _get_connection(self) -> sqlite3.Connection:
        return self._conn

    def _init_db(self, conn: sqlite3.Connection, seed_defaults: bool = True):
        with conn:
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS replacements (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    raw_text TEXT UNIQUE,
                    corrected_text TEXT NOT NULL,
                    count INTEGER DEFAULT 1,
                    is_active INTEGER DEFAULT 1,
                    created_at TEXT,
                    updated_at TEXT
                )
            """)
            # Migrate legacy UNIQUE COLLATE NOCASE schema so English case variants ('in' vs 'In') coexist cleanly
            cursor.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='replacements'"
            )
            tbl_row = cursor.fetchone()
            if tbl_row and tbl_row[0] and "NOCASE" in tbl_row[0].upper():
                cursor.execute("""
                    CREATE TABLE replacements_v2 (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        raw_text TEXT UNIQUE,
                        corrected_text TEXT NOT NULL,
                        count INTEGER DEFAULT 1,
                        is_active INTEGER DEFAULT 1,
                        created_at TEXT,
                        updated_at TEXT
                    )
                """)
                cursor.execute("""
                    INSERT OR IGNORE INTO replacements_v2
                    (id, raw_text, corrected_text, count, is_active, created_at, updated_at)
                    SELECT id, raw_text, corrected_text, count, is_active, created_at, updated_at
                    FROM replacements
                """)
                cursor.execute("DROP TABLE replacements")
                cursor.execute("ALTER TABLE replacements_v2 RENAME TO replacements")

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS vocabulary (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    word TEXT UNIQUE,
                    frequency INTEGER DEFAULT 1,
                    category TEXT DEFAULT 'general'
                )
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    page_name TEXT,
                    raw_line TEXT,
                    corrected_line TEXT,
                    timestamp TEXT,
                    pairs_json TEXT DEFAULT '',
                    prev_state_json TEXT DEFAULT ''
                )
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS char_confusions (
                    raw_ch TEXT NOT NULL,
                    corr_ch TEXT NOT NULL,
                    count INTEGER DEFAULT 1,
                    PRIMARY KEY (raw_ch, corr_ch)
                )
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )
            """)

            # Safe schema migration for older databases lacking pairs_json / prev_state_json
            cursor.execute("PRAGMA table_info(history)")
            hist_cols = {row[1] for row in cursor.fetchall()}
            if "pairs_json" not in hist_cols:
                cursor.execute("ALTER TABLE history ADD COLUMN pairs_json TEXT DEFAULT ''")
            if "prev_state_json" not in hist_cols:
                cursor.execute("ALTER TABLE history ADD COLUMN prev_state_json TEXT DEFAULT ''")

            # Clean up untouched legacy pre-v1.6 harmful auto-seeded defaults once per upgraded DB
            cursor.execute("SELECT value FROM meta WHERE key = 'purged_legacy_defaults_v16'")
            if cursor.fetchone() is None:
                placeholders = ",".join("?" for _ in _LEGACY_HARMFUL_RAWS)
                cursor.execute(
                    f"UPDATE replacements SET is_active = 0 "
                    f"WHERE raw_text IN ({placeholders}) AND count <= 1 "
                    f"AND COALESCE(created_at, '') = COALESCE(updated_at, '')",
                    _LEGACY_HARMFUL_RAWS,
                )
                cursor.execute(
                    "INSERT OR REPLACE INTO meta (key, value) VALUES ('purged_legacy_defaults_v16', '1')"
                )

            if not seed_defaults:
                # Permanently mark explicitly unseeded/restored profiles so future upgrades never inject defaults
                cursor.execute("SELECT COUNT(*) FROM replacements")
                if cursor.fetchone()[0] == 0:
                    cursor.execute(
                        "INSERT OR IGNORE INTO meta (key, value) VALUES ('seed_defaults', '0')"
                    )
            else:
                cursor.execute("SELECT value FROM meta WHERE key = 'seed_defaults'")
                seed_flag = cursor.fetchone()
                if seed_flag is None or seed_flag[0] != "0":
                    cursor.execute("SELECT COUNT(*) FROM replacements")
                    rep_count = int(cursor.fetchone()[0])
                    cursor.execute("SELECT value FROM meta WHERE key = 'seeded_defaults_count'")
                    seeded_row = cursor.fetchone()
                    target_count_str = str(len(DEFAULT_CORRECTIONS))

                    if rep_count == 0:
                        now = datetime.now().isoformat()
                        for raw, corr in DEFAULT_CORRECTIONS:
                            cursor.execute(
                                """
                                INSERT OR IGNORE INTO replacements
                                (raw_text, corrected_text, count, is_active, created_at, updated_at)
                                VALUES (?, ?, 1, 1, ?, ?)
                                """,
                                (raw, corr, now, now),
                            )
                        cursor.execute(
                            "INSERT OR REPLACE INTO meta (key, value) VALUES ('seeded_defaults_count', ?)",
                            (target_count_str,),
                        )
                    elif seeded_row is None or seeded_row[0] != target_count_str:
                        # Incrementally add newly shipped built-in Torah rules to upgraded default profiles
                        # (confirmed by >= 10 existing built-in keys), never overwriting user edits or disabled rules.
                        builtin_raws = [raw for raw, _ in DEFAULT_CORRECTIONS]
                        placeholders = ",".join("?" for _ in builtin_raws)
                        cursor.execute(
                            f"SELECT COUNT(*) FROM replacements WHERE raw_text IN ({placeholders})",
                            builtin_raws,
                        )
                        existing_builtins = int(cursor.fetchone()[0])
                        if existing_builtins >= 10:
                            now = datetime.now().isoformat()
                            for raw, corr in DEFAULT_CORRECTIONS:
                                cursor.execute(
                                    """
                                    INSERT OR IGNORE INTO replacements
                                    (raw_text, corrected_text, count, is_active, created_at, updated_at)
                                    VALUES (?, ?, 1, 1, ?, ?)
                                    """,
                                    (raw, corr, now, now),
                                )
                            for w in DEFAULT_VOCABULARY:
                                cursor.execute(
                                    """
                                    INSERT OR IGNORE INTO vocabulary (word, frequency, category)
                                    VALUES (?, 5, 'talmud')
                                    """,
                                    (w,),
                                )
                            cursor.execute(
                                "INSERT OR REPLACE INTO meta (key, value) VALUES ('seeded_defaults_count', ?)",
                                (target_count_str,),
                            )

                    # Seed vocabulary if table is empty
                    cursor.execute("SELECT COUNT(*) FROM vocabulary")
                    if cursor.fetchone()[0] == 0:
                        for w in DEFAULT_VOCABULARY:
                            cursor.execute(
                                """
                                INSERT OR IGNORE INTO vocabulary (word, frequency, category)
                                VALUES (?, 5, 'talmud')
                                """,
                                (w,),
                            )

    def _validate_sqlite_backup(self, path: str) -> None:
        """Validates that a SQLite backup file is readable and contains the expected profile schema."""
        try:
            with contextlib.closing(sqlite3.connect(path)) as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='replacements'"
                )
                if cur.fetchone() is None:
                    raise ValueError("קובץ הגיבוי אינו מכיל טבלת תיקונים תקינה (replacements)")
                cur.execute("PRAGMA table_info(replacements)")
                cols = {row[1] for row in cur.fetchall()}
                required = {"raw_text", "corrected_text", "count", "is_active"}
                missing = required - cols
                if missing:
                    raise ValueError(f"מבנה מסד הנתונים בגיבוי חסר עמודות: {', '.join(sorted(missing))}")
                # Force a read to catch truncated/corrupt SQLite files
                cur.execute("SELECT COUNT(*) FROM replacements")
                cur.fetchone()
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"קובץ גיבוי SQLite פגום או לא תקין: {exc}") from exc

    # =========================================================================
    # Profile Operations (List, Create, Switch, Enable/Stack, Rename, Delete)
    # =========================================================================

    def list_profiles(self) -> List[Dict[str, Any]]:
        """Returns a list of all profiles with their metadata, rule counts, and active/enabled states."""
        with self._lock:
            result = []
            for pid, meta in self.profiles_metadata.items():
                path = self._get_profile_path(pid)
                rule_count = 0
                if pid == self.active_profile_id and self._conn is not None:
                    try:
                        cur = self._conn.cursor()
                        cur.execute("SELECT COUNT(*) FROM replacements WHERE is_active = 1")
                        rule_count = cur.fetchone()[0]
                    except Exception:
                        pass
                elif os.path.exists(path):
                    try:
                        with contextlib.closing(sqlite3.connect(path)) as c:
                            cur = c.cursor()
                            cur.execute("SELECT COUNT(*) FROM replacements WHERE is_active = 1")
                            rule_count = cur.fetchone()[0]
                    except Exception:
                        pass

                result.append({
                    "id": pid,
                    "name": meta.get("name", pid),
                    "description": meta.get("description", ""),
                    "filename": meta.get("filename", f"{pid}.db"),
                    "created_at": meta.get("created_at", ""),
                    "rule_count": rule_count,
                    "is_active": (pid == self.active_profile_id),
                    "is_enabled": (pid in self.enabled_profiles),
                })
            # Sort so active profile is at the top, followed by alphabetical
            result.sort(key=lambda p: (not p["is_active"], p["name"]))
            return result

    def get_active_profile_id(self) -> str:
        with self._lock:
            return self.active_profile_id

    def get_active_profile_name(self) -> str:
        with self._lock:
            meta = self.profiles_metadata.get(self.active_profile_id, {})
            return meta.get("name", self.active_profile_id)

    def set_active_profile(self, profile_id: str, keep_stacked: bool = False) -> bool:
        """
        Switches the active profile (where new learning is saved).
        By default (`keep_stacked=False`), isolates `enabled_profiles` to `[profile_id]`
        so another scribe's rules do not silently bleed into the active profile.
        Pass `keep_stacked=True` (or call `set_enabled_profiles`) to stack multiple profiles.
        """
        with self._lock:
            if profile_id not in self.profiles_metadata:
                return False
            if profile_id != self.active_profile_id:
                self._switch_connection_to_profile(profile_id)
            if keep_stacked:
                if profile_id not in self.enabled_profiles:
                    self.enabled_profiles.append(profile_id)
            else:
                self.enabled_profiles = [profile_id]
            self._save_profiles_config()
            self._bump_cache()
            return True

    def set_enabled_profiles(self, profile_ids: List[str]):
        """Sets which profiles contribute rules during OCR transcription (explicit multi-person stacking)."""
        with self._lock:
            cleaned: List[str] = []
            for pid in profile_ids:
                if pid in self.profiles_metadata and pid not in cleaned:
                    cleaned.append(pid)
            if self.active_profile_id not in cleaned:
                cleaned.append(self.active_profile_id)
            self.enabled_profiles = cleaned
            self._save_profiles_config()
            self._bump_cache()

    def get_enabled_profile_ids(self) -> List[str]:
        with self._lock:
            return list(self.enabled_profiles)

    def create_profile(
        self,
        name: str,
        description: str = "",
        seed_defaults: bool = True,
        auto_stack: bool = False,
    ) -> str:
        """
        Creates a new isolated handwriting profile and returns its profile_id.
        Does NOT silently add the new profile to `enabled_profiles` unless `auto_stack=True`.
        """
        with self._lock:
            name = name.strip()
            if not name:
                raise ValueError("שם הפרופיל אינו יכול להיות ריק")

            base_id = _sanitize_profile_slug(name, fallback="profile")
            pid = base_id
            idx = 1
            while pid in self.profiles_metadata:
                pid = f"{base_id}_{idx}"
                idx += 1

            filename = f"{pid}.db"
            target_path = os.path.join(self.profiles_dir, filename)

            with contextlib.closing(sqlite3.connect(target_path)) as conn:
                self._init_db(conn, seed_defaults=seed_defaults)

            self.profiles_metadata[pid] = {
                "id": pid,
                "name": name,
                "description": description,
                "filename": filename,
                "created_at": datetime.now().isoformat(),
            }
            if auto_stack and pid not in self.enabled_profiles:
                self.enabled_profiles.append(pid)
                self._bump_cache()
            self._save_profiles_config()
            return pid

    def rename_profile(self, profile_id: str, new_name: str, new_description: str = None) -> bool:
        with self._lock:
            new_name = new_name.strip()
            if not new_name or profile_id not in self.profiles_metadata:
                return False
            self.profiles_metadata[profile_id]["name"] = new_name
            if new_description is not None:
                self.profiles_metadata[profile_id]["description"] = new_description
            self._save_profiles_config()
            return True

    def delete_profile(self, profile_id: str) -> bool:
        """Deletes a profile. Cannot delete if it is the only remaining profile."""
        with self._lock:
            if profile_id not in self.profiles_metadata or len(self.profiles_metadata) <= 1:
                return False

            if profile_id == self.active_profile_id:
                other_pids = [p for p in self.profiles_metadata if p != profile_id]
                self.set_active_profile(other_pids[0])

            filename = self.profiles_metadata[profile_id].get("filename")
            if filename:
                path = os.path.join(self.profiles_dir, filename)
                if os.path.exists(path):
                    try:
                        os.remove(path)
                    except Exception:
                        pass

            if profile_id in self.enabled_profiles:
                self.enabled_profiles.remove(profile_id)
            del self.profiles_metadata[profile_id]
            self._save_profiles_config()
            self._bump_cache()
            return True

    def duplicate_profile(self, profile_id: str, new_name: str) -> str:
        """Clones an existing profile and all its learned rules into a new isolated profile."""
        with self._lock:
            if profile_id not in self.profiles_metadata:
                raise ValueError("פרופיל המקור אינו קיים")

            new_pid = self.create_profile(
                new_name,
                description=f"עותק של {self.profiles_metadata[profile_id]['name']}",
                seed_defaults=False,
                auto_stack=False,
            )
            src_path = self._get_profile_path(profile_id)
            dst_path = self._get_profile_path(new_pid)

            with contextlib.closing(sqlite3.connect(src_path)) as src_conn:
                with contextlib.closing(sqlite3.connect(dst_path)) as dst_conn:
                    src_conn.backup(dst_conn)

            return new_pid

    # =========================================================================
    # Backup, Restore & Profile Merging
    # =========================================================================

    def quick_backup(self, profile_id: str = None) -> str:
        """Creates an instant timestamped backup of a profile in the backups directory."""
        with self._lock:
            if profile_id is None:
                profile_id = self.active_profile_id

            meta = self.profiles_metadata.get(profile_id, {})
            pname = meta.get("name", profile_id)
            safe_pname = _sanitize_profile_slug(pname, fallback="profile")
            now = datetime.now()
            timestamp = now.strftime("%Y%m%d_%H%M%S") + f"_{now.microsecond // 1000:03d}"
            backup_filename = f"OhrHaKsav_Backup_{safe_pname}_{timestamp}.ohrhaksav"
            target_path = os.path.join(self.backups_dir, backup_filename)
            counter = 1
            while os.path.exists(target_path):
                backup_filename = f"OhrHaKsav_Backup_{safe_pname}_{timestamp}_{counter}.ohrhaksav"
                target_path = os.path.join(self.backups_dir, backup_filename)
                counter += 1

            self.backup_profile(profile_id, target_path)
            return target_path

    def backup_profile(self, profile_id: str, target_file_path: str) -> bool:
        """Backs up a single profile SQLite database using the SQLite backup API."""
        with self._lock:
            src_path = self._get_profile_path(profile_id)
            if not os.path.exists(src_path):
                return False

            os.makedirs(os.path.dirname(os.path.abspath(target_file_path)), exist_ok=True)
            with contextlib.closing(sqlite3.connect(src_path)) as src_conn:
                with contextlib.closing(sqlite3.connect(target_file_path)) as dst_conn:
                    src_conn.backup(dst_conn)
            return True

    def restore_profile(
        self,
        source_file_path: str,
        profile_name: str = "",
        as_new_profile: bool = True,
    ) -> str:
        """
        Restores a profile from a .ohrhaksav, .ksavbackup, .db, or .json file.
        Validates backup format & SQLite schema BEFORE closing `self._conn` or mutating active state.
        If `as_new_profile` is True, creates a new isolated profile.
        If False, restores into the currently active profile (creates a safety backup first).
        """
        with self._lock:
            if not os.path.exists(source_file_path):
                raise FileNotFoundError(f"קובץ הגיבוי לא נמצא: {source_file_path}")

            # JSON file restore/import
            if source_file_path.lower().endswith(".json"):
                with open(source_file_path, "r", encoding="utf-8") as f:
                    raw_rules = json.load(f)
                valid_rules = _validate_json_rules(raw_rules)

                self.quick_backup(self.active_profile_id)

                if as_new_profile:
                    name = profile_name or f"שוחזר מ-{os.path.basename(source_file_path)}"
                    target_pid = self.create_profile(name, seed_defaults=False, auto_stack=False)
                    target_path = self._get_profile_path(target_pid)
                    try:
                        with contextlib.closing(sqlite3.connect(target_path)) as conn:
                            with conn:
                                cur = conn.cursor()
                                now = datetime.now().isoformat()
                                for raw_t, corr_t, cnt, active_flag in valid_rules:
                                    cur.execute(
                                        """
                                        INSERT OR IGNORE INTO replacements
                                        (raw_text, corrected_text, count, is_active, created_at, updated_at)
                                        VALUES (?, ?, ?, ?, ?, ?)
                                        """,
                                        (raw_t, corr_t, cnt, active_flag, now, now),
                                    )
                    except Exception:
                        self.delete_profile(target_pid)
                        raise
                    return target_pid
                else:
                    now = datetime.now().isoformat()
                    with self._get_connection() as conn:
                        cur = conn.cursor()
                        for raw_t, corr_t, cnt, active_flag in valid_rules:
                            cur.execute(
                                """
                                INSERT INTO replacements (raw_text, corrected_text, count, is_active, created_at, updated_at)
                                VALUES (?, ?, ?, ?, ?, ?)
                                ON CONFLICT(raw_text) DO UPDATE SET
                                    count = CASE
                                        WHEN replacements.corrected_text = excluded.corrected_text
                                        THEN replacements.count + excluded.count
                                        ELSE excluded.count
                                    END,
                                    corrected_text = excluded.corrected_text,
                                    is_active = excluded.is_active,
                                    updated_at = excluded.updated_at
                                """,
                                (raw_t, corr_t, cnt, active_flag, now, now),
                            )
                        conn.commit()
                    self._bump_cache()
                    return self.active_profile_id

            # SQLite DB / .ohrhaksav / .ksavbackup file restore:
            # ALWAYS validate schema BEFORE closing self._conn or creating a profile!
            self._validate_sqlite_backup(source_file_path)

            # Safety backup of active profile first
            self.quick_backup(self.active_profile_id)

            if as_new_profile:
                name = profile_name or f"שוחזר מ-{os.path.splitext(os.path.basename(source_file_path))[0]}"
                target_pid = self.create_profile(name, seed_defaults=False, auto_stack=False)
                target_path = self._get_profile_path(target_pid)
                try:
                    with contextlib.closing(sqlite3.connect(source_file_path)) as src_conn:
                        with contextlib.closing(sqlite3.connect(target_path)) as dst_conn:
                            src_conn.backup(dst_conn)
                            self._init_db(dst_conn, seed_defaults=False)
                except Exception:
                    self.delete_profile(target_pid)
                    raise
                return target_pid
            else:
                target_path = self._get_profile_path(self.active_profile_id)
                if self._conn is not None:
                    self._conn.close()
                    self._conn = None
                try:
                    with contextlib.closing(sqlite3.connect(source_file_path)) as src_conn:
                        with contextlib.closing(sqlite3.connect(target_path)) as dst_conn:
                            src_conn.backup(dst_conn)
                finally:
                    # Always restore live active connection even if backup raised an error
                    self._switch_connection_to_profile(self.active_profile_id)
                return self.active_profile_id

    def merge_profiles(self, source_path_or_pid: str) -> int:
        """
        Merges learned rules and vocabulary from another profile or backup file into the active profile.
        Returns the number of rules inserted or updated.
        """
        with self._lock:
            if source_path_or_pid in self.profiles_metadata:
                source_path = self._get_profile_path(source_path_or_pid)
            else:
                source_path = source_path_or_pid

            if not os.path.exists(source_path):
                raise FileNotFoundError(f"קובץ המקור למיזוג אינו קיים: {source_path}")

            merged_count = 0
            now = datetime.now().isoformat()

            if source_path.lower().endswith(".json"):
                with open(source_path, "r", encoding="utf-8") as f:
                    raw_rules = json.load(f)
                valid_rules = _validate_json_rules(raw_rules)
                with self._get_connection() as dst_conn:
                    dst_cur = dst_conn.cursor()
                    for raw_t, corr_t, cnt, active_flag in valid_rules:
                        dst_cur.execute(
                            """
                            INSERT INTO replacements (raw_text, corrected_text, count, is_active, created_at, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?)
                            ON CONFLICT(raw_text) DO UPDATE SET
                                count = CASE
                                    WHEN replacements.corrected_text = excluded.corrected_text
                                    THEN replacements.count + excluded.count
                                    ELSE CASE WHEN excluded.count > 0 THEN excluded.count ELSE 1 END
                                END,
                                corrected_text = excluded.corrected_text,
                                is_active = excluded.is_active,
                                updated_at = excluded.updated_at
                            WHERE excluded.is_active = 1 OR replacements.is_active = 0
                            """,
                            (raw_t, corr_t, cnt, active_flag, now, now),
                        )
                        if dst_cur.rowcount > 0:
                            merged_count += 1
                    dst_conn.commit()
                self._bump_cache()
                return merged_count

            # Guard against merging the active profile SQLite file into itself (would double counts!)
            if self.db_path and os.path.realpath(source_path) == os.path.realpath(self.db_path):
                return 0

            self._validate_sqlite_backup(source_path)

            with contextlib.closing(sqlite3.connect(source_path)) as src_conn:
                src_cur = src_conn.cursor()
                with self._get_connection() as dst_conn:
                    dst_cur = dst_conn.cursor()

                    # Merge replacements (reset count on target change; never let disabled source overwrite active target!)
                    src_cur.execute("SELECT raw_text, corrected_text, count, is_active FROM replacements")
                    for raw, corr, cnt, active in src_cur.fetchall():
                        dst_cur.execute(
                            """
                            INSERT INTO replacements (raw_text, corrected_text, count, is_active, created_at, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?)
                            ON CONFLICT(raw_text) DO UPDATE SET
                                count = CASE
                                    WHEN replacements.corrected_text = excluded.corrected_text
                                    THEN replacements.count + excluded.count
                                    ELSE CASE WHEN excluded.count > 0 THEN excluded.count ELSE 1 END
                                END,
                                corrected_text = excluded.corrected_text,
                                is_active = excluded.is_active,
                                updated_at = excluded.updated_at
                            WHERE excluded.is_active = 1 OR replacements.is_active = 0
                            """,
                            (raw, corr, cnt, active, now, now),
                        )
                        if dst_cur.rowcount > 0:
                            merged_count += 1

                    # Merge vocabulary if table exists in source
                    src_cur.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name='vocabulary'"
                    )
                    if src_cur.fetchone() is not None:
                        src_cur.execute("SELECT word, frequency, category FROM vocabulary")
                        for word, freq, cat in src_cur.fetchall():
                            dst_cur.execute(
                                """
                                INSERT INTO vocabulary (word, frequency, category)
                                VALUES (?, ?, ?)
                                ON CONFLICT(word) DO UPDATE SET frequency = vocabulary.frequency + excluded.frequency
                                """,
                                (word, freq, cat),
                            )

                    dst_conn.commit()

            self._bump_cache()
            return merged_count

    # =========================================================================
    # Rule Queries, Editing, Undo & Learning (Multi-Profile Aware)
    # =========================================================================

    @staticmethod
    def _row_to_rule_dict(row: tuple, profile_id: str, profile_name: str) -> Dict[str, Any]:
        raw_val, corr_val = row[1], row[2]
        return {
            "id": row[0],
            "raw_text": raw_val,
            "corrected_text": corr_val,
            "count": row[3],
            "is_active": bool(row[4]),
            "created_at": row[5] or "",
            "updated_at": row[6] or "",
            "profile_id": profile_id,
            "profile_name": profile_name,
            "source": "default" if (raw_val, corr_val) in _DEFAULT_PAIR_SET else "learned",
        }

    def get_all_replacements(
        self,
        active_only: bool = True,
        include_all_enabled: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Retrieves replacement rules (including `created_at` and `source`).
        If `include_all_enabled` is True, aggregates rules across all enabled profiles.
        Active profile rules take precedence over secondary profiles.
        """
        with self._lock:
            select_sql = (
                "SELECT id, raw_text, corrected_text, count, is_active, created_at, updated_at "
                "FROM replacements"
            )
            if not include_all_enabled or len(self.enabled_profiles) <= 1 or self._standalone_mode:
                query = select_sql
                if active_only:
                    query += " WHERE is_active = 1"
                query += " ORDER BY count DESC, raw_text ASC"
                cursor = self._get_connection().cursor()
                cursor.execute(query)
                rows = cursor.fetchall()
                pname = self.get_active_profile_name()
                return [self._row_to_rule_dict(r, self.active_profile_id, pname) for r in rows]

            # Multi-Profile Aggregate:
            # Load secondary profiles first, then active profile so active overrides
            combined_rules: Dict[str, Dict[str, Any]] = {}

            # 1. Secondary profiles
            for pid in self.enabled_profiles:
                if pid == self.active_profile_id:
                    continue
                path = self._get_profile_path(pid)
                if not os.path.exists(path):
                    continue
                pname = self.profiles_metadata.get(pid, {}).get("name", pid)
                try:
                    with contextlib.closing(sqlite3.connect(path)) as conn:
                        cur = conn.cursor()
                        query = select_sql + (" WHERE is_active = 1" if active_only else "")
                        cur.execute(query)
                        for r in cur.fetchall():
                            raw_key = r[1]
                            combined_rules[raw_key] = self._row_to_rule_dict(r, pid, pname)
                except Exception:
                    pass

            # 2. Active profile (overrides secondary)
            cursor = self._get_connection().cursor()
            query = select_sql + (" WHERE is_active = 1" if active_only else "")
            cursor.execute(query)
            active_pname = self.get_active_profile_name()
            for r in cursor.fetchall():
                raw_key = r[1]
                combined_rules[raw_key] = self._row_to_rule_dict(r, self.active_profile_id, active_pname)

            results = list(combined_rules.values())
            results.sort(key=lambda r: (r["count"], len(r["raw_text"])), reverse=True)
            return results

    def add_or_update_replacement(self, raw_text: str, corrected_text: str, increment: int = 1) -> bool:
        raw_text = raw_text.strip()
        corrected_text = corrected_text.strip()
        if not raw_text or not corrected_text or raw_text == corrected_text:
            return False

        inc = max(1, int(increment))
        now = datetime.now().isoformat()
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    INSERT INTO replacements (raw_text, corrected_text, count, is_active, created_at, updated_at)
                    VALUES (?, ?, ?, 1, ?, ?)
                    ON CONFLICT(raw_text) DO UPDATE SET
                        count = CASE
                            WHEN replacements.corrected_text = excluded.corrected_text
                            THEN replacements.count + excluded.count
                            ELSE excluded.count
                        END,
                        corrected_text = excluded.corrected_text,
                        is_active = 1,
                        updated_at = excluded.updated_at
                    """,
                    (raw_text, corrected_text, inc, now, now),
                )
                conn.commit()
            self._bump_cache()
        return True

    def update_replacement(self, replacement_id: int, raw_text: str, corrected_text: str) -> bool:
        """Inline-edits an existing replacement rule by ID."""
        raw_text = raw_text.strip()
        corrected_text = corrected_text.strip()
        if not raw_text or not corrected_text or raw_text == corrected_text:
            return False

        now = datetime.now().isoformat()
        with self._lock:
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute(
                        """
                        UPDATE replacements
                        SET raw_text = ?, corrected_text = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (raw_text, corrected_text, now, replacement_id),
                    )
                    conn.commit()
                    changed = cursor.rowcount > 0
            except sqlite3.IntegrityError:
                return False
            if changed:
                self._bump_cache()
            return changed

    def delete_replacement(self, replacement_id: int) -> bool:
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM replacements WHERE id = ?", (replacement_id,))
                conn.commit()
                changed = cursor.rowcount > 0
            if changed:
                self._bump_cache()
            return changed

    def toggle_replacement(self, replacement_id: int, active: bool) -> bool:
        now = datetime.now().isoformat()
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE replacements SET is_active = ?, updated_at = ? WHERE id = ?",
                    (1 if active else 0, now, replacement_id),
                )
                conn.commit()
                changed = cursor.rowcount > 0
            if changed:
                self._bump_cache()
            return changed

    def disable_rule_by_raw(self, raw_text: str) -> bool:
        """
        1-click revert/disable for a rule by its raw OCR string in the active profile.
        Also persists a disabled override if the rule originated from BUILTIN_CURSIVE_FIXES.
        """
        raw_text = (raw_text or "").strip()
        if not raw_text:
            return False

        now = datetime.now().isoformat()
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE replacements SET is_active = 0, updated_at = ? WHERE raw_text = ?",
                    (now, raw_text),
                )
                changed = cursor.rowcount > 0
                if not changed:
                    fallback_target = (
                        BUILTIN_CURSIVE_FIXES.get(raw_text)
                        or _CONTEXTUAL_ACRONYM_TARGETS.get(raw_text)
                    )
                    if fallback_target:
                        cursor.execute(
                            """
                            INSERT INTO replacements (raw_text, corrected_text, count, is_active, created_at, updated_at)
                            VALUES (?, ?, 1, 0, ?, ?)
                            """,
                            (raw_text, fallback_target, now, now),
                        )
                        changed = True
                conn.commit()
            if changed:
                self._bump_cache()
            return changed

    def extract_corrections(self, raw_text: str, corrected_text: str) -> List[Tuple[str, str]]:
        """
        Extracts candidate (raw, corrected) replacement pairs from proofreading edits
        WITHOUT writing to the database. Delegates to core.rule_engine.extract_corrections.
        """
        return extract_corrections(raw_text, corrected_text)

    def extract_corrections_with_context(self, raw_text: str, corrected_text: str) -> List[Dict[str, str]]:
        """
        Extracts candidate replacement dicts {'raw_text', 'corrected_text', 'context'}
        WITHOUT writing to the database. Delegates to core.rule_engine.extract_corrections_with_context.
        """
        return extract_corrections_with_context(raw_text, corrected_text)

    @staticmethod
    def _extract_char_substitutions(raw_sub: str, corr_sub: str) -> List[Tuple[str, str]]:
        """Extracts single-Hebrew-character substitutions aligned between raw & corrected single words."""
        if not raw_sub or not corr_sub or " " in raw_sub or " " in corr_sub:
            return []
        if not (_HEBREW_CHAR_ONLY_RE.search(raw_sub) and _HEBREW_CHAR_ONLY_RE.search(corr_sub)):
            return []
        if abs(len(raw_sub) - len(corr_sub)) > 1:
            return []
        subs: List[Tuple[str, str]] = []
        sm = difflib.SequenceMatcher(None, raw_sub, corr_sub, autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "replace" and (i2 - i1) == 1 and (j2 - j1) == 1:
                rc, cc = raw_sub[i1], corr_sub[j1]
                if _HEBREW_CHAR_ONLY_RE.match(rc) and _HEBREW_CHAR_ONLY_RE.match(cc) and rc != cc:
                    subs.append((rc, cc))
        return subs

    def commit_corrections(
        self,
        pairs: List[Tuple[str, str]],
        page_name: str = "",
        raw_text: str = "",
        corrected_text: str = "",
    ) -> List[Tuple[str, str]]:
        """Saves approved (raw, corrected) pairs into the ACTIVE profile, tracking exact undo snapshots & writer char confusions."""
        learned: List[Tuple[str, str]] = []
        prev_rules: Dict[str, Any] = {}
        char_deltas: List[Tuple[str, str]] = []
        vocab_words: List[str] = []
        now = datetime.now().isoformat()
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                for raw_sub, corr_sub in pairs:
                    raw_sub = raw_sub.strip()
                    corr_sub = corr_sub.strip()
                    if raw_sub and corr_sub and raw_sub != corr_sub:
                        if raw_sub not in prev_rules:
                            cursor.execute(
                                "SELECT corrected_text, count, is_active, created_at, updated_at FROM replacements WHERE raw_text = ?",
                                (raw_sub,),
                            )
                            prev_row = cursor.fetchone()
                            prev_rules[raw_sub] = (
                                {
                                    "corrected_text": prev_row[0],
                                    "count": int(prev_row[1]),
                                    "is_active": int(prev_row[2]),
                                    "created_at": prev_row[3] or now,
                                    "updated_at": prev_row[4] or now,
                                }
                                if prev_row is not None
                                else None
                            )
                        cursor.execute(
                            """
                            INSERT INTO replacements (raw_text, corrected_text, count, is_active, created_at, updated_at)
                            VALUES (?, ?, 1, 1, ?, ?)
                            ON CONFLICT(raw_text) DO UPDATE SET
                                count = CASE
                                    WHEN replacements.corrected_text = excluded.corrected_text
                                    THEN replacements.count + 1
                                    ELSE 1
                                END,
                                corrected_text = excluded.corrected_text,
                                is_active = 1,
                                updated_at = excluded.updated_at
                            """,
                            (raw_sub, corr_sub, now, now),
                        )
                        learned.append((raw_sub, corr_sub))
                        for rc, cc in self._extract_char_substitutions(raw_sub, corr_sub):
                            char_deltas.append((rc, cc))
                            cursor.execute(
                                """
                                INSERT INTO char_confusions (raw_ch, corr_ch, count)
                                VALUES (?, ?, 1)
                                ON CONFLICT(raw_ch, corr_ch) DO UPDATE SET count = char_confusions.count + 1
                                """,
                                (rc, cc),
                            )

                if corrected_text:
                    # Keep Hebrew geresh/gershayim attached (רש"י, בס"ד, תוס') cleanly for WordLM
                    vocab_words = sorted({
                        tok
                        for tok in tokenize_for_diff(corrected_text)
                        if _HEBREW_CHAR_ONLY_RE.search(tok) and len(tok) >= 2
                    })
                    for w in vocab_words:
                        cursor.execute(
                            """
                            INSERT INTO vocabulary (word, frequency, category)
                            VALUES (?, 1, 'learned')
                            ON CONFLICT(word) DO UPDATE SET frequency = vocabulary.frequency + 1
                            """,
                            (w,),
                        )

                if page_name or learned:
                    pairs_json = json.dumps(learned, ensure_ascii=False)
                    prev_state_json = json.dumps(
                        {
                            "prev_rules": prev_rules,
                            "vocab_words": vocab_words,
                            "char_deltas": char_deltas,
                        },
                        ensure_ascii=False,
                    )
                    cursor.execute(
                        """
                        INSERT INTO history (page_name, raw_line, corrected_line, timestamp, pairs_json, prev_state_json)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (page_name, raw_text[:500], corrected_text[:500], now, pairs_json, prev_state_json),
                    )

                conn.commit()
            self._bump_cache()

        return learned

    def learn_from_corrections(
        self,
        raw_text: str,
        corrected_text: str,
        page_name: str = "",
    ) -> List[Tuple[str, str]]:
        """
        Learns corrections from user proofreading into the ACTIVE profile.
        Returns list of (raw, corrected) pairs learned.
        """
        pairs = self.extract_corrections(raw_text, corrected_text)
        return self.commit_corrections(
            pairs, page_name=page_name, raw_text=raw_text, corrected_text=corrected_text
        )

    def get_history(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Returns recent learning history sessions for the active profile."""
        with self._lock:
            cursor = self._get_connection().cursor()
            cursor.execute(
                """
                SELECT id, page_name, raw_line, corrected_line, timestamp, pairs_json
                FROM history
                ORDER BY id DESC
                LIMIT ?
                """,
                (max(1, int(limit)),),
            )
            rows = cursor.fetchall()
            out: List[Dict[str, Any]] = []
            for r in rows:
                parsed_pairs: List[Tuple[str, str]] = []
                if r[5]:
                    try:
                        loaded = json.loads(r[5])
                        if isinstance(loaded, list):
                            parsed_pairs = [
                                (str(item[0]), str(item[1]))
                                for item in loaded
                                if isinstance(item, (list, tuple)) and len(item) >= 2
                            ]
                    except Exception:
                        parsed_pairs = []
                out.append({
                    "id": r[0],
                    "page_name": r[1] or "",
                    "raw_line": r[2] or "",
                    "corrected_line": r[3] or "",
                    "timestamp": r[4] or "",
                    "pairs": parsed_pairs,
                    "pairs_count": len(parsed_pairs),
                })
            return out

    def undo_last_learn(self) -> Dict[str, Any]:
        """
        Rolls back the most recent learning history session in the active profile:
        decrements (or deletes when count <= 1) each learned rule from that session
        and removes the history row.
        Returns `{"undone": count, "page_name": ..., "pairs": [...]}`.
        """
        now = datetime.now().isoformat()
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT id, page_name, raw_line, corrected_line, pairs_json, prev_state_json
                    FROM history
                    ORDER BY id DESC
                    LIMIT 1
                    """
                )
                row = cursor.fetchone()
                if row is None:
                    return {"undone": 0, "page_name": "", "pairs": []}

                hist_id, page_name, raw_line, corrected_line, pairs_json, prev_state_json = row
                pairs: List[Tuple[str, str]] = []
                if pairs_json:
                    try:
                        loaded = json.loads(pairs_json)
                        if isinstance(loaded, list):
                            pairs = [
                                (str(item[0]), str(item[1]))
                                for item in loaded
                                if isinstance(item, (list, tuple)) and len(item) >= 2
                            ]
                    except Exception:
                        pairs = []
                elif raw_line and corrected_line:
                    pairs = extract_corrections(raw_line, corrected_line)

                prev_state: Dict[str, Any] = {}
                if prev_state_json:
                    try:
                        loaded_ps = json.loads(prev_state_json)
                        if isinstance(loaded_ps, dict):
                            prev_state = loaded_ps
                    except Exception:
                        prev_state = {}

                undone = 0
                prev_rules = prev_state.get("prev_rules")
                has_snapshot = isinstance(prev_state, dict) and (
                    (isinstance(prev_rules, dict) and bool(prev_rules))
                    or bool(prev_state.get("vocab_words"))
                    or bool(prev_state.get("char_deltas"))
                )
                if has_snapshot:
                    if isinstance(prev_rules, dict):
                        for raw_sub, snap in prev_rules.items():
                            if snap is None:
                                cursor.execute("DELETE FROM replacements WHERE raw_text = ?", (raw_sub,))
                                undone += cursor.rowcount
                            elif isinstance(snap, dict):
                                cursor.execute(
                                    """
                                    INSERT INTO replacements (raw_text, corrected_text, count, is_active, created_at, updated_at)
                                    VALUES (?, ?, ?, ?, ?, ?)
                                    ON CONFLICT(raw_text) DO UPDATE SET
                                        corrected_text = excluded.corrected_text,
                                        count = excluded.count,
                                        is_active = excluded.is_active,
                                        created_at = excluded.created_at,
                                        updated_at = excluded.updated_at
                                    """,
                                    (
                                        raw_sub,
                                        snap.get("corrected_text", ""),
                                        max(1, int(snap.get("count", 1))),
                                        int(snap.get("is_active", 1)),
                                        snap.get("created_at", now),
                                        snap.get("updated_at", now),
                                    ),
                                )
                                undone += 1
                    vocab_reverted = 0
                    for w in prev_state.get("vocab_words") or ():
                        cursor.execute("SELECT frequency FROM vocabulary WHERE word = ?", (w,))
                        vrow = cursor.fetchone()
                        if vrow is not None:
                            if int(vrow[0]) <= 1:
                                cursor.execute("DELETE FROM vocabulary WHERE word = ?", (w,))
                            else:
                                cursor.execute(
                                    "UPDATE vocabulary SET frequency = frequency - 1 WHERE word = ?",
                                    (w,),
                                )
                            vocab_reverted += 1
                    for item in prev_state.get("char_deltas") or ():
                        if isinstance(item, (list, tuple)) and len(item) >= 2:
                            rc, cc = item[0], item[1]
                            cursor.execute(
                                "SELECT count FROM char_confusions WHERE raw_ch = ? AND corr_ch = ?",
                                (rc, cc),
                            )
                            crow = cursor.fetchone()
                            if crow is not None:
                                if int(crow[0]) <= 1:
                                    cursor.execute(
                                        "DELETE FROM char_confusions WHERE raw_ch = ? AND corr_ch = ?",
                                        (rc, cc),
                                    )
                                else:
                                    cursor.execute(
                                        "UPDATE char_confusions SET count = count - 1 WHERE raw_ch = ? AND corr_ch = ?",
                                        (rc, cc),
                                    )
                    if not (isinstance(prev_rules, dict) and prev_rules) and vocab_reverted > 0:
                        undone += vocab_reverted
                else:
                    for raw_sub, corr_sub in pairs:
                        cursor.execute(
                            "SELECT id, corrected_text, count FROM replacements WHERE raw_text = ?",
                            (raw_sub,),
                        )
                        match = cursor.fetchone()
                        if match is None:
                            continue
                        rep_id, cur_corr, cur_cnt = match
                        if cur_corr != corr_sub:
                            continue
                        if int(cur_cnt) <= 1:
                            cursor.execute("DELETE FROM replacements WHERE id = ?", (rep_id,))
                        else:
                            cursor.execute(
                                "UPDATE replacements SET count = count - 1, updated_at = ? WHERE id = ?",
                                (now, rep_id),
                            )
                        undone += 1

                cursor.execute("DELETE FROM history WHERE id = ?", (hist_id,))
                conn.commit()
            self._bump_cache()

        return {"undone": undone, "page_name": page_name or "", "pairs": pairs}

    def get_profile_vocabulary_words(self, min_freq: int = 1) -> Dict[str, int]:
        """
        Returns aggregated vocabulary word frequencies across all enabled profiles
        for beam-search WordLM fusion.
        """
        vocab: Dict[str, int] = {}
        min_f = max(1, int(min_freq))
        with self._lock:
            # Active profile vocabulary + replacement target tokens
            try:
                cur = self._get_connection().cursor()
                cur.execute("SELECT word, frequency FROM vocabulary WHERE frequency >= ?", (min_f,))
                for word, freq in cur.fetchall():
                    if word:
                        vocab[word] = vocab.get(word, 0) + max(1, int(freq))
                cur.execute(
                    "SELECT corrected_text, count FROM replacements WHERE is_active = 1 AND count >= ?",
                    (min_f,),
                )
                for corr_text, freq in cur.fetchall():
                    for tok in tokenize_for_diff(corr_text or ""):
                        if _HEBREW_CHAR_ONLY_RE.search(tok) and len(tok) >= 2:
                            vocab[tok] = max(vocab.get(tok, 0), max(1, int(freq)))
            except Exception:
                pass

            # Secondary enabled profiles
            if not self._standalone_mode and len(self.enabled_profiles) > 1:
                for pid in self.enabled_profiles:
                    if pid == self.active_profile_id:
                        continue
                    path = self._get_profile_path(pid)
                    if not os.path.exists(path):
                        continue
                    try:
                        with contextlib.closing(sqlite3.connect(path)) as conn:
                            cur = conn.cursor()
                            cur.execute(
                                "SELECT word, frequency FROM vocabulary WHERE frequency >= ?",
                                (min_f,),
                            )
                            for word, freq in cur.fetchall():
                                if word:
                                    vocab[word] = vocab.get(word, 0) + max(1, int(freq))
                            cur.execute(
                                "SELECT corrected_text, count FROM replacements WHERE is_active = 1 AND count >= ?",
                                (min_f,),
                            )
                            for corr_text, freq in cur.fetchall():
                                for tok in tokenize_for_diff(corr_text or ""):
                                    if _HEBREW_CHAR_ONLY_RE.search(tok) and len(tok) >= 2:
                                        vocab[tok] = max(vocab.get(tok, 0), max(1, int(freq)))
                    except Exception:
                        pass
        return vocab

    def get_learned_cursive_swaps(self, min_count: int = 2) -> Dict[str, Tuple[str, ...]]:
        """Returns writer-specific single-character substitutions learned from the active profile's history."""
        swaps: Dict[str, List[str]] = {}
        with self._lock:
            try:
                cur = self._get_connection().cursor()
                cur.execute(
                    "SELECT raw_ch, corr_ch FROM char_confusions WHERE count >= ? ORDER BY count DESC",
                    (max(1, int(min_count)),),
                )
                for rc, cc in cur.fetchall():
                    if rc and cc and rc != cc:
                        lst = swaps.setdefault(rc, [])
                        if cc not in lst:
                            lst.append(cc)
            except Exception:
                pass
        return {k: tuple(v) for k, v in swaps.items()}

    def _resolve_cursive_swap(self, word: str, known_targets: set) -> Optional[str]:
        """Backward-compatible wrapper around core.rule_engine.resolve_cursive_swap."""
        return resolve_cursive_swap(
            word,
            known_targets,
            is_common_hebrew_fn=self._is_common_hebrew,
            lexicon_freq_fn=self._get_hebrew_word_freq,
            extra_swaps=self.get_learned_cursive_swaps(min_count=2),
        )

    def _get_compiled_applier(self) -> CompiledRuleApplier:
        """Builds and caches a CompiledRuleApplier keyed on `_cache_version`."""
        with self._lock:
            if (
                self._applier_cache is not None
                and self._applier_cache_version == self._cache_version
            ):
                return self._applier_cache

            # Start with built-in cursive fixes, removing any rules explicitly disabled in active profile
            rule_map: Dict[str, str] = dict(BUILTIN_CURSIVE_FIXES)
            disabled_raws: set = set()
            try:
                cur = self._get_connection().cursor()
                cur.execute("SELECT raw_text FROM replacements WHERE is_active = 0")
                for (disabled_raw,) in cur.fetchall():
                    if disabled_raw:
                        disabled_raws.add(disabled_raw)
            except Exception:
                pass

            # Overlay active user/profile rules (active profile wins over secondary),
            # then enforce active-profile disables even if a stacked secondary profile enables that rule!
            replacements = self.get_all_replacements(active_only=True, include_all_enabled=True)
            for rule in replacements:
                raw = rule["raw_text"]
                corr = rule["corrected_text"]
                if raw and corr and raw != corr:
                    rule_map[raw] = corr

            for d_raw in disabled_raws:
                rule_map.pop(d_raw, None)

            # Known Hebrew targets for cursive-swap resolution
            known_targets = set(TORAH_CURSIVE_TARGETS)
            try:
                vocab = self.get_profile_vocabulary_words(min_freq=2)
                for w in vocab:
                    if len(w) >= 4:
                        known_targets.add(w)
            except Exception:
                pass

            def _is_protected(word: str, _disabled=frozenset(disabled_raws)) -> bool:
                if word in _disabled:
                    return True
                return self._is_common_hebrew(word)

            # Track built-in cursive/default keys that were NOT explicitly learned by the user
            learned_raws = {
                rule["raw_text"]
                for rule in replacements
                if rule.get("source") == "learned"
            }
            cursive_only_keys = (
                set(BUILTIN_CURSIVE_FIXES.keys()) | {raw for raw, _ in DEFAULT_CORRECTIONS}
            ) - learned_raws

            applier = CompiledRuleApplier(
                rule_map=rule_map,
                known_targets=known_targets,
                is_common_hebrew_fn=_is_protected,
                enable_contextual_acronyms=True,
                disabled_contextual_acronyms=disabled_raws & set(_CONTEXTUAL_ACRONYM_TARGETS.keys()),
                lexicon_freq_fn=self._get_hebrew_word_freq,
                extra_swaps=self.get_learned_cursive_swaps(min_count=2),
                cursive_only_keys=cursive_only_keys,
            )
            self._applier_cache = applier
            self._applier_cache_version = self._cache_version
            return applier

    def apply_corrections(
        self,
        text: str,
        line_lang: str = "he",
        allow_cursive_swaps: bool = True,
    ) -> Tuple[str, List[Tuple[str, str]]]:
        """
        Applies active learned corrections to raw OCR text using the cached
        CompiledRuleApplier (zero per-line SQLite queries or regex recompilation).
        Supports `line_lang='he'`, `'mixed'`, and `'en'` (English lines apply only
        English/Latin user rules and never fire Hebrew rules or cursive swaps).
        When `allow_cursive_swaps=False` (printed/sefer/digital PDF lines), skips
        handwriting-only cursive swaps and built-in cursive defaults while keeping explicit user rules.
        Returns (processed_text, applied_rules_list).
        """
        if not text:
            return "", []
        applier = self._get_compiled_applier()
        return applier.apply(text, line_lang=line_lang, allow_cursive_swaps=allow_cursive_swaps)
