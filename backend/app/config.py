from typing import Optional

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "StressFree BD Copilot"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api"

    # No fixed fallback secret. Generate a local value for each environment.
    SECRET_KEY: str = ""
    DATABASE_URL: str = "sqlite:///./bd_copilot.db"
    GEMINI_API_KEY: Optional[str] = None
    ENVIRONMENT: str = "development"

    CORS_ORIGINS: str = "http://localhost:8000,http://127.0.0.1:8000"

    SESSION_COOKIE_NAME: str = "bd_session"
    SESSION_COOKIE_SECURE: bool = False
    SESSION_COOKIE_SAMESITE: str = "lax"
    CSRF_COOKIE_NAME: str = "bd_csrf"
    SESSION_IDLE_MINUTES: int = 60
    SESSION_ABSOLUTE_HOURS: int = 12

    LOGIN_MAX_FAILED_ATTEMPTS: int = 5
    LOGIN_LOCKOUT_MINUTES: int = 15
    LOGIN_THROTTLE_ATTEMPTS: int = 20
    LOGIN_THROTTLE_WINDOW_SECONDS: int = 300
    PASSWORD_MIN_LENGTH: int = 12
    INVITATION_EXPIRY_DAYS: int = 7
    DEV_OUTBOX_DIR: str = "dev_outbox"

    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=True,
        extra="ignore",
    )

    @field_validator("SESSION_COOKIE_SAMESITE")
    @classmethod
    def validate_samesite(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"lax", "strict", "none"}:
            raise ValueError("SESSION_COOKIE_SAMESITE must be one of: lax, strict, none")
        return normalized

    @model_validator(mode="after")
    def validate_security_settings(self):
        origins = [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]
        if "*" in origins:
            raise ValueError("CORS_ORIGINS must contain explicit origins, not '*'.")
        if self.SESSION_COOKIE_SAMESITE == "none" and not self.SESSION_COOKIE_SECURE:
            raise ValueError("SESSION_COOKIE_SECURE must be true when SameSite=None.")
        if self.ENVIRONMENT.lower() == "production" and not self.SESSION_COOKIE_SECURE:
            raise ValueError("SESSION_COOKIE_SECURE must be true in production.")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def cookie_samesite(self) -> str:
        return self.SESSION_COOKIE_SAMESITE


settings = Settings()
