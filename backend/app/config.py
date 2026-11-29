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

    # Database pool/timeout settings are used only for non-SQLite engines.
    DATABASE_POOL_SIZE: int = 5
    DATABASE_MAX_OVERFLOW: int = 10
    DATABASE_POOL_TIMEOUT_SECONDS: int = 30
    DATABASE_POOL_RECYCLE_SECONDS: int = 1800
    DATABASE_CONNECT_TIMEOUT_SECONDS: int = 10

    # SQLite is supported for local development and controlled single-server
    # use. WAL/busy-timeout reduce lock contention but do not make SQLite a
    # multi-worker production database.
    SQLITE_WAL_ENABLED: bool = True
    SQLITE_BUSY_TIMEOUT_MS: int = 5000
    ALLOW_SQLITE_PRODUCTION: bool = False
    WEB_CONCURRENCY: int = 1
    HOST: str = "127.0.0.1"
    PORT: int = 8000

    # Request security. Hosts and proxy addresses are explicit; forwarded
    # headers are only acted on by the production launcher when the peer is
    # listed in TRUSTED_PROXY_IPS.
    TRUSTED_HOSTS: str = "localhost,127.0.0.1,testserver"
    TRUSTED_PROXY_IPS: str = ""
    SECURITY_HEADERS_ENABLED: bool = True
    HSTS_ENABLED: bool = True
    HSTS_MAX_AGE_SECONDS: int = 31536000
    # The frontend currently uses inline event handlers and inline styles, so
    # script/style 'unsafe-inline' is required until a separate frontend
    # refactor removes them. 'unsafe-eval' is never allowed. Google Fonts is
    # loaded by frontend/css/global.css and must be explicitly permitted.
    CSP_POLICY: str = (
        "default-src 'self'; base-uri 'self'; object-src 'none'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "img-src 'self' data: https:; "
        "font-src 'self' data: https://fonts.gstatic.com; "
        "connect-src 'self'; frame-ancestors 'none'; form-action 'self'"
    )
    PERMISSIONS_POLICY: str = (
        "camera=(), microphone=(), geolocation=(), payment=(), usb=(), "
        "interest-cohort=()"
    )
    REFERRER_POLICY: str = "strict-origin-when-cross-origin"

    # Structured application logging. JSON is recommended in production;
    # plain text remains the default for local development.
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "plain"

    # Readiness requires the credential key ring in production. Local
    # development may explicitly opt in without blocking CRM-only use.
    READINESS_REQUIRE_ENCRYPTION: bool = False

    # Transactional email. SMTP is the initial provider-neutral transport.
    # Email delivery is opt-in outside development/test; production readiness
    # fails if it is enabled without a complete configuration.
    EMAIL_DELIVERY_ENABLED: bool = False
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_SECURITY: str = "starttls"  # starttls | ssl | none
    SMTP_TIMEOUT_SECONDS: int = 10
    EMAIL_FROM_ADDRESS: str = ""
    EMAIL_FROM_NAME: str = "BD_Copilot"
    PUBLIC_APP_BASE_URL: str = "http://localhost:8000"
    EMAIL_ENCRYPTION_KEYS: str = ""
    EMAIL_ENCRYPTION_ACTIVE_KEY_VERSION: int = 1
    EMAIL_MAX_ATTEMPTS: int = 5
    EMAIL_RETRY_BASE_SECONDS: int = 30
    EMAIL_RETRY_MAX_SECONDS: int = 3600
    EMAIL_BATCH_SIZE: int = 20
    EMAIL_WORKER_POLL_SECONDS: int = 5
    EMAIL_PROCESSING_TIMEOUT_SECONDS: int = 900
    EMAIL_REQUEST_COOLDOWN_SECONDS: int = 60
    EMAIL_VERIFICATION_TTL_MINUTES: int = 1440
    PASSWORD_RESET_TTL_MINUTES: int = 30
    READINESS_REQUIRE_EMAIL: bool = False

    # Backup, restore and disaster-recovery foundation. Backups are always
    # encrypted with a dedicated key ring; no plaintext database is written to
    # the configured destination. Local filesystem storage is for development
    # and isolated testing. Production disaster recovery requires an off-host
    # backend.
    BACKUP_STORAGE_BACKEND: str = "filesystem"  # filesystem | s3
    BACKUP_LOCAL_PATH: str = "backups"
    BACKUP_WORK_DIR: str = ""  # empty -> temporary directory
    BACKUP_ENCRYPTION_KEYS: str = ""
    BACKUP_ENCRYPTION_ACTIVE_KEY_VERSION: int = 1
    BACKUP_CHUNK_SIZE_BYTES: int = 1048576
    BACKUP_LOCK_STALE_SECONDS: int = 86400
    BACKUP_RETENTION_DAYS: int = 0  # 0 disables pruning
    BACKUP_RETENTION_MIN_COUNT: int = 3
    BACKUP_PG_DUMP_PATH: str = ""
    BACKUP_PG_RESTORE_PATH: str = ""
    BACKUP_PG_TIMEOUT_SECONDS: int = 3600
    BACKUP_VERIFY_DATABASE_NAME_TOKENS: str = "test,verify,restore,scratch,drill"
    BACKUP_APPLICATION_COMMIT: str = ""
    BACKUP_S3_ENDPOINT_URL: str = ""
    BACKUP_S3_BUCKET: str = ""
    BACKUP_S3_PREFIX: str = "bd_copilot"
    BACKUP_S3_REGION: str = "us-east-1"
    BACKUP_S3_ACCESS_KEY_ID: str = ""
    BACKUP_S3_SECRET_ACCESS_KEY: str = ""
    BACKUP_S3_SESSION_TOKEN: str = ""
    BACKUP_S3_TIMEOUT_SECONDS: int = 60

    # Data exports. Artifacts are encrypted with a dedicated key ring and are
    # temporary delivery files, not a business-data retention mechanism.
    EXPORT_STORAGE_PATH: str = "exports"
    EXPORT_WORK_DIR: str = ""  # empty -> temporary directory
    EXPORT_ENCRYPTION_KEYS: str = ""
    EXPORT_ENCRYPTION_ACTIVE_KEY_VERSION: int = 1
    EXPORT_CHUNK_SIZE_BYTES: int = 1048576
    EXPORT_BATCH_SIZE: int = 500
    EXPORT_ARTIFACT_TTL_HOURS: int = 24
    EXPORT_STALE_PROCESSING_MINUTES: int = 60
    EXPORT_REQUEST_COOLDOWN_SECONDS: int = 60
    EXPORT_MAX_COMPLETED_PER_SCOPE: int = 10

    # Destructive lifecycle execution is disabled until an operator explicitly
    # configures a non-zero grace period and enables the relevant command.
    WORKSPACE_DELETION_ENABLED: bool = False
    WORKSPACE_DELETION_GRACE_PERIOD_HOURS: int = 0
    ACCOUNT_DELETION_ENABLED: bool = False
    ACCOUNT_DELETION_GRACE_PERIOD_HOURS: int = 0

    # Retention cleanup batches are resumable; policy periods are stored in the
    # database and no category is enabled by default.
    RETENTION_BATCH_SIZE: int = 500
    RETENTION_MAX_BATCHES: int = 20

    # Optional operator-only Prometheus-style metrics endpoint. Without a token
    # the endpoint is not exposed. It contains aggregate counts/latency only.
    METRICS_TOKEN: str = ""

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

    @field_validator("ENVIRONMENT")
    @classmethod
    def validate_environment(cls, value: str) -> str:
        normalized = str(value or "").strip().lower()
        if normalized not in {"development", "local", "test", "production"}:
            raise ValueError(
                "ENVIRONMENT must be one of: development, local, test, production"
            )
        return normalized

    @field_validator("DATABASE_URL")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        text = str(value or "").strip()
        if not text:
            raise ValueError("DATABASE_URL must not be empty.")
        if text.startswith("postgres://"):
            text = "postgresql+psycopg://" + text[len("postgres://") :]
        elif text.startswith("postgresql://"):
            text = "postgresql+psycopg://" + text[len("postgresql://") :]
        parsed = urlsplit(text)
        scheme = parsed.scheme.lower()
        if scheme.startswith("sqlite"):
            return text
        if scheme == "postgresql+psycopg":
            if not parsed.netloc or not parsed.path or parsed.path == "/":
                raise ValueError(
                    "PostgreSQL DATABASE_URL must include a host and database name."
                )
            return text
        raise ValueError(
            "DATABASE_URL must use sqlite://, postgresql:// or "
            "postgresql+psycopg://."
        )

    @field_validator("TRUSTED_PROXY_IPS")
    @classmethod
    def validate_trusted_proxy_ips(cls, value: str) -> str:
        import ipaddress

        entries = [item.strip() for item in str(value or "").split(",") if item.strip()]
        for entry in entries:
            try:
                ipaddress.ip_network(entry, strict=False)
            except ValueError as exc:
                raise ValueError(
                    f"TRUSTED_PROXY_IPS contains an invalid address or network: {entry}"
                ) from exc
        return ",".join(entries)

    @field_validator("WEB_CONCURRENCY")
    @classmethod
    def validate_web_concurrency(cls, value: int) -> int:
        if value < 1:
            raise ValueError("WEB_CONCURRENCY must be at least 1.")
        return value

    @field_validator("LOG_FORMAT")
    @classmethod
    def validate_log_format(cls, value: str) -> str:
        normalized = str(value or "plain").strip().lower()
        if normalized not in {"plain", "json"}:
            raise ValueError("LOG_FORMAT must be either 'plain' or 'json'.")
        return normalized

    @field_validator("BACKUP_STORAGE_BACKEND")
    @classmethod
    def validate_backup_storage_backend(cls, value: str) -> str:
        normalized = str(value or "filesystem").strip().lower()
        if normalized not in {"filesystem", "s3"}:
            raise ValueError("BACKUP_STORAGE_BACKEND must be filesystem or s3.")
        return normalized

    @field_validator("BACKUP_S3_ENDPOINT_URL")
    @classmethod
    def validate_backup_s3_endpoint(cls, value: str) -> str:
        cleaned = str(value or "").strip().rstrip("/")
        if not cleaned:
            return cleaned
        parsed = urlsplit(cleaned)
        if (
            parsed.scheme.lower() not in {"http", "https"}
            or not parsed.netloc
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError(
                "BACKUP_S3_ENDPOINT_URL must be an absolute HTTP(S) URL without "
                "credentials, query or fragment."
            )
        return cleaned

    @field_validator("SMTP_SECURITY")
    @classmethod
    def validate_smtp_security(cls, value: str) -> str:
        normalized = str(value or "starttls").strip().lower()
        if normalized not in {"starttls", "ssl", "none"}:
            raise ValueError("SMTP_SECURITY must be starttls, ssl or none.")
        return normalized

    @field_validator("PUBLIC_APP_BASE_URL")
    @classmethod
    def validate_public_app_base_url(cls, value: str) -> str:
        cleaned = str(value or "").strip().rstrip("/")
        parsed = urlsplit(cleaned)
        if (
            parsed.scheme.lower() not in {"http", "https"}
            or not parsed.netloc
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError(
                "PUBLIC_APP_BASE_URL must be an absolute HTTP(S) URL without "
                "credentials, query or fragment."
            )
        return cleaned

    @field_validator("LOG_LEVEL")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        normalized = str(value or "INFO").strip().upper()
        if normalized not in {
            "CRITICAL",
            "ERROR",
            "WARNING",
            "INFO",
            "DEBUG",
            "NOTSET",
        }:
            raise ValueError("LOG_LEVEL is not a valid logging level.")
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
        if self.ENVIRONMENT == "production":
            if not self.SESSION_COOKIE_SECURE:
                raise ValueError("SESSION_COOKIE_SECURE must be true in production.")
            if self.SECRET_KEY in {
                "replace-with-a-generated-secret",
                "change-me",
                "changeme",
                "secret",
            }:
                raise ValueError(
                    "SECRET_KEY must not use a documented sample value in production."
                )
            if len(self.SECRET_KEY or "") < 32:
                raise ValueError(
                    "SECRET_KEY must contain at least 32 characters in production."
                )
            hosts = [
                host.strip().lower()
                for host in self.TRUSTED_HOSTS.split(",")
                if host.strip()
            ]
            if not hosts or any("*" in host for host in hosts):
                raise ValueError(
                    "TRUSTED_HOSTS must contain explicit hostnames in production."
                )
            if any(
                host in {"localhost", "127.0.0.1", "::1", "testserver"}
                for host in hosts
            ):
                raise ValueError(
                    "TRUSTED_HOSTS must not use local/test hosts in production."
                )
            if any(urlsplit(origin).scheme.lower() != "https" for origin in origins):
                raise ValueError(
                    "CORS_ORIGINS must use HTTPS in production."
                )
            if self.DATABASE_URL.startswith("sqlite"):
                if not self.ALLOW_SQLITE_PRODUCTION:
                    raise ValueError(
                        "SQLite in production requires ALLOW_SQLITE_PRODUCTION=true "
                        "and a single worker."
                    )
                if self.WEB_CONCURRENCY != 1:
                    raise ValueError(
                        "SQLite production deployments must use WEB_CONCURRENCY=1."
                    )
        if self.HSTS_MAX_AGE_SECONDS < 0:
            raise ValueError("HSTS_MAX_AGE_SECONDS cannot be negative.")
        if self.DATABASE_POOL_SIZE < 1 or self.DATABASE_MAX_OVERFLOW < 0:
            raise ValueError("Database pool settings are invalid.")
        if self.DATABASE_POOL_TIMEOUT_SECONDS < 1:
            raise ValueError("DATABASE_POOL_TIMEOUT_SECONDS must be at least 1.")
        if self.SQLITE_BUSY_TIMEOUT_MS < 0:
            raise ValueError("SQLITE_BUSY_TIMEOUT_MS cannot be negative.")

        if self.SMTP_PORT < 1 or self.SMTP_PORT > 65535:
            raise ValueError("SMTP_PORT must be between 1 and 65535.")
        if self.SMTP_TIMEOUT_SECONDS < 1:
            raise ValueError("SMTP_TIMEOUT_SECONDS must be at least 1.")
        if self.EMAIL_MAX_ATTEMPTS < 1:
            raise ValueError("EMAIL_MAX_ATTEMPTS must be at least 1.")
        if self.EMAIL_BATCH_SIZE < 1:
            raise ValueError("EMAIL_BATCH_SIZE must be at least 1.")
        if self.EMAIL_RETRY_BASE_SECONDS < 0:
            raise ValueError("EMAIL_RETRY_BASE_SECONDS cannot be negative.")
        if self.EMAIL_RETRY_MAX_SECONDS < self.EMAIL_RETRY_BASE_SECONDS:
            raise ValueError(
                "EMAIL_RETRY_MAX_SECONDS must be at least EMAIL_RETRY_BASE_SECONDS."
            )
        if self.EMAIL_REQUEST_COOLDOWN_SECONDS < 0:
            raise ValueError("EMAIL_REQUEST_COOLDOWN_SECONDS cannot be negative.")
        if self.EMAIL_VERIFICATION_TTL_MINUTES < 1:
            raise ValueError("EMAIL_VERIFICATION_TTL_MINUTES must be at least 1.")
        if self.PASSWORD_RESET_TTL_MINUTES < 1:
            raise ValueError("PASSWORD_RESET_TTL_MINUTES must be at least 1.")
        if self.EMAIL_DELIVERY_ENABLED:
            missing = [
                name
                for name, value in (
                    ("SMTP_HOST", self.SMTP_HOST),
                    ("EMAIL_FROM_ADDRESS", self.EMAIL_FROM_ADDRESS),
                    ("EMAIL_ENCRYPTION_KEYS", self.EMAIL_ENCRYPTION_KEYS),
                )
                if not str(value or "").strip()
            ]
            if missing:
                raise ValueError(
                    "Email delivery is enabled but required configuration is "
                    f"missing: {', '.join(missing)}."
                )
            if self.SMTP_USERNAME and not self.SMTP_PASSWORD:
                raise ValueError(
                    "SMTP_PASSWORD is required when SMTP_USERNAME is configured."
                )
            if self.is_production and self.SMTP_SECURITY == "none":
                raise ValueError(
                    "SMTP_SECURITY=none is not allowed in production."
                )
        if self.is_production and urlsplit(self.PUBLIC_APP_BASE_URL).scheme != "https":
            raise ValueError("PUBLIC_APP_BASE_URL must use HTTPS in production.")

        if self.BACKUP_CHUNK_SIZE_BYTES < 64 * 1024:
            raise ValueError("BACKUP_CHUNK_SIZE_BYTES must be at least 65536.")
        if self.BACKUP_CHUNK_SIZE_BYTES > 16 * 1024 * 1024:
            raise ValueError("BACKUP_CHUNK_SIZE_BYTES must be at most 16777216.")
        if self.BACKUP_LOCK_STALE_SECONDS < 60:
            raise ValueError("BACKUP_LOCK_STALE_SECONDS must be at least 60.")
        if self.BACKUP_RETENTION_DAYS < 0:
            raise ValueError("BACKUP_RETENTION_DAYS cannot be negative.")
        if self.BACKUP_RETENTION_MIN_COUNT < 1:
            raise ValueError("BACKUP_RETENTION_MIN_COUNT must be at least 1.")
        if self.BACKUP_PG_TIMEOUT_SECONDS < 1:
            raise ValueError("BACKUP_PG_TIMEOUT_SECONDS must be at least 1.")
        if not str(self.BACKUP_LOCAL_PATH or "").strip():
            raise ValueError("BACKUP_LOCAL_PATH must not be empty.")
        if self.BACKUP_STORAGE_BACKEND == "s3":
            missing_backup = [
                name
                for name, value in (
                    ("BACKUP_S3_ENDPOINT_URL", self.BACKUP_S3_ENDPOINT_URL),
                    ("BACKUP_S3_BUCKET", self.BACKUP_S3_BUCKET),
                    ("BACKUP_S3_ACCESS_KEY_ID", self.BACKUP_S3_ACCESS_KEY_ID),
                    ("BACKUP_S3_SECRET_ACCESS_KEY", self.BACKUP_S3_SECRET_ACCESS_KEY),
                )
                if not str(value or "").strip()
            ]
            if missing_backup:
                raise ValueError(
                    "BACKUP_STORAGE_BACKEND=s3 requires: "
                    + ", ".join(missing_backup)
                    + "."
                )
            if self.is_production and not self.BACKUP_S3_ENDPOINT_URL.startswith(
                "https://"
            ):
                raise ValueError(
                    "BACKUP_S3_ENDPOINT_URL must use HTTPS in production."
                )

        if not str(self.EXPORT_STORAGE_PATH or "").strip():
            raise ValueError("EXPORT_STORAGE_PATH must not be empty.")
        if self.EXPORT_CHUNK_SIZE_BYTES < 64 * 1024:
            raise ValueError("EXPORT_CHUNK_SIZE_BYTES must be at least 65536.")
        if self.EXPORT_CHUNK_SIZE_BYTES > 16 * 1024 * 1024:
            raise ValueError("EXPORT_CHUNK_SIZE_BYTES must be at most 16777216.")
        if self.EXPORT_BATCH_SIZE < 1:
            raise ValueError("EXPORT_BATCH_SIZE must be at least 1.")
        if self.EXPORT_ARTIFACT_TTL_HOURS < 0:
            raise ValueError("EXPORT_ARTIFACT_TTL_HOURS cannot be negative.")
        if self.EXPORT_STALE_PROCESSING_MINUTES < 1:
            raise ValueError("EXPORT_STALE_PROCESSING_MINUTES must be at least 1.")
        if self.EXPORT_REQUEST_COOLDOWN_SECONDS < 0:
            raise ValueError("EXPORT_REQUEST_COOLDOWN_SECONDS cannot be negative.")
        if self.EXPORT_MAX_COMPLETED_PER_SCOPE < 1:
            raise ValueError("EXPORT_MAX_COMPLETED_PER_SCOPE must be at least 1.")
        if self.WORKSPACE_DELETION_GRACE_PERIOD_HOURS < 0:
            raise ValueError(
                "WORKSPACE_DELETION_GRACE_PERIOD_HOURS cannot be negative."
            )
        if self.ACCOUNT_DELETION_GRACE_PERIOD_HOURS < 0:
            raise ValueError("ACCOUNT_DELETION_GRACE_PERIOD_HOURS cannot be negative.")
        if self.WORKSPACE_DELETION_ENABLED and self.WORKSPACE_DELETION_GRACE_PERIOD_HOURS <= 0:
            raise ValueError(
                "WORKSPACE_DELETION_ENABLED requires a non-zero grace period."
            )
        if self.ACCOUNT_DELETION_ENABLED and self.ACCOUNT_DELETION_GRACE_PERIOD_HOURS <= 0:
            raise ValueError(
                "ACCOUNT_DELETION_ENABLED requires a non-zero grace period."
            )
        if self.RETENTION_BATCH_SIZE < 1 or self.RETENTION_MAX_BATCHES < 1:
            raise ValueError("Retention batch settings must be at least 1.")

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
    def trusted_host_list(self) -> list[str]:
        return [
            host.strip().lower()
            for host in self.TRUSTED_HOSTS.split(",")
            if host.strip()
        ]

    @property
    def trusted_proxy_ip_list(self) -> list[str]:
        return [
            address.strip()
            for address in self.TRUSTED_PROXY_IPS.split(",")
            if address.strip()
        ]

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @property
    def database_is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")

    @property
    def demo_seeding_enabled(self) -> bool:
        return self.ENVIRONMENT in {"development", "local", "test"}

    @property
    def email_requires_configuration(self) -> bool:
        return self.is_production or self.READINESS_REQUIRE_EMAIL

    @property
    def backup_storage_is_off_host(self) -> bool:
        return self.BACKUP_STORAGE_BACKEND == "s3"

    @property
    def backup_verify_name_tokens(self) -> list[str]:
        return [
            token.strip().lower()
            for token in self.BACKUP_VERIFY_DATABASE_NAME_TOKENS.split(",")
            if token.strip()
        ]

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
