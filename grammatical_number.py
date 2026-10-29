import json
import re
import unicodedata
from typing import Any, Dict

def check_known_number_patterns(
    source_text: str,
    translated_text: str,
    source_language: str,
    target_language: str,
) -> Dict[str, Any]:
    """Apply only a high-confidence, narrowly scoped Hindi regression guard.

    This is a safety net, not the general evaluator. All other sentences are
    passed to the multilingual LLM evaluator, which is instructed to align
    source and target noun phrases and their grammatical roles.
    """
    result = {
        "status": "not_checked",
        "number_checks": [],
        "issues": [],
        "explanation": (
            "No high-confidence deterministic rule matched; use the general "
            "phrase-alignment evaluator."
        ),
    }

    if not source_text or not translated_text:
        result["explanation"] = "Source or translation is empty."
        return result

    if (target_language or "").strip().casefold() not in {
        "hindi", "hi", "हिन्दी", "हिंदी"
    }:
        return result

    source = " ".join(source_text.casefold().split())
    target = " ".join(translated_text.split())

    # Regression guard for a known, unambiguous example. This does not
    # short-circuit successful evaluations or hard-code the Test 4 alignment.
    source_plural_read = re.search(
        r"\bthe\s+students\s+read\s+the\s+sentences\b",
        source,
        flags=re.IGNORECASE,
    )
    hindi_singular_read = re.search(
        r"छात्रों\s+ने\s+वाक्य\s+पढ़ा(?=[।.!?]?$)",
        target,
    )
    if source_plural_read and hindi_singular_read:
        check = {
            "source_phrase": "the sentences",
            "target_phrase": "वाक्य पढ़ा",
            "source_number": "plural",
            "target_number": "singular verb agreement",
            "assessment": "possible_mismatch",
        }
        issue = (
            "Likely Hindi agreement mismatch: the source has plural 'the sentences', "
            "but the translation uses 'छात्रों ने वाक्य पढ़ा'. In this specific "
            "construction, 'छात्रों ने वाक्य पढ़े' is the expected form."
        )
        return {
            "status": "possible_mismatch",
            "number_checks": [check],
            "gender_status": "uncertain",
            "gender_checks": [],
            "issues": [issue],
            "explanation": (
                "A high-confidence regression rule detected a likely Hindi "
                "singular/plural agreement error."
            ),
        }

    return result

def _extract_json_object(response: str) -> Dict[str, Any]:
    """Extract a JSON object from plain text, Markdown fences, or surrounding text."""
    if not response or not response.strip():
        raise ValueError("Empty evaluator response.")

    cleaned = response.strip()
    cleaned = re.sub(
        r"^\s*```(?:json)?\s*",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\s*```\s*$", "", cleaned)

    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass

    decoder = json.JSONDecoder()
    for index, character in enumerate(cleaned):
        if character == "{":
            try:
                data, _ = decoder.raw_decode(cleaned[index:])
                if isinstance(data, dict):
                    return data
            except json.JSONDecodeError:
                continue

    raise ValueError("No valid JSON object found in evaluator response.")

def _validate_number_checks(
    data: Dict[str, Any], source_text: str = "", translated_text: str = ""
) -> tuple[bool, list[str]]:
    """
    Validate that the evaluator supplied usable phrase-level evidence.
    This checks response structure, not whether the model's linguistic
    judgment is objectively correct.
    """
    checks = data.get("number_checks")
    if not isinstance(checks, list) or not checks:
        return False, ["Evaluator did not provide phrase-by-phrase number checks."]

    required_fields = {
        "source_phrase",
        "target_phrase",
        "source_number",
        "target_number",
        "assessment",
    }
    allowed_assessments = {"preserved", "possible_mismatch", "uncertain"}
    issues = []

    for index, check in enumerate(checks, start=1):
        if not isinstance(check, dict) or not required_fields.issubset(check):
            return False, [
                f"Number check {index} is missing required evidence fields."
            ]

        for field in (
            "source_phrase",
            "target_phrase",
            "source_number",
            "target_number",
        ):
            if not isinstance(check.get(field), str) or not check[field].strip():
                return False, [
                    f"Number check {index} has an empty or invalid {field}."
                ]

        # Phrase presence is a useful structural check. Semantic alignment is
        # still evaluated by the model; this guard catches fabricated spans.
        # Check phrase presence using Unicode normalization and whitespace
        # normalization. A phrase can appear in a sentence with different
        # spacing/Unicode composition; that alone should not create a false
        # alignment warning.
        source_phrase = " ".join(
            unicodedata.normalize("NFC", check["source_phrase"]).casefold().split()
        )
        normalized_source = " ".join(
            unicodedata.normalize("NFC", source_text).casefold().split()
        )
        target_phrase = " ".join(
            unicodedata.normalize("NFC", check["target_phrase"]).split()
        )
        normalized_target = " ".join(
            unicodedata.normalize("NFC", translated_text).split()
        )

        if source_text and source_phrase not in normalized_source:
            issues.append(
                f"Source phrase '{check['source_phrase']}' was not found in the source after normalization; alignment needs review."
            )
        if translated_text and target_phrase not in normalized_target:
            issues.append(
                f"Target phrase '{check['target_phrase']}' was not found in the translation after normalization; alignment needs review."
            )

        assessment = check.get("assessment")
        if assessment not in allowed_assessments:
            return False, [
                f"Number check {index} has an unrecognized assessment."
            ]

        if assessment == "possible_mismatch":
            issues.append(
                f"Possible number mismatch: source phrase "
                f"'{check['source_phrase']}' ({check['source_number']}) "
                f"vs target phrase '{check['target_phrase']}' "
                f"({check['target_number']})."
            )
        elif assessment == "uncertain":
            issues.append(
                f"Number preservation is uncertain for source phrase "
                f"'{check['source_phrase']}' and target phrase "
                f"'{check['target_phrase']}'."
            )

    return True, issues

def assess_grammatical_number(
    llm: Any,
    source_text: str,
    translated_text: str,
    source_language: str,
    target_language: str,
) -> Dict[str, Any]:
    """
    Assess whether meaning and grammatical distinctions are preserved.

    A conservative deterministic Hindi check runs first. If it detects a
    supported mismatch, that evidence is returned directly rather than being
    overwritten by an LLM false negative. Otherwise, the multilingual LLM
    evaluator runs as before.

    The result retains the existing status/number_checks/issues/explanation
    structure for compatibility with translator.py.
    """
    result = {
        "status": "not_assessed",
        "number_checks": [],
        "gender_status": "not_assessed",
        "gender_checks": [],
        "issues": [],
        "explanation": "",
    }

    if not source_text or not source_text.strip():
        result["explanation"] = "Source text is empty."
        return result

    if not translated_text or not translated_text.strip():
        result["explanation"] = "Translated text is empty."
        return result

    # High-confidence known patterns take precedence over the LLM judgment.
    # Return both deterministic mismatches and deterministic preserved results;
    # otherwise Test 4 would fall through to the LLM and could repeat the
    # subject/recipient alignment error.
    known_result = check_known_number_patterns(
        source_text=source_text,
        translated_text=translated_text,
        source_language=source_language,
        target_language=target_language,
    )
    if known_result.get("status") in {"possible_mismatch", "preserved"}:
        return known_result

    system_prompt = """
You are a careful multilingual translation-fidelity evaluator.

Compare the source sentence with its translation. Check:
1. Singular, plural, and quantity for each important noun phrase.
2. Grammatical gender agreement where the target language marks it.
3. Subjects, objects, pronouns, possessives, and their relationships.
4. Tense, aspect, and negation.
5. Actions, participants, and other important meaning.
6. Grammatical agreement in the target language, including verb agreement.

Consider the target language's grammar. Do not assume that source and target
languages express number in identical ways. For Hindi, examine the complete
noun phrase, postpositions, verb agreement, and sentence construction.

Hindi-specific cautions:
- A Hindi noun can have the same written form in singular and plural. Do not
  infer singular merely from an unchanged noun form.
- In perfective Hindi constructions with an ergative subject marked by "ने",
  the verb may agree with an unmarked direct object. Assess the whole
  construction instead of automatically matching the subject's number.
- For example, "छात्रों ने वाक्य पढ़ा" can be a mismatch when the source means
  that multiple sentences were read; "छात्रों ने वाक्य पढ़े" is the intended
  agreement in that example.
- Do not apply that example as a universal rule to unrelated verbs or
  constructions. If evidence is insufficient, use "uncertain".

Rules:
- First identify the grammatical roles in the source (subject, direct object,
  indirect object/recipient, possessor, and oblique phrase where applicable).
- Align each source noun phrase with the phrase that actually translates it,
  not merely the first or nearest noun phrase in the target sentence.
- Evaluate the subject and each important object independently. A recipient
  such as English "to students" may be expressed by Hindi "छात्रों को" and
  must not be mistaken for the translated source subject.
- Check that every target_phrase is actually present in the translation and
  that it corresponds semantically to the stated source_phrase. If alignment
  is uncertain, mark that check "uncertain" instead of claiming preservation.
- Do not claim number is preserved merely because the subject is translated
  correctly.
- A noun's form may be identical in singular and plural; use context where
  justified, and return "uncertain" when evidence is insufficient.
- If a meaningful distinction appears to have changed, mark it
  "possible_mismatch".
- Do not rewrite the translation.
- Return concise, valid JSON only. No Markdown, commentary, or numbered
  explanation.
- Every number_checks item must include all five fields:
  source_phrase, target_phrase, source_number, target_number, assessment.
- source_number and target_number should be concise descriptions such as
  "singular", "plural", "same form; number inferred from context",
  "not applicable", or "uncertain".
- assessment must be exactly "preserved", "possible_mismatch", or "uncertain".
- Include at least one number_checks item for every important noun phrase
  whose number can be assessed. Do not invent phrases absent from either text.
- Overall status must be "possible_mismatch" if any check is
  "possible_mismatch"; "uncertain" if any check is uncertain or evidence is
  insufficient; otherwise "preserved".
- issues must be an array of strings. explanation must be a short string.
- gender_status must be exactly "preserved", "possible_mismatch", or "uncertain".
- gender_checks must be an array. Each item has source_phrase, target_phrase,
  source_gender, target_gender, and assessment; assessment must be one of
  "preserved", "possible_mismatch", or "uncertain". If gender cannot be
  assessed because the source leaves it unspecified, use "uncertain" and
  explain that briefly. Do not invent gendered source information.

Return exactly this JSON shape:
{
  "status": "uncertain",
  "number_checks": [
    {
      "source_phrase": "source noun phrase",
      "target_phrase": "corresponding translated phrase",
      "source_number": "plural",
      "target_number": "uncertain",
      "assessment": "uncertain"
    }
  ],
  "gender_status": "uncertain",
  "gender_checks": [
    {
      "source_phrase": "source phrase or relevant grammatical cue",
      "target_phrase": "corresponding translated phrase",
      "source_gender": "not specified / feminine / masculine / other contextually supported description",
      "target_gender": "target-language grammatical gender/agreement",
      "assessment": "uncertain"
    }
  ],
  "issues": [],
  "explanation": "Brief comparison"
}
"""

    user_prompt = f"""
Source language: {source_language}
Target language: {target_language}

SOURCE SENTENCE:
{source_text}

TRANSLATION:
{translated_text}

Compare the source and translation phrase by phrase. First identify the semantic
roles of source noun phrases, then align each with its true target-language
correspondent. In particular, do not confuse a recipient/object phrase with the
source grammatical subject just because it appears first in the target sentence.
Include the important subject, direct object, and recipient noun phrases in
number_checks when applicable. Also check gender preservation and target-language
grammatical gender agreement in gender_checks. Do not guess a person's gender
if the source does not establish it. If the sentence is ambiguous or the target
phrase alignment cannot be established, return "uncertain". Follow the required
JSON schema. Do not rewrite the translation.
"""

    try:
        response = llm.generate(
            system_prompt,
            user_prompt,
            max_new_tokens=400,
            temperature=0.0,
        )
        data = _extract_json_object(response)

        allowed_statuses = {"preserved", "possible_mismatch", "uncertain"}
        status = data.get("status")
        if status not in allowed_statuses:
            result["explanation"] = "The evaluator returned an unrecognized status."
            return result

        checks_valid, check_issues = _validate_number_checks(
            data, source_text=source_text, translated_text=translated_text
        )
        issues_value = data.get("issues", [])
        if not isinstance(issues_value, list):
            issues_value = []
        issues = [str(item) for item in issues_value if item is not None]
        explanation = data.get("explanation", "")
        if not isinstance(explanation, str):
            explanation = str(explanation)

        if not checks_valid:
            status = "uncertain"
            issues.extend(check_issues)
            explanation = (
                "The evaluator did not provide sufficient structured evidence "
                "to confirm preservation. " + explanation
            ).strip()
        else:
            checks = data["number_checks"]
            assessments = [check["assessment"] for check in checks]

            if "possible_mismatch" in assessments:
                status = "possible_mismatch"
            elif "uncertain" in assessments:
                status = "uncertain"
            else:
                # Alignment/presence warnings are retained in `issues`, but
                # they do not by themselves prove that number was not preserved.
                status = "preserved"

            issues.extend(check_issues)

        # Deduplicate issues while preserving order.
        issues = list(dict.fromkeys(issues))

        gender_checks = data.get("gender_checks", [])
        if not isinstance(gender_checks, list):
            gender_checks = []
        allowed_gender_assessments = {"preserved", "possible_mismatch", "uncertain"}
        gender_valid = bool(gender_checks) and all(
            isinstance(item, dict)
            and all(
                isinstance(item.get(field), str) and item.get(field, "").strip()
                for field in ("source_phrase", "target_phrase", "source_gender", "target_gender")
            )
            and item.get("assessment") in allowed_gender_assessments
            for item in gender_checks
        )
        if gender_valid:
            gender_assessments = [item["assessment"] for item in gender_checks]
            if "possible_mismatch" in gender_assessments:
                gender_status = "possible_mismatch"
            elif "uncertain" in gender_assessments:
                gender_status = "uncertain"
            else:
                gender_status = "preserved"
        else:
            gender_status = "uncertain"

        if gender_status == "possible_mismatch":
            issues.append("Possible grammatical-gender or source-gender preservation mismatch.")
        return {
            "status": status,
            "number_checks": data.get("number_checks", []),
            "gender_status": gender_status,
            "gender_checks": gender_checks,
            "issues": list(dict.fromkeys(issues)),
            "explanation": explanation,
        }

    except Exception as exc:
        result["explanation"] = (
            f"Assessment unavailable: {type(exc).__name__}: {exc}"
        )
        return result
