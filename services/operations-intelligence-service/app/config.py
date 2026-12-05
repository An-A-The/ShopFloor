from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str = "operations-intelligence-service"
    database_url: str = (
        "postgresql+asyncpg://intelligence_user:intel_pass@localhost:5432/intelligence_db"
    )
    rabbitmq_url: str = "amqp://sf_rabbit:sf_rabbit_pass@rabbitmq:5672/"
    production_service_url: str = "http://production-service:8001"
    production_service_grpc_url: str = "production-service:50051"
    redis_url: str | None = None
    log_level: str = "INFO"
    port: int = 8003


settings = Settings()
