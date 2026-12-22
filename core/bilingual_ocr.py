# -*- coding: utf-8 -*-
"""
TorahNotesOCR (Ohr HaKsav) - Offline Bilingual Hebrew + English OCR Module.

Combines:
  - Mishkefet-v1 (offline Hebrew handwriting CTC neural recognizer)
  - Microsoft TrOCR-small-handwritten (offline English handwritten & printed ViT encoder-decoder)
  - Hebrew lexicon validation (model_assets/hebrew_words.json) + English word/phonotactic scoring
  - Two-stage line & intra-line mixed-script routing:
      * Stage 1: Whole-line dual recognition & confidence/lexicon scoring for fast pure-Hebrew / pure-English routing
      * Stage 2: Ink-valley horizontal word/span segmentation for lines mixing Hebrew and English on the same line,
                 reassembled in logical Unicode BiDi order.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

_log = logging.getLogger(__name__)

import cv2
import numpy as np
from PIL import Image

from core.english_vocab import COMMON_ENGLISH_WORDS as _COMMON_ENGLISH_WORDS
from core.resources import get_app_data_dir
from core.rule_engine import (
    BUILTIN_CURSIVE_FIXES as _BUILTIN_CURSIVE_FIXES,
    DEFAULT_CORRECTIONS as _DEFAULT_CORRECTIONS,
    SAFE_COMMON_HEBREW as _SAFE_COMMON_HEBREW,
    TORAH_ARAMAIC_DOMAIN_VOCAB as _TORAH_ARAMAIC_DOMAIN_VOCAB,
)

# Valid OCR language modes
VALID_LANGUAGE_MODES = ("he", "he+en", "en")
DEFAULT_ENGLISH_MODEL_ID = "microsoft/trocr-small-handwritten"
ENGLISH_MODEL_DIRNAME = "trocr-small-handwritten"
ENHANCED_ENGLISH_MODEL_ID = "microsoft/trocr-base-handwritten"
ENHANCED_ENGLISH_MODEL_DIRNAME = "trocr-base-handwritten"

_HEBREW_CHAR_RE = re.compile(r"[\u0590-\u05FF]")
_HEBREW_LETTER_ONLY_RE = re.compile(r"[\u05D0-\u05EA]")
# Strip combining cantillation & vowel marks while preserving Maqaf (\u05BE), Paseq (\u05C0), and Sof Pasuq (\u05C3)
_HEBREW_NIQQUD_RE = re.compile(r"[\u0591-\u05BD\u05BF\u05C1\u05C2\u05C4\u05C5\u05C7]")
_LATIN_CHAR_RE = re.compile(r"[A-Za-z]")
_ALNUM_EN_RE = re.compile(r"[A-Za-z0-9]")
_HEBREW_PREFIXES = ("ב", "ה", "ו", "כ", "ל", "מ", "ש")
_HEBREW_FINALS = frozenset("ךםןףץ")
_GERSHAYIM_VALID_RE = re.compile(r'^[\u05D0-\u05EA]{1,5}"[\u05D0-\u05EA]$')
_GERESH_VALID_RE = re.compile(r"^[\u05D0-\u05EA]{2,6}'$")

# Genuine Torah / Aramaic domain words valid in both handwritten notes and printed sefarim
_DOMAIN_VALID_HEBREW = frozenset(
    w.replace("״", '"').replace("׳", "'")
    for w in (*_TORAH_ARAMAIC_DOMAIN_VOCAB, *_SAFE_COMMON_HEBREW)
    if w
)

# Known cursive-only raw OCR forms recognized when gating Stage 1 Hebrew skip_english (never counted as valid print)
_KNOWN_CURSIVE_RAW_HEBREW = frozenset(
    {
        *(k.replace("״", '"').replace("׳", "'") for k in _BUILTIN_CURSIVE_FIXES.keys()),
        *(k.replace("״", '"').replace("׳", "'") for k, _ in _DEFAULT_CORRECTIONS),
        "שיעורא", "שיעורב", "שיעורג", "שיעורד", "שיעורה", "שיעורו", "שיעורז", "שיעורח", "שיעורט", "שיעורי",
    }
)

# Hebrew section/header nouns after which 1-2 letter gematria numerals (e.g. 'שיעור ט', 'פרק יב', 'דף ב') are valid
_HEBREW_GEMATRIA_PRECEDERS = frozenset({
    "שיעור", "פרק", "דף", "סימן", "סי'", "סעיף", "סעי'", "אות", "הלכה", "חלק",
    "עמוד", "עמ'", "משנה", "פסוק", "שאלה", "תשובה", "כלל", "סדר", "שער", "מאמר",
})
_HEBREW_2LETTER_GEMATRIA_RE = re.compile(r"^(?:טו|טז|[יכלמנסעפצ][א-ט]|ק[א-ט]?|ר[א-ט]?|ש[א-ט]?|ת[א-ט]?)$")

# Curated valid 2-letter Hebrew / Aramaic / Torah words
_VALID_2_LETTER_HEBREW = frozenset({
    "של", "על", "את", "עם", "או", "גם", "לא", "זה", "כל", "כי", "אך", "זו", "עד",
    "הם", "יש", "אל", "בן", "בו", "פי", "כך", "שם", "אם", "אף", "רק", "לו", "בה",
    "כן", "תל", "הן", "מן", "אז", "בי", "לי", "לך", "מי", "מה", "פה", "יד", "לב",
    "כח", "אש", "אב", "אח", "בת", "רב", "דף", "שן", "חם", "קר", "חג", "גג", "גן",
    "דג", "דם", "דת", "זך", "זר", "חד", "חי", "חן", "טל", "טף", "ים", "כד", "כף",
    "לח", "מר", "מת", "נר", "נס", "סף", "סל", "עז", "עץ", "ער", "פח", "פן", "פת",
    "צד", "צו", "צל", "צץ", "קב", "קץ", "קל", "קן", "קש", "רע", "רץ", "רש", "שד",
    "שה", "שי", "שק", "שר", "תא", "תם", "תף", "תו", "הא", "דא", "נא", "נו", "די",
    "בר", "מר", "גז", "גל", "דל", "הר", "זז", "זן", "חץ", "טס", "סב", "עט", "עף",
    "פז", "פס", "צר", "קו", "קל", "רך", "רם", "שב", "שך", "שם", "שר", "תת",
})

# Curated Torah, rabbinic, and common Hebrew abbreviations (normalized to ASCII ' and ")
_KNOWN_HEBREW_ABBREVIATIONS = frozenset({
    'בס"ד', 'בע"ה', 'אי"ה', 'ב"ה', 'רש"י', 'רמב"ם', 'רמב"ן', 'ראב"ד', 'הראב"ד',
    'רי"ף', 'רא"ש', 'רשב"א', 'רשב"ם', 'ריטב"א', 'ר"ן', 'ר"ת', 'מהר"ם', 'מהרש"א',
    'מהרש"ל', 'מהר"ל', 'מהרי"ל', 'מהרי"ט', 'ח"נ', 'נ"ש', 'נפק"מ', 'קמ"ל', 'סד"א',
    'דסד"א', 'לפי"ז', 'ברה"ר', 'ברה"י', 'משא"כ', 'א"כ', 'אי"כ', 'עיי"ש', 'עי"ש',
    'עכ"ד', 'עכ"ל', 'מנ"ל', 'ת"ר', 'י"ל', 'צ"ל', 'צ"ב', 'צ"ע', 'ממ"נ', 'פנ"י',
    'הנצי"ב', 'הגרש"פ', 'הגרי"ז', 'הגר"א', 'הגר"ח', 'גר"א', 'חז"ל', 'ב"ק', 'ב"מ',
    'ב"ב', 'ב"י', 'שו"ע', 'ש"ך', 'ט"ז', 'מג"א', 'מ"ב', 'רמ"א', 'ב"ח', 'א"ח',
    'יו"ד', 'חו"מ', 'אה"ע', 'או"ח', 'ס"ק', 'ד"ה', 'א"א', 'א"ל', 'א"ר', 'אר"י',
    'ב"ד', 'ב"ש', 'ביהמ"ק', 'ביה"כ', 'בנ"י', 'בע"כ', 'בע"מ', 'בעל"פ', 'בפ"ע',
    'בפ"ק', 'בר"פ', 'ג"כ', 'ד"א', 'ד"ת', 'ה"א', 'ה"ה', 'ה"מ', 'ה"נ', 'ה"ק',
    'הקב"ה', 'נימוק"י', 'הנימוק"י', 'פ"ק', 'פ"ב', 'פ"ג', 'פ"ד', 'ס"א', 'ס"ב',
    'ס"ג', 'ר"פ', 'ר"ה', 'ר"ח', 'יו"ט', 'יוה"כ', 'ת"ח', 'ת"ת', 'ק"ו', 'ק"ש',
    'ש"ס', 'ש"ץ', 'תנ"ך', 'חו"ל', 'א"י', 'ע"ש', 'ע"ז', 'ע"פ', 'ע"י', 'ע"ג',
    'ע"מ', 'ע"ד', 'ל"א', 'ל"ש', 'מ"מ', 'מ"ד', 'מ"ס', 'מ"ט', 'נ"מ', 'ס"ל',
    'ס"ס', 'כ"א', 'כ"כ', 'כ"מ', 'כ"ע', 'כ"ש', 'אע"פ', 'אעפ"י', 'אע"ג', 'עכ"פ',
    'מכ"מ', 'בד"כ', 'לפ"ז', 'לח"א', 'שליט"א', 'זצ"ל', 'ז"ל', 'ע"ה', 'הי"ד',
    'נ"י', 'ת"ל', 'ח"ו', 'ר"ל', 'ל"ע', 'דו"ק', 'וק"ל', 'אכמ"ל', 'א"ש', 'את"ל',
    'למ"ד', 'כמ"ד', 'המ"ד', 'הנ"ל', 'כנ"ל', 'לע"ד', 'לענ"ד', 'י"א', 'איכ"ל',
    'א"צ', 'ל"צ', 'ב"נ', 'י"ט', 'חוה"מ', 'מוצ"ש', 'ער"ש', 'בע"ש', 'י"ג', 'כ"ד',
    'תרי"ג', 'צה"ל', 'ארה"ב', 'ח"כ', 'מנכ"ל', 'ש"ח', 'ד"ר', 'עו"ד', 'רו"ח',
    'כ"י', 'ב"י', 'ש"ע', 'שמו"ע', 'מ"ח', 'בי"כ', 'ביהכ"נ', 'ביה"מ', 'בה"מ', 'ש"ק',
    'ע"ז', 'ק"ש', 'ר"ע', 'ר"י', 'ת"א', 'א"א', 'כ"א', 'ה"ה',
    'אה"נ', 'צ"ל', 'אח"כ', 'עמ"ב', 'הרשב"א', 'הרי"ף',
    # Geresh abbreviations
    "תוס'", "גמ'", "מתנ'", "מתני'", "וכו'", "וגו'", "פר'", "סי'", "עמ'", "מס'",
    "לכאו'", "אפ'", "אפי'", "שמ'", "בר'", "שמו'", "ויק'", "במד'", "דב'", "תה'",
    "מש'", "ישע'", "ירמ'", "יחז'", "שבו'", "כתו'", "קיד'", "סנה'", "גיט'", "חול'",
    "יבמ'", "נד'", "פסח'", "עירו'", "סוכ'", "ביצ'", "מגי'", "תענ'", "חגי'", "זבח'",
    "מנח'", "בכור'", "ערכ'", "תמור'", "כרית'", "מעיל'", "יומ'", "מקו'", "טומ'", "טהר'",
    "מח'", "לכא'", "ביה'", "ביהמ'",
    # Slash-style shorthand occasionally handwritten in Torah notes
    "ע/ז", "ב/ה", "ב/ש", "ק/ש",
})

# Valid single-letter Hebrew geresh/quote abbreviations (e.g. ה' / "ה = Hashem, ר' = Rebbi, א' = Alef)
_VALID_1_LETTER_HEBREW_ABBREVS = frozenset({
    "ה'", 'ה"', '"ה', "ר'", 'ר"',
    "א'", "ב'", "ג'", "ד'", "ו'", "ז'", "ח'", "ט'", "י'", "כ'", "ל'", "מ'", "נ'", "ס'", "ע'", "פ'", "צ'", "ק'", "ש'", "ת'",
})

# Common Yiddish words appearing in yeshiva/heimish Torah notes
_KNOWN_YIDDISH_WORDS = frozenset({
    "ערלייכער", "ערליכער", "דאווענען", "דאווען", "געדאווענט", "שול", "איד", "אידן",
    "יידיש", "אידיש", "לערנען", "געלערנט", "רעדן", "זאגן", "זאגט", "געזאגט",
    "מאכן", "מאכט", "געמאכט", "האבן", "האט", "גיין", "גייט", "קומען", "קומט",
    "געבן", "גיט", "נעמען", "נעמט", "נישט", "ניט", "איז", "זיך", "אין", "מיט",
    "אויף", "פאר", "ווען", "וואס", "דער", "די", "דאס", "פון", "צו", "ביי",
    "און", "אבער", "אדער", "ווייל", "אזוי", "גוט", "שלעכט", "גרויס", "קליין",
    "מענטש", "מענטשן", "קינד", "קינדער", "טאטע", "מאמע", "רבי", "רב", "היים",
    "לייענען", "געלייענט", "שלאפן", "עסן", "טרינקען", "ארבעט", "געלט", "הארץ",
})

# Common English dotted abbreviations & citation forms
_COMMON_ENGLISH_ABBREVS = frozenset({
    "e.g", "e.g.", "i.e", "i.e.", "cf", "cf.", "dr", "dr.", "mr", "mr.", "mrs", "mrs.",
    "ms", "ms.", "jr", "jr.", "sr", "sr.", "st", "st.", "p", "p.", "pp", "pp.",
    "vs", "vs.", "v", "v.", "ch", "ch.", "sec", "sec.", "vol", "vol.", "no", "no.",
    "etc", "etc.", "ed", "ed.", "trans", "trans.", "fig", "fig.", "ref", "ref.",
    "b.k", "b.k.", "b.m", "b.m.", "b.b", "b.b.", "s.a", "s.a.", "o.c", "o.c.",
    "y.d", "y.d.", "c.m", "c.m.", "e.h", "e.h.", "d.h", "d.h.", "r", "r.",
    "a.m", "a.m.", "p.m", "p.m.", "u.s", "u.s.", "u.s.a", "u.s.a.",
    "bef", "bef.", "bec", "bec.", "prob", "prob.", "diff", "diff.", "cont", "cont.",
    "min", "min.", "hr", "hr.", "hrs", "hrs.", "yr", "yr.", "yrs", "yrs.", "approx", "approx.",
    "w/", "w/o", "s/o", "b/c", "c/o", "n/a", "y/n",
})

# English & Torah-transliteration word set loaded from core.english_vocab as _COMMON_ENGLISH_WORDS

_ENGLISH_VOWELS = frozenset("aeiouyAEIOUY")


def normalize_language_mode(mode: Optional[str]) -> str:
    """Normalizes user/API language mode strings into 'he+en' (auto default), 'he', or 'en'."""
    if not mode:
        return "he+en"
    val = str(mode).strip().lower().replace(" ", "")
    if val in ("he", "heb", "hebrew"):
        return "he"
    if val in ("en", "eng", "english"):
        return "en"
    if val in ("auto", "he+en", "en+he", "heb+eng", "eng+heb", "both", "mixed", "bilingual", "hebrew+english"):
        return "he+en"
    return "he+en"


def _is_strict_offline() -> bool:
    """Returns True if air-gapped / strict offline mode is enabled via env var or ui_settings.json."""
    if os.environ.get("OHR_HAKSAV_OFFLINE_ONLY", "").strip().lower() in ("1", "true", "yes"):
        return True
    try:
        cfg_path = os.path.join(get_app_data_dir(), "ui_settings.json")
        if os.path.isfile(cfg_path):
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            if bool(cfg.get("strict_offline_mode", False)) or bool(cfg.get("offline_only", False)):
                return True
    except Exception:
        pass
    return False


def _is_known_english_word(word: str) -> bool:
    """Fast O(1) English word lookup with simple morphological suffix checks."""
    if not word:
        return False
    lower = word.lower()
    if lower in _COMMON_ENGLISH_WORDS:
        return True
    if len(lower) >= 4:
        if lower.endswith("s") and lower[:-1] in _COMMON_ENGLISH_WORDS:
            return True
        if lower.endswith("es") and lower[:-2] in _COMMON_ENGLISH_WORDS:
            return True
        if lower.endswith("ies") and (lower[:-3] + "y") in _COMMON_ENGLISH_WORDS:
            return True
        if lower.endswith("ed"):
            if lower[:-2] in _COMMON_ENGLISH_WORDS or lower[:-1] in _COMMON_ENGLISH_WORDS:
                return True
        if lower.endswith("ing") and len(lower) >= 5:
            stem = lower[:-3]
            if stem in _COMMON_ENGLISH_WORDS or (stem + "e") in _COMMON_ENGLISH_WORDS:
                return True
        if lower.endswith("ly") and lower[:-2] in _COMMON_ENGLISH_WORDS:
            return True
        if lower.endswith("er") and (lower[:-2] in _COMMON_ENGLISH_WORDS or lower[:-1] in _COMMON_ENGLISH_WORDS):
            return True
        if lower.endswith("est") and (lower[:-3] in _COMMON_ENGLISH_WORDS or lower[:-2] in _COMMON_ENGLISH_WORDS):
            return True
    return False


def _has_trocr_tokenizer(d: str) -> bool:
    """Returns True if directory `d` holds either a SentencePiece or HuggingFace BPE tokenizer."""
    return (
        os.path.isfile(os.path.join(d, "sentencepiece.bpe.model"))
        or os.path.isfile(os.path.join(d, "tokenizer.json"))
        or (
            os.path.isfile(os.path.join(d, "vocab.json"))
            and os.path.isfile(os.path.join(d, "merges.txt"))
        )
    )


def _is_valid_trocr_dir(d: Optional[str]) -> bool:
    """Checks whether `d` directly contains all required offline TrOCR model files (small or base)."""
    if not d or not os.path.isdir(d):
        return False
    return (
        os.path.isfile(os.path.join(d, "config.json"))
        and _has_trocr_tokenizer(d)
        and (
            os.path.isfile(os.path.join(d, "model.safetensors"))
            or os.path.isfile(os.path.join(d, "pytorch_model.bin"))
        )
    )


def _detect_trocr_variant(model_dir: Optional[str]) -> str:
    """Detects whether a TrOCR model directory represents 'base' (enhanced) or 'small'."""
    if not model_dir:
        return "small"
    norm_name = os.path.basename(os.path.normpath(model_dir)).lower()
    if "base" in norm_name or "large" in norm_name:
        return "base"
    if os.path.isdir(model_dir):
        if os.path.isfile(os.path.join(model_dir, "sentencepiece.bpe.model")):
            return "small"
        if os.path.isfile(os.path.join(model_dir, "vocab.json")) or os.path.isfile(
            os.path.join(model_dir, "tokenizer.json")
        ):
            return "base"
    return "small"


def _get_preferred_english_variant() -> str:
    """Returns user/env English model preference: 'auto' (use base if installed else small), 'base', or 'small'."""
    env_pref = os.environ.get("OHR_HAKSAV_ENGLISH_MODEL", "").strip().lower()
    if env_pref in ("base", "enhanced", "large", "trocr-base-handwritten"):
        return "base"
    if env_pref in ("small", "default", "fast", "trocr-small-handwritten"):
        return "small"
    try:
        cfg_path = os.path.join(get_app_data_dir(), "ui_settings.json")
        if os.path.isfile(cfg_path):
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            val = str(cfg.get("english_model_variant", "auto")).strip().lower()
            if val in ("base", "enhanced"):
                return "base"
            if val in ("small", "fast"):
                return "small"
    except Exception:
        pass
    return "auto"


def resolve_english_model_dir(
    base_model_dir: Optional[str] = None,
    prefer_enhanced: Optional[bool] = None,
) -> str:
    """Finds the local offline TrOCR English model directory (supporting both trocr-base and trocr-small)."""
    env_dir = os.environ.get("OHR_HAKSAV_ENGLISH_MODEL_DIR")
    if env_dir and _is_valid_trocr_dir(env_dir):
        return env_dir

    pref = "base" if prefer_enhanced is True else ("small" if prefer_enhanced is False else _get_preferred_english_variant())
    dirnames = (
        [ENGLISH_MODEL_DIRNAME, ENHANCED_ENGLISH_MODEL_DIRNAME]
        if pref == "small"
        else [ENHANCED_ENGLISH_MODEL_DIRNAME, ENGLISH_MODEL_DIRNAME]
    )

    candidates: List[str] = []
    if base_model_dir:
        # Support passing a direct model folder even if its basename isn't standard
        if _is_valid_trocr_dir(base_model_dir):
            return base_model_dir
        for dn in dirnames:
            candidates.append(os.path.join(base_model_dir, dn))

    if getattr(sys, "frozen", False):
        root_dir = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    else:
        root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    for dn in dirnames:
        candidates.append(os.path.join(root_dir, "model_assets", dn))
        candidates.append(os.path.join(root_dir, "models", dn))

    # Also check local offline HuggingFace Hub snapshots for TrOCR (never nesting inside Mishkefet's snapshot)
    for dn, repo_slug in (
        (ENHANCED_ENGLISH_MODEL_DIRNAME, "models--microsoft--trocr-base-handwritten"),
        (ENGLISH_MODEL_DIRNAME, "models--microsoft--trocr-small-handwritten"),
    ):
        if dn not in dirnames:
            continue
        snap_root = os.path.expanduser(os.path.join("~", ".cache", "huggingface", "hub", repo_slug, "snapshots"))
        if os.path.isdir(snap_root):
            try:
                for entry in sorted(os.listdir(snap_root), reverse=True):
                    candidates.append(os.path.join(snap_root, entry))
            except Exception:
                pass

    for cand in candidates:
        if _is_valid_trocr_dir(cand):
            return cand

    # Default target download path depends on explicit preference
    # Never nest trocr-small-handwritten inside Mishkefet's HuggingFace snapshot directory!
    default_dirname = ENHANCED_ENGLISH_MODEL_DIRNAME if pref == "base" else ENGLISH_MODEL_DIRNAME
    if base_model_dir and "models--itayinbar--mishkefet" not in str(base_model_dir).lower():
        return os.path.join(base_model_dir, default_dirname)
    return os.path.join(root_dir, "model_assets", default_dirname)


def english_model_exists(base_model_dir: Optional[str] = None) -> bool:
    """Returns True if any local offline English TrOCR model (base or small) is present."""
    if base_model_dir:
        return (
            _is_valid_trocr_dir(base_model_dir)
            or _is_valid_trocr_dir(os.path.join(base_model_dir, ENHANCED_ENGLISH_MODEL_DIRNAME))
            or _is_valid_trocr_dir(os.path.join(base_model_dir, ENGLISH_MODEL_DIRNAME))
        )
    d = resolve_english_model_dir()
    return _is_valid_trocr_dir(d)


def get_english_model_variant(base_model_dir: Optional[str] = None) -> Optional[str]:
    """Returns active local English TrOCR variant ('base', 'small'), or None if not installed."""
    d = resolve_english_model_dir(base_model_dir=base_model_dir)
    if not _is_valid_trocr_dir(d):
        return None
    return _detect_trocr_variant(d)


def get_english_model_status(base_model_dir: Optional[str] = None) -> Dict[str, Any]:
    """Reports installed English TrOCR variants, preferred selection, and active variant."""
    root_dir = (
        getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
        if getattr(sys, "frozen", False)
        else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    )
    search_bases = [base_model_dir] if base_model_dir else []
    search_bases.extend([os.path.join(root_dir, "model_assets"), os.path.join(root_dir, "models")])
    installed: List[str] = []
    for base in search_bases:
        if not base:
            continue
        if _is_valid_trocr_dir(os.path.join(base, ENGLISH_MODEL_DIRNAME)) and "small" not in installed:
            installed.append("small")
        if _is_valid_trocr_dir(os.path.join(base, ENHANCED_ENGLISH_MODEL_DIRNAME)) and "base" not in installed:
            installed.append("base")
    return {
        "available": len(installed) > 0,
        "installed_variants": installed,
        "preferred_variant": _get_preferred_english_variant(),
        "active_variant": get_english_model_variant(base_model_dir=base_model_dir),
    }


class HebrewLexicon:
    """Fast O(1) Hebrew word frequency lookup backed by model_assets/hebrew_words.json."""

    def __init__(self, model_dir: Optional[str] = None):
        self.model_dir = model_dir
        self._counts: Optional[Dict[str, int]] = None
        self._loaded = False

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        candidates: List[str] = []
        if self.model_dir:
            candidates.append(os.path.join(self.model_dir, "hebrew_words.json"))
        root_dir = (
            getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
            if getattr(sys, "frozen", False)
            else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        candidates.append(os.path.join(root_dir, "model_assets", "hebrew_words.json"))
        for path in candidates:
            if os.path.isfile(path):
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if isinstance(data, dict) and isinstance(data.get("counts"), dict):
                        self._counts = data["counts"]
                    elif isinstance(data, dict):
                        self._counts = data
                    else:
                        _log.warning("Hebrew lexicon file has unexpected format: %s", path)
                        continue
                    return
                except Exception as exc:
                    _log.warning("Failed to load Hebrew lexicon %s: %s", path, exc)
        _log.warning("Hebrew lexicon hebrew_words.json not found or unreadable; lexicon validation failing closed.")
        self._counts = {}

    def _is_valid_two_letter(self, word: str) -> bool:
        if len(word) != 2:
            return False
        if word in _VALID_2_LETTER_HEBREW:
            return True
        if self._counts and self._counts.get(word, 0) >= 200:
            return True
        return False

    def _matches_known_abbrev(self, norm_clean: str) -> bool:
        if norm_clean in _KNOWN_HEBREW_ABBREVIATIONS:
            return True
        if len(norm_clean) >= 4 and norm_clean[0] in _HEBREW_PREFIXES:
            if norm_clean[1:] in _KNOWN_HEBREW_ABBREVIATIONS:
                return True
        if len(norm_clean) >= 5 and norm_clean[0] == "ו" and norm_clean[1] in _HEBREW_PREFIXES:
            if norm_clean[2:] in _KNOWN_HEBREW_ABBREVIATIONS:
                return True
        return False

    def word_freq(self, word: str) -> int:
        """Returns corpus count from hebrew_words.json (0 if unknown or illegal final-letter form). Strips niqqud."""
        self._ensure_loaded()
        if not word or not self._counts:
            return 0
        unpointed = _HEBREW_NIQQUD_RE.sub("", word)
        letters_only = "".join(_HEBREW_LETTER_ONLY_RE.findall(unpointed))
        if len(letters_only) < 2 or any(ch in _HEBREW_FINALS for ch in letters_only[:-1]):
            return 0
        freq = int(self._counts.get(letters_only, 0))
        if freq == 0 and letters_only in _DOMAIN_VALID_HEBREW:
            return 35
        return freq

    def is_common_word(self, word: str, min_count: int = 20) -> bool:
        """Returns True if `word` is a genuinely common Hebrew word (used by cursive-swap safety guard)."""
        self._ensure_loaded()
        if not word or not self._counts:
            return False
        unpointed = _HEBREW_NIQQUD_RE.sub("", word)
        letters_only = "".join(_HEBREW_LETTER_ONLY_RE.findall(unpointed))
        if len(letters_only) < 2:
            return False
        if any(ch in _HEBREW_FINALS for ch in letters_only[:-1]):
            return False
        if self._counts.get(letters_only, 0) >= min_count:
            return True
        if len(letters_only) >= 4 and letters_only[0] in _HEBREW_PREFIXES:
            if self._counts.get(letters_only[1:], 0) >= min_count:
                return True
        return False

    def is_valid_word(self, token: str) -> bool:
        """Checks if a Hebrew token (pointed or unpointed, prefixed, maqaf-joined, or Torah abbreviation) is valid."""
        self._ensure_loaded()
        unpointed = _HEBREW_NIQQUD_RE.sub("", token or "")
        clean = unpointed.strip(".,:;!?()[]{}-–—/\\|\u05c3\u05c0")
        if not clean:
            return False

        # Support maqaf-joined Hebrew compounds common in pointed Chumash/sefarim (e.g. 'עַל־פְּנֵי', 'כָּל־הָאָרֶץ')
        if "\u05be" in clean:
            parts = [p for p in clean.split("\u05be") if p]
            return bool(parts) and all(self.is_valid_word(p) for p in parts)

        # Normalize Unicode Hebrew geresh/gershayim to ASCII ' / "
        norm_clean = clean.replace("״", '"').replace("׳", "'")
        if norm_clean in _VALID_1_LETTER_HEBREW_ABBREVS:
            return True
        if norm_clean in _KNOWN_HEBREW_ABBREVIATIONS:
            return True
        if norm_clean in _KNOWN_YIDDISH_WORDS:
            return True
        if norm_clean in _DOMAIN_VALID_HEBREW:
            return True
        # List-numbered single-letter Hebrew markers (e.g. 'א.', 'ב)') when raw token carried trailing '.' or ')'
        raw_unpointed = unpointed.strip()
        if (
            len(norm_clean) == 1
            and _HEBREW_LETTER_ONLY_RE.fullmatch(norm_clean)
            and len(raw_unpointed) >= 2
            and raw_unpointed[-1] in ".)]"
        ):
            return True

        letters_only = "".join(_HEBREW_LETTER_ONLY_RE.findall(norm_clean))
        if len(letters_only) < 2:
            # Never treat bare 1-letter tokens (or isolated final forms) as standalone valid words without context
            return False

        # Reject any illegal mid-word final letter form (ך, ם, ן, ף, ץ)
        if any(ch in _HEBREW_FINALS for ch in letters_only[:-1]):
            return False

        # Handle geresh / gershayim abbreviations with strict structural + lexicon validation
        if '"' in norm_clean or "'" in norm_clean:
            if '"' in norm_clean:
                # Gershayim must appear strictly once before the final Hebrew letter
                if not _GERSHAYIM_VALID_RE.match(norm_clean):
                    return False
                if self._matches_known_abbrev(norm_clean):
                    return True
                # Only accept non-curated gershayim acronyms if the underlying letters are genuinely attested
                if self._counts and self._counts.get(letters_only, 0) >= 10:
                    return True
                return False

            # Geresh (') handling
            if self._matches_known_abbrev(norm_clean):
                return True
            if self._counts and self._counts.get(norm_clean, 0) >= 5:
                return True
            if _GERESH_VALID_RE.match(norm_clean) and self._counts:
                if self._counts.get(letters_only, 0) >= 25:
                    return True
            return False

        # Pure 2-letter tokens require curated set OR high frequency (>= 200)
        if len(letters_only) == 2:
            return self._is_valid_two_letter(letters_only)

        if letters_only in _DOMAIN_VALID_HEBREW:
            return True

        # Words of length >= 3 — fail closed if lexicon failed to load so gibberish isn't accepted.
        # Unprefixed 3-letter words require count >= 45 (or domain vocab) so rare 3-letter Wikipedia
        # acronyms/typos ('ששט', 'אוס', 'לסל') emitted on English cursive never score as valid Hebrew.
        if not self._counts:
            return False
        min_direct_count = 45 if len(letters_only) == 3 else 5
        if self._counts.get(letters_only, 0) >= min_direct_count:
            return True
        # Check stripping common single-letter Hebrew prefixes (ב, ה, ו, כ, ל, מ, ש)
        if letters_only[0] in _HEBREW_PREFIXES:
            stem = letters_only[1:]
            if len(stem) == 2:
                if self._is_valid_two_letter(stem):
                    return True
            elif stem in _DOMAIN_VALID_HEBREW or self._counts.get(stem, 0) >= (35 if len(stem) == 3 else 8):
                return True
        if len(letters_only) >= 4 and letters_only[0] == "ו" and letters_only[1] in _HEBREW_PREFIXES:
            stem2 = letters_only[2:]
            if len(stem2) == 2:
                if self._is_valid_two_letter(stem2):
                    return True
            elif stem2 in _DOMAIN_VALID_HEBREW or self._counts.get(stem2, 0) >= 5:
                return True
        return False


def _preprocess_trocr_image(img: Image.Image) -> Any:
    """
    Pure-PIL/OpenCV preprocessing for TrOCR-small (384x384 RGB normalized to [-1, 1]).
    Avoids requiring torchvision in lightweight CPU/Docker/PyInstaller builds.
    Normalizes dim/uneven phone-photo paper lighting to bright white (~248) before
    background-relative ink cropping and horizontal padding so gray shadows and bleed-through
    never break tight cropping or create dark padding edges.
    """
    im_gray = img.convert("L")
    gray = np.asarray(im_gray, dtype=np.float32)
    h, w = gray.shape

    # 1. Halo-free illumination flattening: morphological dilation removes pen strokes first,
    #    so the background estimate tracks only paper lighting/shadows and lifts dim gray paper
    #    (~170-200) cleanly to bright white (~248) matching TrOCR's IAM training distribution.
    if h >= 8 and w >= 8:
        scale = min(1.0, 160.0 / float(max(h, w)))
        if scale < 1.0:
            sw = max(4, int(round(w * scale)))
            sh = max(4, int(round(h * scale)))
            small = cv2.resize(gray, (sw, sh), interpolation=cv2.INTER_AREA)
        else:
            small = gray
            sh, sw = h, w
        k_size = max(5, min(15, int(round(min(sh, sw) * 0.45)) | 1))
        dil_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_size, k_size))
        dilated = cv2.dilate(small, dil_k)
        blur_sigma = max(3.0, min(sh, sw) * 0.25)
        bg_small = cv2.GaussianBlur(dilated, (0, 0), sigmaX=blur_sigma)
        if scale < 1.0:
            local_bg = cv2.resize(bg_small, (w, h), interpolation=cv2.INTER_LINEAR)
        else:
            local_bg = bg_small
        flat = np.clip(gray / np.maximum(local_bg, 20.0) * 248.0, 0.0, 255.0)
    else:
        bg_est = float(np.percentile(gray, 90)) if gray.size > 0 else 255.0
        flat = np.clip(gray / max(bg_est, 20.0) * 248.0, 0.0, 255.0)

    # Gentle ink contrast stretch ONLY when real faded ink is present (e.g., fine ballpoint/pencil),
    # capping `p_ink <= 198` and `denom >= 90` so empty ruled lines / faint paper grain are never
    # amplified into dark Rorschach noise, while leaving crisp black-on-white scans untouched.
    bg_flat = float(np.percentile(flat, 90)) if flat.size > 0 else 248.0
    p_ink = float(np.percentile(flat, 2)) if flat.size > 0 else 0.0
    if (bg_flat - p_ink) >= 26.0 and 35.0 < p_ink <= 198.0:
        lo = max(0.0, p_ink - 10.0)
        denom = max(90.0, bg_flat - lo)
        flat = np.clip((flat - lo) / denom * 250.0, 0.0, 255.0)
        bg_flat = float(np.percentile(flat, 90))

    im = Image.fromarray(flat.astype(np.uint8)).convert("RGB")

    # 2. Purely background-relative tight crop (never floored at 160, which broke dim phone photos),
    #    stripping thin horizontal ruled-line remnants before locating ink bounds.
    ink_thresh = bg_flat - max(22.0, bg_flat * 0.12)
    ink_mask = flat < ink_thresh
    if np.any(ink_mask) and w >= 24 and h >= 10:
        ink_u8 = (ink_mask.astype(np.uint8) * 255)
        rule_len = max(18, int(round(w * 0.65)))
        if rule_len < w:
            h_runs = cv2.morphologyEx(ink_u8, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (rule_len, 1)))
            if np.any(h_runs):
                thick_k = max(4, int(round(h * 0.12)) + 1)
                thick_h = cv2.morphologyEx(h_runs, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, thick_k)))
                thin_rules = cv2.subtract(h_runs, thick_h)
                if np.any(thin_rules):
                    ink_u8 = cv2.subtract(ink_u8, cv2.dilate(thin_rules, np.ones((3, 1), np.uint8)))
                    ink_mask = ink_u8 > 0
    if np.any(ink_mask):
        ys, xs = np.where(ink_mask)
        pad_x = max(6, int((xs.max() - xs.min()) * 0.04))
        pad_y = max(5, int((ys.max() - ys.min()) * 0.14))
        x1 = max(0, int(xs.min()) - pad_x)
        y1 = max(0, int(ys.min()) - pad_y)
        x2 = min(im.width, int(xs.max()) + pad_x + 1)
        y2 = min(im.height, int(ys.max()) + pad_y + 1)
        # Keep natural vertical scale on narrow single-word / short-span crops so lowercase-only words
        # (e.g. 'say', 'you', 'out') aren't zoomed ~2.5x taller than TrOCR's IAM full-line training distribution.
        if w < h * 3.0 and (y2 - y1) < int(round(h * 0.65)):
            target_h = min(h, int(round(h * 0.65)))
            mid_y = (y1 + y2) // 2
            y1 = max(0, mid_y - target_h // 2)
            y2 = min(im.height, y1 + target_h)
            if (y2 - y1) < target_h:
                y1 = max(0, y2 - target_h)
        if (x2 - x1) >= 8 and (y2 - y1) >= 8:
            im = im.crop((x1, y1, x2, y2))

    # 3. Pad narrow single-word / short crops horizontally with matched normalized paper fill
    cw, ch = im.size
    min_target_w = int(round(ch * 4.8))
    if ch > 0 and cw < min_target_w:
        bg_fill = int(np.clip(round(bg_flat), 235, 255))
        canvas = Image.new("RGB", (min_target_w, ch), (bg_fill, bg_fill, bg_fill))
        x_off = (min_target_w - cw) // 2
        canvas.paste(im, (x_off, 0))
        im = canvas

    im = im.resize((384, 384), Image.BICUBIC)
    arr = np.asarray(im, dtype=np.float32) / 255.0
    arr = (arr - 0.5) / 0.5
    import torch

    return torch.from_numpy(arr).permute(2, 0, 1)


def _crop_has_meaningful_ink(img: Image.Image) -> bool:
    """Returns False for blank paper or leftover horizontal ruled-line-only crops that would
    trigger TrOCR IAM sentence hallucinations."""
    gray = np.asarray(img.convert("L"), dtype=np.float32)
    h, w = gray.shape
    if h < 6 or w < 6 or gray.size == 0:
        return False

    if h >= 8 and w >= 8:
        scale = min(1.0, 160.0 / float(max(h, w)))
        if scale < 1.0:
            sw = max(4, int(round(w * scale)))
            sh = max(4, int(round(h * scale)))
            small = cv2.resize(gray, (sw, sh), interpolation=cv2.INTER_AREA)
        else:
            small = gray
            sh, sw = h, w
        k_size = max(5, min(15, int(round(min(sh, sw) * 0.45)) | 1))
        dilated = cv2.dilate(small, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_size, k_size)))
        bg_small = cv2.GaussianBlur(dilated, (0, 0), sigmaX=max(3.0, min(sh, sw) * 0.25))
        local_bg = cv2.resize(bg_small, (w, h), interpolation=cv2.INTER_LINEAR) if scale < 1.0 else bg_small
        flat = np.clip(gray / np.maximum(local_bg, 20.0) * 248.0, 0.0, 255.0)
    else:
        bg_est = float(np.percentile(gray, 90))
        flat = np.clip(gray / max(bg_est, 20.0) * 248.0, 0.0, 255.0)

    bg_flat = float(np.percentile(flat, 90))
    crisp_mask = (bg_flat - flat) > 28.0
    if not np.any(crisp_mask):
        return False

    ink_u8 = (crisp_mask.astype(np.uint8) * 255)
    rule_len = max(18, int(round(w * 0.60)))
    if w >= 24 and h >= 10 and rule_len < w:
        h_runs = cv2.morphologyEx(ink_u8, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (rule_len, 1)))
        if np.any(h_runs):
            thick_k = max(4, int(round(h * 0.12)) + 1)
            thick_h = cv2.morphologyEx(h_runs, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, thick_k)))
            thin_rules = cv2.subtract(h_runs, thick_h)
            if np.any(thin_rules):
                ink_u8 = cv2.subtract(ink_u8, cv2.dilate(thin_rules, np.ones((3, 1), np.uint8)))

    ink_count = int(np.count_nonzero(ink_u8))
    ink_frac = ink_count / float(h * w)
    return ink_count >= 14 and ink_frac >= 0.0018


class EnglishRecognizer:
    """
    Offline English handwriting + printed text line recognizer powered by Microsoft TrOCR:
      - Default: microsoft/trocr-small-handwritten (~62M params, SentencePiece, CPU-friendly)
      - Optional Enhanced: microsoft/trocr-base-handwritten (~334M params, RoBERTa BPE, higher accuracy
        on messy or ALL-CAPS handwriting when installed in model_assets/trocr-base-handwritten/)
    Supports beam search with lightweight offline English word-frequency LM rescoring.
    """

    def __init__(
        self,
        model_dir: Optional[str] = None,
        device: Optional[str] = None,
        allow_download: Optional[bool] = None,
        prefer_enhanced: Optional[bool] = None,
    ):
        self.model_dir = model_dir or resolve_english_model_dir(prefer_enhanced=prefer_enhanced)
        self.model_variant = _detect_trocr_variant(self.model_dir)
        self.model_id = ENHANCED_ENGLISH_MODEL_ID if self.model_variant == "base" else DEFAULT_ENGLISH_MODEL_ID
        self._device_pref = device
        self._device = None
        if allow_download is None:
            env_allow = os.environ.get("OHR_HAKSAV_ALLOW_MODEL_DOWNLOAD", "").strip().lower() in ("1", "true", "yes")
            self.allow_download = env_allow and not _is_strict_offline()
        else:
            self.allow_download = bool(allow_download)
        self._load_lock = threading.Lock()
        self._model = None
        self._sp = None
        self._hf_tokenizer = None
        self._is_loaded = False

    @property
    def device(self) -> Any:
        if self._device is None:
            import torch

            self._device = torch.device(self._device_pref or ("cuda" if torch.cuda.is_available() else "cpu"))
        return self._device

    def is_ready(self) -> bool:
        return (
            self._is_loaded
            and self._model is not None
            and (self._sp is not None or self._hf_tokenizer is not None)
        )

    def load(self) -> None:
        if self.is_ready():
            return
        with self._load_lock:
            if self.is_ready():
                return
            self._load_locked()

    def _load_locked(self) -> None:

        try:
            from transformers import VisionEncoderDecoderModel
        except ImportError as exc:
            raise ImportError(
                "Bilingual Hebrew + English OCR requires 'transformers'. "
                "Install it with: pip install transformers sentencepiece"
            ) from exc

        local_ready = _is_valid_trocr_dir(self.model_dir)
        if not local_ready:
            effective_allow_download = self.allow_download and not _is_strict_offline()
            if not effective_allow_download:
                dl_flag = "--english-base" if self.model_variant == "base" else "--english"
                raise FileNotFoundError(
                    f"Offline English OCR model not found at: {self.model_dir}. "
                    f"Run 'python scripts/download_model.py {dl_flag}' to download it."
                )
            os.makedirs(self.model_dir, exist_ok=True)
            if self.model_variant == "base":
                from transformers import AutoTokenizer

                tok = AutoTokenizer.from_pretrained(self.model_id)
                tok.save_pretrained(self.model_dir)
                model = VisionEncoderDecoderModel.from_pretrained(self.model_id)
                model.save_pretrained(self.model_dir)
            else:
                from huggingface_hub import hf_hub_download
                import shutil

                sp_dl = hf_hub_download(self.model_id, "sentencepiece.bpe.model")
                shutil.copy2(sp_dl, os.path.join(self.model_dir, "sentencepiece.bpe.model"))
                model = VisionEncoderDecoderModel.from_pretrained(self.model_id)
                model.save_pretrained(self.model_dir)
        else:
            model = VisionEncoderDecoderModel.from_pretrained(self.model_dir, local_files_only=True)

        sp_path = os.path.join(self.model_dir, "sentencepiece.bpe.model")
        if os.path.isfile(sp_path):
            try:
                import sentencepiece as spm
            except ImportError as exc:
                raise ImportError(
                    "TrOCR-small requires 'sentencepiece'. Install it with: pip install sentencepiece"
                ) from exc
            self._sp = spm.SentencePieceProcessor(model_file=sp_path)
            self._hf_tokenizer = None
            self.model_variant = "small"
        else:
            from transformers import AutoTokenizer

            self._hf_tokenizer = AutoTokenizer.from_pretrained(self.model_dir, local_files_only=True)
            self._sp = None
            self.model_variant = "base"

        self._model = model.to(self.device).eval()
        self._is_loaded = True

    def _decode_ids(self, ids: List[int]) -> str:
        if self._hf_tokenizer is not None:
            text = self._hf_tokenizer.decode(ids, skip_special_tokens=True).strip()
        else:
            # Fairseq/XLMRoberta ID mapping: 0=<s>, 1=<pad>, 2=</s>, 3=<unk>, sp_id = id - 1 for id >= 4
            sp_ids = [i - 1 for i in ids if i >= 4]
            text = self._sp.decode(sp_ids).strip()
        # Clean stray leading/trailing underscore artifacts TrOCR occasionally emits on blank margins
        text = re.sub(r"\s*_{2,}\s*", " ", text)
        # Clean IAM-dataset whitespace artifacts before punctuation and contractions (e.g. "yes ," -> "yes,", "don 't" -> "don't")
        text = re.sub(r"\s+([,.;:!?])", r"\1", text)
        text = re.sub(r"([(\[{])\s+", r"\1", text)
        text = re.sub(r"\s+([)\]}])", r"\1", text)
        text = re.sub(r"\b([A-Za-z]+)\s+'(s|t|re|ve|ll|d|m)\b", r"\1'\2", text, flags=re.IGNORECASE)
        text = re.sub(r" {2,}", " ", text).strip()
        return text

    def read(
        self,
        images: List[Image.Image],
        batch_size: int = 8,
        return_confidence: bool = False,
        max_new_tokens: int = 192,
        no_repeat_ngram_size: int = 3,
        num_beams: int = 1,
        rescore_beams: bool = True,
        progress_callback: Optional[Callable[[int, int], None]] = None,
        cancel_event: Optional[Any] = None,
    ) -> Any:
        """Recognizes a list of line or word crops in batches (with optional English beam LM rescoring)."""
        if not images:
            return ([], []) if return_confidence else []

        import torch

        self.load()
        total_imgs = len(images)
        texts: List[str] = [""] * total_imgs
        confs: List[float] = [0.0] * total_imgs
        eff_beams = max(1, int(num_beams or 1))
        n_return = eff_beams if (eff_beams > 1 and rescore_beams) else 1

        # Skip blank paper / leftover ruled-line-only crops so TrOCR never hallucinates sentences
        active_indices = [i for i, im in enumerate(images) if _crop_has_meaningful_ink(im)]
        if not active_indices:
            if progress_callback is not None:
                progress_callback(total_imgs, total_imgs)
            return (texts, confs) if return_confidence else texts

        # Group crops by aspect ratio so narrow single-word/short crops finish quickly without
        # running max_new_tokens=192 autoregressive decoder steps on CPU.
        active_indices.sort(
            key=lambda idx: images[idx].size[0] / max(1.0, float(images[idx].size[1]))
        )
        processed_done = total_imgs - len(active_indices)
        with torch.no_grad():
            for start in range(0, len(active_indices), batch_size):
                if cancel_event is not None and callable(getattr(cancel_event, "is_set", None)) and cancel_event.is_set():
                    break
                chunk_indices = active_indices[start : start + batch_size]
                chunk = [images[i] for i in chunk_indices]
                max_aspect = max(im.size[0] / max(1.0, float(im.size[1])) for im in chunk)
                adaptive_cap = max(20, min(96, int(round(max_aspect * 4.5)) + 14))
                eff_max_tokens = min(int(max_new_tokens), adaptive_cap) if int(max_new_tokens) > 32 else int(max_new_tokens)
                batch_px = torch.stack([_preprocess_trocr_image(im) for im in chunk]).to(self.device)
                gen_kwargs: Dict[str, Any] = {
                    "max_new_tokens": eff_max_tokens,
                    "use_cache": True,
                    "output_scores": True,
                    "return_dict_in_generate": True,
                }
                if no_repeat_ngram_size and no_repeat_ngram_size > 0:
                    gen_kwargs["no_repeat_ngram_size"] = int(no_repeat_ngram_size)
                if eff_beams > 1:
                    gen_kwargs["num_beams"] = eff_beams
                    gen_kwargs["num_return_sequences"] = n_return
                    gen_kwargs["early_stopping"] = True

                out = self._model.generate(batch_px, **gen_kwargs)
                seqs = out.sequences.cpu()
                scores = out.scores  # tuple of (batch, vocab) tensors when greedy
                seq_scores = getattr(out, "sequences_scores", None)

                for b_idx, orig_idx in enumerate(chunk_indices):
                    if eff_beams > 1 and seq_scores is not None and n_return > 1:
                        cands: List[Tuple[str, float]] = []
                        base_row = b_idx * n_return
                        for k in range(n_return):
                            row_idx = base_row + k
                            if row_idx >= len(seqs):
                                break
                            cand_txt = self._decode_ids(seqs[row_idx].tolist())
                            cand_logp = float(seq_scores[row_idx].item())
                            cands.append((cand_txt, cand_logp))
                        best_txt, best_conf = _select_best_english_beam(cands)
                        texts[orig_idx] = best_txt
                        confs[orig_idx] = best_conf
                        continue

                    row_idx = b_idx * n_return
                    seq_ids = seqs[row_idx].tolist()
                    decoded = self._decode_ids(seq_ids)
                    texts[orig_idx] = decoded

                    if eff_beams > 1 and seq_scores is not None:
                        conf = float(torch.exp(seq_scores[row_idx]).clamp(0.0, 1.0).item())
                    else:
                        # Mean max-probability over emitted non-pad/non-eos tokens
                        step_probs: List[float] = []
                        for step_idx, step_logits in enumerate(scores):
                            tok_id = seq_ids[step_idx + 1] if (step_idx + 1) < len(seq_ids) else 2
                            if tok_id in (0, 1, 2):
                                break
                            prob = float(torch.softmax(step_logits[row_idx], dim=-1).max().item())
                            step_probs.append(prob)
                        conf = float(sum(step_probs) / len(step_probs)) if step_probs else 0.0
                    confs[orig_idx] = conf
                processed_done += len(chunk_indices)
                if progress_callback is not None:
                    progress_callback(min(total_imgs, processed_done), total_imgs)

        if return_confidence:
            return texts, confs
        return texts


def _is_contextual_gematria_numeral(tok: str, prev_tok: Optional[str]) -> bool:
    """True if `tok` is a 1- or 2-letter Hebrew gematria numeral following a section noun (e.g. 'שיעור ט', 'דף כד')."""
    if not prev_tok:
        return False
    prev_clean = _HEBREW_NIQQUD_RE.sub("", prev_tok).strip(".,:;!?()[]{}-–—/\\|").replace("״", '"').replace("׳", "'")
    if prev_clean not in _HEBREW_GEMATRIA_PRECEDERS and (
        len(prev_clean) < 3 or prev_clean[0] not in _HEBREW_PREFIXES or prev_clean[1:] not in _HEBREW_GEMATRIA_PRECEDERS
    ):
        return False
    cur_clean = _HEBREW_NIQQUD_RE.sub("", tok).strip(".,:;!?()[]{}-–—/\\|").replace("״", '"').replace("׳", "'").rstrip("'")
    if len(cur_clean) == 1 and _HEBREW_LETTER_ONLY_RE.fullmatch(cur_clean) and cur_clean not in _HEBREW_FINALS:
        return True
    if len(cur_clean) == 2 and _HEBREW_2LETTER_GEMATRIA_RE.fullmatch(cur_clean):
        return True
    return False


def score_hebrew_hypothesis(
    text: str,
    confidence: float,
    lexicon: HebrewLexicon,
    allow_cursive_raw: bool = False,
) -> Tuple[float, float]:
    """
    Scores a Mishkefet Hebrew reading by combining acoustic confidence and Hebrew lexicon validity.
    Returns (composite_score, valid_word_ratio).
    """
    stripped = text.strip()
    if not stripped:
        return 0.0, 0.0

    tokens = [tok for tok in re.split(r"\s+", stripped) if tok]
    heb_tokens: List[Tuple[str, Optional[str]]] = []
    for idx, tok in enumerate(tokens):
        if _HEBREW_CHAR_RE.search(tok):
            prev_t = tokens[idx - 1] if idx > 0 else None
            heb_tokens.append((tok, prev_t))
    if not heb_tokens:
        # Pure digits/punctuation — neutral
        return confidence * 0.65, 0.5

    valid = 0
    for tok, prev_t in heb_tokens:
        if lexicon.is_valid_word(tok) or _is_contextual_gematria_numeral(tok, prev_t):
            valid += 1
        elif allow_cursive_raw:
            norm_t = _HEBREW_NIQQUD_RE.sub("", tok).strip(".,:;!?()[]{}-–—/\\|").replace("״", '"').replace("׳", "'")
            if norm_t in _KNOWN_CURSIVE_RAW_HEBREW:
                valid += 1
    valid_ratio = valid / float(len(heb_tokens))
    # Composite score heavily rewards real Hebrew words so gibberish Hebrew from English input scores low
    score = 0.55 * confidence + 0.45 * valid_ratio
    return score, valid_ratio


def _is_degenerate_repetition(text: str) -> bool:
    """Detects TrOCR autoregressive repetition loops and alphabet-sequence hallucinations
    (e.g. '000 000 000 ...' or 'a b c d e f g h / k. I want to know')."""
    stripped = (text or "").strip()
    if not stripped:
        return False

    # Long single-character run (e.g. '00000000', 'mmmmmmmm', '........')
    if re.search(r"(.)\1{7,}", stripped):
        return True

    tokens = [tok.lower() for tok in re.split(r"\s+", stripped) if tok]
    if len(tokens) < 3:
        return False

    # Ascending single-letter alphabet hallucination run (e.g. 'a b c d e f g h' or short 'a b c')
    single_letters = [
        tok.strip(".,:;!?/\\()[]\"'-") if len(tok.strip(".,:;!?/\\()[]\"'-")) == 1 and tok.strip(".,:;!?/\\()[]\"'-").isascii() and tok.strip(".,:;!?/\\()[]\"'-").isalpha() else ""
        for tok in tokens
    ]
    alpha_run = 1
    for i in range(1, len(single_letters)):
        prev_c, cur_c = single_letters[i - 1], single_letters[i]
        if prev_c and cur_c and (ord(cur_c) - ord(prev_c) == 1):
            alpha_run += 1
            if alpha_run >= 4 or (alpha_run >= 3 and len(tokens) <= 4):
                return True
        else:
            alpha_run = 1

    # Consecutive identical token runs: >= 4 of any token, or >= 3 all-zero tokens ('000 000 000')
    run_len = 1
    for i in range(1, len(tokens)):
        if tokens[i] == tokens[i - 1]:
            run_len += 1
            if run_len >= 4:
                return True
            if run_len >= 3 and re.fullmatch(r"0+", tokens[i]):
                return True
        else:
            run_len = 1

    # Repeated 2-token cycle >= 4 times (e.g. '0 000 0 000 0 000 0 000')
    if len(tokens) >= 8:
        for i in range(0, len(tokens) - 7):
            pair = (tokens[i], tokens[i + 1])
            if (
                (tokens[i + 2], tokens[i + 3]) == pair
                and (tokens[i + 4], tokens[i + 5]) == pair
                and (tokens[i + 6], tokens[i + 7]) == pair
            ):
                return True

    # Dominant single-token collapse across longer hallucinated outputs
    if len(tokens) >= 6:
        counts: Dict[str, int] = {}
        for tok in tokens:
            counts[tok] = counts.get(tok, 0) + 1
        max_freq = max(counts.values())
        if (max_freq / float(len(tokens))) >= 0.65:
            return True
        if len(tokens) >= 8 and (len(counts) / float(len(tokens))) <= 0.25:
            return True

    return False


def _clean_english_output(text: str, conf: float) -> Tuple[str, float]:
    """Filters blank, punctuation-only, degenerate repetition-loop, or ultra-low-confidence noise outputs."""
    stripped = (text or "").strip()
    if not stripped:
        return "", 0.0
    if not _ALNUM_EN_RE.search(stripped):
        return "", 0.0
    if _is_degenerate_repetition(stripped):
        return "", 0.0
    # Reject bare repeated-zero hallucinations (e.g. '000' or '0 000') when confidence is not high
    if re.fullmatch(r"[0\s.,\-]+", stripped) and stripped.count("0") >= 2 and conf < 0.75:
        return "", 0.0
    # Reject 1-2 character ultra-low-confidence specks/hallucinations (e.g. 'g.', 'mm' at 0.12-0.25),
    # while keeping genuine known 1-2 letter English words (e.g. 'in', 'to', 'of', 'on') down to 0.14
    # and pure digits (e.g. '1', '24').
    alnum_only = re.sub(r"[^A-Za-z0-9]", "", stripped)
    if len(alnum_only) <= 2 and conf < 0.28:
        is_short_digit = bool(alnum_only) and alnum_only.isdigit() and conf >= 0.14
        if not (is_short_digit or (conf >= 0.14 and alnum_only.lower() in _COMMON_ENGLISH_WORDS)):
            return "", 0.0
    return stripped, conf


def _is_plausible_english_token(token: str) -> Tuple[bool, bool]:
    """
    Returns (is_known_word, is_plausible_english_or_number).
    Recognizes standard dotted abbreviations (e.g., cf., Dr., Mr., Mrs., p., pp., vs., ch., B.K., B.M., B.B.)
    and slash shorthand (e.g., s/o, w/o, w/, b/c).
    """
    clean_keep_slash = token.strip(",:;!?()[]{}\"'–—-")
    if clean_keep_slash and clean_keep_slash.lower() in _COMMON_ENGLISH_ABBREVS:
        return True, True

    clean_keep_dots = token.strip(",:;!?()[]{}\"'/-–—")
    if not clean_keep_dots:
        return False, False

    lower_dots = clean_keep_dots.lower()
    if lower_dots in _COMMON_ENGLISH_ABBREVS or lower_dots.rstrip(".") in _COMMON_ENGLISH_ABBREVS:
        return True, True

    # General dotted initialisms like "B.K.", "S.A.", "A.B."
    if "." in clean_keep_dots and re.fullmatch(r"(?:[A-Za-z]\.){1,4}[A-Za-z]?", clean_keep_dots):
        return False, True

    clean = clean_keep_dots.strip(".")
    if not clean:
        return False, False
    # Never reward TrOCR's bare multi-zero hallucination token ('00', '000') as a known word
    if re.fullmatch(r"0{2,}", clean):
        return False, False
    # Ordinals like "1st", "2nd", "3rd", "4th", "21st"
    if re.fullmatch(r"\d+(?:st|nd|rd|th)", clean, re.IGNORECASE):
        return True, True
    # Numbers / daf citations like "24a", "12b", "123", "3.14"
    if re.fullmatch(r"\d+[abAB]?([.,:-]\d+[abAB]?)?", clean):
        return True, True
    lower = clean.lower()
    if _is_known_english_word(lower):
        return True, True
    # Must be mostly ASCII letters (allow apostrophes/hyphens like "don't", "well-known")
    if not re.fullmatch(r"[A-Za-z][A-Za-z'\-]*", clean):
        return False, False
    if len(clean) == 1:
        return lower in ("a", "i", "p", "v"), lower in ("a", "i", "p", "v", "b", "c")
    # Real English words (including transliterated names) almost always contain a vowel
    has_vowel = any(ch in _ENGLISH_VOWELS for ch in clean)
    # Reject bizarre repeated consonants or 5+ consecutive consonants
    bad_cluster = bool(re.search(r"[^aeiouyAEIOUY'\-]{5,}", clean))
    return False, (has_vowel and not bad_cluster)


def _english_beam_lm_bonus(text: str) -> float:
    """Computes a bounded [-1.0, +1.0] English lexicon/plausibility score for beam rescoring."""
    stripped = (text or "").strip()
    if not stripped or not _ALNUM_EN_RE.search(stripped) or _is_degenerate_repetition(stripped):
        return -2.0
    tokens = [tok for tok in re.split(r"\s+", stripped) if tok]
    if not tokens:
        return -2.0
    known = 0
    plaus = 0
    for tok in tokens:
        is_k, is_p = _is_plausible_english_token(tok)
        if is_k:
            known += 1
        if is_p:
            plaus += 1
    known_ratio = known / float(len(tokens))
    plaus_ratio = plaus / float(len(tokens))
    lex_score = 0.55 * known_ratio + 0.45 * plaus_ratio
    return (2.0 * lex_score) - 1.0


def _select_best_english_beam(
    candidates: List[Tuple[str, float]],
    lm_weight: float = 0.22,
) -> Tuple[str, float]:
    """
    Rescores TrOCR beam candidates [(text, acoustic_logp), ...] with lightweight offline English
    word-frequency scoring, breaking near-ties in favor of valid English words while rejecting
    degenerate repetition loops whenever a clean alternative beam exists.
    Returns (best_text, confidence_in_0_1).
    """
    if not candidates:
        return "", 0.0

    best_text = candidates[0][0]
    best_logp = candidates[0][1]
    best_combined = float("-inf")

    for cand_text, logp in candidates:
        stripped = (cand_text or "").strip()
        if not stripped or not _ALNUM_EN_RE.search(stripped) or _is_degenerate_repetition(stripped):
            combined = logp - 5.0
        else:
            combined = logp + lm_weight * _english_beam_lm_bonus(stripped)
        if combined > best_combined:
            best_combined = combined
            best_text = cand_text
            best_logp = logp

    conf = float(np.clip(np.exp(best_logp), 0.0, 1.0))
    return best_text, conf


def score_english_hypothesis(text: str, confidence: float) -> Tuple[float, float]:
    """
    Scores a TrOCR English reading by combining model confidence with English word/phonotactic plausibility.
    Returns (composite_score, plausible_ratio).
    """
    stripped = text.strip()
    if not stripped or not _ALNUM_EN_RE.search(stripped) or _is_degenerate_repetition(stripped):
        return 0.0, 0.0

    tokens = [tok for tok in re.split(r"\s+", stripped) if tok]
    if not tokens:
        return 0.0, 0.0

    known_hits = 0
    plausible_hits = 0
    for tok in tokens:
        is_known, is_plaus = _is_plausible_english_token(tok)
        if is_known:
            known_hits += 1
        if is_plaus:
            plausible_hits += 1

    known_ratio = known_hits / float(len(tokens))
    plausible_ratio = plausible_hits / float(len(tokens))
    lex_score = 0.60 * plausible_ratio + 0.40 * known_ratio
    # Gate lexicon bonus when TrOCR acoustic confidence is very low (< 0.50) so
    # hallucinated English stop-words on Hebrew ink (e.g. "of the" at 0.12 conf) never beat Hebrew.
    lex_gate = min(1.0, max(0.0, confidence) / 0.50)
    score = 0.58 * confidence + 0.42 * lex_gate * lex_score
    return score, plausible_ratio


def split_line_into_word_crops(line_img: Image.Image) -> List[Tuple[int, int, Image.Image]]:
    """
    Splits a single line image horizontally into word/span crops using vertical ink projection valleys.
    Uses halo-free morphological background normalization, active ink body height (`core_h`) estimation
    (immune to tall segmentation padding), and bimodal gap thresholding that preserves inter-word spaces
    on both connected cursive handwriting and wide-spaced block letters.
    Returns a list of (x1, x2, crop_img) sorted left-to-right (ascending x1).
    """
    rgb = line_img.convert("RGB")
    gray = np.asarray(rgb.convert("L"), dtype=np.uint8)
    h, w = gray.shape
    if w < 40 or h < 10:
        return [(0, w, rgb)]

    # 1. Halo-free illumination flattening: dilate out dark pen strokes before blurring so
    #    bright halos never narrow inter-word valleys.
    k_bg = max(7, min(25, int(round(min(h, w) * 0.35)) | 1))
    dil_bg = cv2.dilate(gray, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_bg, k_bg)))
    bg = cv2.GaussianBlur(dil_bg.astype(np.float32), (0, 0), sigmaX=max(3.0, k_bg * 0.6))
    flat = np.clip(gray.astype(np.float32) / np.maximum(bg, 20.0) * 245.0, 0.0, 255.0).astype(np.uint8)
    _, binary = cv2.threshold(flat, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # 2. Strip faint thin horizontal ruled lines inside the line crop via horizontal morphological open
    rule_len = max(25, int(round(min(w * 0.45, h * 1.8))))
    if rule_len < w:
        h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (rule_len, 1))
        horiz_runs = cv2.morphologyEx(binary, cv2.MORPH_OPEN, h_kernel)
        if np.any(horiz_runs):
            thick_k = max(3, int(round(h * 0.14)))
            thick_h = cv2.morphologyEx(
                horiz_runs,
                cv2.MORPH_OPEN,
                cv2.getStructuringElement(cv2.MORPH_RECT, (1, thick_k)),
            )
            thin_rules = cv2.subtract(horiz_runs, thick_h)
            if np.any(thin_rules):
                binary = cv2.subtract(binary, cv2.dilate(thin_rules, np.ones((3, 1), np.uint8)))

    # 3. Measure true active ink vertical body (`core_h`) from `ys_ink.min()` (preserving top crossbars
    #    of 'T', 'F', '7', 'ד', 'ר', 'ת') down to p97 (ignoring extreme outlier descender flourishes).
    ys_ink = np.where(binary > 0)[0]
    if ys_ink.size < 16:
        return [(0, w, rgb)]
    y_top = int(ys_ink.min())
    y_bot = int(round(float(np.percentile(ys_ink, 97))))
    core_h = float(np.clip(y_bot - y_top + 1, max(12.0, h * 0.26), float(h)))

    y1_band = max(0, y_top)
    y2_band = min(h, max(y1_band + 4, y_bot + 1))
    band = binary[y1_band:y2_band, :]
    col_ink = (band > 0).sum(axis=0).astype(np.float32)
    if w >= 5:
        col_ink_smooth = np.convolve(
            col_ink, np.array([0.20, 0.60, 0.20], dtype=np.float32), mode="same"
        )
    else:
        col_ink_smooth = col_ink
    valley_thresh = max(1, int(round(0.045 * core_h)))
    is_space = col_ink_smooth <= float(valley_thresh)

    # Measure ink-occupied spans
    raw_spans: List[Tuple[int, int]] = []
    in_span = False
    start_x = 0
    for x in range(w):
        if not is_space[x] and not in_span:
            start_x = x
            in_span = True
        elif is_space[x] and in_span:
            raw_spans.append((start_x, x))
            in_span = False
    if in_span:
        raw_spans.append((start_x, w))

    if len(raw_spans) <= 1:
        return [(0, w, rgb)]

    # Inter-word gap threshold calibrated to `core_h` (not padded box `h`), raising above intra-word
    # letter kerning ONLY when gaps are genuinely bimodal (small letter gaps + much wider word gaps).
    gaps = [raw_spans[i + 1][0] - raw_spans[i][1] for i in range(len(raw_spans) - 1)]
    min_word_gap = max(6, int(round(core_h * 0.23)))
    if len(gaps) >= 4:
        p25_gap = float(np.percentile(gaps, 25))
        max_gap = float(max(gaps))
        if p25_gap <= core_h * 0.26 and max_gap >= max(p25_gap * 2.3, min_word_gap + 4):
            min_word_gap = max(
                min_word_gap,
                min(int(round(core_h * 0.40)), int(round(p25_gap * 1.65))),
            )

    merged: List[Tuple[int, int]] = [raw_spans[0]]
    for x1, x2 in raw_spans[1:]:
        prev_x1, prev_x2 = merged[-1]
        if (x1 - prev_x2) < min_word_gap:
            merged[-1] = (prev_x1, x2)
        else:
            merged.append((x1, x2))

    # Drop tiny noise specks narrower than 4px
    merged = [(x1, x2) for x1, x2 in merged if (x2 - x1) >= 4]
    if len(merged) <= 1:
        return [(0, w, rgb)]

    pad = max(3, int(round(core_h * 0.10)))
    crops: List[Tuple[int, int, Image.Image]] = []
    for x1, x2 in merged:
        cx1 = max(0, x1 - pad)
        cx2 = min(w, x2 + pad)
        crops.append((x1, x2, rgb.crop((cx1, 0, cx2, h))))
    return crops


def _reassemble_bidi_spans(
    spans: List[Tuple[str, str]],
    base_dir: str = "auto",
    page_dir_hint: str = "auto",
) -> str:
    """
    Reassembles visually left-to-right spans [(lang, text), ...] into logical Unicode BiDi order.
    - Pure-digit / punctuation spans are treated neutrally (inheriting neighbor script).
    - Respects explicit `base_dir` ('ltr' or 'rtl') when provided, or uses character-count dominance
      PLUS framing/list-marker heuristics and optional `page_dir_hint` so Hebrew lines quoting English
      stay RTL while English notes containing inline Hebrew phrases keep LTR order.
    """
    non_empty = [(lang, txt.strip()) for lang, txt in spans if txt and txt.strip()]
    if not non_empty:
        return ""
    if len(non_empty) == 1:
        return non_empty[0][1]

    # Resolve neutral (pure-digit / punctuation) spans to inherit neighbor script
    resolved: List[Tuple[str, str]] = []
    for idx, (lang, txt) in enumerate(non_empty):
        has_h = bool(_HEBREW_CHAR_RE.search(txt))
        has_l = bool(_LATIN_CHAR_RE.search(txt))
        if not has_h and not has_l:
            left_lang = next(
                (
                    ("he" if _HEBREW_CHAR_RE.search(non_empty[j][1]) else "en")
                    for j in range(idx - 1, -1, -1)
                    if _HEBREW_CHAR_RE.search(non_empty[j][1]) or _LATIN_CHAR_RE.search(non_empty[j][1])
                ),
                None,
            )
            right_lang = next(
                (
                    ("he" if _HEBREW_CHAR_RE.search(non_empty[j][1]) else "en")
                    for j in range(idx + 1, len(non_empty))
                    if _HEBREW_CHAR_RE.search(non_empty[j][1]) or _LATIN_CHAR_RE.search(non_empty[j][1])
                ),
                None,
            )
            if left_lang and right_lang and left_lang == right_lang:
                inherited = left_lang
            elif right_lang is not None and left_lang is None:
                inherited = right_lang
            elif left_lang is not None and right_lang is None:
                inherited = left_lang
            elif right_lang == "he":
                inherited = "he"
            elif left_lang == "en":
                inherited = "en"
            else:
                inherited = lang
            resolved.append((inherited, txt))
        elif has_h and not has_l:
            resolved.append(("he", txt))
        elif has_l and not has_h:
            resolved.append(("en", txt))
        else:
            resolved.append((lang, txt))

    heb_chars = sum(len(_HEBREW_CHAR_RE.findall(txt)) for _, txt in resolved)
    lat_chars = sum(len(_LATIN_CHAR_RE.findall(txt)) for _, txt in resolved)

    norm_dir = (base_dir or "auto").strip().lower()
    if norm_dir == "ltr":
        is_rtl = False
    elif norm_dir == "rtl":
        is_rtl = True
    elif heb_chars == 0:
        is_rtl = False
    elif lat_chars == 0:
        is_rtl = True
    else:
        meaningful = [
            (lg, txt) for lg, txt in resolved
            if _HEBREW_CHAR_RE.search(txt) or _LATIN_CHAR_RE.search(txt)
        ]
        leftmost_lang, leftmost_txt = meaningful[0] if meaningful else resolved[0]
        rightmost_lang, rightmost_txt = meaningful[-1] if meaningful else resolved[-1]
        heb_span_count = sum(1 for lg, _ in meaningful if lg == "he")
        en_span_count = sum(1 for lg, _ in meaningful if lg == "en")
        leftmost_en_words = (
            len([w for w in leftmost_txt.split() if _LATIN_CHAR_RE.search(w)])
            if leftmost_lang == "en"
            else 0
        )
        rightmost_heb_words = len([w for w in rightmost_txt.split() if _HEBREW_CHAR_RE.search(w)])
        starts_with_ltr_marker = bool(
            re.match(r"^(?:\d+[)\].:]|#\d+|[•\-*])\s*", resolved[0][1])
            and leftmost_lang == "en"
        )
        hint_dir = (page_dir_hint or "auto").strip().lower()

        if starts_with_ltr_marker:
            # English numbered note line (e.g. "13) from the פסוק of חצות לילה אקום...") stays LTR
            # even when it quotes a long Hebrew pasuk on the right half
            is_rtl = False
        elif leftmost_lang == "en" and (
            leftmost_en_words >= 2
            or en_span_count >= 2
            or (hint_dir == "ltr" and rightmost_lang != "he")
        ):
            # English-framed mixed line (e.g. "From the פסוק of ויהי ערב...",
            # "The following 3 סימנים are the משמרות:", "hold the whole night there just saying חצות")
            is_rtl = False
        elif heb_chars >= lat_chars:
            is_rtl = True
        elif rightmost_lang == "he" and (
            leftmost_lang == "he"
            or heb_span_count >= 2
            or (rightmost_heb_words >= 2 and leftmost_lang != "en")
            or rightmost_txt.rstrip().endswith((":", "-", "–", "—"))
        ):
            is_rtl = True
        else:
            is_rtl = False

    ordered = list(reversed(resolved)) if is_rtl else resolved
    return " ".join(txt for _, txt in ordered)


def _is_pure_digit_or_punct(text: str) -> bool:
    stripped = (text or "").strip()
    if not stripped:
        return True
    return not _HEBREW_CHAR_RE.search(stripped) and not _LATIN_CHAR_RE.search(stripped)


def _has_trocr_hebrew_placeholder_hallucination(en_text: str) -> bool:
    """Detects common numeric/year/hash placeholder tokens TrOCR emits when trying to decode Hebrew words
    inside an English sentence (e.g. 'See the Gemara on 1950 24a' or 'in # 2')."""
    if not en_text:
        return False
    if "#" in en_text:
        return True
    for raw_tok in re.split(r"\s+", en_text.strip()):
        clean = raw_tok.strip(".,:;!?()[]{}\"'/-–—")
        if re.fullmatch(r"(?:1[789]\d{2}|20\d{2})s?|0{2,}|\d{5,}", clean):
            return True
    return False


def _has_strong_inline_hebrew_signal(
    text: str,
    conf: float,
    lexicon: HebrewLexicon,
    en_text: str = "",
) -> bool:
    """True when a Mishkefet line reading contains at least one strong real Hebrew word or Torah
    abbreviation so Stage 1 English Fast-Path does not erase embedded Hebrew terms (e.g. שמע, כהן, קרבן, גמרא)."""
    if not text or conf < 0.28:
        return False
    has_placeholder = _has_trocr_hebrew_placeholder_hallucination(en_text)
    two_letter_hits = 0
    for raw_tok in re.split(r"\s+", text.strip()):
        clean = _HEBREW_NIQQUD_RE.sub("", raw_tok).strip(".,:;!?()[]{}-–—/\\|")
        if not clean:
            continue
        norm = clean.replace("״", '"').replace("׳", "'")
        if norm in _KNOWN_HEBREW_ABBREVIATIONS:
            return True
        letters_only = "".join(_HEBREW_LETTER_ONLY_RE.findall(norm))
        if len(letters_only) >= 4:
            if lexicon.is_valid_word(norm) and (
                lexicon.word_freq(letters_only) >= 12
                or norm in _DOMAIN_VALID_HEBREW
                or letters_only in _DOMAIN_VALID_HEBREW
                or lexicon._matches_known_abbrev(norm)
                or (letters_only[0] in _HEBREW_PREFIXES and lexicon.word_freq(letters_only[1:]) >= 12)
            ):
                return True
        elif len(letters_only) == 3:
            min_f = 30 if (conf >= 0.40 or has_placeholder) else 80
            if (
                letters_only in _DOMAIN_VALID_HEBREW
                or lexicon.word_freq(letters_only) >= min_f
                or (
                    letters_only[0] in _HEBREW_PREFIXES
                    and letters_only[1:] in _VALID_2_LETTER_HEBREW
                    and has_placeholder
                )
            ):
                return True
        elif len(letters_only) == 2 and letters_only in _VALID_2_LETTER_HEBREW:
            two_letter_hits += 1
            if two_letter_hits >= 2 and (conf >= 0.42 or has_placeholder):
                return True
    return False


def _has_strong_inline_english_signal(text: str, conf: float) -> bool:
    """True when a TrOCR line reading contains confident real English words, daf citations, or dotted
    abbreviations so Stage 1 Hebrew Fast-Path does not erase embedded English terms."""
    if not text or conf < 0.48:
        return False
    short_known_hits = 0
    for raw_tok in re.split(r"\s+", text.strip()):
        clean_dots = raw_tok.strip(",:;!?()[]{}\"'/-–—")
        if not clean_dots:
            continue
        if "." in clean_dots and (
            clean_dots.lower() in _COMMON_ENGLISH_ABBREVS
            or re.fullmatch(r"(?:[A-Za-z]\.){2,4}", clean_dots)
        ) and conf >= 0.50:
            return True
        clean = clean_dots.strip(".")
        if not clean or not clean.isascii():
            continue
        # Daf citations like '24a', '18b'
        if re.fullmatch(r"\d{1,3}[abAB]", clean) and conf >= 0.52:
            return True
        if clean.isalpha() and _is_known_english_word(clean):
            if len(clean) >= 4:
                return True
            if len(clean) == 3 and conf >= 0.60:
                short_known_hits += 1
                if short_known_hits >= 2:
                    return True
    return False


def _call_hebrew_read(
    hebrew_recognizer: Any,
    images: List[Image.Image],
    hebrew_read_kwargs: Optional[Dict[str, Any]] = None,
    **kwargs,
):
    merged_kwargs = dict(kwargs)
    if hebrew_read_kwargs:
        merged_kwargs.update(hebrew_read_kwargs)
    try:
        return hebrew_recognizer.read(images, **merged_kwargs)
    except TypeError:
        # Graceful fallback for lightweight/mock recognizers that don't accept extra kwargs
        return hebrew_recognizer.read(images, **kwargs)


def _call_english_read(
    english_recognizer: Any,
    images: List[Image.Image],
    english_read_kwargs: Optional[Dict[str, Any]] = None,
    **kwargs,
):
    merged_kwargs = dict(kwargs)
    if english_read_kwargs:
        merged_kwargs.update(english_read_kwargs)
    try:
        return english_recognizer.read(images, **merged_kwargs)
    except TypeError:
        return english_recognizer.read(images, **kwargs)


def recognize_lines_bilingual(
    crops: List[Image.Image],
    hebrew_recognizer: Any,
    english_recognizer: EnglishRecognizer,
    lexicon: HebrewLexicon,
    language_mode: str = "he+en",
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
    hebrew_read_kwargs: Optional[Dict[str, Any]] = None,
    english_read_kwargs: Optional[Dict[str, Any]] = None,
    cancel_event: Optional[Any] = None,
    base_dir: str = "auto",
) -> Tuple[List[str], List[float], List[str]]:
    """
    Recognizes segmented line crops according to `language_mode`:
      - 'he': Hebrew only (Mishkefet-v1)
      - 'en': English only (TrOCR-small-handwritten)
      - 'he+en': Simultaneous Hebrew + English (handles both mixed-page and mixed-line!)
        Runs Mishkefet first and skips TrOCR on confident valid Hebrew lines
        (`h_conf >= 0.84 and h_valid >= 0.70`), then batches all Stage 2 word crops
        and merged span re-reads per engine for fast CPU throughput.

    Returns (texts, confidences, detected_langs) where each detected_lang is 'he', 'en', or 'mixed'.
    """
    mode = normalize_language_mode(language_mode)
    if not crops:
        return [], [], []

    def _cancelled() -> bool:
        return bool(cancel_event is not None and callable(getattr(cancel_event, "is_set", None)) and cancel_event.is_set())

    def _emit_pct(pct: int, stage: str) -> None:
        if progress_callback is not None:
            progress_callback(max(0, min(100, int(pct))), 100, stage)

    def _scaled_hebrew_cb(lo: int, hi: int, label_prefix: str):
        if progress_callback is None:
            return None

        def _cb(raw_pct: int, raw_total: int, label: str = "") -> None:
            frac = max(0.0, min(1.0, (float(raw_pct) / max(1.0, float(raw_total)) - 0.20) / 0.75))
            pct = lo + int(round(frac * (hi - lo)))
            msg = label if label else label_prefix
            if label and label_prefix and label.startswith("Reading line "):
                msg = f"{label_prefix} {label[len('Reading line '):]}"
            _emit_pct(pct, msg)

        return _cb

    def _scaled_english_cb(lo: int, hi: int, label_prefix: str):
        if progress_callback is None:
            return None

        def _cb(done: int, tot: int) -> None:
            frac = max(0.0, min(1.0, float(done) / max(1.0, float(tot))))
            pct = lo + int(round(frac * (hi - lo)))
            _emit_pct(pct, f"{label_prefix} {done} of {tot}...")

        return _cb

    if mode == "he":
        heb_kw = dict(hebrew_read_kwargs or {})
        if progress_callback is not None:
            heb_kw["progress_callback"] = progress_callback
        if cancel_event is not None:
            heb_kw["cancel_event"] = cancel_event
        texts, confs = _call_hebrew_read(
            hebrew_recognizer, crops, hebrew_read_kwargs=heb_kw, return_confidence=True
        )
        return texts, confs, ["he"] * len(crops)

    if mode == "en":
        _emit_pct(20, f"Reading English line 0 of {len(crops)}...")
        en_kw = dict(english_read_kwargs or {})
        if progress_callback is not None:
            en_kw["progress_callback"] = _scaled_english_cb(20, 92, "Reading English line")
        if cancel_event is not None:
            en_kw["cancel_event"] = cancel_event
        raw_texts, raw_confs = _call_english_read(
            english_recognizer,
            crops,
            english_read_kwargs=en_kw,
            return_confidence=True,
        )
        cleaned_texts: List[str] = []
        cleaned_confs: List[float] = []
        for t, c in zip(raw_texts, raw_confs):
            ct, cc = _clean_english_output(t, c)
            cleaned_texts.append(ct)
            cleaned_confs.append(cc)
        return cleaned_texts, cleaned_confs, ["en"] * len(crops)

    # --- Mode: 'he+en' (Simultaneous Hebrew + English) ---
    total = len(crops)
    _emit_pct(15, f"Scanning Hebrew line 0 of {total}...")
    heb_kw_stage1 = dict(hebrew_read_kwargs or {})
    if progress_callback is not None:
        heb_kw_stage1["progress_callback"] = _scaled_hebrew_cb(15, 45, "Scanning Hebrew line")
    if cancel_event is not None:
        heb_kw_stage1["cancel_event"] = cancel_event
    heb_texts, heb_confs = _call_hebrew_read(
        hebrew_recognizer,
        crops,
        hebrew_read_kwargs=heb_kw_stage1,
        return_confidence=True,
        emitting_only=True,
    )
    if _cancelled():
        return [""] * total, [0.0] * total, ["he"] * total

    # Score Hebrew first and skip TrOCR completely on high-confidence valid Hebrew lines!
    h_scores: List[float] = []
    h_valids: List[float] = []
    skip_english: List[bool] = []
    for idx in range(total):
        h_txt_i = heb_texts[idx]
        h_conf_i = heb_confs[idx]
        hs, hv = score_hebrew_hypothesis(h_txt_i, h_conf_i, lexicon)
        _, hv_skip = score_hebrew_hypothesis(h_txt_i, h_conf_i, lexicon, allow_cursive_raw=True)
        h_scores.append(hs)
        h_valids.append(hv)
        heb_letter_count = len(_HEBREW_LETTER_ONLY_RE.findall(h_txt_i))
        heb_tok_count = sum(1 for t in h_txt_i.split() if _HEBREW_CHAR_RE.search(t))
        valid_heb_words = int(round(hv_skip * heb_tok_count))
        confident_heb = (
            bool(_HEBREW_CHAR_RE.search(h_txt_i))
            and not _LATIN_CHAR_RE.search(h_txt_i)
            and (
                (h_conf_i >= 0.78 and hv_skip >= 0.99 and heb_letter_count >= 3)
                or (h_conf_i >= 0.82 and hv_skip >= 0.65 and heb_tok_count >= 2)
                or (h_conf_i >= 0.78 and hv_skip >= 0.75 and valid_heb_words >= 4)
                or (h_conf_i >= 0.85 and hv_skip >= 0.42 and valid_heb_words >= 3)
            )
        )
        skip_english.append(confident_heb)

    en_texts: List[str] = [""] * total
    en_confs: List[float] = [0.0] * total
    e_scores: List[float] = [0.0] * total
    e_valids: List[float] = [0.0] * total

    en_needed_indices = [i for i in range(total) if not skip_english[i]]
    if en_needed_indices:
        _emit_pct(45, f"Scanning candidate English/mixed line 0 of {len(en_needed_indices)}...")
        sub_crops = [crops[i] for i in en_needed_indices]
        en_kw_stage1 = dict(english_read_kwargs or {})
        if progress_callback is not None:
            en_kw_stage1["progress_callback"] = _scaled_english_cb(45, 68, "Scanning English/mixed line")
        if cancel_event is not None:
            en_kw_stage1["cancel_event"] = cancel_event
        sub_en_texts, sub_en_confs = _call_english_read(
            english_recognizer,
            sub_crops,
            english_read_kwargs=en_kw_stage1,
            return_confidence=True,
        )
        for line_idx, et, ec in zip(en_needed_indices, sub_en_texts, sub_en_confs):
            ct, cc = _clean_english_output(et, ec)
            en_texts[line_idx] = ct
            en_confs[line_idx] = cc
            es, ev = score_english_hypothesis(ct, cc)
            e_scores[line_idx] = es
            e_valids[line_idx] = ev

    if _cancelled():
        return [""] * total, [0.0] * total, ["he"] * total

    final_texts: List[str] = [""] * total
    final_confs: List[float] = [0.0] * total
    final_langs: List[str] = ["he"] * total

    # Stage 1 routing: resolve clear pure-Hebrew and pure-English lines; queue ambiguous ones
    ambiguous_indices: List[int] = []
    for idx in range(total):
        if skip_english[idx]:
            final_texts[idx] = heb_texts[idx]
            final_confs[idx] = heb_confs[idx]
            final_langs[idx] = "he"
            continue

        h_txt, h_conf, h_score, h_valid = heb_texts[idx], heb_confs[idx], h_scores[idx], h_valids[idx]
        e_txt, e_conf, e_score, e_valid = en_texts[idx], en_confs[idx], e_scores[idx], e_valids[idx]

        # Fast path 1: Clearly pure Hebrew line (skip only when no strong inline English signal)
        if (
            (
                (h_score >= e_score + 0.14 and h_valid >= 0.45 and e_conf < 0.78)
                or (h_conf >= 0.82 and h_valid >= 0.70 and h_score > e_score and e_conf < 0.78)
            )
            and not (h_valid < 0.99 and _has_strong_inline_english_signal(e_txt, e_conf))
        ):
            final_texts[idx] = h_txt
            final_confs[idx] = h_conf
            final_langs[idx] = "he"
            continue

        # Fast path 2: Clearly pure English line (skip only when no strong inline Hebrew signal)
        if (
            (
                (e_score >= h_score + 0.14 and e_valid >= 0.60 and h_valid < 0.35)
                or (e_conf >= 0.80 and e_valid >= 0.85 and e_score > h_score)
            )
            and not (
                (e_conf < 0.97 or _has_trocr_hebrew_placeholder_hallucination(e_txt))
                and _has_strong_inline_hebrew_signal(h_txt, h_conf, lexicon, en_text=e_txt)
            )
        ):
            final_texts[idx] = e_txt
            final_confs[idx] = e_conf
            final_langs[idx] = "en"
            continue

        ambiguous_indices.append(idx)

    # Infer page-level framing hint from confident Stage 1 lines as tie-breaker for mixed lines
    page_dir_hint = "auto"
    if (base_dir or "auto").strip().lower() == "auto":
        conf_en_lines = sum(
            1
            for i in range(total)
            if final_langs[i] == "en"
            and final_confs[i] >= 0.68
            and e_valids[i] >= 0.60
            and len(_LATIN_CHAR_RE.findall(final_texts[i] or "")) >= 6
        )
        conf_he_lines = sum(
            1
            for i in range(total)
            if final_langs[i] == "he"
            and final_confs[i] >= 0.72
            and h_valids[i] >= 0.60
            and len(_HEBREW_CHAR_RE.findall(final_texts[i] or "")) >= 6
        )
        if conf_en_lines >= 2 and conf_en_lines >= conf_he_lines + 2:
            page_dir_hint = "ltr"

    # Stage 2 (Batched): Word-crop classification across ALL ambiguous lines in one batch per engine
    if ambiguous_indices and not _cancelled():
        if progress_callback:
            progress_callback(68, 100, f"Resolving {len(ambiguous_indices)} mixed/ambiguous line(s)...")

        staged_lines: List[Tuple[int, List[Tuple[int, int, Image.Image]], int, int]] = []
        all_word_imgs: List[Image.Image] = []

        for line_idx in ambiguous_indices:
            word_crops = split_line_into_word_crops(crops[line_idx])
            if len(word_crops) >= 2:
                offset = len(all_word_imgs)
                all_word_imgs.extend(wc[2] for wc in word_crops)
                staged_lines.append((line_idx, word_crops, offset, len(word_crops)))
            else:
                if e_scores[line_idx] > h_scores[line_idx]:
                    final_texts[line_idx] = en_texts[line_idx]
                    final_confs[line_idx] = en_confs[line_idx]
                    final_langs[line_idx] = "en"
                else:
                    final_texts[line_idx] = heb_texts[line_idx]
                    final_confs[line_idx] = heb_confs[line_idx]
                    final_langs[line_idx] = "he"

        if all_word_imgs and not _cancelled():
            heb_kw_words = dict(hebrew_read_kwargs or {})
            if progress_callback is not None:
                heb_kw_words["progress_callback"] = _scaled_hebrew_cb(68, 75, "Checking Hebrew word")
            if cancel_event is not None:
                heb_kw_words["cancel_event"] = cancel_event
            w_heb_texts, w_heb_confs = _call_hebrew_read(
                hebrew_recognizer,
                all_word_imgs,
                hebrew_read_kwargs=heb_kw_words,
                return_confidence=True,
                emitting_only=True,
            )
            en_kw_words = dict(english_read_kwargs or {})
            if progress_callback is not None:
                en_kw_words["progress_callback"] = _scaled_english_cb(75, 82, "Checking English word")
            if cancel_event is not None:
                en_kw_words["cancel_event"] = cancel_event
            w_en_texts, w_en_confs = _call_english_read(
                english_recognizer,
                all_word_imgs,
                english_read_kwargs=en_kw_words,
                return_confidence=True,
                max_new_tokens=32,
            )

            # Collect merged spans across ALL mixed lines; reuse already-decoded single-word spans directly
            mixed_line_plans: Dict[int, List[Tuple[str, Optional[str], float]]] = {}
            mixed_line_fallbacks: Dict[int, List[Tuple[str, str, float]]] = {}
            heb_span_jobs: List[Tuple[int, int, Image.Image]] = []
            en_span_jobs: List[Tuple[int, int, Image.Image]] = []

            for line_idx, word_crops, offset, count in staged_lines:
                raw_word_langs: List[str] = []
                word_decodes: List[Tuple[str, float, str, float]] = []
                for wi in range(count):
                    g_idx = offset + wi
                    wh_t, wh_c = w_heb_texts[g_idx], w_heb_confs[g_idx]
                    we_t, we_c = _clean_english_output(w_en_texts[g_idx], w_en_confs[g_idx])
                    word_decodes.append((wh_t, wh_c, we_t, we_c))
                    if _is_pure_digit_or_punct(wh_t) and _is_pure_digit_or_punct(we_t):
                        raw_word_langs.append("neutral")
                    else:
                        wh_s, wh_v = score_hebrew_hypothesis(wh_t, wh_c, lexicon, allow_cursive_raw=True)
                        we_s, we_plaus_ratio = score_english_hypothesis(we_t, we_c)
                        we_tokens = [t for t in we_t.split() if t]
                        we_all_known = bool(we_tokens) and all(_is_plausible_english_token(t)[0] for t in we_tokens)
                        heb_letters_only = "".join(_HEBREW_LETTER_ONLY_RE.findall(wh_t))
                        heb_letters_n = len(heb_letters_only)
                        wh_norm = wh_t.strip().replace("״", '"').replace("׳", "'")
                        no_heb_digits = not re.search(r"\d", wh_t)
                        we_is_trocr_placeholder = bool(we_t) and no_heb_digits and _has_trocr_hebrew_placeholder_hallucination(we_t)
                        we_is_numeric_placeholder = bool(we_t) and no_heb_digits and bool(
                            re.fullmatch(r"[\d\s.,:/\-+#]+", we_t)
                        )
                        wh_is_abbrev = ('"' in wh_norm or "'" in wh_norm) and wh_v >= 0.99
                        # Require Hebrew hits to be genuinely attested (freq >= 60 for 3-letter, >= 10 for 4+ letter, or domain vocab)
                        wh_is_strong_heb_word = wh_v >= 0.99 and (
                            wh_is_abbrev
                            or wh_norm in _DOMAIN_VALID_HEBREW
                            or heb_letters_only in _DOMAIN_VALID_HEBREW
                            or (heb_letters_n >= 4 and lexicon.word_freq(heb_letters_only) >= 10)
                            or (heb_letters_n >= 4 and heb_letters_only[0] in _HEBREW_PREFIXES and lexicon.word_freq(heb_letters_only[1:]) >= 15)
                            or (heb_letters_n == 3 and lexicon.word_freq(heb_letters_only) >= 60)
                        )

                        # 1. TrOCR frequently emits years/zeros/hashes ('1950', '1960s', '000', '#') or pure digits ('10')
                        #    on Hebrew ink; since Mishkefet reads real numbers as digits, digit-free Hebrew ink wins!
                        if we_is_trocr_placeholder and wh_c >= 0.38 and heb_letters_n >= 2:
                            raw_word_langs.append("he")
                        elif we_is_numeric_placeholder and wh_v >= 0.99 and wh_c >= 0.48 and heb_letters_n >= 2:
                            raw_word_langs.append("he")
                        # 2. Protect valid Hebrew geresh/gershayim abbreviations (ב"ה, א"כ, רש"י, תוס', גמ', ה')
                        elif wh_is_abbrev and wh_c >= 0.56 and (not we_all_known or we_c < 0.58):
                            raw_word_langs.append("he")
                        # 3. Confident known English dictionary words ('see', 'the', 'daf', 'from', 'lain', 'night')
                        #    must NEVER be overridden by overconfident Mishkefet CTC scores on English strokes!
                        elif we_all_known and we_c >= 0.56:
                            raw_word_langs.append("en")
                        # 4. Known English words (down to 0.24 single-word crop conf) or plausible English words (>=0.50,
                        #    e.g. 'daff' for 'daf') beat unattested/weak Hebrew fragments ('ששט', 'אוס', 'לסל', 'ס').
                        elif not wh_is_strong_heb_word and (
                            (we_all_known and we_c >= 0.24)
                            or (we_plaus_ratio >= 0.99 and we_c >= 0.50 and len(re.sub(r"[^A-Za-z]", "", we_t)) >= 3)
                        ):
                            raw_word_langs.append("en")
                        # 5. Protect curated 2-letter Hebrew words ('על', 'של', 'דף', 'רב') against unknown/weak TrOCR guesses
                        elif (
                            wh_v >= 0.99
                            and heb_letters_n == 2
                            and wh_c >= 0.68
                            and (we_c < 0.48 or (not we_all_known and we_c < 0.78))
                        ):
                            raw_word_langs.append("he")
                        # 6. Guard genuine 3+ letter Hebrew Torah words ('שמע', 'פסוק', 'חכמים', 'הרגל', 'גמרא')
                        #    from OOV or low-confidence (<0.56) TrOCR guesses (e.g. 'Philipp', 'Add', or 'if' at 0.48).
                        elif (
                            wh_is_strong_heb_word
                            and heb_letters_n >= 3
                            and wh_c >= 0.56
                            and (we_c < 0.56 or (not we_all_known and we_c < 0.84))
                        ):
                            raw_word_langs.append("he")
                        else:
                            raw_word_langs.append("en" if we_s > wh_s else "he")

                # Neighbor-context rescue: if a short known English word sits between two 'en' words AND
                # Mishkefet did NOT read a valid Hebrew word (wh_v == 0), keep it 'en' so the English span stays unified.
                for wi in range(1, len(raw_word_langs) - 1):
                    if raw_word_langs[wi] == "he":
                        wh_t_i, wh_c_i, we_t_i, we_c_i = word_decodes[wi]
                        _, wh_v_i = score_hebrew_hypothesis(wh_t_i, wh_c_i, lexicon, allow_cursive_raw=True)
                        if (
                            wh_v_i == 0.0
                            and raw_word_langs[wi - 1] == "en"
                            and raw_word_langs[wi + 1] == "en"
                            and we_c_i >= 0.30
                            and bool(we_t_i)
                            and all(_is_plausible_english_token(t)[0] for t in we_t_i.split() if t)
                        ):
                            raw_word_langs[wi] = "en"

                # Resolve neutral digit tokens to inherit neighbor script
                word_langs: List[str] = list(raw_word_langs)
                for wi, wl in enumerate(word_langs):
                    if wl == "neutral":
                        left = next((word_langs[j] for j in range(wi - 1, -1, -1) if word_langs[j] in ("he", "en")), None)
                        right = next((word_langs[j] for j in range(wi + 1, len(word_langs)) if word_langs[j] in ("he", "en")), None)
                        word_langs[wi] = left or right or ("en" if e_scores[line_idx] > h_scores[line_idx] else "he")

                if "he" in word_langs and "en" in word_langs:
                    merged_spans: List[Tuple[str, int, int, List[int]]] = []
                    for wi, ((x1, x2, _), wlang) in enumerate(zip(word_crops, word_langs)):
                        if merged_spans and merged_spans[-1][0] == wlang:
                            prev_lang, prev_x1, _, prev_wis = merged_spans[-1]
                            prev_wis.append(wi)
                            merged_spans[-1] = (prev_lang, prev_x1, x2, prev_wis)
                        else:
                            merged_spans.append((wlang, x1, x2, [wi]))

                    crop = crops[line_idx]
                    lw, lh = crop.size
                    pad = max(3, int(round(lh * 0.08)))
                    plan: List[Tuple[str, Optional[str], float]] = []
                    fallbacks: List[Tuple[str, str, float]] = []
                    for span_idx, (slang, sx1, sx2, wis) in enumerate(merged_spans):
                        # Build fallback from already-decoded per-word results
                        if slang == "en":
                            fb_parts = [word_decodes[w_i][2].strip() for w_i in wis if word_decodes[w_i][2].strip()]
                            fb_confs = [word_decodes[w_i][3] for w_i in wis if word_decodes[w_i][2].strip()]
                        else:
                            fb_parts = [word_decodes[w_i][0].strip() for w_i in wis if word_decodes[w_i][0].strip()]
                            fb_confs = [word_decodes[w_i][1] for w_i in wis if word_decodes[w_i][0].strip()]
                        fb_txt = " ".join(fb_parts)
                        fb_conf = float(sum(fb_confs) / max(1, len(fb_confs))) if fb_confs else 0.0
                        fallbacks.append((slang, fb_txt, fb_conf))

                        if len(wis) == 1:
                            # Reuse already-decoded 1-word span directly (avoids redundant 3rd neural pass)
                            plan.append((slang, fb_txt, fb_conf))
                        else:
                            scrop = crop.crop((max(0, sx1 - pad), 0, min(lw, sx2 + pad), lh))
                            plan.append((slang, None, 0.0))
                            if slang == "en":
                                en_span_jobs.append((line_idx, span_idx, scrop))
                            else:
                                heb_span_jobs.append((line_idx, span_idx, scrop))
                    mixed_line_plans[line_idx] = plan
                    mixed_line_fallbacks[line_idx] = fallbacks
                else:
                    if e_scores[line_idx] > h_scores[line_idx]:
                        final_texts[line_idx] = en_texts[line_idx]
                        final_confs[line_idx] = en_confs[line_idx]
                        final_langs[line_idx] = "en"
                    else:
                        final_texts[line_idx] = heb_texts[line_idx]
                        final_confs[line_idx] = heb_confs[line_idx]
                        final_langs[line_idx] = "he"

            # Single batched re-read of all merged spans per engine!
            if heb_span_jobs or en_span_jobs:
                _emit_pct(82, "Refining mixed Hebrew/English spans...")

            if heb_span_jobs and not _cancelled():
                heb_kw_spans = dict(hebrew_read_kwargs or {})
                if progress_callback is not None:
                    heb_kw_spans["progress_callback"] = _scaled_hebrew_cb(82, 88, "Refining Hebrew span")
                if cancel_event is not None:
                    heb_kw_spans["cancel_event"] = cancel_event
                hs_texts, hs_confs = _call_hebrew_read(
                    hebrew_recognizer,
                    [job[2] for job in heb_span_jobs],
                    hebrew_read_kwargs=heb_kw_spans,
                    return_confidence=True,
                    emitting_only=True,
                )
                for (line_idx, span_idx, _), stxt, sconf in zip(heb_span_jobs, hs_texts, hs_confs):
                    slang = mixed_line_plans[line_idx][span_idx][0]
                    if (stxt or "").strip():
                        mixed_line_plans[line_idx][span_idx] = (slang, stxt, sconf)
                    else:
                        fb_l, fb_t, fb_c = mixed_line_fallbacks[line_idx][span_idx]
                        mixed_line_plans[line_idx][span_idx] = (fb_l, fb_t, fb_c)

            if en_span_jobs and not _cancelled():
                en_kw_spans = dict(english_read_kwargs or {})
                if progress_callback is not None:
                    en_kw_spans["progress_callback"] = _scaled_english_cb(88, 94, "Refining English span")
                if cancel_event is not None:
                    en_kw_spans["cancel_event"] = cancel_event
                es_texts, es_confs = _call_english_read(
                    english_recognizer,
                    [job[2] for job in en_span_jobs],
                    english_read_kwargs=en_kw_spans,
                    return_confidence=True,
                    max_new_tokens=128,
                )
                for (line_idx, span_idx, _), stxt, sconf in zip(en_span_jobs, es_texts, es_confs):
                    ct, cc = _clean_english_output(stxt, sconf)
                    slang = mixed_line_plans[line_idx][span_idx][0]
                    if ct.strip():
                        mixed_line_plans[line_idx][span_idx] = (slang, ct, cc)
                    else:
                        fb_l, fb_t, fb_c = mixed_line_fallbacks[line_idx][span_idx]
                        mixed_line_plans[line_idx][span_idx] = (fb_l, fb_t, fb_c)

            for line_idx, plan in mixed_line_plans.items():
                span_results = [(slang, stxt or "") for slang, stxt, _ in plan]
                span_confs = [sconf for _, stxt, sconf in plan if (stxt or "").strip()]
                combined_text = _reassemble_bidi_spans(
                    span_results,
                    base_dir=base_dir,
                    page_dir_hint=page_dir_hint,
                )
                if combined_text:
                    final_texts[line_idx] = combined_text
                    final_confs[line_idx] = float(sum(span_confs) / max(1, len(span_confs)))
                    final_langs[line_idx] = "mixed"
                elif e_scores[line_idx] > h_scores[line_idx]:
                    final_texts[line_idx] = en_texts[line_idx]
                    final_confs[line_idx] = en_confs[line_idx]
                    final_langs[line_idx] = "en"
                else:
                    final_texts[line_idx] = heb_texts[line_idx]
                    final_confs[line_idx] = heb_confs[line_idx]
                    final_langs[line_idx] = "he"

    # Page-level majority-Hebrew sliver guard: when a page is overwhelmingly confident Hebrew
    # with zero confident English lines, drop stray short/low-confidence TrOCR English hallucinations
    # (such as 'it' on an inter-line ascender or hallucinated fragments on a descender sliver).
    strong_he_lines = sum(
        1
        for i in range(total)
        if final_langs[i] == "he"
        and len(_HEBREW_CHAR_RE.findall(final_texts[i] or "")) >= 8
        and (final_confs[i] >= 0.60 or h_valids[i] >= 0.40)
    )
    strong_en_lines = sum(
        1
        for i in range(total)
        if (
            final_langs[i] == "en"
            and len(_LATIN_CHAR_RE.findall(final_texts[i] or "")) >= 10
            and final_confs[i] >= 0.72
            and e_valids[i] >= 0.60
        )
        or (
            final_langs[i] == "mixed"
            and len(_LATIN_CHAR_RE.findall(final_texts[i] or "")) >= 4
            and final_confs[i] >= 0.78
        )
    )
    non_empty_total = sum(1 for t in final_texts if (t or "").strip())
    if (
        strong_he_lines >= 4
        and strong_en_lines == 0
        and non_empty_total > 0
        and (strong_he_lines / float(non_empty_total)) >= 0.70
    ):
        for i in range(total):
            if final_langs[i] != "en":
                continue
            cand_en = (final_texts[i] or "").strip()
            alnum_only = re.sub(r"[^A-Za-z0-9]", "", cand_en)
            has_digits = any(ch.isdigit() for ch in alnum_only)
            heb_len = len(_HEBREW_CHAR_RE.findall(heb_texts[i] or ""))
            if not has_digits and len(alnum_only) <= 3 and final_confs[i] < 0.85:
                if heb_len >= 3 and h_valids[i] > 0.0:
                    final_texts[i] = heb_texts[i]
                    final_confs[i] = heb_confs[i]
                    final_langs[i] = "he"
                else:
                    final_texts[i] = ""
                    final_confs[i] = 0.0
                    final_langs[i] = "he"
            elif heb_len <= 2 and final_confs[i] < 0.72 and e_valids[i] < 0.85:
                final_texts[i] = ""
                final_confs[i] = 0.0
                final_langs[i] = "he"

    return final_texts, final_confs, final_langs
