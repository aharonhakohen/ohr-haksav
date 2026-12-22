# -*- coding: utf-8 -*-
r"""
Shared OCR Correction, Diff Extraction & Torah Cursive Resolution Engine.
Used by both Desktop (core/learning_engine.py) and Online Web Studio (web/rules.py).

Key improvements (v1.6):
- Atomic Hebrew abbreviation tokenization: keeps internal/trailing geresh (', ׳) and
  gershayim (", ״) attached to Hebrew words so רש"י, בס"ד, תוס', רמב"ם, נפק"מ are
  never mangled with stray spaces during rule extraction.
- Handles insertions/deletions of geresh/gershayim (e.g. תוס -> תוס') and rejects
  punctuation-only noise rules.
- Purges context-free everyday Hebrew words (ראש, פני, מהו, נס, תום, צל, הנציב, אונו, etc.)
  from unconditional defaults so valid Hebrew sentences are never corrupted.
- Adds safe context-gated Torah acronym rules (e.g. דברי ראש -> דברי רא"ש).
- Provides compiled single-pass regex caching and English-safe user rule application.
"""

from __future__ import annotations

import difflib
import re
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

_HEBREW_RE = re.compile(r"[\u0590-\u05FF]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_ALNUM_OR_HEB_RE = re.compile(r"[\u0590-\u05FFA-Za-z0-9]")
WORD_BOUNDARY_CHARS = r"\u0590-\u05FFA-Za-z0-9'\"׳״"


def build_word_boundary_pattern(term: str) -> re.Pattern:
    """Compile a Unicode Hebrew/English/geresh/gershayim word-boundary regex for `term`."""
    return re.compile(
        rf"(?<![{WORD_BOUNDARY_CHARS}])" + re.escape(term) + rf"(?![{WORD_BOUNDARY_CHARS}])"
    )

# Atomic token matcher:
# - Hebrew words with internal/trailing geresh (', ׳) or gershayim (", ״) stay ONE token (רש"י, תוס', בס"ד)
# - English words with internal apostrophes/hyphens/dots stay ONE token (don't, p., B.K., 24a)
# - Numbers and standalone punctuation are kept only as delimiters where needed
_TOKEN_RE = re.compile(
    r'[\u0590-\u05FF]+(?:["\'׳״]+[\u0590-\u05FF]*)*'
    r"|[A-Za-z0-9]+(?:['’.\-][A-Za-z0-9]+)*\.?"
    r"|[.,:;!?()\[\]{}]"
)

# Safe default Torah OCR corrections — EXCLUDES valid everyday Hebrew words
# (removed: ראש, פני, נס, תום, צל, מהו, הנציב, תר, יל, צב, אונו, and identity no-ops).
DEFAULT_CORRECTIONS: List[Tuple[str, str]] = [
    ("בסייד", 'בס"ד'),
    ("בסיידן", 'בס"ד'),
    ("נבסיידן", 'בס"ד'),
    ("בסידן", 'בס"ד'),
    ("בסייקן", 'בס"ד'),
    ("סיידן", 'בס"ד'),
    ("בסדן", 'בס"ד'),
    ("בסיירן", 'בס"ד'),
    ("ובסיידן", 'בס"ד'),
    ("בסדו", 'בס"ד'),
    ("בסיד", 'בס"ד'),
    ("בסד", 'בס"ד'),
    ("שיעורב", "שיעור ב'"),
    ("שיעורג", "שיעור ג'"),
    ("שיעורד", "שיעור ד'"),
    ("שיעורז", "שיעור ז'"),
    ("שיעורח", "שיעור ח'"),
    ("שיעורט", "שיעור ט'"),
    ("שיעורטל", "שיעור ט'"),
    ("מרחשן", "מרחשון"),
    ("קוס", "תוס'"),
    ("קוס'", "תוס'"),
    ("תוס", "תוס'"),
    ("רסי", 'רש"י'),
    ("רשי", 'רש"י'),
    ("רשלי", 'רש"י'),
    ("רמבם", 'רמב"ם'),
    ("ראבד", 'ראב"ד'),
    ("הראבד", 'הראב"ד'),
    ("הנמוקי", 'הנימוק"י'),
    ("ריף", 'רי"ף'),
    ("ראס", 'רא"ש'),
    ("חנין", 'ח"נ'),
    ("חנ", 'ח"נ'),
    ('ח"נ\'', 'ח"נ'),
    ("נש", 'נ"ש'),
    ("גש", 'נ"ש'),
    ("נפקמ", 'נפק"מ'),
    ("קמל", 'קמ"ל'),
    ("סדא", 'סד"א'),
    ("לפיז", 'לפי"ז'),
    ("ברהר", 'ברה"ר'),
    ("ברחר", 'ברה"ר'),
    ("ברהי", 'ברה"י'),
    ("משאכ", 'משא"כ'),
    ('משא"ב', 'משא"כ'),
    ("אכ", 'א"כ'),
    ("איכ", 'אי"כ'),
    ("אצ", 'א"צ'),
    ("אהן", 'אה"נ'),
    ("אהנ", 'אה"נ'),
    ("במ", 'ב"מ'),
    ("עג", 'ע"ג'),
    ("עמב", 'עמ"ב'),
    ("עיש", 'עיי"ש'),
    ("עייש", 'עיי"ש'),
    ("עכד", 'עכ"ד'),
    ("עכל", 'עכ"ל'),
    ("וכו", "וכו'"),
    ("וגו", "וגו'"),
    ("מנל", 'מנ"ל'),
    ("צב'", 'צ"ב'),
    ("ממנ", 'ממ"נ'),
    ("הגמ", "הגמ'"),
    ("גמ", "גמ'"),
    ("מתנ", "מתנ'"),
    ("מתני", "מתני'"),
    ("דכתי", "דכתיב"),
    ("איפכ", "איפכא"),
    ("כדרכ", "כדרכה"),
    ("ביהמק", 'ביהמ"ק'),
    ("ביהכ", 'ביה"כ'),
    ("הקבה", 'הקב"ה'),
]

# Context-gated Torah acronym patterns (only expand ambiguous words like ראש/פני when
# preceded by unambiguous rabbinic commentary markers — never touches ראש השנה / פני האדם!)
CONTEXTUAL_TORAH_PATTERNS: List[Tuple[re.Pattern, str, str, str]] = [
    (
        re.compile(r'(?<![\u0590-\u05FF])(דברי|שיטת|בשיטת|לשיטת|לדעת|בדעת|פסקי|בפסקי|פסק|דעת|כתב|וכתב)\s+ראש(?![\u0590-\u05FF"\'׳״])'),
        r'\1 רא"ש',
        "ראש",
        'רא"ש',
    ),
    (
        re.compile(r'(?<![\u0590-\u05FF])(כתב|וכתב|בשיטת|לשיטת|עיין|ועיין)\s+הנציב(?![\u0590-\u05FF"\'׳״])'),
        r'\1 הנצי"ב',
        "הנציב",
        'הנצי"ב',
    ),
]

# Unambiguous cursive OCR typos that are NOT valid Hebrew/Aramaic words
BUILTIN_CURSIVE_FIXES: Dict[str, str] = {
    "בסיידן": 'בס"ד',
    "נבסיידן": 'בס"ד',
    "בסידן": 'בס"ד',
    "בסייקן": 'בס"ד',
    "סיידן": 'בס"ד',
    "בסדן": 'בס"ד',
    "בסיירן": 'בס"ד',
    "ובסיידן": 'בס"ד',
    "בסדו": 'בס"ד',
    "שיעורט": "שיעור ט'",
    "שיעורטל": "שיעור ט'",
    "מרחשן": "מרחשון",
    "ביון": "כיון",
    "ביין": "כיון",
    "לבאורה": "לכאורה",
    "לכוורה": "לכאורה",
    "לבוורה": "לכאורה",
    "לבאורהן": "לכאורה",
    "בבלל": "בכלל",
    "נבלל": "נכלל",
    "הבלי": "הכלי",
    "הכלין": "הכלי",
    "הילובה": "הילוכה",
    "בהילבותיהן": "בהילכותיהן",
    "מהלבה": "מהלכה",
    "בתב": "כתב",
    "ובתב": "וכתב",
    "דבתב": "דכתב",
    "בשבתב": "כשכתב",
    "ובשבתב": "וכשכתב",
    "בקב": "כתב",
    "פקב": "כתב",
    "בריך": "צריך",
    "צריד": "צריך",
    "המוביא": "המוציא",
    "קולדה": "תולדה",
    "מקחת": "מתחת",
    "להקחייב": "להתחייב",
    "הקחייב": "התחייב",
    "נתבונה": "נתכוונה",
    "נתביונה": "נתכוונה",
    "אודחיה": "אורחיה",
    "לפיז": 'לפי"ז',
    "הראבד": 'הראב"ד',
    "הנמוקי": 'הנימוק"י',
    "משלת": "משלם",
    "האשון": "הראשון",
    "הצרודות": "הצרורות",
    "דרורות": "צרורות",
    "הברורות": "הצרורות",
    "בברורות": "בצרורות",
    "שברורות": "שצרורות",
    "דברורות": "דצרורות",
    "בופר": "כופר",
    "מבופר": "מכופר",
    "וביון": "וכיון",
    "החיבוש": "החידוש",
    "החודוש": "החידוש",
    "שחידיש": "שחידוש",
    "שהחידיש": "שהחידוש",
    "המניק": "המזיק",
    "מניק": "מזיק",
    "מגיק": "מזיק",
    "להגיק": "להזיק",
    "להזוק": "להזיק",
    "שאונו": "שאינו",
    "ןממילא": "וממילא",
    "דסדאן": 'דסד"א',
    "לברשם": "לפרשת",
    "חמשי": "חמישי",
    "נמימשלת": "נמי משלם",
    "בתבתוס": "כתב תוס'",
    "מהבחמה": "מהבהמה",
    "במזוק": "במזיק",
    "שנקגלגל": "שנתגלגל",
    "מיקיה": "מיניה",
    "צרורון": "צרורות",
    "צרורום": "צרורות",
    "צרורוך": "צרורות",
    "עביין": "עדיין",
    "ואפיו": "ואפילו",
    "ישלהעיר": "יש להעיר",
    "ומילאי": "וממילא",
}

TORAH_CURSIVE_TARGETS: Set[str] = {
    "לכאורה", "הילוכה", "מהלכה", "בכלל", "נכלל", "הכלי", "כיון", "כיוון",
    "כתב", "וכתב", "שכתב", "דכתב", "כשכתב", "צריך", "וצריך", "המוציא",
    "תולדה", "מתחת", "להתחייב", "התחייב", "נתכוונה", "אורחיה", "החידוש",
    "המזיק", "להזיק", "הראשון", "משלם", "צרורות", "הצרורות", "בצרורות",
    "משונה", "במשונה", "דמשונה", "כדרכה", "הבהמה", "לבהמה", "מהבהמה",
    "מסתמא", "אליבא", "הלכתא", "ברייתא", "המשנה", "ראשונים", "אחרונים",
    "הגמרא", "חלוקות", "מעשות", "בגופו", "כגופו", "מחובר", "תלוש",
    "ברגליו", "הילכותיהן", "בהילכותיהן", "לפרשת", "חמישי", "מרחשון",
    "מחבירו", "הראיה", "הנושא", "באופן", "ממילא", "וממילא", "ובאמת",
    "לגמרי", "מחמת", "שאינו", "מכלל", "דכתיב", "איפכא", 'הנצי"ב',
    "לשיטת", "כשיטת", "בשיטת", "דעתו", "לדעת", "בדעת", "פירוש",
    "לפירוש", "קושיא", "תירוץ", "חילוק", "סברא", "הסברא", "בסברא",
    "מחלוקת", "במחלוקת", "תוספות", "בתוספות", "התוספות", "שבתוספות",
}

SAFE_COMMON_HEBREW: Set[str] = {
    "ברור", "בנו", "דבר", "דברי", "דברים", "ברך", "בדרך", "דרך", "מלך",
    "כבוד", "במקום", "מקום", "בקר", "בדין", "הדין", "דין", "כדי", "כאן",
    "באמת", "בזה", "בלי", "כלים", "כלי", "רגל", "דגל", "שבר", "ושבר",
    "שברתו", "ושברתו", "נפל", "ונפל", "הוא", "היא", "האם", "אבל", "אלא",
    "אמר", "לומר", "אומר", "אפשר", "עדיין", "קשה", "אמאי", "פשוט", "בפשוט",
    "ספק", "בספק", "חייב", "פטור", "מועד", "מועדת", "קרן", "נזק", "שלם",
    "חצי", "גוף", "כוחו", "ממש", "אחר", "אחד", "שני", "שניהם", "כולם",
    "ביחד", "לבד", "לגבי", "בעצם", "עצם", "מעשה", "לעשות", "עשה", "עושה",
    "יכול", "אינו", "אינה", "אינן", "אינם", "אין", "יש", "היה", "היתה",
    "יהיה", "להיות", "מותר", "אסור", "כשר", "פסול", "טמא", "טהור",
    "ממון", "גזל", "גניבה", "שומר", "שומרים", "בעלים", "הבעלים", "נכסים",
    "בית", "חצר", "שדה", "עיר", "עולם", "אדם", "איש", "אשה", "בן", "בת",
    "אב", "אם", "אח", "אחות", "יום", "לילה", "שבת", "חול", "שנה", "חודש",
    "תורה", "מצוה", "מצות", "עבירה", "הלכה", "משפט", "צדק", "אמת", "שקר",
    "גדול", "קטן", "טוב", "רע", "חדש", "ישן", "רב", "מעט", "הרבה", "קצת",
    "כמו", "כגון", "היינו", "דהיינו", "מכל", "בכל", "לכל", "שכל", "הכל",
    "אף", "גם", "רק", "עוד", "שוב", "כבר", "עתה", "כעת", "אז", "שם",
    "פה", "הכא", "התם", "הכי", "לאו", "נמי", "תו", "הא", "מאי", "דא",
    "בהמה", "חיה", "עוף", "עופות", "צבי", "איל", "חמור", "שור", "בור",
    "מבעה", "הבער", "אש", "מים", "עץ", "אבן", "כלב", "גדי", "עגלה",
    "ראש", "פני", "נס", "תום", "צל", "מהו", "הנציב", "אונו",
} | TORAH_CURSIVE_TARGETS

CURSIVE_CHAR_SWAPS: Dict[str, Tuple[str, ...]] = {
    "ב": ("כ", "צ"),
    "כ": ("ב",),
    "צ": ("ב", "ע"),
    "ע": ("צ",),
    "ק": ("ת",),
    "ת": ("ק", "ח", "ה"),
    "ח": ("ה", "ת"),
    "ה": ("ח", "ת"),
    "ד": ("ר",),
    "ר": ("ד", "ו"),
    "נ": ("ז",),
    "ז": ("נ",),
    "ו": ("י", "ן", "ר"),
    "י": ("ו",),
    "ן": ("ו",),
    "ס": ("ם",),
    "ם": ("ס",),
}

# Core Talmudic, Aramaic & Yeshivish study terms seeded into WordUnigramLM alongside Wikipedia Hebrew
TORAH_ARAMAIC_DOMAIN_VOCAB: Tuple[str, ...] = (
    "אמאי", "תיובתא", "קשיא", "תיקו", "מסתברא", "איתמר", "איבעיא", "פשיטא",
    "דחי", "ליכא", "איכא", "היכא", "כדאמר", "כדאמרינן", "תאנא", "תנינא",
    "מינה", "שמע", "למימרא", "במאי", "עסקינן", "דכולי", "עלמא", "מיהו",
    "ערלייכער", "ערליכער", "דאווענען", "דאווען", "שול", "איד", "אידן", "לערנען",
    "השתא", "מעיקרא", "לבתר", "אפילו", "דלמא", "דילמא", "מדאורייתא", "מדרבנן",
    "אסמכתא", "גזירה", "היקש", "סברא", "חילוק", "מיגו", "חזקה", "רובא",
    "ספק", "טומאה", "טהרה", "איסור", "היתר", "מוקצה", "מלאכה", "תולדה",
    "קושיא", "תירוץ", "מחלוקת", "לכאורה", "ממילא", "איפכא", "ברייתא", "משנה",
    "גמרא", "תוספות", "ראשונים", "אחרונים", "פוסקים", "שו\"ע", "ש\"ך", "ט\"ז",
    "רש\"י", "תוס'", "רמב\"ם", "רמב\"ן", "רשב\"א", "ריטב\"א", "ר\"ן", "ראב\"ד",
    "רי\"ף", "רא\"ש", "מג\"א", "רמ\"א", "מהר\"ם", "מהרש\"א", "רע\"א", "קצות",
    "נתיבות", "חזון", "איש", "גר\"א", "נפק\"מ", "קמ\"ל", "סד\"א", "ממ\"נ",
    "א\"כ", "משא\"כ", "צ\"ע", "צ\"ל", "עיי\"ש", "דו\"ק", "וק\"ל", "בס\"ד",
    "ברכות", "שבת", "עירובין", "פסחים", "יומא", "סוכה", "ביצה", "מגילה",
    "כתובות", "נדרים", "גיטין", "קידושין", "בבא", "קמא", "מציעא", "בתרא",
    "סנהדרין", "מכות", "שבועות", "חולין", "זבחים", "מנחות", "חגיגה", "מועד",
    "דאזלינן", "הלכך", "אמרינן", "נתגלגל", "שנתגלגל", "מיניה", "הכא", "התם",
    "דליל", "הדליל", "והדליל", "אורחיה", "באורחיה", "דהילכתא", "מתרץ", "סתירת",
    "צרורות", "כחלק", "האמרי", "א\"צ", "אה\"נ", "אח\"כ", "ב\"מ", "ע\"ג", "עמ\"ב",
    "הרשב\"א", "הרי\"ף", "הראב\"ד",
)


def get_domain_torah_vocab() -> Dict[str, int]:
    """Return weighted Torah, rabbinic, and Aramaic domain vocabulary for WordLM domain priors."""
    vocab: Dict[str, int] = {}
    for w in TORAH_ARAMAIC_DOMAIN_VOCAB:
        vocab[w] = max(vocab.get(w, 0), 25)
    for w in DEFAULT_VOCABULARY:
        vocab[w] = max(vocab.get(w, 0), 20)
    for w in TORAH_CURSIVE_TARGETS:
        vocab[w] = max(vocab.get(w, 0), 15)
    for _, corr in DEFAULT_CORRECTIONS:
        for tok in tokenize_for_diff(corr):
            if _HEBREW_RE.search(tok) and len(tok) >= 2:
                vocab[tok] = max(vocab.get(tok, 0), 18)
    for corr in BUILTIN_CURSIVE_FIXES.values():
        for tok in tokenize_for_diff(corr):
            if _HEBREW_RE.search(tok) and len(tok) >= 2:
                vocab[tok] = max(vocab.get(tok, 0), 15)
    return vocab

DEFAULT_VOCABULARY: List[str] = [
    "בבא", "קמא", "מציעא", "בתרא", "כיצד", "הרגל", "מועדת", "להלך", "כדרכה",
    "ולשבר", "שן", "ורגל", "קרן", "צרורות", "חצי", "נזק", "שלם", "שינוי",
    "אורחיה", "משונה", "כוחו", "כגופו", "תולדה", "אב", "אבות", "נזיקין",
    'רש"י', "תוספות", "תוס'", 'רמב"ם', 'ראב"ד', 'רי"ף', 'רא"ש', 'מהר"ם',
    "רבינו", "פרץ", 'הגרש"פ', 'הגרי"ז', "ברכת", "שמואל", "אימרי", "משה",
    "רשות", "הרבים", "היחיד", "חצר", "הניזק", "פטור", "חייב", "הלכתא", "גמירי",
]


def tokenize_for_diff(text: str) -> List[str]:
    """
    Tokenizes text while keeping Hebrew geresh/gershayim attached to words
    so abbreviations like רש"י, בס"ד, תוס', נפק"מ remain single atomic tokens.
    """
    if not text:
        return []
    return _TOKEN_RE.findall(text)


def _is_valid_correction_pair(raw_sub: str, corr_sub: str) -> bool:
    """Rejects empty, identical, or pure-punctuation noise pairs."""
    raw_s = raw_sub.strip()
    corr_s = corr_sub.strip()
    if not raw_s or not corr_s or raw_s == corr_s:
        return False
    # At least one side must contain an actual Hebrew/Latin letter or digit
    if not _ALNUM_OR_HEB_RE.search(raw_s) or not _ALNUM_OR_HEB_RE.search(corr_s):
        return False
    # Reject single punctuation-only edits
    if len(raw_s) == 1 and raw_s in ".,:;!?\"'()[]{}":
        return False
    return True


def _extract_pairs_from_tokens(
    raw_tokens: List[str],
    corr_tokens: List[str],
    max_span: int = 3,
    context_line: str = "",
) -> List[Tuple[str, str, str]]:
    """Extracts (raw, corrected, context_snippet) tuples from a single line or block."""
    matcher = difflib.SequenceMatcher(None, raw_tokens, corr_tokens, autojunk=False)
    opcodes = matcher.get_opcodes()
    out: List[Tuple[str, str, str]] = []

    for idx, (tag, i1, i2, j1, j2) in enumerate(opcodes):
        if tag == "replace":
            r_slice = raw_tokens[i1:i2]
            c_slice = corr_tokens[j1:j2]
            if 0 < len(r_slice) <= max_span and 0 < len(c_slice) <= max_span:
                raw_sub = " ".join(r_slice).strip()
                corr_sub = " ".join(c_slice).strip()
                if _is_valid_correction_pair(raw_sub, corr_sub):
                    snippet = context_line or " ".join(corr_tokens[max(0, j1 - 3) : min(len(corr_tokens), j2 + 3)])
                    out.append((raw_sub, corr_sub, snippet))
        elif tag == "insert" and (j2 - j1) == 1:
            # Handle trailing geresh/punctuation attached right after a word (if tokenizer ever split it)
            ins_tok = corr_tokens[j1]
            if ins_tok in ("'", '"', "׳", "״") and i1 > 0 and j1 > 0:
                prev_raw = raw_tokens[i1 - 1]
                prev_corr = corr_tokens[j1 - 1]
                if prev_raw == prev_corr and _HEBREW_RE.search(prev_raw):
                    out.append((prev_raw, prev_raw + ins_tok, context_line or prev_raw + ins_tok))
    return out


def extract_corrections_with_context(
    raw_text: str,
    corrected_text: str,
    max_span: int = 3,
) -> List[Dict[str, str]]:
    """
    Extracts candidate replacement dicts: {'raw_text', 'corrected_text', 'context'}
    preserving Hebrew abbreviations and aligning line-by-line when possible.
    """
    if not raw_text or not corrected_text or raw_text == corrected_text:
        return []

    raw_lines = raw_text.splitlines()
    corr_lines = corrected_text.splitlines()

    raw_triples: List[Tuple[str, str, str]] = []
    if len(raw_lines) == len(corr_lines) and len(raw_lines) > 1:
        for r_ln, c_ln in zip(raw_lines, corr_lines):
            if r_ln.strip() == c_ln.strip():
                continue
            raw_triples.extend(
                _extract_pairs_from_tokens(
                    tokenize_for_diff(r_ln),
                    tokenize_for_diff(c_ln),
                    max_span=max_span,
                    context_line=c_ln.strip(),
                )
            )
    else:
        raw_triples = _extract_pairs_from_tokens(
            tokenize_for_diff(raw_text),
            tokenize_for_diff(corrected_text),
            max_span=max_span,
        )

    results: List[Dict[str, str]] = []
    seen: Set[Tuple[str, str]] = set()
    for raw_sub, corr_sub, ctx in raw_triples:
        key = (raw_sub, corr_sub)
        if key not in seen:
            seen.add(key)
            results.append(
                {
                    "raw_text": raw_sub,
                    "corrected_text": corr_sub,
                    "context": ctx[:140],
                }
            )
    return results


def extract_corrections(raw_text: str, corrected_text: str, max_span: int = 3) -> List[Tuple[str, str]]:
    """Extracts deduplicated (raw_text, corrected_text) tuples without modifying any DB."""
    return [
        (item["raw_text"], item["corrected_text"])
        for item in extract_corrections_with_context(raw_text, corrected_text, max_span=max_span)
    ]


def suggest_fuzzy_rule_matches(
    text: str,
    rules: Iterable[Tuple[str, str]],
    cutoff: float = 0.78,
    max_suggestions: int = 20,
) -> List[Dict[str, Any]]:
    """Finds read-only fuzzy/phonetic candidate matches between tokens in `text` and existing correction rules.
    Useful for catching recurring spelling variants (e.g. 'laighn' -> 'lain', 'shull' -> 'shul') without
    auto-mutating valid words."""
    if not text:
        return []
    rule_list = [(str(r).strip(), str(c).strip()) for r, c in rules if str(r).strip() and str(c).strip()]
    if not rule_list:
        return []
    raw_keys = [r for r, _ in rule_list]
    raw_to_corr = dict(rule_list)
    seen: Set[Tuple[str, str]] = set()
    suggestions: List[Dict[str, Any]] = []
    for tok in tokenize_for_diff(text):
        if len(tok) < 3 or tok in raw_to_corr:
            continue
        low_tok = tok.lower()
        matches = difflib.get_close_matches(low_tok, [k.lower() for k in raw_keys], n=1, cutoff=cutoff)
        if not matches:
            continue
        best_raw = next((k for k in raw_keys if k.lower() == matches[0]), None)
        if not best_raw:
            continue
        corr = raw_to_corr[best_raw]
        if tok.lower() == corr.lower():
            continue
        key = (tok, corr)
        if key in seen:
            continue
        seen.add(key)
        ratio = difflib.SequenceMatcher(None, low_tok, best_raw.lower()).ratio()
        suggestions.append({
            "token": tok,
            "matched_rule_raw": best_raw,
            "suggested_correction": corr,
            "similarity": round(float(ratio), 3),
        })
        if len(suggestions) >= max_suggestions:
            break
    return suggestions


def resolve_cursive_swap(
    word: str,
    known_targets: Set[str],
    is_common_hebrew_fn: Optional[Callable[[str], bool]] = None,
    lexicon_freq_fn: Optional[Callable[[str], int]] = None,
    extra_swaps: Optional[Dict[str, Tuple[str, ...]]] = None,
) -> Optional[str]:
    """
    If `word` (Hebrew, len >= 4) is NOT a known valid Hebrew word, checks whether
    stripping a phantom trailing 'ן' or swapping 1 cursive-confusable letter
    produces a unique exact match in `known_targets` (or an unambiguous high-frequency lexicon word).
    """
    if len(word) < 4 or word in SAFE_COMMON_HEBREW or word in known_targets:
        return None
    if is_common_hebrew_fn is not None and is_common_hebrew_fn(word):
        return None
    if lexicon_freq_fn is not None and lexicon_freq_fn(word) >= 8:
        return None

    # 1. Strip phantom trailing 'ן' glued from a vertical red margin line
    if word.endswith("ן") and len(word) >= 5:
        stem = word[:-1]
        if stem in known_targets or stem in SAFE_COMMON_HEBREW:
            return stem
        if stem in BUILTIN_CURSIVE_FIXES:
            return BUILTIN_CURSIVE_FIXES[stem]

    # 2. Single-character cursive confusions (combining built-in + learned writer swaps)
    target_matches: Set[str] = set()
    lex_candidates: List[Tuple[str, int]] = []
    seen_cands: Set[str] = set()
    for idx, ch in enumerate(word):
        alts: List[str] = list(CURSIVE_CHAR_SWAPS.get(ch, ()))
        if extra_swaps and ch in extra_swaps:
            for a in extra_swaps[ch]:
                if a not in alts:
                    alts.append(a)
        if not alts:
            continue
        for alt in alts:
            cand = word[:idx] + alt + word[idx + 1 :]
            if cand in seen_cands:
                continue
            seen_cands.add(cand)
            if cand in known_targets:
                target_matches.add(cand)
            elif lexicon_freq_fn is not None:
                freq = int(lexicon_freq_fn(cand))
                if freq >= 120:
                    lex_candidates.append((cand, freq))

    if len(target_matches) == 1:
        return next(iter(target_matches))
    if not target_matches and lex_candidates:
        lex_candidates.sort(key=lambda item: item[1], reverse=True)
        top_cand, top_freq = lex_candidates[0]
        if len(lex_candidates) == 1 or top_freq >= lex_candidates[1][1] * 5:
            return top_cand
    return None


class CompiledRuleApplier:
    """
    Caches compiled single-pass regex matchers for fast O(lines) OCR post-processing
    without recompiling regexes or querying SQLite on every line.
    Supports both Hebrew rules and English-safe user rules.
    """

    def __init__(
        self,
        rule_map: Dict[str, str],
        known_targets: Set[str],
        is_common_hebrew_fn: Optional[Callable[[str], bool]] = None,
        enable_contextual_acronyms: bool = True,
        disabled_contextual_acronyms: Optional[Iterable[str]] = None,
        lexicon_freq_fn: Optional[Callable[[str], int]] = None,
        extra_swaps: Optional[Dict[str, Tuple[str, ...]]] = None,
        cursive_only_keys: Optional[Iterable[str]] = None,
    ):
        self.rule_map = dict(rule_map)
        self.known_targets = set(known_targets)
        self.is_common_hebrew_fn = is_common_hebrew_fn
        self.enable_contextual_acronyms = enable_contextual_acronyms
        self.disabled_contextual_acronyms: Set[str] = set(disabled_contextual_acronyms or ())
        self.lexicon_freq_fn = lexicon_freq_fn
        self.extra_swaps = extra_swaps
        if cursive_only_keys is None:
            self._cursive_only_keys: Set[str] = {
                k for k, v in BUILTIN_CURSIVE_FIXES.items() if self.rule_map.get(k) == v
            }
        else:
            self._cursive_only_keys = set(cursive_only_keys)

        # Separate English/Latin user rules so pure-English lines can apply user rules
        # without ever firing Hebrew rules or Hebrew cursive swaps!
        self._he_pattern = self._compile_map(self.rule_map)
        printed_he_map = {
            k: v for k, v in self.rule_map.items() if k not in self._cursive_only_keys
        }
        self._printed_he_map = printed_he_map
        self._printed_he_pattern = self._compile_map(printed_he_map)
        en_map = {k: v for k, v in self.rule_map.items() if _LATIN_RE.search(k)}
        self._en_map = en_map
        self._en_pattern = self._compile_map(en_map)

    @staticmethod
    def _compile_map(rmap: Dict[str, str]) -> Optional[re.Pattern]:
        keys = [k for k, v in rmap.items() if k and v and k != v]
        if not keys:
            return None
        sorted_keys = sorted(keys, key=len, reverse=True)
        alt = "|".join(re.escape(k) for k in sorted_keys)
        return re.compile(
            rf"(?<![{WORD_BOUNDARY_CHARS}])(?:" + alt + rf")(?![{WORD_BOUNDARY_CHARS}])"
        )

    def apply(
        self,
        text: str,
        line_lang: str = "he",
        allow_cursive_swaps: bool = True,
    ) -> Tuple[str, List[Tuple[str, str]]]:
        if not text:
            return "", []

        applied: List[Tuple[str, str]] = []
        result = text

        if line_lang == "en":
            if self._en_pattern is not None:
                def _en_cb(m: re.Match) -> str:
                    matched = m.group(0)
                    target = self._en_map[matched]
                    applied.append((matched, target))
                    return target

                result = self._en_pattern.sub(_en_cb, result)
            return result, applied

        # Step 1: Single-pass longest-first exact replacements
        active_pat = self._he_pattern if allow_cursive_swaps else self._printed_he_pattern
        active_map = self.rule_map if allow_cursive_swaps else self._printed_he_map
        if active_pat is not None:
            def _repl_cb(m: re.Match) -> str:
                matched = m.group(0)
                target = active_map[matched]
                applied.append((matched, target))
                return target

            result = active_pat.sub(_repl_cb, result)

        # Step 2: Context-gated Torah acronym expansion (per-acronym disable aware; never corrupts ראש השנה / פני האדם)
        if allow_cursive_swaps and self.enable_contextual_acronyms and _HEBREW_RE.search(result):
            for pat, repl, raw_tok, corr_tok in CONTEXTUAL_TORAH_PATTERNS:
                if raw_tok in self.disabled_contextual_acronyms:
                    continue
                new_res, count = pat.subn(repl, result)
                if count > 0:
                    result = new_res
                    for _ in range(count):
                        applied.append((raw_tok, corr_tok))

        # Step 3: Smart cursive-confusion resolution for remaining unknown Hebrew words (len >= 4)
        if allow_cursive_swaps and _HEBREW_RE.search(result):
            def _cursive_cb(m: re.Match) -> str:
                tok = m.group(0)
                fixed = resolve_cursive_swap(
                    tok,
                    self.known_targets,
                    self.is_common_hebrew_fn,
                    lexicon_freq_fn=self.lexicon_freq_fn,
                    extra_swaps=self.extra_swaps,
                )
                if fixed and fixed != tok:
                    applied.append((tok, fixed))
                    return fixed
                return tok

            result = re.sub(
                r'(?<![\u0590-\u05FF\'"׳״])[\u0590-\u05FF]{4,}(?![\u0590-\u05FF\'"׳״])',
                _cursive_cb,
                result,
            )

        return result, applied
