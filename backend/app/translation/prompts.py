import json
from dataclasses import dataclass, field

from app.translation.segmenter import Item

LANGUAGE_NAMES = {
    "auto": "the source language",
    "en": "English",
    "es": "Spanish (neutral, natural literary register)",
    "ko": "Korean",
    "zh": "Chinese",
    "ja": "Japanese",
    "fr": "French",
    "pt": "Portuguese",
    "it": "Italian",
    "de": "German",
    "ru": "Russian",
}

TERM_CATEGORIES = ("character", "place", "skill", "item", "organization", "title", "other")

TRANSLATION_SCHEMA = {
    "type": "object",
    "properties": {
        "translations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"id": {"type": "integer"}, "text": {"type": "string"}},
                "required": ["id", "text"],
            },
        }
    },
    "required": ["translations"],
}

TERMS_SCHEMA = {
    "type": "object",
    "properties": {
        "terms": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "source": {"type": "string"},
                    "target": {"type": "string"},
                    "category": {"type": "string", "enum": list(TERM_CATEGORIES)},
                },
                "required": ["source", "target", "category"],
            },
        }
    },
    "required": ["terms"],
}


@dataclass
class TranslationContext:
    source_lang: str
    target_lang: str
    glossary: list[tuple[str, str]] = field(default_factory=list)
    previous: list[str] = field(default_factory=list)


def language_name(code: str) -> str:
    return LANGUAGE_NAMES.get(code.split("-")[0], code)


def translation_messages(items: list[Item], context: TranslationContext) -> tuple[str, str]:
    source = language_name(context.source_lang)
    target = language_name(context.target_lang)
    system = (
        f"You are a professional literary translator of web novels from {source} into {target}. "
        "Translate faithfully and completely, keeping tone, humor, dialogue style and paragraph boundaries. "
        "Never summarize, censor, explain, add notes, or leave text untranslated. "
        "Transliterate proper names that are not in the glossary into Latin letters. "
        "Always use the glossary translations exactly. "
        'Answer only with JSON: {"translations":[{"id":<same id>,"text":"<translation>"}]}, '
        "with exactly one entry per input id."
    )
    sections: list[str] = []
    if context.glossary:
        lines = "\n".join(f"{source_term} => {target_term}" for source_term, target_term in context.glossary)
        sections.append(f"GLOSSARY:\n{lines}")
    if context.previous:
        lines = "\n".join(context.previous)
        sections.append(f"PREVIOUS TEXT, ALREADY TRANSLATED (context only, do not translate):\n{lines}")
    payload = json.dumps([{"id": item.id, "text": item.text} for item in items], ensure_ascii=False)
    sections.append(f"TRANSLATE THESE PARAGRAPHS:\n{payload}")
    return system, "\n\n".join(sections)


def term_messages(text: str, existing: list[str], source_lang: str, target_lang: str) -> tuple[str, str]:
    system = (
        f"You build translation glossaries for web novels written in {language_name(source_lang)}. "
        "List only proper nouns and recurring invented terms: characters, places, skills, items, "
        "organizations and titles. Exclude common words. "
        f"Copy 'source' exactly as written in the text, without grammatical particles. "
        f"'target' is its best rendering in {language_name(target_lang)}, transliterating names into Latin letters. "
        'Answer only with JSON: {"terms":[{"source":"","target":"","category":""}]}. '
        f"Valid categories: {', '.join(TERM_CATEGORIES)}. If there are none, answer with an empty list."
    )
    known = ", ".join(existing[:300]) or "(none)"
    return system, f"ALREADY KNOWN, DO NOT LIST AGAIN: {known}\n\nTEXT:\n{text}"
