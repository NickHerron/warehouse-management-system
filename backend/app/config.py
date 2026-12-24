from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    database_url: str = "postgresql+psycopg://wms:wms@127.0.0.1:5432/warehouse"
    test_database_url: str = "postgresql+psycopg://wms:wms@127.0.0.1:5432/warehouse_test"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    plant_timezone: str = "America/Chicago"
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"
    seed_on_start: bool = True
    warehouse_name: str = "Northline Components DC"
    warehouse_code: str = "NL-CHI-01"

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
