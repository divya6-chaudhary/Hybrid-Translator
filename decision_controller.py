"""Sections 10 and 14: TM match classification and the translation decision controller."""
from typing import Any, Dict, List

# Section 14 thresholds, applied to the match content score (see retrieval.py).
ADAPT_THRESHOLD = 0.90
GUIDED_THRESHOLD = 0.75
OPTIONAL_THRESHOLD = 0.55

# Section 10 bands, applied to the fuzzy score.
HIGH_FUZZY = 0.85
MEDIUM_FUZZY = 0.70
LOW_FUZZY = 0.50
SEMANTIC_ONLY_MIN = 0.70

LEVEL_NAMES = [
    "direct_generation",     # 0
    "tm_optional_context",   # 1
    "tm_guided_llm",         # 2
    "tm_adaptation",         # 3
]
# Highest level each Section 10 category may reach.
CATEGORY_CAP = {
    "exact": 3,
    "high": 3,
    "medium": 2,
    "low": 1,
    "semantic_only": 1,
    "none": 0,
}

INSTRUCTIONS = {
    "tm_adaptation": (
        "Example 1 is a very close match. Start from its Target and edit it "
        "minimally so that it translates the Source exactly. Change only the "
        "words, numbers, names or terms that differ between Example 1's Source "
        "and the Source below. Keep all other wording unchanged."
    ),
    "tm_guided_llm": (
        "Use the examples as the main guide for wording and terminology, but "
        "translate the Source below, not the examples. Do not copy parts that "
        "do not apply."
    ),
    "tm_optional_context": (
        "The examples are only weakly related. Use them only if clearly "
        "relevant. Never copy them."
    ),
    "tm_semantic_guidance": (
        "The examples share meaning with the Source but not wording. Use them "
        "for terminology and style only. Never copy them."
    ),
    "direct_generation": (
        "No reliable TM match. Translate independently using the terminology "
        "constraints."
    ),
    "exact_contextual": (
        "Example 1 is the approved translation of this exact Source. Keep its "
        "meaning and approved terminology. Change the wording only as needed "
        "for the requested audience or style."
    ),
}


def _num(obj: Any, name: str) -> float:
    try:
        return float(getattr(obj, name, 0.0) or 0.0)
    except (TypeError, ValueError):
        return 0.0


def classify_tm_match(match: Any) -> str:
    """Section 10 categories, based on the fuzzy score."""
    if _num(match, "exact_score") >= 1.0:
        return "exact"
    fuzzy = _num(match, "fuzzy_score")
    if _num(match, "semantic_score") >= SEMANTIC_ONLY_MIN and fuzzy < LOW_FUZZY:
        return "semantic_only"
    if fuzzy >= HIGH_FUZZY:
        return "high"
    if fuzzy >= MEDIUM_FUZZY:
        return "medium"
    if fuzzy >= LOW_FUZZY:
        return "low"
    return "none"


class DecisionController:
    def __init__(
        self,
        adapt_threshold: float = ADAPT_THRESHOLD,
        guided_threshold: float = GUIDED_THRESHOLD,
        optional_threshold: float = OPTIONAL_THRESHOLD,
        max_prompt_matches: int = 5,
    ):
        self.adapt_threshold = adapt_threshold
        self.guided_threshold = guided_threshold
        self.optional_threshold = optional_threshold
        self.max_prompt_matches = max_prompt_matches

    def _score_level(self, score: float) -> int:
        if score >= self.adapt_threshold:
            return 3
        if score >= self.guided_threshold:
            return 2
        if score >= self.optional_threshold:
            return 1
        return 0

    def decide(
        self,
        matches: List[Any],
        source_text: str,
        entity_count: int = 0,
        contextual_adaptation: bool = False,
    ) -> Dict[str, Any]:
        reasons: List[str] = []
        usable = []

        for m in matches or []:
            if getattr(m, "trust", "trusted") == "untrusted":
                reasons.append(
                    f"TM id {m.id} excluded: untrusted (status or quality)."
                )
                continue
            if (
                _num(m, "exact_score") >= 1.0
                or _num(m, "content_score") >= self.optional_threshold
            ):
                usable.append(m)

        usable.sort(
            key=lambda m: (
                _num(m, "exact_score"),
                _num(m, "content_score"),
                _num(m, "final_score"),
            ),
            reverse=True,
        )

        top = usable[0] if usable else None
        category, score, level = "none", 0.0, 0

        if top is None:
            reasons.append("No usable TM match.")
        else:
            category = classify_tm_match(top)
            score = 1.0 if category == "exact" else _num(top, "content_score")
            # The more conservative of the score-based level (section 14)
            # and the category-based cap (section 10) applies.
            level = min(self._score_level(score), CATEGORY_CAP.get(category, 0))

            if category != "exact":
                if _num(top, "domain_score") == 0.0 and level > 0:
                    level -= 1
                    reasons.append(
                        "Top match is from a different domain: lowered one level."
                    )
                if getattr(top, "trust", "trusted") == "advisory" and level > 1:
                    level = 1
                    reasons.append(
                        "Top match is lower quality (advisory): optional context only."
                    )
                if level == 3 and len(source_text.split()) <= 3:
                    level = 2
                    reasons.append("Very short sentence: adaptation not used.")
                if level == 3 and entity_count >= 3:
                    level = 2
                    reasons.append("Many named entities: adaptation not used.")

        if level == 1 and category == "semantic_only":
            strategy = "tm_semantic_guidance"
        else:
            strategy = LEVEL_NAMES[level]

        if category == "exact" and contextual_adaptation:
            instruction = INSTRUCTIONS["exact_contextual"]
        else:
            instruction = INSTRUCTIONS[strategy]

        prompt_matches = [] if level == 0 else usable[: self.max_prompt_matches]
        category_out = category if prompt_matches else "none"

        return {
            "strategy": strategy,
            "category": category_out,
            "match_score": score,
            "prompt_matches": prompt_matches,
            "instruction": instruction,
            "public": {
                "strategy": strategy,
                "category": category_out,
                "match_score": round(score, 3),
                "top_match_id": getattr(top, "id", None),
                "reasons": reasons,
            },
        }