from typing import Any

import httpx

from app.translation.engines.base import (
    EngineBadResponse,
    EngineRateLimited,
    EngineUnavailable,
    TranslationEngine,
    parse_json_loose,
)

REQUEST_TIMEOUT = httpx.Timeout(connect=15, read=300, write=60, pool=10)
DEFAULT_RETRY_AFTER = 120


class OpenAICompatibleEngine(TranslationEngine):
    """Cualquier API con `/chat/completions`: OpenRouter, DeepSeek, OpenAI..."""

    default_base_url: str | None = "https://openrouter.ai/api/v1"

    @property
    def url(self) -> str:
        url = self.base_url or self.default_base_url
        if not url:
            raise EngineUnavailable("El perfil no tiene URL base")
        return url.rstrip("/")

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self.model,
            "temperature": float(self.options.get("temperature", 0.3)),
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if self.options.get("json_mode", True):
            body["response_format"] = {"type": "json_object"}
        try:
            response = httpx.post(f"{self.url}/chat/completions", json=body, headers=self.headers, timeout=REQUEST_TIMEOUT)
        except httpx.HTTPError as exc:
            raise EngineUnavailable(f"No se puede conectar con {self.name}: {exc}") from exc
        if response.status_code == 429:
            raise EngineRateLimited(f"{self.name} ha alcanzado su límite de uso", self._retry_after(response))
        if response.status_code in (401, 403) or response.status_code >= 500:
            raise EngineUnavailable(f"{self.name} devolvió {response.status_code}: {response.text[:300]}")
        if response.status_code != 200:
            raise EngineBadResponse(f"{self.name} devolvió {response.status_code}: {response.text[:300]}")
        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise EngineBadResponse(f"Respuesta inesperada de {self.name}") from exc
        return parse_json_loose(content or "")

    @staticmethod
    def _retry_after(response: httpx.Response) -> float:
        try:
            return max(float(response.headers.get("retry-after", DEFAULT_RETRY_AFTER)), 1)
        except ValueError:
            return DEFAULT_RETRY_AFTER

    def health(self) -> dict[str, Any]:
        if not self.api_key:
            return {"ok": False, "detail": "Falta la API key"}
        try:
            response = httpx.get(f"{self.url}/models", headers=self.headers, timeout=10)
        except (httpx.HTTPError, EngineUnavailable) as exc:
            return {"ok": False, "detail": f"Sin conexión: {exc}"}
        if response.status_code != 200:
            return {"ok": False, "detail": f"Respuesta {response.status_code}: {response.text[:200]}"}
        return {"ok": True, "detail": f"{self.name} responde"}
