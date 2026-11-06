"""Service settings: the ONLY source of configuration (see docs/roadmap-asr.md, "Konfiguration")."""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# asr/.env for local runs; inside Docker the variables come from the environment (compose env_file).
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True
    )

    asr_model: str = "medium"  # multilingual only, never *.en
    asr_device: str = "cuda"
    asr_compute_type: str = "float16"
    asr_max_speakers: int = 4  # 0 = automatic
    asr_diarization_model: str = "pyannote/speaker-diarization-community-1"
    # Pinned: pyannote checkpoints are pickles, only load a reviewed revision.
    asr_diarization_revision: str = "3533c8cf8e369892e6b79ff1bf80f7b0286a54ee"
    asr_models_dir: Path = Path("/models")
    asr_api_key: SecretStr | None = None
    hf_token: SecretStr | None = None  # first download of the gated pyannote models only
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
