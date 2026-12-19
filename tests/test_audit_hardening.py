# -*- coding: utf-8 -*-
"""Regression tests for the approved P0/P1/P2 security, logic, and UX hardening fixes."""

import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.bilingual_ocr import (
    EnglishRecognizer,
    HebrewLexicon,
    _clean_english_output,
    _is_plausible_english_token,
)
from core.docx_exporter import export_notes_to_docx
from core.hebocr.wordlm import WordUnigramLM
from core.learning_engine import LearningEngine, _sanitize_profile_slug
from core.rule_engine import CompiledRuleApplier, DEFAULT_CORRECTIONS
from ui.update_dialog import (
    DownloadWorker,
    UpdateDialog,
    extract_zip_safely,
    is_allowed_update_url,
    is_valid_semver,
    is_valid_sha256_hex,
    verify_file_sha256,
)
from web import app as web_app_mod
from web.rules import StatelessLearningEngine


def test_updater_semver_and_url_allowlist():
    assert is_valid_semver("1.6.4") is True
    assert is_valid_semver("v1.6.4") is True
    assert is_valid_semver("1.6.4/../../evil") is False
    assert is_valid_semver("1.6") is False
    assert is_valid_semver("1.6.4-beta") is False

    assert is_allowed_update_url("https://github.com/aharonhakohen/OhrHaKsav/releases/download/v1.6.4/setup.exe") is True
    assert is_allowed_update_url("https://objects.githubusercontent.com/github-production-release-asset/foo") is True
    assert is_allowed_update_url("http://github.com/aharonhakohen/OhrHaKsav/releases/download/v1.6.4/setup.exe") is False
    assert is_allowed_update_url("https://evil.example.com/setup.exe") is False
    assert is_allowed_update_url("https://raw.githubusercontent.com/aharonhakohen/OhrHaKsav/main/version.json", allow_raw=True) is True
    assert is_allowed_update_url("https://raw.githubusercontent.com/aharonhakohen/OhrHaKsav/main/version.json", allow_raw=False) is False


def test_updater_sha256_fail_closed_and_download_worker():
    assert is_valid_sha256_hex("") is False
    assert is_valid_sha256_hex("abc") is False
    assert is_valid_sha256_hex("z" * 64) is False
    assert is_valid_sha256_hex("a" * 64) is True

    with tempfile.TemporaryDirectory() as tmpdir:
        sample = os.path.join(tmpdir, "payload.bin")
        with open(sample, "wb") as f:
            f.write(b"hello")
        assert verify_file_sha256(sample, "") is False
        assert verify_file_sha256(sample, "not-a-hash") is False

    # DownloadWorker must reject blank/invalid SHA-256 and invalid semver before any network call
    errors = []
    worker = DownloadWorker(
        download_url="https://github.com/aharonhakohen/OhrHaKsav/releases/download/v1.6.4/setup.exe",
        version="1.6.4",
        expected_sha256="",
    )
    worker.error.connect(errors.append)
    worker.run()
    assert errors and "SHA-256" in errors[0]

    errors.clear()
    worker_bad_ver = DownloadWorker(
        download_url="https://github.com/aharonhakohen/OhrHaKsav/releases/download/v1.6.4/setup.exe",
        version="1.6.4/../../pwn",
        expected_sha256="a" * 64,
    )
    worker_bad_ver.error.connect(errors.append)
    worker_bad_ver.run()
    assert errors and "Invalid update version" in errors[0]


def test_updater_run_local_installer_fails_closed():
    """UpdateDialog._run_local_installer must refuse execution when SHA-256 is missing/invalid."""
    from types import SimpleNamespace
    dlg = SimpleNamespace(
        latest_data={"installerSha256": ""},
        source_local_path="",
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        exe = os.path.join(tmpdir, "OhrHaKsav_Setup_v1.6.4.exe")
        with open(exe, "wb") as f:
            f.write(b"MZfake")
        with patch("ui.update_dialog.QMessageBox.critical") as mock_crit, \
             patch("ui.update_dialog.subprocess.Popen") as mock_popen:
            UpdateDialog._run_local_installer(dlg, exe)
            assert mock_crit.called
            assert not mock_popen.called


def test_extract_zip_safely_blocks_zip_slip_and_symlinks():
    with tempfile.TemporaryDirectory() as tmpdir:
        bad_zip = os.path.join(tmpdir, "traversal.zip")
        dest = os.path.join(tmpdir, "out")
        with zipfile.ZipFile(bad_zip, "w") as zf:
            zf.writestr("../escape.txt", "boom")
        with pytest.raises(ValueError):
            extract_zip_safely(bad_zip, dest)

        sym_zip = os.path.join(tmpdir, "symlink.zip")
        with zipfile.ZipFile(sym_zip, "w") as zf:
            zi = zipfile.ZipInfo("link")
            zi.external_attr = (0o120777 << 16)
            zf.writestr(zi, "/etc/passwd")
        with pytest.raises(ValueError):
            extract_zip_safely(sym_zip, dest)

        good_zip = os.path.join(tmpdir, "good.zip")
        with zipfile.ZipFile(good_zip, "w") as zf:
            zf.writestr("sub/ok.txt", "safe")
        extracted = extract_zip_safely(good_zip, dest)
        assert any(p.endswith("ok.txt") for p in extracted)
        assert os.path.exists(os.path.join(dest, "sub", "ok.txt"))


def test_default_corrections_preserve_valid_aramaic_words():
    raw_keys = {raw for raw, _ in DEFAULT_CORRECTIONS}
    for word in ("שיעורא", "שיעורה", "שיעורו", "כן בסיבן"):
        assert word not in raw_keys, f"{word} should not be unconditionally replaced"


def test_per_acronym_disable_in_compiled_applier_and_engines():
    text = "כתב ראש וכתב הנציב"
    applier = CompiledRuleApplier({}, set(), enable_contextual_acronyms=True, disabled_contextual_acronyms={"ראש"})
    out, applied = applier.apply(text)
    assert 'רא"ש' not in out
    assert 'הנצי"ב' in out
    assert ("הנציב", 'הנצי"ב') in applied

    # Stateless web engine
    sle = StatelessLearningEngine(
        [{"raw_text": "ראש", "corrected_text": 'רא"ש', "count": 1, "is_active": False}]
    )
    out_web, _ = sle.apply_corrections(text)
    assert 'רא"ש' not in out_web
    assert 'הנצי"ב' in out_web

    # Desktop SQLite LearningEngine
    with tempfile.TemporaryDirectory() as tmpdir:
        le = LearningEngine(app_dir=tmpdir)
        try:
            le.add_or_update_replacement("ראש", 'רא"ש')
            le.disable_rule_by_raw("ראש")
            out_dt, _ = le.apply_corrections(text)
            assert 'רא"ש' not in out_dt
            assert 'הנצי"ב' in out_dt
        finally:
            le.close()


def test_learning_engine_hardening():
    assert _sanitize_profile_slug("CON") == "con_prof"
    assert _sanitize_profile_slug("../evil/name") == "evil_name"

    with tempfile.TemporaryDirectory() as tmpdir:
        le = LearningEngine(app_dir=tmpdir)
        try:
            # Containment check keeps traversal profile IDs and tampered metadata strictly inside profiles_dir
            real_profiles_dir = os.path.realpath(le.profiles_dir)
            trav_path = os.path.realpath(le._get_profile_path("../../escape"))
            assert os.path.commonpath([real_profiles_dir, trav_path]) == real_profiles_dir
            le.profiles_metadata["tampered"] = {"id": "tampered", "name": "Tampered", "filename": r"..\..\evil.db"}
            tampered_path = os.path.realpath(le._get_profile_path("tampered"))
            assert os.path.commonpath([real_profiles_dir, tampered_path]) == real_profiles_dir
            le.profiles_metadata.pop("tampered", None)

            # quick_backup produces unique filenames even when called twice back-to-back
            b1 = le.quick_backup()
            b2 = le.quick_backup()
            assert b1 != b2 and os.path.exists(b1) and os.path.exists(b2)

            # JSON restore preserves is_active and validates schema
            bad_json = os.path.join(tmpdir, "bad.json")
            with open(bad_json, "w", encoding="utf-8") as f:
                json.dump({"not": "a list"}, f)
            with pytest.raises(ValueError):
                le.restore_profile(bad_json, as_new_profile=True)

            good_json = os.path.join(tmpdir, "rules.json")
            with open(good_json, "w", encoding="utf-8") as f:
                json.dump(
                    [
                        {"raw_text": "אאא", "corrected_text": "בבב", "count": 2, "is_active": False},
                        {"raw_text": "גגג", "corrected_text": "דדד", "count": 3, "is_active": True},
                    ],
                    f,
                )
            new_pid = le.restore_profile(good_json, profile_name="RestoredJSON", as_new_profile=True)
            le.set_active_profile(new_pid)
            rules_by_raw = {r["raw_text"]: r for r in le.get_all_replacements(active_only=False)}
            assert rules_by_raw["אאא"]["is_active"] == 0
            assert rules_by_raw["גגג"]["is_active"] == 1

            # JSON merge preserves is_active
            merge_json = os.path.join(tmpdir, "merge.json")
            with open(merge_json, "w", encoding="utf-8") as f:
                json.dump(
                    [{"raw_text": "ההה", "corrected_text": "ווו", "count": 1, "is_active": False}],
                    f,
                )
            le.merge_profiles(merge_json)
            assert {r["raw_text"]: r for r in le.get_all_replacements(active_only=False)}["ההה"]["is_active"] == 0

            # SQLite self-merge returns 0 safely
            assert le.merge_profiles(new_pid) == 0

            # SQLite merge: disabled source rule does not overwrite active destination rule
            src_pid = le.create_profile("SourceDisabled", seed_defaults=False, auto_stack=False)
            src_path = le._get_profile_path(src_pid)
            with contextlib.closing(sqlite3.connect(src_path)) as conn:
                with conn:
                    conn.execute(
                        "INSERT INTO replacements (raw_text, corrected_text, count, is_active, created_at, updated_at) "
                        "VALUES ('גגג', 'זזז', 5, 0, '2026-01-01', '2026-01-01')"
                    )
            le.merge_profiles(src_pid)
            r_ggg = {r["raw_text"]: r for r in le.get_all_replacements(active_only=False)}["גגג"]
            assert r_ggg["is_active"] == 1
            assert r_ggg["corrected_text"] == "דדד"

            # Vocab-only learn undo rolls back vocabulary words even when prev_rules is empty
            with le._get_connection() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO vocabulary (word, frequency) VALUES ('ווקאבייחודי', 1)"
                )
                conn.execute(
                    "INSERT INTO history (timestamp, page_name, raw_line, corrected_line, pairs_json, prev_state_json) "
                    "VALUES ('2026-01-01', 'p1', '', '', '[]', ?)",
                    (json.dumps({"prev_rules": {}, "vocab_words": ["ווקאבייחודי"], "char_deltas": []}),),
                )
                conn.commit()
            res = le.undo_last_learn()
            assert res["undone"] >= 1
            with le._get_connection() as conn:
                row = conn.execute("SELECT word FROM vocabulary WHERE word = 'ווקאבייחודי'").fetchone()
            assert row is None

            # Failed SQLite restore as new profile must roll back newly created empty profile
            before_ids = {p["id"] for p in le.list_profiles()}
            bad_db = os.path.join(tmpdir, "corrupt.db")
            with open(bad_db, "wb") as f:
                f.write(b"not a sqlite db")
            with pytest.raises(Exception):
                le.restore_profile(bad_db, profile_name="ShouldRollback", as_new_profile=True)
            after_ids = {p["id"] for p in le.list_profiles()}
            assert after_ids == before_ids
        finally:
            le.close()


def test_bilingual_ocr_and_wordlm_hardening():
    # HebrewLexicon fails closed when JSON lexicon file is missing
    lex = HebrewLexicon(model_dir=os.path.join(tempfile.gettempdir(), "definitely_missing_lex_12345"))
    with patch("core.bilingual_ocr.os.path.isfile", return_value=False):
        assert lex.is_valid_word("בדיקה") is False

    # EnglishRecognizer defaults allow_download=False
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("OHR_HAKSAV_ALLOW_MODEL_DOWNLOAD", None)
        rec = EnglishRecognizer(model_dir=os.path.join(tempfile.gettempdir(), "missing_trocr_dir"))
        assert rec.allow_download is False

    # Short pure digits and ordinals preserved
    txt, _ = _clean_english_output("24", 0.20)
    assert txt == "24"
    for ord_tok in ("1st", "2nd", "3rd", "4th"):
        plausible, _ = _is_plausible_english_token(ord_tok)
        assert plausible is True, f"{ord_tok} should be plausible"

    # WordUnigramLM.prune() recomputes total accurately
    lm = WordUnigramLM()
    lm.train(["שלום שלום עולם"])
    assert lm.total == 3
    lm.prune(min_count=2)
    assert lm.total == 2
    assert lm.counts["שלום"] == 2
    assert "עולם" not in lm.counts


def test_docx_english_title_detection():
    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = os.path.join(tmpdir, "eng_title.docx")
        export_notes_to_docx(
            [{"page_num": 1, "text": ""}],
            out_path,
            document_title="Physics Lecture Notes",
        )
        assert os.path.exists(out_path)
        with zipfile.ZipFile(out_path, "r") as zf:
            xml = zf.read("word/document.xml").decode("utf-8")
            assert "Physics Lecture Notes" in xml


def test_web_security_headers_favicon_404_and_filename():
    client = TestClient(web_app_mod.app)

    res_home = client.get("/")
    assert res_home.status_code == 200
    assert "Content-Security-Policy" in res_home.headers
    csp = res_home.headers["Content-Security-Policy"]
    assert "script-src 'self';" in csp
    assert "script-src 'self' 'unsafe-inline'" not in csp
    assert "object-src 'none'" in csp
    assert "Strict-Transport-Security" in res_home.headers
    assert "Permissions-Policy" in res_home.headers
    assert '<meta name="description"' in res_home.text
    assert 'rel="icon" href="/favicon.ico"' in res_home.text
    assert "beam=10" in res_home.text

    res_fav = client.get("/favicon.ico")
    assert res_fav.status_code == 200

    res_html_404 = client.get("/does-not-exist-page")
    assert res_html_404.status_code == 404
    assert "text/html" in res_html_404.headers.get("content-type", "")

    res_api_404 = client.get("/api/does-not-exist")
    assert res_api_404.status_code == 404
    assert "application/json" in res_api_404.headers.get("content-type", "")

    assert web_app_mod._safe_filename(r"C:\evil\path\note.jpg") == "note.jpg"
    assert web_app_mod._safe_filename("../../secret.png") == "secret.png"

    # _scan_semaphore must be BoundedSemaphore(1)
    assert web_app_mod._scan_semaphore._value == 1
    assert web_app_mod._scan_semaphore.acquire(blocking=False) is True
    try:
        assert web_app_mod._scan_semaphore.acquire(blocking=False) is False
    finally:
        web_app_mod._scan_semaphore.release()


def test_hebrew_words_json_zero_pickle_and_lazy_torch():
    """Hebrew lexicon uses safe JSON with zero pickle usage and core.bilingual_ocr lazy-imports torch."""
    import re
    import subprocess

    json_path = ROOT_DIR / "model_assets" / "hebrew_words.json"
    pkl_path = ROOT_DIR / "model_assets" / "hebrew_words.pkl"
    assert json_path.is_file()
    assert not pkl_path.exists()

    lm = WordUnigramLM.load(json_path)
    assert lm.total > 10_000_000
    assert len(lm.counts) > 200_000
    assert lm.known("שלום")

    # Round-trip save/load in JSON and explicit rejection of .pkl paths
    with tempfile.TemporaryDirectory() as tmpdir:
        out_json = Path(tmpdir) / "mini_lm.json"
        mini = WordUnigramLM()
        mini.train(["שלום עולם שלום"])
        mini.save(out_json)
        reloaded = WordUnigramLM.load(out_json)
        assert reloaded.counts == mini.counts
        assert reloaded.total == mini.total

        with pytest.raises(ValueError, match="pickle"):
            WordUnigramLM.load(Path(tmpdir) / "legacy.pkl")
        with pytest.raises(ValueError, match="pickle"):
            mini.save(Path(tmpdir) / "legacy.pkl")

    # Zero pickle imports/calls in production packages
    for pkg in ("core", "web", "ui"):
        for py_file in (ROOT_DIR / pkg).rglob("*.py"):
            src = py_file.read_text(encoding="utf-8")
            assert not re.search(r"\bimport\s+pickle\b|\bfrom\s+pickle\b|pickle\.load|pickle\.dump", src), (
                f"Unsafe pickle reference found in {py_file}"
            )

    # Importing core.bilingual_ocr must NOT eagerly import torch
    proc = subprocess.run(
        [sys.executable, "-c", "import sys; import core.bilingual_ocr; assert 'torch' not in sys.modules"],
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"torch was eagerly imported: {proc.stderr}"


def test_desktop_async_loader_workers_and_shortcut_clarity():
    """Desktop PageImportWorker/PagePreviewWorker work off-thread and Ctrl+S vs Ctrl+Alt+S labels stay distinct."""
    from PIL import Image
    from PyQt6.QtCore import QCoreApplication
    from ui.i18n import STRINGS
    from ui.main_window import PageImportWorker, PagePreviewWorker

    _app = QCoreApplication.instance() or QCoreApplication([])

    # Distinct EN/HE labels and exact parity for Ctrl+S (.txt) vs Ctrl+Alt+S (.ksav)
    for lang in ("en", "he"):
        s = STRINGS[lang]
        assert "Ctrl+Alt+S" in s["menu_file_save_proj"] and ".ksav" in s["menu_file_save_proj"]
        assert "Ctrl+S" in s["menu_file_export_txt"] and ".txt" in s["menu_file_export_txt"]
        assert s["menu_file_save_proj_tooltip"]
        assert s["menu_file_export_txt_tooltip"]
    assert set(STRINGS["en"].keys()) == set(STRINGS["he"].keys())

    # Test PageImportWorker + PagePreviewWorker on a synthetic PNG
    class _StubOCR:
        def detect_and_split_two_page_spread(self, img, force=False):
            return None

        def auto_orient_if_sideways(self, img):
            return img, False

    with tempfile.TemporaryDirectory() as tmpdir:
        img_path = os.path.join(tmpdir, "sample_note.png")
        Image.new("RGB", (400, 600), (250, 250, 248)).save(img_path)

        ready_pages = []
        done_flags = []
        imp = PageImportWorker(_StubOCR(), [img_path])
        imp.page_ready.connect(ready_pages.append)
        imp.import_completed.connect(lambda count, spread: done_flags.append((count, spread)))
        imp.run()
        assert len(ready_pages) == 1
        assert ready_pages[0]["filename"] == "sample_note.png"
        assert ready_pages[0]["thumbnail"] is not None
        assert done_flags == [(1, False)]

        loaded = []
        prev = PagePreviewWorker(request_id=7, page_row=0, image_path=img_path, rotation=90)
        prev.preview_loaded.connect(lambda req, row, im, rot: loaded.append((req, row, im.size, rot)))
        prev.run()
        assert loaded == [(7, 0, (400, 600), 90)]
