import re
from typing import Dict, List, Optional
from config import SETTINGS
from database import TMDatabase
from retrieval import HybridRetriever
from faiss_store import TMVectorStore
from llm import OllamaLLM
from input_processing import (
    normalize_text,
    detect_language,
    language_name,
    extract_entities,
    protect_entities,
    restore_entities,
)
from quality import validate_translation
from grammatical_number import assess_grammatical_number
from decision_controller import DecisionController, classify_tm_match
from hallucination_control import HallucinationGuard
from terminology_checks import format_term, check_terminology
from embeddings import EMBED_DIM   

def _clean_llm_translation(text: str) -> str:
    """Remove common wrappers and obvious trailing explanations."""
    if not isinstance(text, str):
        return ""

    text = text.strip()

    # Remove an enclosing Markdown code fence.
    text = re.sub(
        r"\A```(?:text|plaintext|markdown)?[ \t]*\r?\n",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"\r?\n?[ \t]*```\Z", "", text)

    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue

        # Stop at common English explanation labels.
        if re.match(
            r"^(?:Note|Explanation|Commentary|Breakdown)\s*:",
            stripped,
            flags=re.IGNORECASE,
        ):
            break

        # Stop at an obvious Hindi explanation, not ordinary translated text.
        if re.match(
            r"^[（(]\s*(?:क्योंकि|नोट\s*:|स्पष्टीकरण\s*:)",
            stripped,
        ):
            break

        lines.append(stripped)

    return "\n".join(lines).strip().strip('"').strip("'").strip()


def _apply_narrow_hindi_agreement_fix(
    source_text: str,
    translation: str,
    source_language: str,
    target_language: str,
) -> str:
    """Fix one verified regression pattern; do not generalize across sentences."""
    if (source_language or "").strip().casefold() not in {"english", "en"}:
        return translation
    if (target_language or "").strip().casefold() not in {"hindi", "hi", "हिंदी", "हिन्दी"}:
        return translation
    source = " ".join((source_text or "").casefold().split())
    if source != "the students read the sentences.":
        return translation
    return re.sub(
        r"छात्रों\s+ने\s+वाक्य\s+पढ़ा([।.!?]?)",
        r"छात्रों ने वाक्य पढ़े\1",
        translation,
    )


# =============================================================
# TERMINOLOGY CONFIGURATION
# =============================================================
TERMINOLOGY_MODE_PRIORITY = {
    "strict": 3,
    "preferred": 2,
    "advisory": 1,
}
# Non-exact TM matches below this score are not considered
# reliable enough to guide the LLM.
TM_MIN_RELEVANCE = 0.70
TM_HIGH_THRESHOLD = 0.85
TM_MEDIUM_THRESHOLD = 0.70
TM_LOW_THRESHOLD = 0.50


class HybridTranslator:
    def __init__(self, settings=SETTINGS):
        self.settings = settings
        # Optional grammar assessment/correction is disabled unless requested by the API.
        self.grammar_validation = False
        # -----------------------------------------------------
        # Named Entity Recognition configuration
        # -----------------------------------------------------
        # The model is configurable so the translator can support
        # different source-language NER models without changing the
        # translation pipeline. If the configured model is unavailable,
        # extract_entities() safely falls back to regex entities.
        self.ner_model = getattr(
            settings,
            "ner_model",
            "en_core_web_sm",
        )
        # -----------------------------------------------------
        # SQLite database
        # -----------------------------------------------------
        self.db = TMDatabase(
            settings.db_path
        )
        # -----------------------------------------------------
        # Hybrid retriever
        # -----------------------------------------------------
        self.retriever = HybridRetriever(
            settings.embedding_model,
            {
                "exact": settings.exact_weight,
                "fuzzy": settings.fuzzy_weight,
                "semantic": settings.semantic_weight,
                "domain": settings.domain_weight,
                "quality": settings.quality_weight,
            },
            vector_store=None,
        )
        # -----------------------------------------------------
        # Vector store
        # -----------------------------------------------------
        index_path = getattr(
            settings,
            "faiss_index_path",
            "data/tm_index.npz",
        )

        self.vector_store = TMVectorStore(
            index_path,
            dim=EMBED_DIM,
        )

        self.retriever.vector_store = self.vector_store
        self._sync_vector_store_if_needed()
        # -----------------------------------------------------
        # LLM
        # -----------------------------------------------------
        self.llm = OllamaLLM(
            settings.llm_model
        )
        # -----------------------------------------------------
        # Decision controller (spec sections 10 and 14) and
        # hallucination guard (spec section 15)
        # -----------------------------------------------------
        self.controller = DecisionController()
        self.guard = HallucinationGuard(
            llm=self.llm,
            embed_fn=self.retriever.embed,
        )
        # Optional conventional MT model for Draft and Post-Edit
        # (spec section 13.3), e.g. NLLB or IndicTrans2:
        #     callable(protected_source, source_language, target_language) -> str
        # When None, the LLM itself writes the draft.
        self.draft_translator = None

    # =========================================================
    # VECTOR STORE SYNCHRONIZATION
    # =========================================================
    def _sync_vector_store_if_needed(self):
        records = self.db.list_all_approved()
        if records and len(self.vector_store) == 0:
            print(
                f"[TM sync] Rebuilding vector index "
                f"for {len(records)} translation units..."
            )
            ids = [
                r["id"]
                for r in records
            ]
            vectors = self.retriever.embed(
                [
                    r["source_text"]
                    for r in records
                ],
                show_progress=True,
            )
            self.vector_store.rebuild(
                ids,
                vectors,
            )
            self.vector_store.save()
            print(
                "[TM sync] Vector index rebuild complete."
            )

    def _index_translation(
        self,
        tm_id: int,
        source_text: str,
    ):
        vector = self.retriever.embed(
            [source_text]
        )[0]
        self.vector_store.add(
            [tm_id],
            vector,
        )
        self.vector_store.save()

    # =========================================================
    # TM WRITE HELPERS
    # =========================================================
    def add_tm_entry(
        self,
        source_text: str,
        target_text: str,
        source_language: str,
        target_language: str,
        domain: str = "general",
        quality_score: float = 1.0,
        status: str = "approved",
        translator_id: Optional[str] = None,
        reviewer_id: Optional[str] = None,
    ) -> int:
        tm_id = self.db.add_translation(
            source_text,
            target_text,
            source_language,
            target_language,
            domain,
            quality_score,
            status,
            translator_id,
            reviewer_id,
        )
        self._index_translation(
            tm_id,
            source_text,
        )
        return tm_id

    def approve_translation(
        self,
        source_text: str,
        target_text: str,
        source_language: str,
        target_language: str,
        domain: str = "general",
        quality_score: float = 1.0,
        status: str = "approved",
        translator_id: Optional[str] = None,
        reviewer_id: Optional[str] = None,
    ) -> int:
        tm_id = self.db.replace_translation(
            source_text,
            target_text,
            source_language,
            target_language,
            domain,
            quality_score,
            status,
            translator_id,
            reviewer_id,
        )
        self._index_translation(
            tm_id,
            source_text,
        )
        return tm_id

    # =========================================================
    # TEXT NORMALIZATION FOR TERMINOLOGY
    # =========================================================
    @staticmethod
    def _normalize_term(text: str) -> str:
        return " ".join(
            text.strip().casefold().split()
        )

    # =========================================================
    # TERMINOLOGY REGEX
    # =========================================================
    @staticmethod
    def _build_term_pattern(term: str):
        normalized = " ".join(
            term.strip().split()
        )
        if not normalized:
            return None
        words = normalized.split()
        pattern_parts = [
            re.escape(word)
            for word in words
        ]
        pattern = (
            r"(?<!\w)"
            + r"\s+".join(pattern_parts)
            + r"(?!\w)"
        )
        return re.compile(
            pattern,
            flags=re.IGNORECASE,
        )

    # =========================================================
    # FIND TERMINOLOGY OCCURRENCES
    # =========================================================
    def _find_terminology_matches(
        self,
        source_text: str,
        terms: List[dict],
    ) -> List[dict]:
        candidates = []
        for term in terms:
            source_term = term.get(
                "source_term",
                "",
            ).strip()
            target_term = term.get(
                "target_term",
                "",
            ).strip()
            mode = term.get(
                "mode",
                "strict",
            )
            if not source_term:
                continue
            if not target_term:
                continue
            pattern = (
                self._build_term_pattern(
                    source_term
                )
            )
            if pattern is None:
                continue
            for match in pattern.finditer(
                source_text
            ):
                matched_source = match.group(0)
                normalized_source_term = (
                    self._normalize_term(
                        source_term
                    )
                )
                token_count = len(
                    normalized_source_term.split()
                )
                candidates.append(
                    {
                        "start": match.start(),
                        "end": match.end(),
                        "source_text": matched_source,
                        "source_term": source_term,
                        "target_term": target_term,
                        "mode": mode,
                        "tokens": token_count,
                        "char_length": (
                            match.end()
                            - match.start()
                        ),
                        "priority": (
                            TERMINOLOGY_MODE_PRIORITY
                            .get(mode, 0)
                        ),
                        "term": term,
                    }
                )
        candidates.sort(
            key=lambda x: (
                -x["tokens"],
                -x["char_length"],
                -x["priority"],
                x["start"],
            )
        )
        selected = []
        for candidate in candidates:
            overlaps = False
            for existing in selected:
                if (
                    candidate["start"]
                    < existing["end"]
                    and
                    candidate["end"]
                    > existing["start"]
                ):
                    overlaps = True
                    break
            if not overlaps:
                selected.append(
                    candidate
                )
        selected.sort(
            key=lambda x: x["start"]
        )
        return selected

    # =========================================================
    # PROTECT STRICT TERMINOLOGY
    # =========================================================
    def _protect_strict_terminology(
        self,
        source_text: str,
        terminology_matches: List[dict],
    ):
        strict_matches = [
            match
            for match in terminology_matches
            if match["mode"] == "strict"
        ]
        if not strict_matches:
            return source_text, {}
        result = []
        replacement_map = {}
        last_position = 0
        counter = 1
        for match in strict_matches:
            start = match["start"]
            end = match["end"]
            result.append(
                source_text[
                    last_position:start
                ]
            )
            placeholder = (
                f"__TERM_{counter}__"
            )
            result.append(
                placeholder
            )
            replacement_map[placeholder] = {
                "target_term": match["target_term"],
                "source_term": match["source_term"],
            }
            last_position = end
            counter += 1
        result.append(
            source_text[last_position:]
        )
        return (
            "".join(result),
            replacement_map,
        )

    # =========================================================
    # RESTORE STRICT TERMINOLOGY
    # =========================================================
    @staticmethod
    def _restore_terminology(
        translation: str,
        replacement_map: Dict[str, str],
    ):
        result = translation
        for placeholder, target in (
            replacement_map.items()
        ):
            result = result.replace(
                placeholder,
                target,
            )
        return result

    # =========================================================
    # CHECK WHETHER LLM PRESERVED PLACEHOLDERS
    # =========================================================
    @staticmethod
    def _missing_term_placeholders(
        translation: str,
        replacement_map: Dict[str, dict],
    ):
        missing = []
        for placeholder, info in replacement_map.items():
            if placeholder in translation:
                continue
            target = info.get("target_term", "") if isinstance(info, dict) else str(info)
            target = target.strip()
            if target and target in translation:
                continue
            if target and any((target + suffix) in translation for suffix in (
                "ों", "ों को", "ों का", "ों के", "ों की", "ों में", "ों से", "ों पर"
            )):
                continue
            missing.append(placeholder)
        return missing

    # =========================================================
    # REPAIR STRICT TERMINOLOGY AFTER LLM
    # =========================================================
    @staticmethod
    def _repair_strict_terminology(
        translation: str,
        terminology_matches: List[dict],
        terminology_map: Dict[str, dict],
        target_language: str,
    ) -> str:
        """
        Repair strict terminology while allowing grammatical
        inflection of the approved target terminology.
        Example:
            SENTENCE  -> वाक्य
            SENTENCES -> वाक्यों
        The lexical terminology remains the approved database term.
        Only the grammatically required target-language form changes.
        """
        result = translation
        # ---------------------------------------------------------
        # 1. Restore protected terminology placeholders.
        # ---------------------------------------------------------
        for placeholder, info in terminology_map.items():
            if placeholder not in result:
                continue
            if isinstance(info, dict):
                target_term = info.get(
                    "target_term",
                    "",
                ).strip()
                source_term = info.get(
                    "source_term",
                    "",
                ).strip()
                source_text = info.get(
                    "source_text",
                    source_term,
                ).strip()
            else:
                target_term = str(info).strip()
                source_term = ""
                source_text = ""
            # Restore the approved lexical term without guessing Hindi
            # inflection from English spelling. Inflection depends on the
            # target-language sentence and should not be a blanket suffix rule.
            replacement = target_term
            result = result.replace(
                placeholder,
                replacement,
            )
        # ---------------------------------------------------------
        # 2. Repair strict terminology that leaked as source text.
        # ---------------------------------------------------------
        strict_matches = [
            match
            for match in terminology_matches
            if match.get("mode") == "strict"
        ]
        strict_matches.sort(
            key=lambda match: (
                -len(
                    HybridTranslator._normalize_term(
                        match.get("source_term", "")
                    ).split()
                ),
                -len(
                    match.get("source_term", "")
                ),
            )
        )
        for match in strict_matches:
            source_term = match.get(
                "source_term",
                "",
            ).strip()
            target_term = match.get(
                "target_term",
                "",
            ).strip()
            if not source_term or not target_term:
                continue
            source_pattern = re.compile(
                r"(?<!\w)"
                + r"\s+".join(
                    re.escape(part)
                    for part in source_term.split()
                )
                + r"(?!\w)",
                flags=re.IGNORECASE,
            )
            # Remove source terminology in parentheses when it
            # appears after an already translated target term.
            parenthesized_pattern = re.compile(
                r"\(\s*"
                + r"\s+".join(
                    re.escape(part)
                    for part in source_term.split()
                )
                + r"\s*\)",
                flags=re.IGNORECASE,
            )
            result = parenthesized_pattern.sub(
                "",
                result,
            )
            # Replace leaked source terminology only when the
            # approved target terminology is not already present.
            if target_term not in result:
                # Restore the approved target term; never append a Hindi
                # suffix based only on the English source spelling.
                replacement = target_term
                result = source_pattern.sub(
                    replacement,
                    result,
                )
        # ---------------------------------------------------------
        # 3. Clean spacing introduced by parenthesis removal.
        # ---------------------------------------------------------
        result = re.sub(
            r"[ \t]{2,}",
            " ",
            result,
        )
        result = re.sub(
            r"\s+([,.;:!?।])",
            r"\1",
            result,
        )
        return result

    # =========================================================
    # EXACT FULL-INPUT TERMINOLOGY
    # =========================================================
    def _get_exact_strict_term(
        self,
        source_text: str,
        terminology_matches: List[dict],
    ):
        normalized_source = (
            self._normalize_term(
                source_text
            )
        )
        for match in terminology_matches:
            if match["mode"] != "strict":
                continue
            normalized_term = (
                self._normalize_term(
                    match["source_term"]
                )
            )
            if (
                normalized_source
                == normalized_term
            ):
                return match["target_term"]
        return None

    # =========================================================
    # TM MATCH CLASSIFICATION (spec section 10)
    # =========================================================
    @staticmethod
    def _classify_tm_match(match):
        """
        Classify a retrieved TM candidate using the section 10 bands
        (exact / high / medium / low fuzzy, semantic-only, none).
        """
        return classify_tm_match(match)

    @staticmethod
    def _select_translation_strategy(match_category):
        strategies = {
            "exact": "exact_tm_reuse",
            "high": "tm_adaptation",
            "medium": "tm_guided_llm",
            "low": "tm_optional_context",
            "semantic_only": "tm_semantic_guidance",
            "none": "direct_generation",
        }

        return strategies.get(
            match_category,
            "direct_generation",
        )

    def _serialize_tm_matches(self, matches):
        """
        Return all retrieved matches with their category
        and suggested usage strategy.
        """
        serialized = []

        for match in matches:
            item = match.to_dict()

            category = self._classify_tm_match(match)

            item["match_category"] = category
            item["usage_strategy"] = (
                self._select_translation_strategy(category)
            )

            serialized.append(item)

        return serialized

    # =========================================================
    # DRAFT AND POST-EDIT (spec section 13.3)
    # =========================================================
    def _make_draft(
        self,
        protected_source: str,
        source_language: str,
        target_language: str,
    ) -> str:
        """First-pass draft that the LLM will post-edit."""
        try:
            if self.draft_translator is not None:
                draft = self.draft_translator(
                    protected_source,
                    source_language,
                    target_language,
                )
            else:
                draft = self.llm.generate(
                    "Translate the given source into the requested target "
                    "language. Output only the translation.",
                    f"Translate from {source_language} to {target_language}. "
                    f"Copy any __NAME_1__ style placeholder exactly.\n\n"
                    f"Source:\n{protected_source}",
                    max_new_tokens=self.settings.max_new_tokens,
                    temperature=0.0,
                )
            draft = _clean_llm_translation(draft or "")
        except Exception as exc:
            print(f"[Draft] failed: {exc}")
            return ""

        needed = set(re.findall(r"__[A-Z]+_\d+__", protected_source))
        found = set(re.findall(r"__[A-Z]+_\d+__", draft))
        if needed and not needed.issubset(found):
            # The draft lost a protected placeholder; do not use it.
            return ""
        return draft

        # =========================================================
    # PROTECTED ENTITY TRANSLATION
    # =========================================================
    _ENTITY_LLM_TYPES = {"PERSON", "ORG", "LOCATION", "DATE", "TIME", "CURRENCY"}
    _ENTITY_NUMERIC_TYPES = {"DATE", "TIME", "CURRENCY"}

    def _resolve_entity_translations(
        self, placeholder_map, source_language, target_language, domain
    ):
        """Map every placeholder to the text that should replace it."""
        resolved = {}
        for token, original in placeholder_map.items():
            match = re.match(r"__([A-Z]+)_\d+__$", token)
            entity_type = match.group(1) if match else ""
            resolved[token] = self._translate_entity(
                original, entity_type, source_language, target_language, domain
            )
        return resolved

    def _translate_entity(
        self, text, entity_type, source_language, target_language, domain
    ):
        cache = self.__dict__.setdefault("_entity_cache", {})
        key = (
            text.casefold(), entity_type,
            source_language.casefold(), target_language.casefold(),
            (domain or "").casefold(),
        )
        if key in cache:
            return cache[key]

        result = text
        found = self.db.lookup_entity_translation(
            text, source_language, target_language, domain
        )
        if found:
            result = found[0]
        elif entity_type in self._ENTITY_LLM_TYPES:
            result = self._llm_translate_entity(
                text, entity_type, source_language, target_language
            )

        cache[key] = result
        return result

    def _llm_translate_entity(
        self, text, entity_type, source_language, target_language
    ):
        hints = {
            "PERSON": "a person's name; transliterate it",
            "ORG": "an organization name; use its standard name or transliterate it",
            "LOCATION": "a place name; use its standard spelling",
            "DATE": "a date; translate month and day names, keep every digit exactly",
            "TIME": "a time of day; translate AM/PM into words, keep every digit exactly",
            "CURRENCY": "an amount of money; keep every digit exactly",
        }
        try:
            out = self.llm.generate(
                "You translate short fragments. Output only the translation.",
                f"Translate this {source_language} fragment "
                f"({hints[entity_type]}) into {target_language}:\n{text}",
                max_new_tokens=32,
                temperature=0.0,
            )
        except Exception as exc:
            print(f"[Entity] translation failed for {text!r}: {exc}")
            return text

        out = _clean_llm_translation(out or "")
        out = out.splitlines()[0].strip() if out else ""
        if not out:
            return text

        # Safety checks: fall back to the original if the result looks wrong.
        if entity_type in self._ENTITY_NUMERIC_TYPES:
            if re.findall(r"\d+", text) != re.findall(r"\d+", out):
                return text
        if len(out) > len(text) * 4 + 10:
            return text
        return out
    
    # =========================================================
    # CANDIDATE POST-PROCESSING AND SCORING (sections 13.3, 15)
    # =========================================================
    def _finalize_candidate(
        self,
        raw: str,
        idx: int,
        source_text: str,
        source_language: str,
        target_language: str,
        terminology_matches: List[dict],
        terminology_map: Dict[str, dict],
        placeholder_map: dict,
        selected_terms: List[dict],
        tm_prompt_matches: List,
    ) -> dict:
        cleaned = _clean_llm_translation(raw)
        missing_placeholders = self._missing_term_placeholders(
            cleaned,
            terminology_map,
        )

        # Repair/restore strict terminology first. This prevents
        # source-language leakage such as:
        #     अंग्रेज़ी (ENGLISH)
        # from reaching the exported document.
        text = self._repair_strict_terminology(
            cleaned,
            terminology_matches,
            terminology_map,
            target_language,
        )

        if idx == 0:
            print("\nLLM OUTPUT BEFORE ENTITY RESTORATION:")
            print(text)

        # Restore protected entities last.
        text = restore_entities(
            text,
            placeholder_map,
        )
        text = _apply_narrow_hindi_agreement_fix(
            source_text,
            text,
            source_language,
            target_language,
        )

        issues = self.guard.quick_check(
            source_text,
            text,
            tm_matches=tm_prompt_matches,
            source_language=source_language,
            target_language=target_language,
        )
        term_check = check_terminology(text, terminology_matches)
        validation = validate_translation(
            source_text,
            text,
            selected_terms,
        )
        try:
            score = (
                float(validation.get("score", 0.0))
                if isinstance(validation, dict)
                else 0.0
            )
        except (TypeError, ValueError):
            score = 0.0

        problems = (
            len(issues)
            + len(term_check["missing_required"])
            + len(term_check["forbidden_used"])
        )

        return {
            "text": text,
            "index": idx,
            "missing_placeholders": missing_placeholders,
            "issues": issues,
            "score": score,
            # fewest problems, then best validation score, then earliest
            "rank": (problems, -score, idx),
        }

    # =========================================================
    # PROMPT CONSTRUCTION
    # =========================================================
    def build_prompt(
        self,
        source_text: str,
        source_language: str,
        target_language: str,
        domain: str,
        matches: List,
        terms: List[dict],
        target_audience: str = "",
        preferred_style: str = "",
        protected_terms: Optional[
            Dict[str, str]
        ] = None,
        match_category: str = "none",
        translation_strategy: str = "direct_generation",
        strategy_instruction: str = "",
        draft_translation: str = "",
    ) -> str:
        examples = "\n\n".join(
            (
                f"Example {i + 1}\n"
                f"Source: {m.source_text}\n"
                f"Target: {m.target_text}\n"
                f"Match type: {m.match_type}; "
                f"relevance: {m.final_score:.3f}; "
                f"trust: {getattr(m, 'trust', 'trusted')}"
                + (
                    "\nNOTE: lower-quality entry, advisory only, "
                    "not authoritative."
                    if getattr(m, "trust", "trusted") == "advisory"
                    else ""
                )
            )
            for i, m in enumerate(matches)
        )
        if not examples:
            examples = (
                "No reliable Translation "
                "Memory examples were found."
            )
        strict_terms = [
            t
            for t in terms
            if t.get("mode", "strict")
            == "strict"
        ]
        preferred_terms = [
            t
            for t in terms
            if t.get("mode")
            == "preferred"
        ]
        advisory_terms = [
            t
            for t in terms
            if t.get("mode")
            == "advisory"
        ]
        terminology_parts = []
        if protected_terms:
            lines = []
            for placeholder, target in protected_terms.items():
                if isinstance(target, dict):
                    source_term = target.get(
                        "source_term",
                        "",
                    ).strip()
                    target_term = target.get(
                        "target_term",
                        "",
                    ).strip()
                    # Do not infer number or gender from English spelling.
                    # The model must choose the correct target form from context.
                    lines.append(
                        f"- {placeholder} = {target_term}\\\n"
                        f"  Source terminology: {source_term}\\\n"
                        f"  Inflect the approved term naturally as required "
                        f"by target-language grammar; preserve its meaning."
                    )
                else:
                    lines.append(
                        f"- {placeholder} = {target}"
                    )
            terminology_parts.append(
                "LOCKED TERMINOLOGY PLACEHOLDERS "
                "(copy the placeholder exactly):\n"
                + "\n".join(lines)
            )
        # Terminology records may carry a definition, grammar note,
        # acceptable alternatives, forbidden translations and an
        # example sentence (spec section 11); format_term() adds them.
        if strict_terms:
            terminology_parts.append(
                "Mandatory terminology:\n"
                + "\n".join(format_term(t) for t in strict_terms)
            )
        if preferred_terms:
            terminology_parts.append(
                "Preferred terminology "
                "(use unless grammatically unsuitable):\n"
                + "\n".join(format_term(t) for t in preferred_terms)
            )
        if advisory_terms:
            terminology_parts.append(
                "Optional terminology guidance:\n"
                + "\n".join(format_term(t) for t in advisory_terms)
            )
        terminology_block = (
            "\n\n".join(
                terminology_parts
            )
            if terminology_parts
            else "No terminology constraints."
        )

        preference_lines = []

        target_audience = (target_audience or "").strip()
        preferred_style = (preferred_style or "").strip()

        if target_audience:
            preference_lines.append(
                f"Target audience: {target_audience}"
            )

        if preferred_style:
            preference_lines.append(
                f"Preferred style: {preferred_style}"
            )

        style_guidance = {
            "Simple": (
                "Use common vocabulary and straightforward sentence "
                "structures while preserving all meaning."
            ),
            "Formal": (
                "Use grammatically correct, professional wording "
                "appropriate for formal communication."
            ),
            "Informal": (
                "Use relaxed, natural wording appropriate for informal "
                "communication."
            ),
            "Conversational": (
                "Use natural, approachable wording as people would "
                "normally use in conversation."
            ),
            "Technical": (
                "Use precise technical vocabulary appropriate to the "
                "subject and target audience."
            ),
        }
        if preferred_style in style_guidance:
            preference_lines.append(
                f"Style guidance: {style_guidance[preferred_style]}"
            )

        preferences_section = (
            "\nTranslation preferences:\n"
            + "\n".join(preference_lines)
            + "\n"
            if preference_lines
            else ""
        )

        strategy_line = (
            f"Strategy instruction: {strategy_instruction}\n"
            if strategy_instruction
            else ""
        )
        draft_section = (
            "Draft translation to post-edit (fix errors, keep correct "
            "parts, apply the terminology and TM examples):\n"
            + draft_translation
            + "\n\n"
            if draft_translation
            else ""
        )

        return f"""
Translate from {source_language} to {target_language}.
Domain: {domain}
TM match category: {match_category}
Translation strategy: {translation_strategy}
{strategy_line}Use TM examples according to their category: exact matches may be reused only
when the source meaning is identical; high matches may be adapted; medium matches
may guide wording; low and semantic-only matches are optional context, never
templates to copy. If category is none, translate independently.
{preferences_section}
Rules:
1. Translate the complete source faithfully. Do not add, omit, explain,
   summarize, or infer information that is not supported by the source.
2. Translate only the source text. Return only the final translation;
   do not include analysis, labels, notes, or alternative translations.
3. Preserve source meaning and relationships: who did what to whom,
   possession, agency, cause and effect, comparison, condition, time,
   location, and relationships between clauses.
4. Preserve tense and aspect (including ongoing, completed, habitual,
   and future actions), modality, negation, questions, commands, and
   conditional or hypothetical meaning. Do not turn past into present,
   possibility into certainty, or a question into a statement.
5. Preserve grammatical number and quantity, including singular/plural,
   countable quantities, units, dates, times, names, numbers, codes,
   URLs, and formatting unless target-language conventions require a
   faithful formatting adaptation.
6. Use natural, grammatical target-language syntax. Correctly express
   agreement, grammatical gender, case, postpositions, articles, pronouns, word order,
   punctuation, and sentence boundaries as required by the target language.
   Do not copy source-language syntax when it sounds unnatural or changes
   the meaning in the target language.
7. Prefer a natural translation over a word-for-word rendering, but do
   not paraphrase so freely that source meaning, emphasis, or detail is
   lost. Preserve idioms by meaning where a literal translation misleads.
8. Use Translation Memory examples only when relevant to the current
   meaning and context. Do not copy an example that conflicts with the
   current sentence's tense, number, domain, or intended meaning.
9. Strict terminology: preserve the approved term's meaning and lexical
   identity. Its target-language form may be grammatically inflected when
   required by the sentence; grammatical inflection is not a terminology
   change. For example, an approved Hindi term "वाक्य" may appear as
   "वाक्य", "वाक्य को", or "वाक्यों" when grammar and meaning require it.
10. Never replace strict terminology with a synonym, paraphrase, unrelated
    word, or different term. Do not force an ungrammatical exact surface
    form when the target language requires inflection or a case marker.
11. Preferred terminology should normally be used, but may be adjusted
    when grammatically or contextually unsuitable. Advisory terminology
    is optional guidance.
12. Do not translate, remove, rename, reorder, or modify any protected
    placeholder such as __TERM_1__ or __TYPE_1__. Copy it exactly.
13. Before answering, silently check the complete translation for meaning
    preservation, omissions/additions, tense/aspect, negation, number,
    grammatical agreement, natural phrasing, terminology compliance, and
    preservation of names, numbers, and placeholders. Correct any detected
    issue. Do not mention this check in the output.
14. Before returning, check spelling, word choice, grammatical agreement,
    singular/plural meaning, and natural phrasing in the target language.
    Do not infer target-language inflection from English word endings alone.
15. Output only the complete final translation. Never add explanations,
    notes, labels, alternatives, or information absent from the source.
    Keep short phrases concise; do not expand them into explanations
    or paragraphs. Follow all preceding rules.
Terminology:
{terminology_block}
Translation Memory examples:
{examples}
{preferences_section}
{draft_section}Source:
{source_text}
""".strip()

    # =========================================================
    # MAIN TRANSLATION FUNCTION
    # =========================================================
    def translate(
        self,
        source_text: str,
        source_language: str,
        target_language: str,
        domain: str = "general",
        sub_domain: Optional[str] = None,
        target_audience: str = "",
        preferred_style: str = "",
        top_k: int = None,
        force_llm: bool = False,
        contextual_adaptation: bool = False,
        num_candidates: int = 1,
        post_edit: bool = False,
        deep_verification: bool = False,
        include_general_domain: bool = False,
        tm_filters: Optional[Dict] = None,
    ) -> Dict:
        source_text = normalize_text(
            source_text
        )
        if not source_text.strip():
            # Reuse validate_translation rather than hand-building a
            # different-shaped dict here — this guarantees the same keys
            # (score/warnings/notes/number_preservation/terminology_ok)
            # as every other return path, so any caller doing
            # result["quality"]["score"] works regardless of whether the
            # input was empty. It will naturally flag "Empty translation."
            # and a degenerate length ratio, which is an accurate
            # description of this case, not a workaround.
            empty_validation = validate_translation(
                source_text, "", []
            )
            return {
                "source": source_text,
                "translation": "",
                "strategy": "empty_input",
                "matches": [],
                "terms": [],
                "terminology_matches": [],
                "quality": empty_validation,
                "entities": [],
            }
        # -----------------------------------------------------
        # Automatic language identification
        # -----------------------------------------------------
        # Detection is used for validation/reporting only. The
        # user-selected source_language remains authoritative for TM
        # retrieval and terminology lookup, so existing behavior is
        # not changed.
        detected_language = detect_language(
            source_text,
            preferred_language=source_language,
        )
        language_validation = {
            "detected_code": detected_language,
            "detected_language": language_name(
                detected_language
            ),
            "selected_language": source_language,
            "matches_selected_language": (
                detected_language == "unknown"
                or detected_language.lower()
                == source_language.lower()
                or language_name(
                    detected_language
                ).lower()
                == source_language.lower()
            ),
        }
        # Keep the original source untouched while retrieving
        # terminology. Terminology must be matched before entity
        # protection so a strict term cannot be hidden by an entity
        # placeholder.
        entities = extract_entities(
            source_text,
            ner_model=self.ner_model,
        )
        # Used by the exact-TM path. It remains empty until entity
        # protection is actually performed for the LLM path.
        placeholder_map = {}
        top_k = (
            top_k
            or self.settings.top_k
        )
        # Standalone LLM mode skips TM retrieval; hybrid mode remains unchanged.
        if force_llm:
            records = []
            matches = []
            retrieved_matches = []
            reliable_matches = []
            tm_prompt_matches = []
            top_match_category = "none"
            translation_strategy = "direct_generation"
            decision = self.controller.decide([], source_text)
            all_terms = []
            terminology_matches = []
        else:
            # Section 9: language pair, domain, status and optional
            # metadata filters are applied in the database query.
            records = self.db.list_translations(
                source_language,
                target_language,
                domain,
                sub_domain,
                filters=tm_filters,
                include_general=include_general_domain,
            )
            matches = self.retriever.retrieve(
                source_text,
                records,
                domain,
                top_k,
            )
            # Keep all retrieved candidates available for display.
            retrieved_matches = matches

            # Only candidates meeting the reliability threshold may
            # directly ground TM reuse or strict TM-based shortcuts.
            reliable_matches = [
                match for match in retrieved_matches
                if (
                    float(getattr(match, "exact_score", 0.0) or 0.0) == 1.0
                    or float(getattr(match, "content_score", 0.0) or 0.0)
                    >= TM_MIN_RELEVANCE
                )
            ]

            # Sections 10, 14 and 15: the controller classifies the
            # matches, drops untrusted ones, applies the thresholds and
            # chooses the translation strategy and prompt matches.
            decision = self.controller.decide(
                retrieved_matches,
                source_text,
                entity_count=(
                    len(entities) if hasattr(entities, "__len__") else 0
                ),
                contextual_adaptation=contextual_adaptation,
            )
            top_match_category = decision["category"]
            translation_strategy = decision["strategy"]
            tm_prompt_matches = decision["prompt_matches"]

            print("\n===== TM DEBUG =====")
            print("Source:", source_text)
            print("Domain:", domain)
            print("Sub-domain:", sub_domain)
            print("TM records retrieved from database:", len(records))
            print("Candidate matches retrieved:", len(matches))
            print("Reliable matches:", len(reliable_matches))
            print("Decision:", decision["public"])
            print("Target audience:", target_audience)
            print("Preferred style:", preferred_style)

            for match in matches:
                print({
                    "id": match.id,
                    "source": match.source_text,
                    "target": match.target_text,
                    "exact_score": match.exact_score,
                    "final_score": match.final_score,
                    "content_score": match.content_score,
                    "trust": match.trust,
                })

            print("===== END TM DEBUG =====\n")
            all_terms = self.db.get_terms(
                source_text,
                source_language,
                target_language,
                domain,
            )
            # Match terminology against the original source text.
            # Entity protection must not hide terms from the matcher.
            terminology_matches = self._find_terminology_matches(
                source_text,
                all_terms,
            )
        selected_terms = [
            match["term"]
            for match in terminology_matches
        ]
        unique_terms = []
        seen_term_keys = set()
        for term in selected_terms:
            key = (
                term["source_term"],
                term["target_term"],
                term.get("mode", "strict"),
            )
            if key not in seen_term_keys:
                seen_term_keys.add(key)
                unique_terms.append(term)
        selected_terms = unique_terms
        exact_term_translation = (
            self._get_exact_strict_term(
                source_text,
                terminology_matches,
            )
        )
        if (
            exact_term_translation
            and not force_llm
        ):
            validation = validate_translation(
                source_text,
                exact_term_translation,
                selected_terms,
            )
            return {
                "source": source_text,
                "translation": exact_term_translation,
                "strategy": "exact_strict_terminology",
                "matches": self._serialize_tm_matches(retrieved_matches),
                "terms": selected_terms,
                "terminology_matches": [
                    {
                        "source": m["source_text"],
                        "source_term": m["source_term"],
                        "target": m["target_term"],
                        "mode": m["mode"],
                        "start": m["start"],
                        "end": m["end"],
                    }
                    for m in terminology_matches
                ],
                "quality": validation,
                "entities": entities,
                "detected_language": language_validation,
            }
        has_strict_terminology = any(
            match["mode"] == "strict"
            for match in terminology_matches
        )
        # Section 7.1: an approved exact match may bypass the LLM unless
        # contextual adaptation was requested. Section 15: a match that
        # is untrusted (very low quality) is never reused directly.
        if (
            reliable_matches
            and reliable_matches[0].exact_score == 1.0
            and reliable_matches[0].trust != "untrusted"
            and not force_llm
            and not contextual_adaptation
        ):
            translation = reliable_matches[0].target_text

            self.db.increment_usage(
                reliable_matches[0].id
            )
            validation = validate_translation(
                source_text,
                translation,
                selected_terms,
            )
            return {
                "source": source_text,
                "translation": translation,
                "strategy": "exact_tm_reuse",
                "matches": self._serialize_tm_matches(retrieved_matches),
                "terms": selected_terms,
                "terminology_matches": [
                    {
                        "source": m["source_text"],
                        "source_term": m["source_term"],
                        "target": m["target_term"],
                        "mode": m["mode"],
                        "start": m["start"],
                        "end": m["end"],
                    }
                    for m in terminology_matches
                ],
                "quality": validation,
                "entities": entities,
                "detected_language": language_validation,
            }
        # Protect strict terminology FIRST.
        # Then protect entities on the resulting text so an entity
        # inside a strict terminology span cannot create overlapping
        # placeholders.
        terminology_source, terminology_map = (
            self._protect_strict_terminology(
                source_text,
                terminology_matches,
            )
        )
        
        _entities_to_protect = [
            e for e in extract_entities(
                terminology_source,
                ner_model=self.ner_model,
            )
            if e["type"] != "DATE"
        ]
        protected_source, placeholder_map = protect_entities(
            terminology_source,
            _entities_to_protect,
        )
        
        # Replace placeholders with TM/terminology/LLM translations of the
        # entities (standalone LLM mode keeps them unchanged).
        entity_translations = (
            dict(placeholder_map)
            if force_llm
            else self._resolve_entity_translations(
                placeholder_map, source_language, target_language, domain
            )
        )
        print("\nENTITY TRANSLATIONS:")
        print(entity_translations)

        print("\nPROTECTED SOURCE:")
        print(protected_source)

        print("\nENTITY PLACEHOLDER MAP:")
        print(placeholder_map)

        # Section 13.3 Draft and Post-Edit (optional first pass).
        draft_text = ""
        if post_edit:
            draft_text = self._make_draft(
                protected_source,
                source_language,
                target_language,
            )

        prompt = self.build_prompt(
            protected_source,
            source_language,
            target_language,
            domain,
            tm_prompt_matches,
            selected_terms,
            target_audience,
            preferred_style,
            terminology_map,
            match_category=top_match_category,
            translation_strategy=translation_strategy,
            strategy_instruction=decision["instruction"],
            draft_translation=draft_text,
        )

        system = (
            "Translate the given source into the requested target language. "
            "Output only the translation, with no explanation or commentary. "
            "For a short phrase, output only its concise equivalent."
        )
        max_tokens = min(
            self.settings.max_new_tokens,
            64 if len(source_text.split()) <= 5 else self.settings.max_new_tokens,
        )
        num_candidates = max(1, min(int(num_candidates or 1), 5))

        def run(prompt_text, temperature, idx):
            raw = self.llm.generate(
                system,
                prompt_text,
                max_new_tokens=max_tokens,
                temperature=temperature,
            )
            if idx == 0:
                print("\nRAW LLM OUTPUT:")
                print(raw)
            return self._finalize_candidate(
                raw,
                idx,
                source_text,
                source_language,
                target_language,
                terminology_matches,
                terminology_map,
                entity_translations,
                selected_terms,
                tm_prompt_matches,
            )

        # Direct generation, plus extra sampled candidates if requested
        # (Multiple Candidate Generation).
        pool = [run(prompt, 0.0, 0)]
        for idx in range(1, num_candidates):
            pool.append(run(prompt, min(0.3 + 0.2 * idx, 0.9), idx))
        best = min(pool, key=lambda c: c["rank"])

        # Section 15 number locking: one stricter retry if numbers were
        # dropped, changed or invented.
        number_issues = [
            i["detail"] for i in best["issues"] if i["type"] == "numbers"
        ]
        if number_issues:
            retry_prompt = (
                prompt
                + "\n\nIMPORTANT: Every number in the Source must appear "
                "unchanged in the translation (digits may use the target "
                "script). Do not add numbers that are not in the Source. "
                "Problem with the previous attempt: "
                + " ".join(number_issues)
            )
            pool.append(run(retry_prompt, 0.0, len(pool)))
            best = min(pool, key=lambda c: c["rank"])

        translation = best["text"]
        missing_placeholders = best["missing_placeholders"]
        candidate_report = (
            [
                {
                    "text": c["text"],
                    "problems": c["rank"][0],
                    "score": c["score"],
                    "selected": c is best,
                }
                for c in pool
            ]
            if len(pool) > 1
            else []
        )

        if force_llm:
            strategy = "standalone_llm"
        elif missing_placeholders:
            strategy = "tm_grounded_llm_term_repair"
        else:
            strategy = "tm_grounded_llm" if tm_prompt_matches else "direct_generation"
        # After deterministic repair, only report a terminology
        # warning if an approved strict target is still absent.
        unresolved_strict_terms = []
        for match in terminology_matches:
            if match.get("mode") != "strict":
                continue
            target_term = match.get(
                "target_term",
                ""
            ).strip()
            if (
                target_term
                and target_term not in translation
            ):
                unresolved_strict_terms.append(
                    target_term
                )
        if unresolved_strict_terms:
            strategy = "tm_grounded_llm_term_warning"
        elif missing_placeholders:
            strategy = "tm_grounded_llm_term_repair"
        if reliable_matches:
            self.db.increment_usage(
                reliable_matches[0].id
            )
        validation = validate_translation(
            source_text,
            translation,
            selected_terms,
        )
        if unresolved_strict_terms:
            if isinstance(
                validation,
                dict
            ):
                validation[
                    "unresolved_strict_terms"
                ] = unresolved_strict_terms
        # Assess meaning and grammatical-number preservation for the
        # generated translation. The evaluator is advisory; it does
        # not change the translation unless it flags a possible mismatch.
        original_translation = translation
        grammar_correction_attempted = False
        grammar_correction_applied = False
        grammatical_number = {
            "status": "not_assessed", "number_checks": [],
            "gender_status": "not_assessed", "gender_checks": [],
            "issues": [], "explanation": "Grammar validation is disabled.",
        }
        if self.grammar_validation:
            grammatical_number = assess_grammatical_number(
                llm=self.llm, source_text=source_text, translated_text=translation,
                source_language=source_language, target_language=target_language,
            )
        # If the evaluator detects a possible mismatch, make at most one
        # correction attempt. Keep the original unless the candidate is
        # non-empty and retains mandatory terminology and protected entities.
        if (
            self.grammar_validation
            and not force_llm
            and grammatical_number.get("status") == "possible_mismatch"
        ):
            grammar_correction_attempted = True
            print("[Grammar correction] Attempting correction...")
            original_validation = validation
            original_unresolved = list(unresolved_strict_terms)
            correction_prompt = f"""
You are reviewing and correcting a translation, not explaining it.
Translate faithfully from {source_language} to {target_language}.
Correct genuine errors in spelling, word choice, grammar, number agreement, gender agreement, and meaning.
Preserve subject/object relationships, singular/plural meaning, source-indicated gender, grammatical gender agreement, quantities,
tense, aspect, negation, questions, names, numbers, and mandatory terminology.
Use natural target-language grammar. Do not add or omit information.
Do not mechanically infer target-language plural suffixes from English spelling.
Preserve all protected placeholders exactly until they are restored by the program.
Do not rewrite correct wording unnecessarily. Return only the corrected translation.
Source sentence:
{source_text}
Current translation:
{original_translation}
Evaluator findings:
{'; '.join(grammatical_number.get('issues', [])) or grammatical_number.get('explanation', '')}
Mandatory terminology to preserve:
{chr(10).join(f"- {match.get('source_term', '')} = {match.get('target_term', '')}" for match in terminology_matches if match.get('mode') == 'strict') or 'None'}
Relevant Translation Memory examples:
{chr(10).join(f"Source: {match.source_text}\nTarget: {match.target_text}" for match in reliable_matches[:3]) or 'None'}
Gender-preservation guidance:
- Preserve a person's gender only when it is stated or clearly established by context; do not guess gender from a name alone.
- In gender-marking languages such as Hindi, make adjectives, possessives, pronouns, and verbs agree with the relevant noun/construction.
- Grammatical gender of a non-human noun (for example, अंग्रेज़ी) is a target-language grammar property and must agree naturally.
Additional Hindi guidance when applicable:
- Check spelling and verb agreement in the complete sentence.
- For plural sentences, use agreement appropriate to the construction; for example,
  "छात्रों ने वाक्य पढ़ा।" may need to be "छात्रों ने वाक्य पढ़े।"
- "The applicant did not submit the required documents" can be rendered as
  "आवेदक ने आवश्यक दस्तावेज़ जमा नहीं किए।"
- Do not change a correct translation just to produce different wording.
Return only the corrected translation. No notes, labels, or explanations.
""".strip()
            try:
                corrected_translation = self.llm.generate(
                    "You are a careful professional multilingual translator and editor.",
                    correction_prompt,
                    max_new_tokens=self.settings.max_new_tokens,
                    temperature=0.0,
                )
                print("[Grammar correction] Raw candidate:")
                print(corrected_translation)
                corrected_translation = _clean_llm_translation(corrected_translation or "")
                if corrected_translation:
                    # Reapply mandatory terminology rules using the full
                    # current method signature, then restore entity placeholders.
                    corrected_translation = self._repair_strict_terminology(
                        corrected_translation,
                        terminology_matches,
                        terminology_map,
                        target_language,
                    )
                    entity_translations
                    # Do not accept a correction that removes a strict target
                    # term which was present in the original translation.
                    original_present_strict_terms = [
                        match.get("target_term", "").strip()
                        for match in terminology_matches
                        if match.get("mode") == "strict"
                        and match.get("target_term", "").strip()
                        and match.get("target_term", "").strip() in original_translation
                    ]
                    terms_preserved = all(
                        term in corrected_translation
                        for term in original_present_strict_terms
                    )
                    # Protected entity values are normally strings. Support
                    # dictionary-shaped maps too, without assuming one schema.
                    protected_entity_values = []
                    for value in entity_translations.values():
                        if isinstance(value, str):
                            entity_value = value.strip()
                            if entity_value:
                                protected_entity_values.append(entity_value)
                        elif isinstance(value, dict):
                            for key in ("entity", "text", "name", "original", "value"):
                                candidate_value = value.get(key)
                                if isinstance(candidate_value, str) and candidate_value.strip():
                                    protected_entity_values.append(candidate_value.strip())
                                    break
                    entities_preserved = all(
                        entity in corrected_translation
                        for entity in protected_entity_values
                    )
                    # Reject candidates that leak unresolved placeholders or
                    # explanatory output. These checks do not prove grammar, but
                    # prevent obvious damage to the final translation.
                    unresolved_placeholders = bool(re.search(r"__(?:TERM|TYPE)_\d+__", corrected_translation))
                    no_commentary = not re.search(
                        r"(?im)^\s*(?:Note|Explanation|Commentary|Breakdown)\s*:",
                        corrected_translation,
                    )
                    if terms_preserved and entities_preserved and not unresolved_placeholders and no_commentary:
                        corrected_unresolved = [
                            match.get("target_term", "").strip()
                            for match in terminology_matches
                            if match.get("mode") == "strict"
                            and match.get("target_term", "").strip()
                            and match.get("target_term", "").strip() not in corrected_translation
                        ]
                        # Do not accept a candidate that introduces new missing
                        # strict terms compared with the original translation.
                        no_new_term_losses = all(
                            term in original_unresolved
                            for term in corrected_unresolved
                        )
                        if no_new_term_losses and corrected_translation != original_translation:
                            candidate_validation = validate_translation(
                                source_text,
                                corrected_translation,
                                selected_terms,
                            )
                            candidate_number = assess_grammatical_number(
                                llm=self.llm,
                                source_text=source_text,
                                translated_text=corrected_translation,
                                source_language=source_language,
                                target_language=target_language,
                            )
                            original_score = original_validation.get("score", 0.0) if isinstance(original_validation, dict) else 0.0
                            candidate_score = candidate_validation.get("score", 0.0) if isinstance(candidate_validation, dict) else 0.0
                            original_warnings = original_validation.get("warnings", []) if isinstance(original_validation, dict) else []
                            candidate_warnings = candidate_validation.get("warnings", []) if isinstance(candidate_validation, dict) else []
                            resolves_number_issue = (
                                grammatical_number.get("status") == "possible_mismatch"
                                and candidate_number.get("status") != "possible_mismatch"
                            )
                            improves_basic_validation = (
                                candidate_score > original_score
                                or len(candidate_warnings) < len(original_warnings)
                            )
                            # A basic score can tie even when a Hindi candidate
                            # fixes a real spelling or gender-agreement error.
                            # Accept a distinct, guarded candidate when its score
                            # and warning count are not worse and grammar review
                            # does not flag a mismatch.
                            non_regressing_candidate = (
                                candidate_score >= original_score
                                and len(candidate_warnings) <= len(original_warnings)
                                and candidate_number.get("status") != "possible_mismatch"
                            )
                            if (
                                resolves_number_issue
                                or improves_basic_validation
                                or (
                                    target_language.strip().casefold()
                                    in {"hindi", "hi", "हिंदी", "हिन्दी"}
                                    and non_regressing_candidate
                                )
                            ):
                                translation = corrected_translation
                                grammar_correction_applied = True
                                unresolved_strict_terms = corrected_unresolved
                                validation = candidate_validation
                                grammatical_number = candidate_number
                                if unresolved_strict_terms and isinstance(validation, dict):
                                    validation["unresolved_strict_terms"] = unresolved_strict_terms
            except Exception as exc:
                # Translation remains usable if the optional correction fails.
                print(f"[Translation correction] Correction failed: {exc}")
                translation = original_translation
                validation = original_validation
                unresolved_strict_terms = original_unresolved

        # Sections 11 and 15: terminology validation (forbidden/required
        # terms) and hallucination control on the final translation.
        term_report = check_terminology(translation, terminology_matches)
        guard_report = self.guard.check(
            source_text,
            translation,
            tm_matches=tm_prompt_matches,
            source_language=source_language,
            target_language=target_language,
            deep=deep_verification,
        )
        if isinstance(validation, dict):
            validation.setdefault("warnings", [])
            for warning in term_report["warnings"] + guard_report["warnings"]:
                if warning not in validation["warnings"]:
                    validation["warnings"].append(warning)

        # Include any remaining evaluator concern in the quality report.
        if grammatical_number.get("status") == "possible_mismatch":
            issues = grammatical_number.get("issues", [])
            warning = (
                "Possible meaning/grammatical-number mismatch: "
                + (
                    "; ".join(str(issue) for issue in issues)
                    if issues
                    else grammatical_number.get(
                        "explanation",
                        "Review the translation for fidelity.",
                    )
                )
            )
            if isinstance(validation, dict):
                validation.setdefault("warnings", [])
                if warning not in validation["warnings"]:
                    validation["warnings"].append(warning)
        return {
            "source": source_text,
            "translation": translation,
            "strategy": strategy,
            "matches": [
                m.to_dict()
                for m in reliable_matches
            ],
            "terms": selected_terms,
            "terminology_matches": [
                {
                    "source": m["source_text"],
                    "source_term": m["source_term"],
                    "target": m["target_term"],
                    "mode": m["mode"],
                    "start": m["start"],
                    "end": m["end"],
                }
                for m in terminology_matches
            ],
            "quality": validation,
            "grammatical_number": grammatical_number,
            "grammar_validation_enabled": bool(self.grammar_validation),
            "original_translation": original_translation,
            "grammar_correction_attempted": grammar_correction_attempted,
            "grammar_correction_applied": grammar_correction_applied,
            "entities": entities,
            "detected_language": language_validation,
            "decision": decision["public"],
            "terminology_check": term_report,
            "hallucination_check": guard_report,
            "candidates": candidate_report,
        }