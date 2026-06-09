from functools import lru_cache
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+asyncpg://idp_user:idp_password@postgres:5432/idp_db"
    redis_url: str = "redis://redis:6379/0"
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None
    llm_model: str = "gpt-4o"
    llm_max_retries: int = 3
    confidence_threshold: float = 0.85
    presidio_confidence_threshold: float = 0.5
    debug: bool = False
    log_level: str = "INFO"
    upload_dir: str = "/tmp/uploads"
    layoutlmv3_enabled: bool = False

    class Config:
        env_file = ".env"
        extra = "ignore"


@lru_cache
def get_settings() -> Settings:
    return Settings()
