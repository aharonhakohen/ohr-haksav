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
    # HebrewLexicon fails closed when pickle file is missing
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
    assert "object-src 'none'" in res_home.headers["Content-Security-Policy"]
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
