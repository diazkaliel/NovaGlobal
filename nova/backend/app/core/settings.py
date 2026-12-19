from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    DATABASE_URL: str
    SECRET_KEY: str
    ENVIRONMENT: str = "development"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    BRAVO_WHATSAPP_ALERT_FROM: str = ""
    BRAVO_WHATSAPP_ALERT_TO: str = ""
    WHATSAPP_BRIDGE_SECRET: str = "bravo-local-bridge-dev-secret"
    WHATSAPP_BRIDGE_URL: str = "http://127.0.0.1:8182"
    WHATSAPP_HUMAN_PAUSE_MINUTES: int = 240
    WHATSAPP_ADMIN_PHONES: str = ""
    WHATSAPP_TRAINER_PHONES: str = ""
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_FALLBACK_MODELS: str = "gemini-3.1-flash-lite,gemini-3.5-flash-lite,gemini-flash-lite-latest"
    CORS_ORIGINS: str = ""
    CORS_ORIGIN_REGEX: str = ""


settings = Settings()
