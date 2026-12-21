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
    # Follows Tesnim's draft (docs/architecture/kafka_integration.md on the Tesnim branch).
    kafka_topic: str = "campus.events"

    # Login tokens. A placeholder format until Islem's Auth service decides it.
    jwt_secret: SecretStr
    jwt_algorithm: str = "HS256"
    jwt_audience: str = "uniflow"
    admin_role: str = "admin"

    # How long a loan lasts before it is due back.
    loan_days: int = 7


settings = Settings()
