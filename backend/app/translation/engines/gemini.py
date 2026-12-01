from app.translation.engines.openai_compatible import OpenAICompatibleEngine


class GeminiEngine(OpenAICompatibleEngine):
    default_base_url = "https://generativelanguage.googleapis.com/v1beta/openai"
