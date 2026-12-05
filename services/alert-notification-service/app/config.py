from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str = "alert-notification-service"
    database_url: str = (
        "postgresql+asyncpg://alert_user:alert_pass@localhost:5432/alerts_db"
    )
    rabbitmq_url: str = "amqp://sf_rabbit:sf_rabbit_pass@rabbitmq:5672/"
    log_level: str = "INFO"
    port: int = 8005
    # HTTP client timeout for outbound webhook delivery
    webhook_timeout_seconds: float = 10.0


settings = Settings()
