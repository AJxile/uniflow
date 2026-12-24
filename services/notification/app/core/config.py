from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    DATABASE_URL:str
    KAFKA_BOOTSTRAP_SERVERS: str
    KAFKA_EVENTS_TOPIC: str
    KAFKA_CONSUMER_GROUP: str = "notification-service-group"

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()