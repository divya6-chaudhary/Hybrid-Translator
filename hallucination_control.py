"""Section 15: hallucination control checks."""
import json
import re
import unicodedata
from collections import Counter
from typing import Any, Callable, Dict, List, Optional

import numpy as np
from rapidfuzz import fuzz

_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
_PLACEHOLDER_RE = re.compile(r"__[A-Z]+_\d+__")
_UNSPACED_LANGUAGES = {"chinese", "japanese", "thai", "lao", "khmer", "burmese"}


def extract_numbers(text: str) -> List[str]:
    """Numbers as ASCII digit strings (Devanagari etc. digits are converted)."""
    text = _PLACEHOLDER_RE.sub(" ", text or "")
    text = "".join(
        str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text
    )
    return [t.replace(",", "") for t in _NUMBER_RE.findall(text)]


def _issue(kind: str, detail: str) -> Dict[str, str]:
    return {"type": kind, "detail": detail}


class HallucinationGuard:
    MAX_WORD_RATIO = 3.0
    MIN_WORD_RATIO = 0.35
    SEMANTIC_MIN = 0.55          # calibrate for your embedding model
    BACKTRANSLATION_MIN = 40     # rapidfuzz token_sort_ratio, 0-100

    def __init__(self, llm: Any = None, embed_fn: Optional[Callable] = None):
        self.llm = llm
        self.embed_fn = embed_fn

    @staticmethod
    def _norm(text: str) -> str:
        return " ".join(str(text or "").casefold().split())

    # ---------------- cheap, deterministic checks ----------------
    def quick_check(
        self,
        source_text: str,
        translation: str,
        tm_matches: Optional[List[Any]] = None,
        source_language: str = "",
        target_language: str = "",
    ) -> List[Dict[str, str]]:
        issues: List[Dict[str, str]] = []

        if not (translation or "").strip():
            return [_issue("empty", "Translation is empty.")]

        # Number locking
        src = Counter(extract_numbers(source_text))
        tgt = Counter(extract_numbers(translation))
        missing = sorted((src - tgt).elements())
        extra = sorted((tgt - src).elements())

        if missing:
            issues.append(_issue(
                "numbers",
                "Number(s) from the source are missing or changed: "
                + ", ".join(missing) + ".",
            ))
        if extra:
            tm_numbers = set()
            for m in tm_matches or []:
                tm_numbers.update(extract_numbers(m.target_text))
            carried = [n for n in extra if n in tm_numbers]
            detail = (
                "Number(s) not in the source appear in the translation: "
                + ", ".join(extra) + "."
            )
            if carried:
                detail += (
                    " Likely carried over from a TM example: "
                    + ", ".join(carried) + "."
                )
            issues.append(_issue("numbers", detail))

        # Length ratio (added or dropped content)
        langs = {
            (source_language or "").casefold(),
            (target_language or "").casefold(),
        }
        if not (langs & _UNSPACED_LANGUAGES):
            sw, tw = len(source_text.split()), len(translation.split())
            if sw >= 4:
                ratio = tw / sw
                if ratio > self.MAX_WORD_RATIO or ratio < self.MIN_WORD_RATIO:
                    issues.append(_issue(
                        "length",
                        f"Unusual length ratio ({ratio:.2f}); content may be "
                        "added or omitted.",
                    ))
            elif tw > sw * 3 + 3:
                issues.append(_issue(
                    "length", "Translation is much longer than the short source."
                ))

        # Retrieved-context verification: the output copies the stored
        # translation of a different source sentence.
        norm_s, norm_t = self._norm(source_text), self._norm(translation)
        for m in tm_matches or []:
            if (
                getattr(m, "exact_score", 0.0) >= 1.0
                or getattr(m, "fuzzy_score", 0.0) >= 0.95
            ):
                continue
            if (
                self._norm(m.source_text) != norm_s
                and self._norm(m.target_text) == norm_t
            ):
                issues.append(_issue(
                    "tm_copy",
                    "Output is identical to the stored translation of a "
                    f"different sentence (TM id {m.id}).",
                ))
                break

        return issues

    # ---------------- optional, slower checks ----------------
    def deep_check(
        self,
        source_text: str,
        translation: str,
        source_language: str,
        target_language: str,
    ):
        report: Dict[str, Any] = {
            "semantic_similarity": None,
            "back_translation": None,
            "back_translation_score": None,
            "self_verification": None,
        }
        issues: List[Dict[str, str]] = []

        # Source-target semantic similarity (needs a multilingual model)
        if self.embed_fn is not None:
            try:
                vecs = self.embed_fn([source_text, translation])
                sim = float(np.dot(vecs[0], vecs[1]))
                report["semantic_similarity"] = round(sim, 3)
                if sim < self.SEMANTIC_MIN:
                    issues.append(_issue(
                        "semantic",
                        f"Low source-translation similarity ({sim:.2f}).",
                    ))
            except Exception as exc:
                report["semantic_similarity"] = f"skipped: {exc}"

        if self.llm is not None:
            # Back-translation check
            try:
                back = self.llm.generate(
                    "Translate the given text. Output only the translation.",
                    f"Translate from {target_language} to {source_language}."
                    f"\n\nSource:\n{translation}",
                    max_new_tokens=256,
                    temperature=0.0,
                )
                score = fuzz.token_sort_ratio(
                    self._norm(back), self._norm(source_text)
                )
                report["back_translation"] = back
                report["back_translation_score"] = round(float(score), 1)
                if score < self.BACKTRANSLATION_MIN:
                    issues.append(_issue(
                        "back_translation",
                        "Back-translation differs strongly from the source "
                        f"(score {score:.0f}).",
                    ))
            except Exception as exc:
                report["back_translation"] = f"skipped: {exc}"

            # LLM self-verification
            try:
                reply = self.llm.generate(
                    "You are a strict translation checker. Reply with JSON only.",
                    f"Source ({source_language}):\n{source_text}\n\n"
                    f"Translation ({target_language}):\n{translation}\n\n"
                    'Reply with JSON only: {"added_content": true|false, '
                    '"omitted_content": true|false, "meaning_changed": '
                    'true|false, "details": "short note"}',
                    max_new_tokens=200,
                    temperature=0.0,
                )
                found = re.search(r"\{.*\}", reply or "", re.DOTALL)
                data = json.loads(found.group(0)) if found else {}
                report["self_verification"] = data
                flags = [
                    k
                    for k in ("added_content", "omitted_content", "meaning_changed")
                    if data.get(k) is True
                ]
                if flags:
                    issues.append(_issue(
                        "self_verification",
                        "LLM self-check flagged: " + ", ".join(flags) + ". "
                        + str(data.get("details", "")),
                    ))
            except Exception as exc:
                report["self_verification"] = f"skipped: {exc}"

        return report, issues

    def check(
        self,
        source_text: str,
        translation: str,
        tm_matches: Optional[List[Any]] = None,
        source_language: str = "",
        target_language: str = "",
        deep: bool = False,
    ) -> Dict[str, Any]:
        issues = self.quick_check(
            source_text,
            translation,
            tm_matches,
            source_language,
            target_language,
        )
        deep_report = None
        if deep and (translation or "").strip():
            deep_report, deep_issues = self.deep_check(
                source_text, translation, source_language, target_language
            )
            issues += deep_issues

        return {
            "passed": not issues,
            "issues": issues,
            "warnings": [f"[{i['type']}] {i['detail']}" for i in issues],
            "deep": deep_report,
        }