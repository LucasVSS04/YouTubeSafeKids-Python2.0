"""Configuração da aplicação sem credenciais obrigatórias no import."""

from functools import lru_cache
from typing import ClassVar, Dict, Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Credenciais devem vir exclusivamente do ambiente do processo. O arquivo
    # .env legado do repositório não é uma fonte autorizada para tokens/chaves.
    model_config = SettingsConfigDict(case_sensitive=True)

    PROJECT_NAME: str = "YouTube Safe Kids"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"
    YOUTUBE_API_KEY: Optional[str] = None
    PORT: int = 10000
    HOST: str = "0.0.0.0"
    RELOAD: bool = True
    HUGGINGFACE_HUB_TOKEN: Optional[str] = None
    MODEL_PATH: str = "./ModeloToxidade"
    EVIDENCE_EXPORT_ENABLED: bool = False
    EVIDENCE_EXPORT_DIR: str = "artifacts/evidence_exports"
    EVIDENCE_EXPORT_ACCESS_TOKEN: Optional[str] = None
    DEMO_CORPUS_DIR: str = "data/demo_corpus"

    FILTER_WEIGHTS: ClassVar[Dict[str, float]] = {
        "duration": 1.0,
        "engagement": 1.0,
        "age_rating": 1.0,
        "interactivity": 1.0,
        "language": 1.0,
        "toxicity": 1.0,
        "sentiment": 1.0,
        "educational": 1.0,
        "diversity": 1.0,
        "sensitive": 1.0,
    }


@lru_cache()
def get_settings() -> Settings:
    return Settings()
