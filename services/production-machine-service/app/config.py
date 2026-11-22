from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str = "production-machine-service"
    database_url: str = (
        "postgresql+asyncpg://production_user:prod_pass@localhost:5432/production_db"
    )
    rabbitmq_url: str = "amqp://fp_rabbit:fp_rabbit_pass@rabbitmq:5672/"
    log_level: str = "INFO"
    port: int = 8001


settings = Settings()
