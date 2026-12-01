import json
import re
from abc import ABC, abstractmethod
from typing import Any

from app.translation.prompts import (
    TERMS_SCHEMA,
    TRANSLATION_SCHEMA,
    TranslationContext,
    term_messages,
    translation_messages,
)
from app.translation.segmenter import Item

DEFAULT_MAX_CHUNK_TOKENS = 900


class EngineUnavailable(Exception):
    """El motor no responde o está mal configurado."""


class EngineRateLimited(Exception):
    def __init__(self, message: str, retry_after: float = 60) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class EngineBadResponse(Exception):
    """Respuesta del motor no válida."""


def parse_json_loose(text: str) -> dict[str, Any]:
    """Extrae JSON aunque venga entre texto o bloques de código."""
    cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    for candidate in (cleaned, cleaned[cleaned.find("{") : cleaned.rfind("}") + 1]):
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise EngineBadResponse("La respuesta del modelo no es JSON válido")


class TranslationEngine(ABC):
    def __init__(
        self,
        name: str,
        model: str,
        base_url: str | None = None,
        api_key: str | None = None,
        options: dict[str, Any] | None = None,
    ) -> None:
        self.name = name
        self.model = model
        self.base_url = base_url
        self.api_key = api_key
        self.options = options or {}

    @property
    def max_chunk_tokens(self) -> int:
        return int(self.options.get("max_chunk_tokens", DEFAULT_MAX_CHUNK_TOKENS))

    @abstractmethod
    def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        """Envía el mensaje y devuelve el JSON de la respuesta."""

    @abstractmethod
    def health(self) -> dict[str, Any]:
        """Devuelve `{"ok": bool, "detail": str}` sin lanzar excepciones."""

    def translate(self, items: list[Item], context: TranslationContext) -> dict[int, str]:
        system, user = translation_messages(items, context)
        data = self.complete_json(system, user, TRANSLATION_SCHEMA)
        entries = data.get("translations")
        if not isinstance(entries, list):
            raise EngineBadResponse("Falta la lista de traducciones")
        result: dict[int, str] = {}
        for entry in entries:
            if isinstance(entry, dict) and isinstance(entry.get("id"), int) and isinstance(entry.get("text"), str):
                result[entry["id"]] = entry["text"].strip()
        return result

    def extract_terms(self, text: str, existing: list[str], source_lang: str, target_lang: str) -> list[dict[str, str]]:
        system, user = term_messages(text, existing, source_lang, target_lang)
        terms = self.complete_json(system, user, TERMS_SCHEMA).get("terms")
        if not isinstance(terms, list):
            raise EngineBadResponse("Falta la lista de términos")
        return [term for term in terms if isinstance(term, dict)]
