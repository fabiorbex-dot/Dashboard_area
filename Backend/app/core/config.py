"""Application settings — secrets only from environment / secret store."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from pydantic import Field, SecretStr, ValidationInfo, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.secrets import REDACTED, mask_url_credentials


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Dashboard Area Comunale"
    environment: str = Field(default="development", pattern="^(development|staging|production)$")
    debug: bool = False
    api_prefix: str = "/api/v1"

    # Logging
    log_level: str = Field(default="INFO", pattern="^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$")
    log_json: bool = True

    # Queue: memory (local/tests) | redis (staging/production)
    queue_backend: str = Field(default="memory", pattern="^(memory|redis)$")
    seed_bootstrap_admin: bool = True

    # Connectors (EO / meteo / DEM)
    use_live_connectors: bool = True
    connector_timeout_seconds: float = Field(default=45.0, ge=5.0, le=120.0)
    # Up to 256px preview — screening toward fuller EO (not full COG pipeline yet)
    connector_raster_max_px: int = Field(default=128, ge=16, le=256)
    connector_max_download_bytes: int = Field(default=3_000_000, ge=50_000, le=8_000_000)
    connector_history_days: int = Field(default=90, ge=7, le=366)

    # Security — SecretStr never appears in repr/str
    secret_key: SecretStr = Field(min_length=32)
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    algorithm: str = "HS256"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])

    # Infrastructure (may embed credentials)
    database_url: SecretStr = "postgresql+asyncpg://dac_api:change-me@127.0.0.1:5432/dac"
    redis_url: SecretStr = "redis://127.0.0.1:6379/0"
    storage_root: str = "./Storage/data"
    storage_signed_url_ttl_seconds: int = 300

    # Limits (DoS / cost control)
    # Puglia provinces (e.g. Foggia ~6900 km²) as ISTAT AOI
    max_aoi_area_km2: float = 8000.0
    max_aoi_vertices: int = 5000
    max_upload_bytes: int = 50 * 1024 * 1024
    rate_limit_per_minute: int = 120
    max_jobs_per_tenant_day: int = Field(default=50, ge=1, le=10_000)
    storage_retention_days: int = Field(default=90, ge=7, le=3650)

    # Outbound allowlist (comma-separated hosts)
    outbound_allowed_hosts: str = (
        "planetarycomputer.microsoft.com,"
        "api.open-meteo.com,"
        "archive-api.open-meteo.com,"
        "marine-api.open-meteo.com,"
        "tile.openstreetmap.org,"
        "raw.githubusercontent.com,"
        "maps.effis.emergency.copernicus.eu,"
        "forest-fire.emergency.copernicus.eu,"
        "drought.emergency.copernicus.eu,"
        "wmts.marine.copernicus.eu,"
        "firms.modaps.eosdis.nasa.gov,"
        "confini-amministrativi.it"
    )

    @field_validator("debug")
    @classmethod
    def debug_off_in_production(cls, v: bool, info: ValidationInfo) -> bool:
        env = (info.data or {}).get("environment")
        if env == "production" and v:
            raise ValueError("debug must be False in production")
        return v

    @model_validator(mode="after")
    def harden_production(self) -> Settings:
        if self.environment == "production":
            db = self.database_url.get_secret_value()
            weak = ("change-me", "localhost", "example", "127.0.0.1")
            if any(w in db for w in weak):
                raise ValueError("production database_url looks insecure")
            sk = self.secret_key.get_secret_value()
            if sk.startswith("replace-") or sk.startswith("local-dev-") or len(sk) < 32:
                raise ValueError("production secret_key invalid")
            if self.log_level == "DEBUG":
                raise ValueError("DEBUG logs forbidden in production")
            if self.seed_bootstrap_admin:
                raise ValueError("seed_bootstrap_admin must be False in production")
            if self.queue_backend != "redis":
                raise ValueError("queue_backend must be redis in production")
            bad_cors = ("localhost", "127.0.0.1", "*")
            for origin in self.cors_origins:
                low = origin.lower()
                if any(b in low for b in bad_cors):
                    raise ValueError("production cors_origins must not use localhost/wildcard")
        return self

    @property
    def outbound_hosts(self) -> frozenset[str]:
        hosts = self.outbound_allowed_hosts.split(",")
        return frozenset(h.strip().lower() for h in hosts if h.strip())

    def safe_public_dict(self) -> dict[str, Any]:
        """Diagnostics-safe settings snapshot (no raw secrets)."""
        return {
            "app_name": self.app_name,
            "environment": self.environment,
            "debug": self.debug,
            "api_prefix": self.api_prefix,
            "log_level": self.log_level,
            "log_json": self.log_json,
            "cors_origins": list(self.cors_origins),
            "database_url": mask_url_credentials(self.database_url),
            "redis_url": mask_url_credentials(self.redis_url),
            "storage_root": self.storage_root,
            "secret_key": REDACTED,
            "max_aoi_area_km2": self.max_aoi_area_km2,
            "max_upload_bytes": self.max_upload_bytes,
            "queue_backend": self.queue_backend,
            "seed_bootstrap_admin": self.seed_bootstrap_admin,
            "use_live_connectors": self.use_live_connectors,
            "connector_raster_max_px": self.connector_raster_max_px,
            "connector_history_days": self.connector_history_days,
            "rate_limit_per_minute": self.rate_limit_per_minute,
            "max_jobs_per_tenant_day": self.max_jobs_per_tenant_day,
            "storage_retention_days": self.storage_retention_days,
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()
