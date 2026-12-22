from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MS_")

    database_url: str = "postgresql+psycopg://morpho:morpho@localhost:5432/morphosearch"
    storage_dir: Path = Path("/app/storage")
    data_dir: Path = Path("/app/data")
    results_dir: Path = Path("/app/evaluation")
    max_file_mb: int = 20
    max_request_mb: int = 100
    masha_password: str = ""
    alisa_password: str = ""
    dasha_password: str = ""
    seed_demo_on_start: bool = True
    log_level: str = "INFO"

    @property
    def max_file_bytes(self) -> int:
        return self.max_file_mb * 1024 * 1024

    @property
    def max_request_bytes(self) -> int:
        return self.max_request_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
