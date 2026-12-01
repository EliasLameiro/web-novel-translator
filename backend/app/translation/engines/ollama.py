from typing import Any

import httpx

from app.config import settings
from app.translation.engines.base import (
    EngineBadResponse,
    EngineUnavailable,
    TranslationEngine,
    parse_json_loose,
)

REQUEST_TIMEOUT = httpx.Timeout(connect=10, read=600, write=60, pool=10)


def list_ollama_models(base_url: str | None = None) -> list[str]:
    response = httpx.get(f"{(base_url or settings.ollama_url).rstrip('/')}/api/tags", timeout=5)
    response.raise_for_status()
    return sorted(model["name"] for model in response.json().get("models", []))


class OllamaEngine(TranslationEngine):
    @property
    def url(self) -> str:
        return (self.base_url or settings.ollama_url).rstrip("/")

    def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        body = {
            "model": self.model,
            "stream": False,
            "think": False,
            "format": schema,
            "keep_alive": "10m",
            "options": {
                "temperature": float(self.options.get("temperature", 0.3)),
                "num_ctx": int(self.options.get("num_ctx", 8192)),
            },
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        try:
            response = httpx.post(f"{self.url}/api/chat", json=body, timeout=REQUEST_TIMEOUT)
        except httpx.HTTPError as exc:
            raise EngineUnavailable(f"No se puede conectar con Ollama en {self.url}: {exc}") from exc
        if response.status_code == 404:
            raise EngineUnavailable(f"Ollama no tiene el modelo '{self.model}'. Descárgalo con: ollama pull {self.model}")
        if response.status_code >= 500:
            raise EngineUnavailable(f"Ollama devolvió un error {response.status_code}: {response.text[:300]}")
        if response.status_code != 200:
            raise EngineBadResponse(f"Ollama devolvió {response.status_code}: {response.text[:300]}")
        return parse_json_loose(response.json().get("message", {}).get("content", ""))

    def health(self) -> dict[str, Any]:
        try:
            models = list_ollama_models(self.base_url)
        except (httpx.HTTPError, ValueError) as exc:
            return {"ok": False, "detail": f"Ollama no responde en {self.url}: {exc}"}
        if self.model not in models:
            return {"ok": False, "detail": f"Falta el modelo '{self.model}'. Ejecuta: ollama pull {self.model}"}
        return {"ok": True, "detail": f"Ollama listo con {self.model}"}
