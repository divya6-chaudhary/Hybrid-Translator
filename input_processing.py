"""
Input Processing Layer (spec section 5)

Prepares raw text/files for retrieval and translation:

 - file parsing (5.1)
 - sentence segmentation (5.2)
 - text normalization (5.3)
 - language identification (5.4)
 - named entity / number identification (5.5)

Language identification:
 - Uses langdetect when available.
 - Falls back to Unicode/script heuristics when langdetect is unavailable.
 - Returns ISO-style language codes such as "en", "hi", "fr", etc.
 - Returns "unknown" when identification is unreliable.

Named Entity Recognition:
 - Regex identifies structured entities such as numbers, dates,
   currency, emails, URLs and codes.
 - spaCy NER identifies unstructured entities such as PERSON, ORG
   and LOCATION when a suitable model is installed.
 - Regex entities have priority when spans overlap.
"""

import re
import unicodedata

from pathlib import Path
from typing import List, Dict, Tuple, Optional


# =============================================================
# 5.1 FILE PARSING
# =============================================================


def parse_table_file(file_path: str) -> List[List[str]]:
    """
    Read CSV/XLSX/XLS without assuming that the first row is a header.

    This is important for translation documents because the first row may
    be actual user data. The original row/column structure is preserved.
    """
    from pathlib import Path

    ext = Path(file_path).suffix.lower()

    if ext == ".csv":
        import pandas as pd

        df = pd.read_csv(
            file_path,
            header=None,
            dtype=object,
            keep_default_na=False,
        )

    elif ext in (".xlsx", ".xls"):
        import pandas as pd

        df = pd.read_excel(
            file_path,
            header=None,
            dtype=object,
        ).fillna("")

    else:
        raise ValueError(
            f"Unsupported table file type: {ext}"
        )

    df = df.fillna("")

    return [
        [
            "" if value is None else str(value)
            for value in row
        ]
        for row in df.values.tolist()
    ]


def parse_file(file_path: str) -> str:
    """Extract plain text from an uploaded file based on extension."""

    ext = Path(file_path).suffix.lower()

    if ext == ".txt":

        return Path(
            file_path
        ).read_text(
            encoding="utf-8",
            errors="ignore"
        )

    elif ext == ".docx":

        import docx

        doc = docx.Document(file_path)

        return "\n".join(
            p.text
            for p in doc.paragraphs
            if p.text.strip()
        )

    elif ext == ".pdf":

        import fitz

        text_parts = []

        with fitz.open(file_path) as pdf:

            for page in pdf:

                text_parts.append(
                    page.get_text()
                )

        return "\n".join(text_parts)

    elif ext in (".csv", ".xlsx", ".xls"):

        rows = parse_table_file(file_path)

        return "\n".join(
            " ".join(row)
            for row in rows
        )

    else:

        raise ValueError(
            f"Unsupported file type: {ext}"
        )


# =============================================================
# 5.2 TEXT SEGMENTATION
# =============================================================

_ABBREVIATIONS = {
    "mr",
    "mrs",
    "ms",
    "dr",
    "prof",
    "sr",
    "jr",
    "st",
    "vs",
    "etc",
    "e.g",
    "i.e",
    "no",
    "fig",
    "eq",
    "approx",
    "dept",
    "univ",
    "govt",
    "inc",
    "ltd",
    "co",
    "corp",
    "u.s",
    "u.k",
    "u.n",
}

_ABBR_RE = re.compile(
    r"\b("
    + "|".join(
        re.escape(a)
        for a in sorted(
            _ABBREVIATIONS,
            key=len,
            reverse=True
        )
    )
    + r")\.",
    re.IGNORECASE
)

_SENTENCE_SPLIT_RE = re.compile(
    r"(?<=[.!?।])\s+"
)

_PLACEHOLDER = "\uE000"


def _protect_abbreviations(text: str) -> str:

    return _ABBR_RE.sub(
        lambda m: m.group(1) + _PLACEHOLDER,
        text
    )


def _restore_abbreviations(text: str) -> str:

    return text.replace(
        _PLACEHOLDER,
        "."
    )


def _regex_segment(
    paragraph: str
) -> List[str]:

    protected = _protect_abbreviations(
        paragraph
    )

    parts = _SENTENCE_SPLIT_RE.split(
        protected
    )

    return [
        _restore_abbreviations(s).strip()
        for s in parts
        if s.strip()
    ]


_SPACY_SEGMENTERS: Dict[str, object] = {}


def _get_spacy_segmenter(
    lang_code: str
):

    if lang_code in _SPACY_SEGMENTERS:

        return _SPACY_SEGMENTERS[
            lang_code
        ]

    try:

        import spacy

        nlp = spacy.blank(
            lang_code
        )

        nlp.add_pipe(
            "sentencizer"
        )

        _SPACY_SEGMENTERS[
            lang_code
        ] = nlp

        return nlp

    except Exception:

        _SPACY_SEGMENTERS[
            lang_code
        ] = None

        return None


def segment_sentences(
    text: str,
    lang_code: Optional[str] = None
) -> List[str]:
    """
    Split text into sentence-level translation units.

    If a spaCy language pipeline is available,
    it is used. Otherwise the existing regex
    segmentation is used.
    """

    paragraphs = [
        p.strip()
        for p in text.split("\n")
        if p.strip()
    ]

    sentences = []

    nlp = (
        _get_spacy_segmenter(
            lang_code
        )
        if lang_code
        else None
    )

    for para in paragraphs:

        if nlp is not None:

            try:

                doc = nlp(para)

                sentences.extend(
                    s.text.strip()
                    for s in doc.sents
                    if s.text.strip()
                )

                continue

            except Exception:

                pass

        sentences.extend(
            _regex_segment(para)
        )

    return sentences


# =============================================================
# 5.3 TEXT NORMALIZATION
# =============================================================

_QUOTES = {
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
}

_INVISIBLE_CHARS_RE = re.compile(
    r"[\u200b\u200c\u200d\ufeff]"
)


def normalize_text(text: str) -> str:
    """
    Unicode-normalize, standardize quotes,
    remove invisible characters and collapse whitespace.
    """

    text = unicodedata.normalize(
        "NFC",
        text
    )

    text = _INVISIBLE_CHARS_RE.sub(
        "",
        text
    )

    for src, tgt in _QUOTES.items():

        text = text.replace(
            src,
            tgt
        )

    text = " ".join(
        text.split()
    )

    return text.strip()


# =============================================================
# 5.4 LANGUAGE IDENTIFICATION
# =============================================================

# Cache so the language detector does not
# need to be initialized repeatedly.
_LANGUAGE_DETECTOR_AVAILABLE = None


def detect_language(
    text: str,
    preferred_language: str = "",
) -> str:
    """
    Detect the most likely language.

    Returns an ISO-style language code:
        en -> English
        hi -> Hindi
        fr -> French
        es -> Spanish
        etc.

    Returns "unknown" if detection fails.

    Primary method:
        langdetect

    Fallback:
        Unicode/script heuristics.
    """

    text = normalize_text(
        text
    )

    if not text:

        return "unknown"

    # ---------------------------------------------------------
    # Strong English lexical signal for short Latin text
    # ---------------------------------------------------------
    # langdetect can misclassify short English headings/labels such
    # as "ENGLISH SENTENCES" as German. Use a small set of highly
    # distinctive English words before invoking langdetect. This is
    # intentionally conservative: it requires at least two English
    # words, or one strong word when English is the selected source.
    # ---------------------------------------------------------

    latin_only = bool(
        re.fullmatch(
            r"[A-Za-z0-9 .,'&()\-_/]+",
            text,
        )
    )

    if latin_only:
        english_words = {
            "a", "an", "and", "are", "as", "at", "be", "been",
            "brother", "but", "by", "car", "cricket", "do", "does",
            "english", "every", "for", "from", "has", "have", "he",
            "her", "his", "i", "if", "in", "is", "it", "model",
            "my", "of", "on", "or", "our", "play", "plays",
            "sentence", "sentences", "she", "students", "the",
            "this", "to", "volume", "was", "we", "weight", "were",
            "with", "you", "your",
        }

        words = re.findall(
            r"[A-Za-z]+",
            text.lower(),
        )

        english_hits = sum(
            1 for word in words
            if word in english_words
        )

        preferred_is_english = (
            str(preferred_language or "")
            .strip()
            .lower()
            == "english"
        )

        if english_hits >= 2 or (
            preferred_is_english and english_hits >= 1
        ):
            return "en"

    # ---------------------------------------------------------
    # Short Latin tokens are often identifiers, abbreviations,
    # or brand names.  langdetect is unreliable for very short
    # inputs such as "id", "car", or "audi" and can return an
    # unrelated language (for example "id" -> Indonesian).
    # For short alphabetic Latin tokens, use English as the
    # validation language instead of producing a false mismatch.
    # Numeric/code values are handled separately by the table
    # translator and are not sent here as normal text.
    # ---------------------------------------------------------

    if re.fullmatch(r"[A-Za-z]+", text) and len(text) <= 4:

        return "en"

    # ---------------------------------------------------------
    # Primary language detection using langdetect
    # ---------------------------------------------------------

    try:

        from langdetect import (
            detect,
            LangDetectException
        )

        try:

            detected = detect(
                text
            )

            if detected:

                return detected

        except LangDetectException:

            pass

        except Exception:

            pass

    except ImportError:

        pass

    # ---------------------------------------------------------
    # Fallback script-based detection
    # ---------------------------------------------------------

    devanagari_count = 0
    latin_count = 0
    bengali_count = 0
    gurmukhi_count = 0
    tamil_count = 0
    telugu_count = 0
    kannada_count = 0
    malayalam_count = 0
    gujarati_count = 0

    for char in text:

        code = ord(char)

        # Devanagari
        if 0x0900 <= code <= 0x097F:

            devanagari_count += 1

        # Bengali
        elif 0x0980 <= code <= 0x09FF:

            bengali_count += 1

        # Gurmukhi
        elif 0x0A00 <= code <= 0x0A7F:

            gurmukhi_count += 1

        # Gujarati
        elif 0x0A80 <= code <= 0x0AFF:

            gujarati_count += 1

        # Tamil
        elif 0x0B80 <= code <= 0x0BFF:

            tamil_count += 1

        # Telugu
        elif 0x0C00 <= code <= 0x0C7F:

            telugu_count += 1

        # Kannada
        elif 0x0C80 <= code <= 0x0CFF:

            kannada_count += 1

        # Malayalam
        elif 0x0D00 <= code <= 0x0D7F:

            malayalam_count += 1

        # Latin
        elif (
            0x0041 <= code <= 0x005A
            or
            0x0061 <= code <= 0x007A
        ):

            latin_count += 1

    script_counts = {
        "hi": devanagari_count,
        "bn": bengali_count,
        "pa": gurmukhi_count,
        "gu": gujarati_count,
        "ta": tamil_count,
        "te": telugu_count,
        "kn": kannada_count,
        "ml": malayalam_count,
        "en": latin_count,
    }

    detected_language = max(
        script_counts,
        key=script_counts.get
    )

    if script_counts[
        detected_language
    ] == 0:

        return "unknown"

    return detected_language


# =============================================================
# LANGUAGE NAME HELPER
# =============================================================

_LANGUAGE_NAMES = {
    "en": "English",
    "hi": "Hindi",
    "fr": "French",
    "es": "Spanish",
    "de": "German",
    "it": "Italian",
    "pt": "Portuguese",
    "ru": "Russian",
    "zh-cn": "Chinese",
    "zh-tw": "Chinese",
    "ja": "Japanese",
    "ko": "Korean",
    "ar": "Arabic",
    "bn": "Bengali",
    "pa": "Punjabi",
    "gu": "Gujarati",
    "ta": "Tamil",
    "te": "Telugu",
    "kn": "Kannada",
    "ml": "Malayalam",
    "mr": "Marathi",
    "ur": "Urdu",
}


def language_name(
    language_code: str
) -> str:

    return _LANGUAGE_NAMES.get(
        language_code.lower(),
        language_code
    )


# =============================================================
# 5.5 NAMED ENTITY / NUMBER IDENTIFICATION
# =============================================================

_PATTERNS = {
    "TIME":
        re.compile(
            r"\b\d{1,2}:\d{2}(?::\d{2})?\b"
        ),

    "NUMBER":
        re.compile(
            r"\b\d+(?:[.,]\d+)?\b"
        ),

    "DATE":
        re.compile(
            r"\b\d{1,2}"
            r"(?:st|nd|rd|th)?\s+"
            r"(?:January|February|March|April|May|June|"
            r"July|August|September|October|November|December)"
            r"\s+\d{4}\b"
            r"|"
            r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b",
            re.IGNORECASE
        ),

    "CURRENCY":
        re.compile(
            r"[₹$€£]\s?"
            r"\d+(?:[.,]\d+)?"
            r"|"
            r"\b\d+(?:[.,]\d+)?\s?"
            r"(?:Rs\.?|INR|USD)\b"
        ),

    "EMAIL":
        re.compile(
            r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"
        ),

    "URL":
        re.compile(
            r"https?://\S+|www\.\S+"
        ),

    "CODE":
        re.compile(
            r"\b[A-Z]{1,4}[-/]?\d{2,}[-/]?[A-Z0-9]*\b"
            r"|"
            r"\b\d{1,4}[-/][A-Z]{1,3}\b"
        ),
}


# =============================================================
# SPACY NER
# =============================================================

_SPACY_LABEL_MAP = {

    "PERSON": "PERSON",
    "PER": "PERSON",

    "ORG": "ORG",

    "GPE": "LOCATION",
    "LOC": "LOCATION",
}


_SPACY_NER: Dict[str, object] = {}


def _get_spacy_ner(
    model_name: str
):

    if model_name in _SPACY_NER:

        return _SPACY_NER[
            model_name
        ]

    try:

        import spacy

        nlp = spacy.load(
            model_name
        )

        _SPACY_NER[
            model_name
        ] = nlp

        return nlp

    except Exception:

        _SPACY_NER[
            model_name
        ] = None

        return None


# =============================================================
# REGEX ENTITY EXTRACTION
# =============================================================

def _regex_entities(
    text: str
) -> Tuple[
    List[Dict],
    List[Tuple[int, int]]
]:

    found = []

    claimed_spans = []

    ordered_types = [
        "TIME",
        "DATE",
        "CURRENCY",
        "EMAIL",
        "URL",
        "CODE",
        "NUMBER",
    ]

    for entity_type in ordered_types:

        for match in _PATTERNS[
            entity_type
        ].finditer(text):

            span = (
                match.start(),
                match.end()
            )

            # Regex entity already owns
            # this span.
            if any(
                span[0] < existing[1]
                and
                span[1] > existing[0]
                for existing in claimed_spans
            ):

                continue

            found.append(
                {
                    "type": entity_type,
                    "text": match.group(),
                    "start": span[0],
                    "end": span[1],
                    "source": "regex",
                }
            )

            claimed_spans.append(
                span
            )

    return found, claimed_spans


# =============================================================
# SPACY ENTITY EXTRACTION
# =============================================================

def _ner_entities(
    text: str,
    model_name: str,
    claimed_spans: List[
        Tuple[int, int]
    ]
) -> List[Dict]:

    nlp = _get_spacy_ner(
        model_name
    )

    if nlp is None:

        return []

    found = []

    try:

        doc = nlp(
            text
        )

    except Exception:

        return []

    for entity in doc.ents:

        entity_type = _SPACY_LABEL_MAP.get(
            entity.label_
        )

        if entity_type is None:

            continue

        span = (
            entity.start_char,
            entity.end_char
        )

        # Regex has priority.
        if any(
            span[0] < existing[1]
            and
            span[1] > existing[0]
            for existing in claimed_spans
        ):

            continue

        found.append(
            {
                "type": entity_type,
                "text": entity.text,
                "start": entity.start_char,
                "end": entity.end_char,
                "source": "ner",
            }
        )

        claimed_spans.append(
            span
        )

    return found


# =============================================================
# COMBINED ENTITY EXTRACTION
# =============================================================

def extract_entities(
    text: str,
    ner_model: Optional[str] = None
) -> List[Dict]:
    """
    Extract structured and named entities.

    Structured entities:
        NUMBER
        DATE
        CURRENCY
        EMAIL
        URL
        CODE

    Named entities:
        PERSON
        ORG
        LOCATION

    Regex extraction is always performed.

    spaCy NER is performed only when
    ner_model is provided and available.
    """

    found, claimed_spans = _regex_entities(
        text
    )

    if ner_model:

        found.extend(
            _ner_entities(
                text,
                ner_model,
                claimed_spans
            )
        )

    found.sort(
        key=lambda e: e["start"]
    )

    return found


# =============================================================
# ENTITY PROTECTION
# =============================================================

def protect_entities(
    text: str,
    entities: List[Dict]
) -> Tuple[
    str,
    Dict[str, str]
]:
    """
    Replace entities with placeholders
    so the LLM cannot modify them.
    """

    placeholder_map = {}

    protected_text = text

    # Reverse order keeps character
    # offsets valid.
    for i, entity in enumerate(
        reversed(entities)
    ):

        idx = len(entities) - i

        token = (
            f"__{entity['type']}_{idx}__"
        )

        placeholder_map[
            token
        ] = entity["text"]

        protected_text = (
            protected_text[
                :entity["start"]
            ]
            + token
            + protected_text[
                entity["end"]:
            ]
        )

    return (
        protected_text,
        placeholder_map
    )


# =============================================================
# ENTITY RESTORATION
# =============================================================

def restore_entities(
    text: str,
    placeholder_map: Dict[str, str]
) -> str:
    """
    Restore protected entities after
    translation.
    """

    for token, original in (
        placeholder_map.items()
    ):

        text = text.replace(
            token,
            original
        )

    return text


# =============================================================
# SIMPLE TEST
# =============================================================

if __name__ == "__main__":

    text = (
        "Microsoft CEO Satya Nadella "
        "visited New Delhi on 15 March 2026. "
        "The meeting cost ₹50,000."
    )

    print(
        "Detected language:",
        detect_language(text)
    )

    print(
        "Language name:",
        language_name(
            detect_language(text)
        )
    )

    print(
        "\nEntities:"
    )

    entities = extract_entities(
        text,
        ner_model="en_core_web_sm"
    )

    for entity in entities:

        print(entity)

    protected, mapping = (
        protect_entities(
            text,
            entities
        )
    )

    print(
        "\nProtected:"
    )

    print(protected)

    restored = restore_entities(
        protected,
        mapping
    )

    print(
        "\nRestored:"
    )

    print(restored)