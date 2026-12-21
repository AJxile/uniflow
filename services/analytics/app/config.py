"""Settings, read from environment variables set in docker-compose.yml."""

from pydantic import SecretStr
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    db_host: str
    db_port: int = 5432
    db_name: str
    db_user: str
    db_password: SecretStr

    kafka_bootstrap_servers: str = "kafka:9092"
    kafka_group_id: str = "analytics-service-group"
    # Comma-separated. The names follow Tesnim's draft
    # (docs/architecture/kafka_integration.md on the Tesnim branch).
    kafka_topics: str = "campus.events"
    kafka_dlq_topic: str = "campus.events.analytics.dlq"

    @property
    def topics(self) -> list[str]:
        return [topic.strip() for topic in self.kafka_topics.split(",") if topic.strip()]


settings = Settings()
