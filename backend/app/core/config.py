"""Environment-backed application settings."""

from pathlib import Path
import secrets

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

PROJECT_ROOT = Path(__file__).resolve().parents[3]
_DEVELOPMENT_JWT_SECRET = secrets.token_urlsafe(64)
_SYNC_POSTGRES_PREFIXES = (
    "postgres://",
    "postgresql://",
    "postgresql+psycopg://",
    "postgresql+psycopg2://",
)


def to_asyncpg_url(url: str) -> str:
    """Normalize PostgreSQL connection URLs to use the asyncpg driver."""
    for prefix in _SYNC_POSTGRES_PREFIXES:
        if url.startswith(prefix):
            return url.replace(prefix, "postgresql+asyncpg://", 1)
    return url


class Settings(BaseSettings):
    """Runtime settings with safe local defaults for development."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    database_url: str | None = Field(default=None)
    test_database_url: str | None = Field(default=None)
    postgres_db: str = "bizflow_erp"
    postgres_user: str = "bizflow"
    postgres_password: str = "bizflow_local_dev_only"
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    frontend_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    environment: str = "development"
    jwt_secret_key: SecretStr | None = None
    jwt_issuer: str = "bizflow-erp"
    jwt_audience: str = "bizflow-client"
    access_token_minutes: int = Field(default=15, ge=10, le=15)
    refresh_token_days: int = Field(default=14, ge=1, le=90)
    auth_cookie_secure: bool = False
    auth_cookie_same_site: str = "lax"
    frontend_url: str = "http://localhost:5173"
    redis_url: str | None = None
    smtp_host: str | None = None
    smtp_port: int = 1025
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_starttls: bool = False
    auth_email_from: str = "BizFlow <no-reply@bizflow.local>"
    login_rate_limit: int = Field(default=10, ge=1)
    register_rate_limit: int = Field(default=5, ge=1)
    recovery_rate_limit: int = Field(default=5, ge=1)

    @model_validator(mode="after")
    def validate_production_settings(self) -> "Settings":
        if self.environment.lower() == "production":
            missing = []
            if self.jwt_secret_key is None:
                missing.append("JWT_SECRET_KEY")
            if not self.redis_url:
                missing.append("REDIS_URL")
            if not self.smtp_host:
                missing.append("SMTP_HOST")
            if missing:
                raise ValueError(
                    "Production authentication requires: " + ", ".join(missing)
                )
            if len(self.jwt_signing_key) < 32:
                raise ValueError("Production JWT_SECRET_KEY must contain at least 32 characters")
        if self.auth_cookie_same_site.lower() not in {"lax", "strict", "none"}:
            raise ValueError("AUTH_COOKIE_SAME_SITE must be lax, strict, or none")
        if self.auth_cookie_same_site.lower() == "none" and not self.cookie_secure:
            raise ValueError("SameSite=None cookies require Secure")
        return self

    @property
    def async_database_url(self) -> str:
        """Return the configured async PostgreSQL URL or build one from POSTGRES_* values."""
        if self.database_url:
            return to_asyncpg_url(self.database_url)

        return URL.create(
            drivername="postgresql+asyncpg",
            username=self.postgres_user,
            password=self.postgres_password,
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        ).render_as_string(hide_password=False)

    @property
    def async_test_database_url(self) -> str:
        """Return the dedicated async PostgreSQL test URL, falling back to async_database_url."""
        if self.test_database_url:
            return to_asyncpg_url(self.test_database_url)
        return self.async_database_url

    @property
    def jwt_signing_key(self) -> str:
        if self.jwt_secret_key is not None:
            return self.jwt_secret_key.get_secret_value()
        return _DEVELOPMENT_JWT_SECRET

    @property
    def cookie_secure(self) -> bool:
        return self.auth_cookie_secure or self.environment.lower() == "production"

    @property
    def csrf_cookie_name(self) -> str:
        return "bizflow_csrf"

    @property
    def refresh_cookie_name(self) -> str:
        return "bizflow_refresh"


settings = Settings()
