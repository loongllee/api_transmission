from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


DEFAULT_ADMIN_PASSWORD = "admin123456"


def _environment() -> str:
    return (os.getenv("APP_ENV") or os.getenv("RELAY_ENV") or "development").strip().lower()


def _is_production(environment: str) -> bool:
    return environment in {"prod", "production"}


def _load_or_create_secret(data_dir: Path, production: bool) -> str:
    env_secret = os.getenv("APP_SECRET")
    if env_secret:
        return env_secret
    if production:
        raise RuntimeError("APP_SECRET must be set when APP_ENV=production")

    data_dir.mkdir(parents=True, exist_ok=True)
    secret_file = data_dir / ".app_secret"
    if secret_file.exists():
        return secret_file.read_text(encoding="utf-8").strip()

    secret = secrets.token_urlsafe(48)
    secret_file.write_text(secret, encoding="utf-8")
    return secret


@dataclass(frozen=True)
class Settings:
    environment: str
    host: str
    port: int
    domain: str | None
    data_dir: Path
    db_path: Path
    app_secret: str
    admin_username: str
    admin_password: str
    public_registration: bool
    upstream_timeout_seconds: int
    default_free_points: int


def load_settings() -> Settings:
    environment = _environment()
    production = _is_production(environment)
    data_dir = Path(os.getenv("DATA_DIR", "data")).resolve()
    db_path = Path(os.getenv("DB_PATH", str(data_dir / "relay_station.sqlite3"))).resolve()
    admin_password = os.getenv("ADMIN_PASSWORD", DEFAULT_ADMIN_PASSWORD)
    if production and admin_password == DEFAULT_ADMIN_PASSWORD:
        raise RuntimeError("ADMIN_PASSWORD must be changed when APP_ENV=production")

    return Settings(
        environment=environment,
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
        domain=os.getenv("APP_DOMAIN") or None,
        data_dir=data_dir,
        db_path=db_path,
        app_secret=_load_or_create_secret(data_dir, production),
        admin_username=os.getenv("ADMIN_USERNAME", "admin"),
        admin_password=admin_password,
        public_registration=_truthy(os.getenv("ALLOW_PUBLIC_REGISTRATION")),
        upstream_timeout_seconds=int(os.getenv("UPSTREAM_TIMEOUT_SECONDS", "120")),
        default_free_points=int(os.getenv("DEFAULT_FREE_POINTS", "20000")),
    )
