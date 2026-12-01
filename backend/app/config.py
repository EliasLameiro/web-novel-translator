from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    data_dir: Path = Path("data")
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "gemma3:12b"
    # Solo tests: permite URLs de red local.
    allow_private_sources: bool = False
    # Solo tests: sin hilos de cola.
    disable_workers: bool = False
    max_upload_mb: int = 50

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.data_dir / 'app.db'}"


settings = Settings()
settings.data_dir.mkdir(parents=True, exist_ok=True)
