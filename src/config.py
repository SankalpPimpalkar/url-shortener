from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_PORT: int = 8000
    MAX_URL_GENERATION_ATTEMPTS: int = 3
    REDIS_QUEUE_SIZE: int = 1_000_000
    
    POSTGRES_URL: str
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str
    POSTGRES_DB: str
    POSTGRES_PORT: int

    REDIS_PASSWORD: str
    REDIS_URL: str

    model_config = SettingsConfigDict(extra="ignore")

CONFIG = Settings()