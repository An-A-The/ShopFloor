from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str = "auth-service"
    database_url: str = "postgresql+asyncpg://auth_user:auth_pass@localhost:5432/auth_db"
    log_level: str = "INFO"
    port: int = 8006

    jwt_secret_key: str = "changeme-set-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 30

    # Bootstrap: if set and no admin exists, create one on startup
    admin_email: str = ""
    admin_initial_password: str = ""


settings = Settings()
