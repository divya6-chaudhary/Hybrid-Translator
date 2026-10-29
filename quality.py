import re

import json

from typing import List, Dict, Optional, Any

# ============================================================================

# BASIC TRANSLATION QUALITY VALIDATION

# ============================================================================

def extract_numbers(text: str) -> List[str]:

    """

    Extract numeric tokens from text for cross-language

    number-preservation checks.

    Handles two known false-positive cases:

    1. Ordinal suffixes ("15th", "2nd")

       The suffix breaks the regex word boundary,

       silently dropping the number. Stripped before extraction.

    2. On-the-hour clock times ("5:00 PM" vs. Hindi "5 बजे")

       Many languages drop ":00" when a time is spoken/written

       on the hour.

       Only the hour is treated as semantically required.

       Non-zero minutes such as "5:30" are still checked in full.

    """

    text = re.sub(

        r"\b(\d+)(st|nd|rd|th)\b",

        r"\1",

        text,

        flags=re.IGNORECASE,

    )

    clock_times = re.findall(

        r"\b(\d{1,2}):(\d{2})\b",

        text,

    )

    text_without_times = re.sub(

        r"\b\d{1,2}:\d{2}\b",

        " ",

        text,

    )

    plain_numbers = re.findall(

        r"\b\d+(?:[.,]\d+)?\b",

        text_without_times,

    )

    normalized = []

    for hour, minute in clock_times:

        if minute == "00":

            normalized.append(

                str(int(hour))

            )

        else:

            normalized.append(

                str(int(hour))

            )

            normalized.append(

                minute

            )

    normalized.extend(

        plain_numbers

    )

    return normalized

def validate_translation(
    source: str,
    target: str,
    terms: List[dict],
) -> Dict:

    """

    Basic translation validation.

    terms:

        list of dicts with at least:

            source_term

            target_term

            mode

        mode can be:

            strict

            preferred

            advisory

    Behaviour:

        strict:

            Missing term produces a warning and lowers score.

        preferred:

            Missing term produces an informational note

            and does NOT lower the score.

        advisory:

            Not checked.

    Backward compatibility:

        Older term dictionaries containing:

            strict=True

        are treated as:

            mode="strict"

        Older term dictionaries containing:

            strict=False

        are treated as:

            mode="advisory"

    """

    # Normalize nullable text inputs without changing the existing API.
    source = "" if source is None else str(source)
    target = "" if target is None else str(target)
    terms = terms or []

    # Normalize nullable text inputs without changing the existing API.
    source = "" if source is None else str(source)
    target = "" if target is None else str(target)
    terms = terms or []

    warnings = []

    notes = []

    # ------------------------------------------------------------

    # Number preservation

    # ------------------------------------------------------------

    src_numbers = extract_numbers(

        source

    )

    tgt_numbers = extract_numbers(

        target

    )

    numbers_match = (

        sorted(src_numbers)

        == sorted(tgt_numbers)

    )

    if not numbers_match:

        warnings.append(

            "Number mismatch: "

            f"source={src_numbers}, "

            f"target={tgt_numbers}"

        )

    # ------------------------------------------------------------

    # Terminology validation

    # ------------------------------------------------------------

    missing_strict = []

    missing_preferred = []

    for term in terms:

        if not isinstance(term, dict):
            continue

        mode = term.get(

            "mode"

        )

        # Backward compatibility

        if mode is None:

            mode = (

                "strict"

                if term.get("strict")

                else "advisory"

            )

        if isinstance(mode, str):
            mode = mode.strip().lower()

        if isinstance(mode, str):
            mode = mode.strip().lower()

        if mode == "advisory":

            continue

        source_term = str(

            term.get(

                "source_term",

                "",

            )

        )

        target_term = str(

            term.get(

                "target_term",

                "",

            )

        )

        if not target_term:

            continue

        normalized_target = re.sub(r"\s+", " ", target).strip().casefold()
        normalized_term = re.sub(
            r"\s+", " ", target_term
        ).strip().casefold()

        term_present = bool(normalized_term) and (
            normalized_term in normalized_target
        )

        if term_present:

            continue

        if mode == "strict":

            missing_strict.append(

                target_term

            )

        elif mode == "preferred":

            missing_preferred.append(

                target_term

            )

    # ------------------------------------------------------------

    # Terminology warnings

    # ------------------------------------------------------------

    if missing_strict:

        warnings.append(

            "Missing required terminology: "

            + ", ".join(

                missing_strict

            )

        )

    if missing_preferred:

        notes.append(

            "Preferred terminology not used "

            "(may be acceptable if grammatically "

            "unsuitable): "

            + ", ".join(

                missing_preferred

            )

        )

    # ------------------------------------------------------------

    # Empty translation

    # ------------------------------------------------------------

    if not target.strip():

        warnings.append(

            "Empty translation."

        )

    # ------------------------------------------------------------

    # Source-target length ratio

    # ------------------------------------------------------------

    ratio = (

        len(target.strip())

        / max(

            1,

            len(source.strip()),

        )

    )

    if ratio < 0.25 or ratio > 4.0:

        warnings.append(

            "Unusual source-target length ratio: "

            f"{ratio:.2f}"

        )

    # ------------------------------------------------------------

    # Score

    # ------------------------------------------------------------

    #

    # Only actual warnings affect the score.

    #

    # Preferred terminology is informational.

    # ------------------------------------------------------------

    score = max(

        0.0,

        1.0 - 0.2 * len(warnings),

    )

    return {

        "score": round(

            score,

            3,

        ),

        "score_type": "basic_validation",

        "warnings": warnings,

        "notes": notes,

        "number_preservation":

            numbers_match,

        "terminology_ok":

            not missing_strict,

    }

# ============================================================================

# ADVANCED TRANSLATION QUALITY EVALUATION

# ============================================================================

#

# Reference-based metrics:

#

#   - COMET

#   - BERTScore

#   - BLEU

#   - chrF++

#   - TER

#

# Reference-free:

#

#   - COMETKiwi

#   - LLM-MQM

#

# Important:

#

# BLEU, chrF++ and TER can now be independently enabled/disabled.

#

# Heavy ML dependencies are imported lazily so the normal translator

# does not require all evaluation packages just to start.

# ============================================================================

_ADVANCED_MODEL_CACHE = {}

# ============================================================================

# LANGUAGE NORMALIZATION

# ============================================================================

def _normalise_metric_language(

    language: str,

) -> str:

    """

    Convert common language names/codes to short ISO-style codes.

    """

    if not language:

        return "en"

    value = str(

        language

    ).strip().lower()

    aliases = {

        "english": "en",

        "hindi": "hi",

        "french": "fr",

        "german": "de",

        "spanish": "es",

        "italian": "it",

        "portuguese": "pt",

        "russian": "ru",

        "arabic": "ar",

        "chinese": "zh",

        "mandarin": "zh",

        "japanese": "ja",

        "korean": "ko",

        "bengali": "bn",

        "tamil": "ta",

        "telugu": "te",

        "marathi": "mr",

        "gujarati": "gu",

        "punjabi": "pa",

        "malayalam": "ml",

        "kannada": "kn",

        "urdu": "ur",

        "nepali": "ne",

        "sanskrit": "sa",

        "odia": "or",

        "oriya": "or",

        "assamese": "as",

    }

    return aliases.get(

        value,

        value.split("-")[0]

        .split("_")[0],

    )

# ============================================================================

# COMMON METRIC RESULT HELPERS

# ============================================================================

def _metric_success(

    value,

    details=None,

):

    """

    Create a consistent successful metric result.

    """

    result = {

        "available": True,

        "score": float(

            value

        ),

    }

    if details:

        result[

            "details"

        ] = details

    return result

def _metric_unavailable(

    reason,

):

    """

    Create a consistent unavailable metric result.

    """

    return {

        "available": False,

        "score": None,

        "reason": str(

            reason

        ),

    }

# ============================================================================

# COMET MODEL LOADER

# ============================================================================

def _load_comet_model(

    model_name: str,

):

    """

    Load and cache a COMET model checkpoint.

    """

    if (

        model_name

        in _ADVANCED_MODEL_CACHE

    ):

        return _ADVANCED_MODEL_CACHE[

            model_name

        ]

    from comet import (

        download_model,

        load_from_checkpoint,

    )

    model_path = download_model(

        model_name

    )

    model = load_from_checkpoint(

        model_path

    )

    _ADVANCED_MODEL_CACHE[

        model_name

    ] = model

    return model

# ============================================================================

# COMET

# ============================================================================

def evaluate_comet(

    source: str,

    target: str,

    reference: str,

) -> Dict:

    """

    Evaluate translation quality with reference-based COMET.

    """

    if (

        not reference

        or not reference.strip()

    ):

        return _metric_unavailable(

            "A reference translation is required for COMET."

        )

    try:

        model = _load_comet_model(

            "Unbabel/wmt22-comet-da"

        )

        data = [

            {

                "src": source,

                "mt": target,

                "ref": reference,

            }

        ]

        output = model.predict(

            data,

            batch_size=1,

            gpus=0,

            progress_bar=False,

        )

        scores = output[0]

        if isinstance(

            scores,

            (list, tuple),

        ):

            score = float(

                scores[0]

            )

        else:

            score = float(

                scores

            )

        return _metric_success(

            score,

            details={

                "model":

                    "Unbabel/wmt22-comet-da",

                "reference_based":

                    True,

            },

        )

    except Exception as exc:

        return _metric_unavailable(

            f"COMET could not be evaluated: {exc}"

        )

# ============================================================================

# COMETKIWI

# ============================================================================

def evaluate_cometkiwi(

    source: str,

    target: str,

) -> Dict:

    """

    Evaluate translation quality without a reference using COMETKiwi.

    First attempts to use a locally cached Hugging Face checkpoint.

    Falls back to COMET's model loader when no local checkpoint exists.

    """

    try:

        import glob

        import os

        from comet import (

            load_from_checkpoint

        )

        model_name = (

            "Unbabel/wmt22-cometkiwi-da"

        )

        cache_root = os.path.expanduser(

            "~/.cache/huggingface/hub/"

            "models--Unbabel--wmt22-cometkiwi-da"

        )

        checkpoints = glob.glob(

            os.path.join(

                cache_root,

                "snapshots",

                "*",

                "checkpoints",

                "model.ckpt",

            )

        )

        local_checkpoint = None

        if checkpoints:

            local_checkpoint = max(

                checkpoints,

                key=os.path.getmtime,

            )

            cache_key = (

                f"local::{model_name}"

            )

            if (

                cache_key

                in _ADVANCED_MODEL_CACHE

            ):

                model = (

                    _ADVANCED_MODEL_CACHE[

                        cache_key

                    ]

                )

            else:

                model = load_from_checkpoint(

                    local_checkpoint

                )

                _ADVANCED_MODEL_CACHE[

                    cache_key

                ] = model

        else:

            model = _load_comet_model(

                model_name

            )

        data = [

            {

                "src": source,

                "mt": target,

            }

        ]

        output = model.predict(

            data,

            batch_size=1,

            gpus=0,

            progress_bar=False,

        )

        scores = output[0]

        if isinstance(

            scores,

            (list, tuple),

        ):

            score = float(

                scores[0]

            )

        else:

            score = float(

                scores

            )

        return _metric_success(

            score,

            details={

                "reference_free":

                    True,

                "model":

                    model_name,

                "local_checkpoint":

                    local_checkpoint,

            },

        )

    except Exception as exc:

        return _metric_unavailable(

            f"COMETKiwi could not be evaluated: {exc}"

        )

# ============================================================================

# BERTSCORE

# ============================================================================

def evaluate_bertscore(

    target: str,

    reference: str,

    target_language: str = "en",

) -> Dict:

    """

    Evaluate semantic similarity with BERTScore.

    """

    if (

        not reference

        or not reference.strip()

    ):

        return _metric_unavailable(

            "A reference translation is required for BERTScore."

        )

    try:

        from bert_score import (

            score as bert_score

        )

        lang = (

            _normalise_metric_language(

                target_language

            )

        )

        precision, recall, f1 = (

            bert_score(

                [target],

                [reference],

                lang=lang,

                verbose=False,

            )

        )

        precision_value = float(

            precision[0]

        )

        recall_value = float(

            recall[0]

        )

        f1_value = float(

            f1[0]

        )

        return _metric_success(

            f1_value,

            details={

                "precision":

                    precision_value,

                "recall":

                    recall_value,

                "f1":

                    f1_value,

                "language":

                    lang,

            },

        )

    except Exception as exc:

        return _metric_unavailable(

            f"BERTScore could not be evaluated: {exc}"

        )

# ============================================================================

# BLEU

# ============================================================================

def evaluate_bleu(

    target: str,

    reference: str,

) -> Dict:

    """

    Calculate BLEU independently.

    """

    if (

        not reference

        or not reference.strip()

    ):

        return _metric_unavailable(

            "A reference translation is required for BLEU."

        )

    try:

        import sacrebleu

        bleu = sacrebleu.corpus_bleu(

            [target],

            [[reference]],

        )

        return _metric_success(

            float(

                bleu.score

            ),

            details={

                "score_100":

                    float(

                        bleu.score

                    ),

                "signature":

                    str(bleu),

            },

        )

    except Exception as exc:

        return _metric_unavailable(

            f"BLEU could not be evaluated: {exc}"

        )

# ============================================================================

# chrF++

# ============================================================================

def evaluate_chrf(

    target: str,

    reference: str,

) -> Dict:

    """

    Calculate chrF++ independently.

    """

    if (

        not reference

        or not reference.strip()

    ):

        return _metric_unavailable(

            "A reference translation is required for chrF++."

        )

    try:

        import sacrebleu

        chrf = sacrebleu.corpus_chrf(

            [target],

            [[reference]],

            word_order=2,

        )

        return _metric_success(

            float(

                chrf.score

            ),

            details={

                "score_100":

                    float(

                        chrf.score

                    ),

                "signature":

                    str(chrf),

            },

        )

    except Exception as exc:

        return _metric_unavailable(

            f"chrF++ could not be evaluated: {exc}"

        )

# ============================================================================

# TER

# ============================================================================

def evaluate_ter(

    target: str,

    reference: str,

) -> Dict:

    """

    Calculate TER independently.

    TER is an error rate:

        lower TER = fewer edits

    For consistency with the UI, the normal `score` remains the

    actual TER value. `details.quality_100` provides an intuitive

    0-100 quality interpretation.

    """

    if (

        not reference

        or not reference.strip()

    ):

        return _metric_unavailable(

            "A reference translation is required for TER."

        )

    try:

        import sacrebleu

        ter = sacrebleu.corpus_ter(

            [target],

            [[reference]],

        )

        ter_score = float(

            ter.score

        )

        quality_100 = max(

            0.0,

            100.0 - ter_score,

        )

        return _metric_success(

            ter_score,

            details={

                "ter":

                    ter_score,

                "quality_100":

                    quality_100,

                "signature":

                    str(ter),

            },

        )

    except Exception as exc:

        return _metric_unavailable(

            f"TER could not be evaluated: {exc}"

        )

# ============================================================================

# BACKWARD-COMPATIBLE SACREBLEU FUNCTION

# ============================================================================

def evaluate_sacrebleu_metrics(

    target: str,

    reference: str,

) -> Dict:

    """

    Backward-compatible helper.

    This still calculates all three SacreBLEU metrics.

    New advanced_quality_evaluation() code uses the individual

    functions so BLEU, chrF++ and TER can be selected independently.

    """

    return {

        "bleu":

            evaluate_bleu(

                target,

                reference,

            ),

        "chrf":

            evaluate_chrf(

                target,

                reference,

            ),

        "ter":

            evaluate_ter(

                target,

                reference,

            ),

    }

# ============================================================================

# LLM-MQM PROMPT

# ============================================================================

def _build_mqm_prompt(

    source: str,

    target: str,

    reference: str = "",

    source_language: str = "",

    target_language: str = "",

) -> str:

    """

    Build a robust MQM-style prompt.

    The prompt strongly requests JSON-only output because the

    application needs to parse the response programmatically.

    """

    if (

        reference

        and reference.strip()

    ):

        reference_block = (

            "\nReference translation:\n"

            f"{reference}\n"

        )

    else:

        reference_block = (

            "\nNo reference translation is available. "

            "Evaluate the candidate against the source meaning.\n"

        )

    language_block = ""

    if source_language:

        language_block += (

            f"\nSource language: "

            f"{source_language}\n"

        )

    if target_language:

        language_block += (

            f"Target language: "

            f"{target_language}\n"

        )

    return f"""

You are a professional machine-translation quality evaluator.

Evaluate the candidate translation using an MQM-style framework.

{language_block}

Source:

{source}

Candidate translation:

{target}

{reference_block}

Check for:

- accuracy

- mistranslation

- omission

- addition

- terminology

- fluency

- grammar

- spelling

- syntax

- unnatural wording

- style

- formatting

- numbers

- dates

- named entities

Severity levels:

- minor

- major

- critical

Return ONLY a valid JSON object.

Do NOT use Markdown.

Do NOT use ```json.

Do NOT use code fences.

Do NOT write explanations before or after the JSON.

Use EXACTLY this structure:

{{

  "overall_quality": 0.0,

  "errors": [

    {{

      "category": "accuracy",

      "severity": "minor",

      "description": "short explanation"

    }}

  ],

  "summary": "short overall assessment"

}}

Rules for overall_quality:

0.0 = completely incorrect

0.25 = very poor

0.50 = partially correct

0.75 = good with some errors

0.90 = very good

1.0 = excellent

The score must be a number between 0.0 and 1.0.

A fluent translation that changes the meaning must receive a lower score.

If there are no meaningful errors, return:

"overall_quality": 1.0

and:

"errors": []

Return JSON only.

""".strip()

# ============================================================================

# ROBUST LLM JSON PARSER

# ============================================================================

def _parse_llm_json(

    raw: Any,

) -> Optional[Dict]:

    """

    Parse an LLM response safely.

    Handles:

    1. A Python dict returned directly.

    2. Normal JSON.

    3. ```json ... ``` responses.

    4. JSON surrounded by explanatory text.

    5. Leading/trailing whitespace.

    Returns:

        dict if parsing succeeds

        None otherwise

    """

    if raw is None:

        return None

    # ------------------------------------------------------------

    # Already a dict

    # ------------------------------------------------------------

    if isinstance(

        raw,

        dict,

    ):

        return raw

    text = str(

        raw

    ).strip()

    if not text:

        return None

    # ------------------------------------------------------------

    # Remove Markdown code fences

    # ------------------------------------------------------------

    text = re.sub(

        r"^```(?:json)?\s*",

        "",

        text,

        flags=re.IGNORECASE,

    )

    text = re.sub(

        r"\s*```$",

        "",

        text,

    )

    text = text.strip()

    # ------------------------------------------------------------

    # Direct JSON parsing

    # ------------------------------------------------------------

    try:

        parsed = json.loads(

            text

        )

        if isinstance(

            parsed,

            dict,

        ):

            return parsed

    except Exception:

        pass

    # ------------------------------------------------------------

    # Extract JSON object from surrounding text

    # ------------------------------------------------------------

    start = text.find(

        "{"

    )

    end = text.rfind(

        "}"

    )

    if (

        start == -1

        or end == -1

        or end <= start

    ):

        return None

    candidate = text[

        start:end + 1

    ]

    try:

        parsed = json.loads(

            candidate

        )

        if isinstance(

            parsed,

            dict,

        ):

            return parsed

    except Exception:

        pass

    return None

# ============================================================================

# LLM-MQM

# ============================================================================

def evaluate_llm_mqm(

    source: str,

    target: str,

    reference: str = "",

    llm_callable=None,

    model: str = "",

    source_language: str = "",

    target_language: str = "",

) -> Dict:

    """

    LLM-based MQM-style evaluation.

    Preferred integration:

        pass the project's existing LLM generation method.

    Fallback integration:

        if no callable is supplied, use a local Ollama server.

    The function is intentionally defensive because LLM responses

    are not guaranteed to be valid JSON.

    """

    if not target.strip():

        return _metric_unavailable(

            "Cannot evaluate an empty translation."

        )

    prompt = _build_mqm_prompt(

        source,

        target,

        reference,

        source_language,

        target_language,

    )

    try:

        # ========================================================

        # EXISTING PROJECT LLM

        # ========================================================

        if llm_callable is not None:

            raw = None

            # ----------------------------------------------------

            # Preferred:

            #

            # llm_callable(

            #     system,

            #     prompt,

            #     max_new_tokens=...,

            #     temperature=...

            # )

            # ----------------------------------------------------

            system = (

                "You are an expert machine-translation "

                "quality evaluator. "

                "Perform MQM-style evaluation. "

                "Return valid JSON only."

            )

            try:

                raw = llm_callable(

                    system,

                    prompt,

                    max_new_tokens=512,

                    temperature=0.0,

                )

            except TypeError:

                # ------------------------------------------------

                # Backward compatibility:

                #

                # llm_callable(prompt)

                # ------------------------------------------------

                raw = llm_callable(

                    prompt

                )

        # ========================================================

        # OLLAMA FALLBACK

        # ========================================================

        else:

            import os

            import requests

            base_url = os.getenv(

                "OLLAMA_BASE_URL",

                "http://localhost:11434",

            ).rstrip("/")

            selected_model = (

                model

                or os.getenv(

                    "OLLAMA_MODEL"

                )

                or "aya-expanse:8b"

            )

            response = requests.post(

                f"{base_url}/api/generate",

                json={

                    "model":

                        selected_model,

                    "prompt":

                        prompt,

                    "stream":

                        False,

                    "format":

                        "json",

                    "options": {

                        "temperature":

                            0.0,

                    },

                },

                timeout=120,

            )

            response.raise_for_status()

            response_json = (

                response.json()

            )

            raw = response_json.get(

                "response",

                "",

            )

        # ========================================================

        # EMPTY RESPONSE

        # ========================================================

        if raw is None:

            return _metric_unavailable(

                "LLM-MQM returned no response."

            )

        if isinstance(

            raw,

            str,

        ):

            raw_text = raw.strip()

        else:

            raw_text = str(

                raw

            ).strip()

        if not raw_text:

            return _metric_unavailable(

                "LLM-MQM returned an empty response."

            )

        # ========================================================

        # PARSE JSON

        # ========================================================

        parsed = _parse_llm_json(

            raw

        )

        if not parsed:

            return _metric_unavailable(

                "LLM-MQM returned invalid JSON."

            )

        # ========================================================

        # READ QUALITY SCORE

        # ========================================================

        #

        # Support both:

        #

        # "overall_quality": 0.95

        #

        # and:

        #

        # "quality_score": 95

        #

        # and:

        #

        # "quality_score": 0.95

        # ========================================================

        quality_value = parsed.get(

            "overall_quality"

        )

        if quality_value is None:

            quality_value = parsed.get(

                "quality_score"

            )

        if quality_value is None:

            return _metric_unavailable(

                (

                    "LLM-MQM response does not "

                    "contain 'overall_quality' "

                    "or 'quality_score'."

                )

            )

        try:

            quality = float(

                quality_value

            )

        except Exception:

            return _metric_unavailable(

                "LLM-MQM quality score is not numeric."

            )

        # --------------------------------------------------------

        # Normalize 0-100 -> 0-1

        # --------------------------------------------------------

        if quality > 1.0:

            quality = (

                quality / 100.0

            )

        quality = max(

            0.0,

            min(

                1.0,

                quality,

            ),

        )

        # ========================================================

        # ERRORS

        # ========================================================

        errors = parsed.get(

            "errors",

            [],

        )

        if not isinstance(

            errors,

            list,

        ):

            errors = []

        # ========================================================

        # SUMMARY

        # ========================================================

        summary = parsed.get(

            "summary",

            "",

        )

        if summary is None:

            summary = ""

        summary = str(

            summary

        ).strip()

        # ========================================================

        # ERROR COUNTS

        # ========================================================

        minor_count = 0

        major_count = 0

        critical_count = 0

        for error in errors:

            if not isinstance(

                error,

                dict,

            ):

                continue

            severity = str(

                error.get(

                    "severity",

                    "",

                )

            ).strip().lower()

            if severity == "minor":

                minor_count += 1

            elif severity == "major":

                major_count += 1

            elif severity == "critical":

                critical_count += 1

        # ========================================================

        # SUCCESS

        # ========================================================

        return _metric_success(

            quality,

            details={

                "errors":

                    errors,

                "summary":

                    summary,

                "quality_100":

                    round(

                        quality * 100.0,

                        2,

                    ),

                "error_counts": {

                    "minor":

                        minor_count,

                    "major":

                        major_count,

                    "critical":

                        critical_count,

                    "total":

                        len(errors),

                },

            },

        )

    except Exception as exc:

        return _metric_unavailable(

            f"LLM-MQM could not be evaluated: {exc}"

        )

# ============================================================================

# ADVANCED QUALITY EVALUATION

# ============================================================================

def advanced_quality_evaluation(

    source: str,

    target: str,

    reference: str = "",

    source_language: str = "en",

    target_language: str = "en",

    run_comet: bool = True,

    run_cometkiwi: bool = True,

    run_bertscore: bool = True,

    run_sacrebleu: bool = True,

    run_llm_mqm: bool = True,

    llm_callable=None,

    llm_model: str = "",

    # ============================================================

    # NEW INDEPENDENT FLAGS

    #

    # None means:

    #

    #     fall back to run_sacrebleu

    #

    # This keeps old backend code working.

    # ============================================================

    run_bleu: Optional[

        bool

    ] = None,

    run_chrf: Optional[

        bool

    ] = None,

    run_ter: Optional[

        bool

    ] = None,

) -> Dict:

    """

    Run the complete advanced quality-evaluation framework.

    Reference-based metrics:

        COMET

        BERTScore

        BLEU

        chrF++

        TER

    Reference-free:

        COMETKiwi

        LLM-MQM

    BLEU, chrF++ and TER are independently selectable.

    Backward compatibility:

        Existing callers that only send:

            run_sacrebleu=True

        will still execute:

            BLEU

            chrF++

            TER

        Existing callers that send:

            run_sacrebleu=False

        will skip all three.

    New callers should send:

        run_bleu=True/False

        run_chrf=True/False

        run_ter=True/False

    """

    source = source or ""

    target = target or ""

    reference = reference or ""

    # ============================================================

    # INDEPENDENT METRIC FLAG RESOLUTION

    # ============================================================

    #

    # If the new flags are not supplied, preserve the old

    # run_sacrebleu behaviour.

    # ============================================================

    if run_bleu is None:

        run_bleu = run_sacrebleu

    if run_chrf is None:

        run_chrf = run_sacrebleu

    if run_ter is None:

        run_ter = run_sacrebleu

    # ============================================================

    # RESULTS

    # ============================================================

    results = {}

    # ============================================================

    # COMET

    # ============================================================

    if run_comet:

        results[

            "comet"

        ] = evaluate_comet(

            source,

            target,

            reference,

        )

    # ============================================================

    # COMETKIWI

    # ============================================================

    if run_cometkiwi:

        results[

            "cometkiwi"

        ] = evaluate_cometkiwi(

            source,

            target,

        )

    # ============================================================

    # BERTSCORE

    # ============================================================

    if run_bertscore:

        results[

            "bertscore"

        ] = evaluate_bertscore(

            target,

            reference,

            target_language,

        )

    # ============================================================

    # BLEU

    # ============================================================

    if run_bleu:

        results[

            "bleu"

        ] = evaluate_bleu(

            target,

            reference,

        )

    # ============================================================

    # chrF++

    # ============================================================

    if run_chrf:

        results[

            "chrf"

        ] = evaluate_chrf(

            target,

            reference,

        )

    # ============================================================

    # TER

    # ============================================================

    if run_ter:

        results[

            "ter"

        ] = evaluate_ter(

            target,

            reference,

        )

    # ============================================================

    # LLM-MQM

    # ============================================================

    if run_llm_mqm:

        results[

            "llm_mqm"

        ] = evaluate_llm_mqm(

            source,

            target,

            reference,

            llm_callable=llm_callable,

            model=llm_model,

            source_language=source_language,

            target_language=target_language,

        )

    # ============================================================

    # AVAILABLE METRICS

    # ============================================================

    available_scores = []

    for item in results.values():

        if not isinstance(

            item,

            dict,

        ):

            continue

        if not item.get(

            "available"

        ):

            continue

        if item.get(

            "score"

        ) is None:

            continue

        try:

            available_scores.append(

                float(

                    item[

                        "score"

                    ]

                )

            )

        except Exception:

            pass

    # ============================================================

    # METRIC COUNTS

    # ============================================================

    available_metric_names = []

    unavailable_metric_names = []

    for name, item in results.items():

        if item.get(

            "available"

        ):

            available_metric_names.append(

                name

            )

        else:

            unavailable_metric_names.append(

                name

            )

    # ============================================================

    # RETURN RESULT

    # ============================================================

    return {

        "reference_provided":

            bool(

                reference.strip()

            ),

        "source_language":

            _normalise_metric_language(

                source_language

            ),

        "target_language":

            _normalise_metric_language(

                target_language

            ),

        "metrics":

            results,

        "available_metrics":

            available_metric_names,

        "unavailable_metrics":

            unavailable_metric_names,

        "available_metric_count":

            len(

                available_scores

            ),

        "selected_metric_count":

            len(

                results

            ),

    }

# ============================================================================

# TEST / SMOKE TEST

# ============================================================================

if __name__ == "__main__":

    # ------------------------------------------------------------

    # Basic validation smoke test

    # ------------------------------------------------------------

    src = (

        "Applicants must submit Form 27-B "

        "along with 2 photocopies of their ID "

        "before 5:30 PM on the 15th of March, 2026."

    )

    tgt = (

        "आवेदकों को 15 मार्च, 2026 को शाम साढ़े 5 बजे तक "

        "अपने आईडी की 2 फ़ोटोकॉपी के साथ "

        "प्रपत्र 27-बी जमा करना होगा।"

    )

    result = validate_translation(

        src,

        tgt,

        terms=[

            {

                "source_term":

                    "form",

                "target_term":

                    "प्रपत्र",

                "mode":

                    "strict",

            },

            {

                "source_term":

                    "applicant",

                "target_term":

                    "आवेदक-गण",

                "mode":

                    "preferred",

            },

            {

                "source_term":

                    "copy",

                "target_term":

                    "प्रतिलिपि",

                "mode":

                    "advisory",

            },

        ],

    )

    print(

        json.dumps(

            result,

            ensure_ascii=False,

            indent=2,

        )

    )
