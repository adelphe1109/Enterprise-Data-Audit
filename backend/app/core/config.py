from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_name: str = "Enterprise Data Audit"
    environment: str = "development"

    # PostgreSQL (métadonnées)
    database_url: str = "postgresql+psycopg://audit:audit@db:5432/audit"

    # Clé Fernet pour chiffrer les credentials de sources externes
    fernet_key: str = ""

    # Stockage fichiers
    storage_root: str = "/data/storage"
    max_upload_mb: int = 200

    # CORS (front en dev)
    cors_origins: list[str] = ["http://localhost:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()