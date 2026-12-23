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
    # What Booking announces. Follows Tesnim's draft (docs/architecture/kafka_integration.md).
    kafka_topic: str = "campus.events"
    # Where the Event service asks for a room. Name from the design document, to confirm with Tesnim.
    kafka_commands_topic: str = "booking-commands"
    kafka_commands_dlq_topic: str = "booking-commands.dlq"
    kafka_group_id: str = "booking-service-group"

    # Login tokens, made by the Auth service.
    jwt_secret: SecretStr
    jwt_algorithm: str = "HS256"
    jwt_audience: str = "uniflow"
    admin_role: str = "admin"

    max_booking_hours: int = 12


settings = Settings()
