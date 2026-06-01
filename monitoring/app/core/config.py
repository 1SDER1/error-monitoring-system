from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

class Settings(BaseSettings):
    """
    Конфигурация приложения на основе переменных окружения.
    
    Получает параметры из системного окружения или .env файла (используется
    веб-сервисом и Celery, параметры совпадают с docker-compose.yaml).
    """
    postgres_user: str = Field(default="postgres", alias="POSTGRES_USER")
    postgres_password: str = Field(default="postgres", alias="POSTGRES_PASSWORD")
    postgres_db: str = Field(default="error_monitoring", alias="POSTGRES_DB")
    postgres_host: str = Field(default="db")
    postgres_port: int = Field(default=5432)

    @property
    def database_url(self) -> str:
        """Сборка DSN для асинхронного драйвера asyncpg."""
        return f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

settings = Settings()
