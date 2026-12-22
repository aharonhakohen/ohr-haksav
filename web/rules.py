# -*- coding: utf-8 -*-
"""Stateless, thread-safe learning and post-OCR correction engine for the Ohr HaKsav web app."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from core.rule_engine import (
    BUILTIN_CURSIVE_FIXES,
    CURSIVE_CHAR_SWAPS,
    DEFAULT_CORRECTIONS,
    DEFAULT_VOCABULARY,
    SAFE_COMMON_HEBREW,
    TORAH_CURSIVE_TARGETS,
    CompiledRuleApplier,
    extract_corrections as _core_extract_corrections,
    extract_corrections_with_context,
    resolve_cursive_swap,
    tokenize_for_diff,
)

MAX_USER_RULES = 5000
MAX_USER_RULES_JSON_CHARS = 1_500_000

_HEBREW_RE = re.compile(r"[\u0590-\u05FF]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_CONTEXTUAL_ACRONYM_RAWS = frozenset({"ראש", "הנציב"})


def normalize_user_rules(raw_rules: Any, max_rules: int = MAX_USER_RULES) -> List[Dict[str, Any]]:
    """Validate and normalize user replacement rules from JSON string or list.

    Matches the desktop LearningEngine JSON export format:
    [{"raw_text": "...", "corrected_text": "...", "count": 1, "is_active": true}, ...]
    """
    parsed: Any = raw_rules
    if isinstance(raw_rules, str):
        if len(raw_rules) > MAX_USER_RULES_JSON_CHARS:
            return []
        stripped = raw_rules.strip()
        if not stripped:
            return []
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            return []

    if not isinstance(parsed, list):
        return []

    normalized: List[Dict[str, Any]] = []
    for item in parsed:
        if len(normalized) >= max_rules:
            break
        if not isinstance(item, dict):
            continue
        raw = str(item.get("raw_text", "")).strip()
        corr = str(item.get("corrected_text", "")).strip()
        raw_active = item.get("is_active", True)
        if isinstance(raw_active, str):
            is_active = raw_active.strip().lower() not in ("false", "0", "no", "")
        else:
            is_active = bool(raw_active)

        if not raw or not corr or raw == corr or len(raw) > 120 or len(corr) > 120:
            continue
        try:
            count = max(1, int(item.get("count", 1)))
        except (TypeError, ValueError):
            count = 1
        normalized.append(
            {
                "raw_text": raw,
                "corrected_text": corr,
                "count": count,
                "is_active": is_active,
            }
        )
    return normalized


class StatelessLearningEngine:
    """Thread-safe per-request correction engine implementing LearningEngine semantics without SQLite."""

    def __init__(self, user_rules: Optional[List[Dict[str, Any]]] = None) -> None:
        self.user_rules = normalize_user_rules(user_rules or [])
        self._cache_version = hash(json.dumps(self.user_rules, sort_keys=True, ensure_ascii=False))

        # Built-in cursive fixes first, then default yeshiva abbreviations, then user overrides/disables.
        rule_map: Dict[str, str] = dict(BUILTIN_CURSIVE_FIXES)
        for raw, corr in DEFAULT_CORRECTIONS:
            if raw and corr and raw != corr:
                rule_map[raw] = corr

        known_targets: Set[str] = set(TORAH_CURSIVE_TARGETS)
        for word in DEFAULT_VOCABULARY:
            if word and len(word) >= 4:
                known_targets.add(word)

        disabled_raws: Set[str] = set()
        for rule in self.user_rules:
            raw = rule["raw_text"]
            corr = rule["corrected_text"]
            if not rule.get("is_active", True):
                # Honor user-disabled built-in or personal rules by removing from active rule map.
                rule_map.pop(raw, None)
                disabled_raws.add(raw)
                continue
            disabled_raws.discard(raw)
            rule_map[raw] = corr
            for hw in tokenize_for_diff(corr):
                if _HEBREW_RE.search(hw) and len(hw) >= 4:
                    known_targets.add(hw)

        user_active_raws = {
            rule["raw_text"] for rule in self.user_rules if rule.get("is_active", True)
        }
        cursive_only_keys = (
            set(BUILTIN_CURSIVE_FIXES.keys()) | {raw for raw, _ in DEFAULT_CORRECTIONS}
        ) - user_active_raws

        self.rule_map = rule_map
        self.known_targets = known_targets
        self.disabled_raws = disabled_raws
        self._applier = CompiledRuleApplier(
            rule_map=self.rule_map,
            known_targets=self.known_targets,
            is_common_hebrew_fn=(lambda w: w in self.disabled_raws) if self.disabled_raws else None,
            enable_contextual_acronyms=True,
            disabled_contextual_acronyms=self.disabled_raws & _CONTEXTUAL_ACRONYM_RAWS,
            cursive_only_keys=cursive_only_keys,
        )

    def get_profile_vocabulary_words(self, min_freq: int = 1) -> Dict[str, int]:
        """Expose user-corrected vocabulary & Torah abbreviations to beam-search WordLM in Web Studio."""
        vocab: Dict[str, int] = {}
        min_f = max(1, int(min_freq))
        for rule in self.user_rules:
            if not rule.get("is_active", True):
                continue
            freq = max(1, int(rule.get("count", 1)))
            if freq < min_f:
                continue
            for tok in tokenize_for_diff(rule["corrected_text"]):
                if _HEBREW_RE.search(tok) and len(tok) >= 2:
                    vocab[tok] = max(vocab.get(tok, 0), freq)
        return vocab

    def _resolve_cursive_swap(self, word: str) -> Optional[str]:
        """Resolve single-character cursive confusions against known Torah targets."""
        if word in self.disabled_raws:
            return None
        return resolve_cursive_swap(
            word,
            self.known_targets,
            is_common_hebrew_fn=(lambda w: w in self.disabled_raws) if self.disabled_raws else None,
        )

    def apply_corrections(
        self,
        text: str,
        line_lang: str = "he",
        allow_cursive_swaps: bool = True,
    ) -> Tuple[str, List[Tuple[str, str]]]:
        """Apply single-pass rule replacements, contextual acronyms, and cursive swap resolution."""
        if not text:
            return "", []
        return self._applier.apply(
            text,
            line_lang=line_lang,
            allow_cursive_swaps=allow_cursive_swaps,
        )

    def apply_to_document(self, text: str, language_mode: str = "he") -> Tuple[str, List[Tuple[str, str]]]:
        """Apply corrections line-by-line across a full page, respecting pure-English lines."""
        if not text:
            return "", []

        out_lines: List[str] = []
        all_applied: List[Tuple[str, str]] = []
        for line in text.split("\n"):
            if not line.strip():
                out_lines.append(line)
                continue
            if language_mode == "en" or (_LATIN_RE.search(line) and not _HEBREW_RE.search(line)):
                eff_lang = "en"
            else:
                eff_lang = "he"
            fixed, applied = self.apply_corrections(line, line_lang=eff_lang)
            out_lines.append(fixed)
            all_applied.extend(applied)
        return "\n".join(out_lines), all_applied


def extract_corrections(
    raw_text: str,
    corrected_text: str,
    max_span: int = 3,
) -> List[Dict[str, str]]:
    """Extract candidate {'raw_text', 'corrected_text', 'context'} pairs from proofreading edits."""
    return extract_corrections_with_context(raw_text, corrected_text, max_span=max_span)


__all__ = [
    "BUILTIN_CURSIVE_FIXES",
    "CURSIVE_CHAR_SWAPS",
    "DEFAULT_CORRECTIONS",
    "DEFAULT_VOCABULARY",
    "MAX_USER_RULES",
    "SAFE_COMMON_HEBREW",
    "TORAH_CURSIVE_TARGETS",
    "CompiledRuleApplier",
    "StatelessLearningEngine",
    "_core_extract_corrections",
    "extract_corrections",
    "extract_corrections_with_context",
    "normalize_user_rules",
]
