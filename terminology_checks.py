"""Section 11: richer terminology records in the prompt, and post-translation validation."""
import re
from typing import Any, Dict, List

_SPLIT = re.compile(r"[;|\n]+")


def split_list(value: Any) -> List[str]:
    """Several alternatives or forbidden terms are separated with ';'."""
    if not value:
        return []
    return [p.strip() for p in _SPLIT.split(str(value)) if p.strip()]


def format_term(term: dict) -> str:
    """Prompt text for one terminology record (definition, grammar, etc.)."""
    lines = [f"- {term['source_term']} = {term['target_term']}"]

    definition = (term.get("definition") or "").strip()
    grammar = (term.get("grammatical_info") or "").strip()
    example = (term.get("example_sentence") or "").strip()
    alternatives = split_list(term.get("alternative_translation"))
    forbidden = split_list(term.get("forbidden_translation"))

    if definition:
        lines.append(f"  Definition: {definition}")
    if grammar:
        lines.append(f"  Grammar: {grammar}")
    if alternatives:
        lines.append("  Acceptable alternatives: " + "; ".join(alternatives))
    if forbidden:
        lines.append("  NEVER use: " + "; ".join(forbidden))
    if example:
        lines.append(f"  Example: {example}")

    return "\n".join(lines)


def check_terminology(
    translation: str,
    terminology_matches: List[dict],
) -> Dict[str, Any]:
    """Terminology validation performed after translation."""
    missing_required, preferred_missing, forbidden_used = [], [], []

    for m in terminology_matches:
        term = m.get("term") or {}
        target = (m.get("target_term") or "").strip()
        mode = m.get("mode", "strict")
        alternatives = split_list(term.get("alternative_translation"))

        if (
            target
            and target not in translation
            and not any(a in translation for a in alternatives)
        ):
            if mode == "strict":
                missing_required.append(target)
            elif mode == "preferred":
                preferred_missing.append(target)

        for bad in split_list(term.get("forbidden_translation")):
            if target and (bad in target or target in bad):
                continue
            if bad in translation:
                forbidden_used.append(
                    {
                        "source_term": m.get("source_term", ""),
                        "forbidden": bad,
                    }
                )

    return {
        "missing_required": missing_required,
        "preferred_missing": preferred_missing,
        "forbidden_used": forbidden_used,
        "warnings": [
            f"Forbidden translation '{f['forbidden']}' used for term "
            f"'{f['source_term']}'."
            for f in forbidden_used
        ],
    }