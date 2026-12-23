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
    kafka_topic: str = "campus.events"

    # Login tokens. Every service checks them with the same secret and audience.
    jwt_secret: SecretStr
    jwt_algorithm: str = "HS256"
    jwt_audience: str = "uniflow"
    admin_role: str = "admin"
    # A new role also takes effect only once the old token has expired.
    token_minutes: int = 60


settings = Settings()
