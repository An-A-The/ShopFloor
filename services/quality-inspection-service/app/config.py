from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str = "quality-inspection-service"
    database_url: str = (
        "postgresql+asyncpg://quality_user:quality_pass@localhost:5432/quality_db"
    )
    rabbitmq_url: str = "amqp://fp_rabbit:fp_rabbit_pass@rabbitmq:5672/"
    log_level: str = "INFO"
    port: int = 8002


settings = Settings()
