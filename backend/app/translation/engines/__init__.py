from app.models import EngineProfile
from app.security import decrypt
from app.translation.engines.base import TranslationEngine
from app.translation.engines.gemini import GeminiEngine
from app.translation.engines.ollama import OllamaEngine
from app.translation.engines.openai_compatible import OpenAICompatibleEngine

ENGINE_KINDS: dict[str, type[TranslationEngine]] = {
    "ollama": OllamaEngine,
    "gemini": GeminiEngine,
    "openai_compatible": OpenAICompatibleEngine,
}


def build_engine(profile: EngineProfile) -> TranslationEngine:
    api_key = decrypt(profile.api_key_encrypted) if profile.api_key_encrypted else None
    return ENGINE_KINDS[profile.kind](
        name=profile.name,
        model=profile.model,
        base_url=profile.base_url,
        api_key=api_key,
        options=profile.options or {},
    )
