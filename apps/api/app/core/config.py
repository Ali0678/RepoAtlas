from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, PostgresDsn, RedisDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        frozen=True,
    )

    web_origin: AnyHttpUrl = AnyHttpUrl("http://localhost:3000")
    api_origin: AnyHttpUrl = AnyHttpUrl("http://localhost:8000")

    database_url: PostgresDsn = PostgresDsn(
        "postgresql+asyncpg://postgres:postgres@localhost:5432/repoatlas"
    )
    redis_url: RedisDsn = RedisDsn("redis://localhost:6379/0")
    github_client_id: str = ""
    github_client_secret: SecretStr = SecretStr("")

    ollama_url: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:11434")
    embedding_model: Literal["qwen3-embedding:0.6b"] = "qwen3-embedding:0.6b"
