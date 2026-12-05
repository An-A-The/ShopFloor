from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str = "incident-corrective-action-service"
    database_url: str = (
        "postgresql+asyncpg://incident_user:incident_pass@localhost:5432/incident_db"
    )
    rabbitmq_url: str = "amqp://sf_rabbit:sf_rabbit_pass@rabbitmq:5672/"
    log_level: str = "INFO"
    port: int = 8004


settings = Settings()
