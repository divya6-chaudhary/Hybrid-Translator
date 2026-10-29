"""
Context Management Module (spec section 12).

Sentence-level translation is often insufficient because translation
decisions depend on surrounding context. This module holds that context
and renders it into a prompt block, with each field capped in length so a
long document title or a runaway previous sentence can't blow up the
prompt (the spec calls this out explicitly: "a configurable context
window may be used to prevent excessive prompt length").
"""

from dataclasses import dataclass
from typing import Optional

# Per-field character caps. Previous/next sentence get more room since
# they're the context most likely to actually change a translation
# decision (pronoun resolution, tense agreement); the rest are short
# labels, not prose, so a small cap is enough and catches accidental
# paste-a-whole-paragraph mistakes.
MAX_SENTENCE_CONTEXT_CHARS = 300
MAX_LABEL_CHARS = 150


def _truncate(text: Optional[str], max_chars: int) -> Optional[str]:
    if not text:
        return None
    text = text.strip()
    if not text:
        return None
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip() + "…"


@dataclass
class TranslationContext:
    previous_sentence: Optional[str] = None
    next_sentence: Optional[str] = None
    document_title: Optional[str] = None
    section_heading: Optional[str] = None
    domain_description: Optional[str] = None
    target_audience: Optional[str] = None
    preferred_style: Optional[str] = None

    def __post_init__(self):
        self.previous_sentence = _truncate(self.previous_sentence, MAX_SENTENCE_CONTEXT_CHARS)
        self.next_sentence = _truncate(self.next_sentence, MAX_SENTENCE_CONTEXT_CHARS)
        self.document_title = _truncate(self.document_title, MAX_LABEL_CHARS)
        self.section_heading = _truncate(self.section_heading, MAX_LABEL_CHARS)
        self.domain_description = _truncate(self.domain_description, MAX_LABEL_CHARS)
        self.target_audience = _truncate(self.target_audience, MAX_LABEL_CHARS)
        self.preferred_style = _truncate(self.preferred_style, MAX_LABEL_CHARS)

    def is_empty(self) -> bool:
        return not any([
            self.previous_sentence, self.next_sentence, self.document_title,
            self.section_heading, self.domain_description,
            self.target_audience, self.preferred_style,
        ])

    def to_prompt_block(self) -> str:
        """Render only the fields that are actually set. Returns an empty
        string (not a placeholder) when there's nothing to show, so
        build_prompt can decide how to handle the empty case itself."""
        if self.is_empty():
            return ""
        lines = []
        if self.document_title:
            lines.append(f"Document title: {self.document_title}")
        if self.section_heading:
            lines.append(f"Section: {self.section_heading}")
        if self.domain_description:
            lines.append(f"Domain description: {self.domain_description}")
        if self.target_audience:
            lines.append(f"Target audience: {self.target_audience}")
        if self.preferred_style:
            lines.append(f"Preferred style: {self.preferred_style}")
        if self.previous_sentence:
            lines.append(f"Previous sentence (for continuity only, do not translate it again): {self.previous_sentence}")
        if self.next_sentence:
            lines.append(f"Next sentence (for continuity only, do not translate it): {self.next_sentence}")
        return "\n".join(lines)