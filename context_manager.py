
from dataclasses import dataclass


MAX_SENTENCE_CONTEXT_CHARS = 300
MAX_LABEL_CHARS = 150


def _truncate(value: str, limit: int) -> str:
    value = (value or "").strip()
    if len(value) <= limit:
        return value
    return value[:limit].rstrip() + "..."


@dataclass
class TranslationContext:
    previous_sentence: str = ""
    next_sentence: str = ""
    paragraph: str = ""
    document_title: str = ""
    section_heading: str = ""
    speaker: str = ""
    dialogue_history: str = ""
    domain_description: str = ""
    target_audience: str = ""
    preferred_style: str = ""

    def is_empty(self) -> bool:
        return not any(
            str(value or "").strip()
            for value in self.__dict__.values()
        )

    def to_prompt_block(self) -> str:
        if self.is_empty():
            return ""

        lines = ["Relevant translation context:"]

        sentence_fields = {
            "Previous sentence": self.previous_sentence,
            "Next sentence": self.next_sentence,
            "Paragraph": self.paragraph,
            "Dialogue history": self.dialogue_history,
        }

        label_fields = {
            "Document title": self.document_title,
            "Section heading": self.section_heading,
            "Speaker": self.speaker,
            "Domain description": self.domain_description,
            "Target audience": self.target_audience,
            "Preferred style": self.preferred_style,
        }

        for label, value in sentence_fields.items():
            value = _truncate(
                value, MAX_SENTENCE_CONTEXT_CHARS
            )
            if value:
                lines.append(f"{label}: {value}")

        for label, value in label_fields.items():
            value = _truncate(value, MAX_LABEL_CHARS)
            if value:
                lines.append(f"{label}: {value}")

        return "\n".join(lines)
