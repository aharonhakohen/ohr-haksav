"""A word-level unigram model, fused at word boundaries during beam search.

`lm.py` argues against word-level modelling for Hebrew, and the objection is
correct as far as it goes: prepositions and conjunctions fuse onto the following
word (ב, ל, כ, ה, ו, ש, מ), spelling varies legitimately (ktiv male/haser), and
a lexicon that rejects unseen tokens throws away correct output.

That argument rules out a *constraint*. It does not rule out a *prior*. This
model never forbids anything. An unknown word is charged a fixed penalty and
stays in the beam; a known word gets a bonus proportional to its frequency. The
decoder can still emit any string the acoustic model likes, it just has to
prefer it more strongly than the alternative that happens to be a real word.

Two things make the prior fit Hebrew rather than fight it:

- The counts come from running text, so the fused forms (ובית, שבבית) are in the
  vocabulary as themselves. Nothing has to be analysed morphologically.
- A word that is unknown but becomes known after stripping one prefix letter is
  charged a discount rather than the full OOV penalty, which covers the fused
  forms that a finite corpus happened to miss.

The motivation is a specific failure in the shipped model: at CER 0.222 its word
coverage is only 0.376. It is getting most characters and few whole words, which
is the signature of output that is character-plausible and not word-plausible.
That is exactly the gap a word prior addresses.
"""

import json
import math
import re
import threading
from collections import Counter
from pathlib import Path
from typing import Dict

from .normalize import normalize

# The single-letter particles that attach to the front of a Hebrew word. Used
# only for backoff, never to segment: the vocabulary holds fused forms already.
PREFIXES = "בהוכלמש"

WORD = re.compile(r"[א-ת'\"׳״]+")


class WordUnigramLM:
    """log P(word), with a fixed floor for words the corpus never saw."""

    def __init__(self, oov_logprob: float = -14.0, prefix_discount: float = -2.5):
        self.counts: Counter = Counter()
        self.total = 0
        self.oov_logprob = oov_logprob
        self.prefix_discount = prefix_discount
        self._cache: dict[str, float] = {}
        self._applied_boosts: dict[str, int] = {}
        self._lock = threading.RLock()

    def train(self, texts, progress_every: int = 0) -> "WordUnigramLM":
        with self._lock:
            for i, text in enumerate(texts):
                words = WORD.findall(normalize(text))
                self.counts.update(words)
                self.total += len(words)
                if progress_every and (i + 1) % progress_every == 0:
                    print(f"  {i+1} lines, {self.total} words, {len(self.counts)} types", flush=True)
            self._cache.clear()
        return self

    def prune(self, min_count: int = 2) -> "WordUnigramLM":
        """Drop hapax legomena. Most are typos, transliterations or markup."""
        with self._lock:
            self.counts = Counter({w: c for w, c in self.counts.items() if c >= min_count})
            self.total = sum(self.counts.values())
            self._cache.clear()
        return self

    def boost_words(
        self,
        word_counts: Dict[str, int],
        boost_factor: int = 500,
        replace: bool = False,
    ) -> int:
        """Boost user profile vocabulary & Torah terms inside beam search.

        When `replace=True`, previous boosts are cleanly reverted before applying
        the new vocabulary map so profile switches never leak stale boosts.
        Single-character tokens are ignored to prevent blank-margin hallucinations.
        """
        with self._lock:
            if replace and self._applied_boosts:
                for prev_w, prev_delta in self._applied_boosts.items():
                    new_val = self.counts.get(prev_w, 0) - prev_delta
                    if new_val > 0:
                        self.counts[prev_w] = new_val
                    else:
                        self.counts.pop(prev_w, None)
                    self.total = max(0, self.total - prev_delta)
                self._applied_boosts.clear()

            boosted = 0
            factor = max(1, int(boost_factor))
            for raw_w, freq in (word_counts or {}).items():
                w = normalize(str(raw_w)).strip()
                if len(w) < 2:
                    continue
                delta = max(1, int(freq)) * factor
                self.counts[w] += delta
                self.total += delta
                self._applied_boosts[w] = self._applied_boosts.get(w, 0) + delta
                boosted += 1

            self._cache.clear()
            return boosted

    def logprob(self, word: str) -> float:
        """log P(word), never -inf.

        A word is scored directly if known. If not, one leading particle is
        stripped and the remainder scored at a discount, which recovers the
        fused forms a finite corpus missed. Failing both, the OOV floor.
        """
        if not word:
            return 0.0
        with self._lock:
            if self.total <= 0:
                return self.oov_logprob
            hit = self._cache.get(word)
            if hit is not None:
                return hit

            count = self.counts.get(word, 0)
            if count:
                score = math.log(count / self.total)
            elif len(word) > 2 and word[0] in PREFIXES and self.counts.get(word[1:], 0):
                score = math.log(self.counts[word[1:]] / self.total) + self.prefix_discount
            else:
                score = self.oov_logprob

            self._cache[word] = score
            return score

    def bonus(self, word: str) -> float:
        """How much better than unknown this word is. Never negative.

        `logprob` alone cannot be fused into a beam that is also scoring
        characters. Every word costs at least the OOV floor, so charging it
        makes a hypothesis with fewer words win on arithmetic rather than on
        evidence, and the decoder starts preferring short output and then empty
        output. Measured, not theorised: at word weight 0.3 the plain-logprob
        form lost 0.014 CER and produced blank lines the character model alone
        never produced.

        Rebasing on the floor removes the bias. An unknown word scores 0 and is
        neither helped nor punished; a known word earns a bonus that grows with
        its frequency. The prior can now only ever promote a real word over a
        non-word of equal acoustic score, which is the whole intent.

        Single-character tokens always receive 0.0 bonus so blank margins never
        hallucinate chains of high-frequency 1-letter tokens like 'ה ה י י'.
        """
        if not word:
            return 0.0
        stripped = word.strip(".,:;!?()[]{}-–—\"/")
        if len(stripped) <= 1:
            return 0.0
        return max(0.0, self.logprob(stripped) - self.oov_logprob)

    def known(self, word: str) -> bool:
        return bool(self.counts.get(word, 0)) or (
            len(word) > 2 and word[0] in PREFIXES and bool(self.counts.get(word[1:], 0))
        )

    def save(self, path: str | Path) -> None:
        target = Path(path)
        if target.suffix.lower() == ".pkl":
            raise ValueError(
                "Legacy pickle format (.pkl) is no longer supported for security; save as .json instead."
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "counts": {str(k): int(v) for k, v in self.counts.items()},
            "total": int(self.total),
            "oov_logprob": float(self.oov_logprob),
            "prefix_discount": float(self.prefix_discount),
        }
        with open(target, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    @classmethod
    def load(cls, path: str | Path) -> "WordUnigramLM":
        source = Path(path)
        if source.suffix.lower() == ".pkl":
            raise ValueError(
                "Legacy pickle format (.pkl) is no longer supported for security; migrate to hebrew_words.json instead."
            )
        with open(source, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict) or not isinstance(data.get("counts"), dict):
            raise ValueError(f"Invalid WordUnigramLM JSON schema in {source}")
        lm = cls(
            oov_logprob=float(data["oov_logprob"]),
            prefix_discount=float(data["prefix_discount"]),
        )
        lm.counts = Counter({str(k): int(v) for k, v in data["counts"].items()})
        lm.total = int(data["total"])
        return lm

    def stats(self) -> dict:
        return {"types": len(self.counts), "tokens": self.total}
