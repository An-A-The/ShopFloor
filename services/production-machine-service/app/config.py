from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str = "production-machine-service"
    database_url: str = (
        "postgresql+asyncpg://production_user:prod_pass@localhost:5432/production_db"
    )
    rabbitmq_url: str = "amqp://sf_rabbit:sf_rabbit_pass@rabbitmq:5672/"
    redis_url: str | None = None
    log_level: str = "INFO"
    port: int = 8001
    grpc_port: int = 50051


settings = Settings()
