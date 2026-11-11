"""Application settings: the ONLY source of configuration (see docs/architecture.md §12)."""

import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# <repo>/.env; absent inside Docker, where variables come from the environment.
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
MIN_SECRET_LENGTH = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,  # `FOO=` in .env means "unset" -> default applies
    )

    # --- General ---
    public_host: str = "murmur.manner.local"
    caddy_tls: str = "internal"
    session_secret: str  # required
    session_max_age_hours: int = 720
    api_token_max_days: int = 365
    data_dir: Path = Path("/data")
    database_url: str = "sqlite:////data/murmur.db"
    log_level: str = "INFO"
    timezone: str = "Europe/Berlin"  # IANA name; dates in PDF and mail

    # --- Auth ---
    auth_mode: Literal["ldap", "dev"] = "ldap"
    dev_users: str | None = None
    ldap_server_host: str = "192.168.136.2"
    ldap_server_port: int = 389
    ldap_use_tls: bool = False
    ldap_app_dn: str = "CN=Mai Ldap,OU=ServiceAccounts,OU=Users,OU=MyBusiness,DC=manner,DC=local"
    ldap_app_password: str | None = None
    ldap_search_base: str = "OU=Employees,OU=SBSUsers,OU=Users,OU=MyBusiness,DC=manner,DC=local"
    ldap_attribute_for_username: str = "sAMAccountName"
    ldap_attribute_for_mail: str = "mail"
    ldap_attribute_for_display_name: str = "displayName"
    ldap_required_group: str | None = None

    # --- Transcription (murmur-asr) ---
    asr_base_url: str = "http://mai.manner.local:9022"
    asr_language: str = "auto"
    # Old names, still read so existing .env files keep working; ASR_* wins from any source
    wlk_base_url: str | None = None
    wlk_language: str | None = None
    asr_api_key: str | None = None
    reuse_live_transcript: bool = False

    # --- LLM ---
    llm_model: str = "openai/nvidia/Qwen3.8-27B-NVFP4"
    llm_api_base: str = "http://mai01.manner.local:8000/v1"
    llm_api_key: str | None = None
    llm_context_tokens: int = 65536
    llm_max_output_tokens: int = 8192
    llm_timeout_seconds: int = 900
    llm_extra_body: dict[str, Any] | None = None  # JSON object, passed through unchanged
    # JSON object of further LiteLLM parameters, e.g. {"reasoning_effort": "low", "top_p": 0.9};
    # LiteLLM maps them per provider and drops those the model does not support. The only
    # default is temperature 0.1 (llm.DEFAULT_TEMPERATURE); `"temperature": null` sends none
    llm_extra_params: dict[str, Any] | None = None
    summary_language: str = "de"

    # --- Jobs, retention, uploads ---
    worker_enabled: bool = True  # tests/one-off scripts switch the job worker off
    worker_concurrency: int = 1
    job_max_attempts: int = 3
    audio_retention_days: int = 30
    stale_recording_hours: int = 12
    max_upload_mb: int = 2048
    sharing_enabled: bool = True  # false: share routes 409, existing shares inert (not deleted)

    # --- Mail & PDF ---
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_starttls: bool = True
    smtp_from: str = "Murmur <murmur@manner.de>"
    pdf_include_transcript: bool = False

    @field_validator("timezone")
    @classmethod
    def _check_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"unknown time zone {value!r} (e.g. Europe/Berlin)") from exc
        return value

    @model_validator(mode="after")
    def _check_required(self) -> "Settings":
        if self.wlk_base_url and "asr_base_url" not in self.model_fields_set:
            self.asr_base_url = self.wlk_base_url
        if self.wlk_language and "asr_language" not in self.model_fields_set:
            self.asr_language = self.wlk_language
        if len(self.session_secret) < MIN_SECRET_LENGTH:
            raise ValueError(
                f"must be at least {MIN_SECRET_LENGTH} characters "
                '(generate one: python -c "import secrets; print(secrets.token_urlsafe(48))")'
            )
        if self.auth_mode == "ldap" and not self.ldap_app_password:
            raise ValueError("LDAP_APP_PASSWORD is required when AUTH_MODE=ldap")
        if self.auth_mode == "dev" and not self.dev_users:
            raise ValueError("DEV_USERS (user:pass,...) is required when AUTH_MODE=dev")
        return self


def format_config_error(exc: ValidationError) -> str:
    lines = ["Invalid configuration (check .env / environment variables):"]
    for err in exc.errors():
        name = ".".join(str(part) for part in err["loc"]).upper()
        msg = err["msg"].removeprefix("Value error, ")
        lines.append(f"  - {name}: {msg}" if name else f"  - {msg}")
    return "\n".join(lines)


@lru_cache
def get_settings() -> Settings:
    """Load settings once; exit with a readable message if they are invalid."""
    try:
        return Settings()  # type: ignore[call-arg]  # required fields come from the environment
    except ValidationError as exc:
        sys.exit(format_config_error(exc))
