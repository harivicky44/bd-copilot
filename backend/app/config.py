from urllib.parse import urlsplit

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "StressFree BD Copilot"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api"

    # No fixed fallback secret. Generate a local value for each environment.
    SECRET_KEY: str = ""
    DATABASE_URL: str = "sqlite:///./bd_copilot.db"
    ENVIRONMENT: str = "development"

    # Workspace AI credentials are encrypted with this environment key ring.
    # Format: ``version:base64-32-byte-key`` entries, comma/newline separated.
    # There is deliberately no fallback key.
    AI_CREDENTIAL_ENCRYPTION_KEYS: str = ""
    AI_CREDENTIAL_ENCRYPTION_ACTIVE_KEY_VERSION: int = 1

    # LinkedIn self-service OpenID Connect only. The client secret and callback
    # configuration are deployment-level values and are never stored in the
    # workspace database or returned to the browser.
    LINKEDIN_CLIENT_ID: str = ""
    LINKEDIN_CLIENT_SECRET: str = ""
    LINKEDIN_REDIRECT_URI: str = ""
    # LinkedIn's current web OIDC flow does not advertise PKCE S256. The code
    # path is implemented and can be enabled when LinkedIn grants/supports it
    # for this application. Never enable it if the token endpoint rejects it.
    LINKEDIN_PKCE_ENABLED: bool = False
    # LinkedIn's ID tokens currently omit the OIDC nonce even when sent. A nonce
    # that is present is always verified. Set this to true only for providers
    # that echo the nonce; leaving it false accepts LinkedIn's documented
    # omission while state, client authentication and the server-side
    # transaction remain mandatory.
    LINKEDIN_REQUIRE_ID_TOKEN_NONCE: bool = False

    # Share on LinkedIn is a separate LinkedIn product. The application cannot
    # query the Developer Portal for product activation, so the operator must
    # explicitly enable this only after the product and w_member_social are
    # actually provisioned. Default remains disabled.
    LINKEDIN_SHARE_PRODUCT_ENABLED: bool = False
    # The official Share page points to OIDC for the Person URN but does not
    # explicitly state that the pairwise OIDC ``sub`` is the Person ID. Keep
    # publishing disabled until an operator confirms and live-tests that
    # mapping for this application, then explicitly enables this flag. Never
    # derive a Person URN from a frontend-supplied value.
    LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID: bool = False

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

    @field_validator(
        "LINKEDIN_CLIENT_ID",
        "LINKEDIN_CLIENT_SECRET",
        "LINKEDIN_REDIRECT_URI",
    )
    @classmethod
    def strip_linkedin_values(cls, value: str) -> str:
        return str(value or "").strip()

    @model_validator(mode="after")
    def validate_security_settings(self):
        origins = [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]
        if "*" in origins:
            raise ValueError("CORS_ORIGINS must contain explicit origins, not '*'.")
        if self.SESSION_COOKIE_SAMESITE == "none" and not self.SESSION_COOKIE_SECURE:
            raise ValueError("SESSION_COOKIE_SECURE must be true when SameSite=None.")
        if self.ENVIRONMENT.lower() == "production" and not self.SESSION_COOKIE_SECURE:
            raise ValueError("SESSION_COOKIE_SECURE must be true in production.")

        linkedin_values = (
            self.LINKEDIN_CLIENT_ID,
            self.LINKEDIN_CLIENT_SECRET,
            self.LINKEDIN_REDIRECT_URI,
        )
        if any(linkedin_values) and not all(linkedin_values):
            raise ValueError(
                "LinkedIn OIDC requires LINKEDIN_CLIENT_ID, "
                "LINKEDIN_CLIENT_SECRET and LINKEDIN_REDIRECT_URI together."
            )
        if all(linkedin_values):
            if len(self.LINKEDIN_CLIENT_ID) > 255:
                raise ValueError("LINKEDIN_CLIENT_ID is too long.")
            if len(self.LINKEDIN_CLIENT_SECRET) > 4096:
                raise ValueError("LINKEDIN_CLIENT_SECRET is too long.")
            parsed = urlsplit(self.LINKEDIN_REDIRECT_URI)
            if (
                not parsed.scheme
                or not parsed.netloc
                or parsed.username
                or parsed.password
                or parsed.fragment
            ):
                raise ValueError(
                    "LINKEDIN_REDIRECT_URI must be an absolute HTTP(S) URL without "
                    "credentials or a fragment."
                )
            if parsed.scheme.lower() != "https":
                local_http = (
                    self.ENVIRONMENT.lower() in {"development", "test", "local"}
                    and parsed.scheme.lower() == "http"
                    and (parsed.hostname or "").lower() in {"localhost", "127.0.0.1", "::1"}
                )
                if not local_http:
                    raise ValueError(
                        "LINKEDIN_REDIRECT_URI must use HTTPS outside local development."
                    )
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def cookie_samesite(self) -> str:
        return self.SESSION_COOKIE_SAMESITE

    @property
    def linkedin_oauth_configured(self) -> bool:
        return bool(
            self.LINKEDIN_CLIENT_ID
            and self.LINKEDIN_CLIENT_SECRET
            and self.LINKEDIN_REDIRECT_URI
        )


settings = Settings()
