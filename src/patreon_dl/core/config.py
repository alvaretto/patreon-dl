"""Configuración cargada/persistida en ``~/.patreon-dl/config.toml``.

Valores fuera de rango se **clampan** con warning (no raise) para no romper
UX. Los rangos duros están codificados como class attributes (``HARD_MAX_*``).
"""

from __future__ import annotations

import tomllib
import warnings
from pathlib import Path
from typing import Any

import tomli_w
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from patreon_dl.core.errors import ConfigError
from patreon_dl.core.name_template import DEFAULT_TEMPLATE

__all__ = ["Config", "default_config_path", "load", "save"]

_DEFAULT_ROOT = Path.home() / ".patreon-dl"

# Topes duros — codificados en el módulo, no configurables por TOML ni env.
_HARD_MAX_CONCURRENT = 2
_HARD_MAX_RATE_MBPS = 5.0
_HARD_MIN_REQUEST_DELAY_S = 1.0


class Config(BaseSettings):
    """Configuración global. Env-overridable con prefijo ``PATREON_DL_``."""

    model_config = SettingsConfigDict(
        env_prefix="PATREON_DL_",
        env_file=None,
        extra="ignore",
        validate_default=True,
    )

    HARD_MAX_CONCURRENT: int = Field(default=2, frozen=True, exclude=True)
    HARD_MAX_RATE_MBPS: float = Field(default=5.0, frozen=True, exclude=True)

    cookies_path: Path = _DEFAULT_ROOT / "cookies.txt"
    download_dir: Path = Path.home() / "Videos" / "Patreon"
    name_template: str = DEFAULT_TEMPLATE
    concurrent: int = Field(default=2, ge=1)
    rate_limit_mbps: float = Field(default=2.0, ge=0.1)
    request_delay_s: float = Field(default=1.0)
    max_retries_429: int = Field(default=3, ge=0, le=10)
    log_dir: Path = _DEFAULT_ROOT / "logs"
    log_retention_d: int = Field(default=30, ge=1, le=365)

    @field_validator("concurrent")
    @classmethod
    def _clamp_concurrent(cls, v: int) -> int:
        if v > _HARD_MAX_CONCURRENT:
            warnings.warn(
                f"concurrent={v} excede el tope de {_HARD_MAX_CONCURRENT}; clampado.",
                stacklevel=2,
            )
            return _HARD_MAX_CONCURRENT
        return v

    @field_validator("rate_limit_mbps")
    @classmethod
    def _clamp_rate(cls, v: float) -> float:
        if v > _HARD_MAX_RATE_MBPS:
            warnings.warn(
                f"rate_limit_mbps={v} excede el tope de {_HARD_MAX_RATE_MBPS}; clampado.",
                stacklevel=2,
            )
            return _HARD_MAX_RATE_MBPS
        return v

    @field_validator("request_delay_s")
    @classmethod
    def _clamp_delay(cls, v: float) -> float:
        if v < _HARD_MIN_REQUEST_DELAY_S:
            warnings.warn(
                f"request_delay_s={v} por debajo del mínimo {_HARD_MIN_REQUEST_DELAY_S}; clampado.",
                stacklevel=2,
            )
            return _HARD_MIN_REQUEST_DELAY_S
        return v

    def expanded_cookies_path(self) -> Path:
        return self.cookies_path.expanduser()

    def expanded_download_dir(self) -> Path:
        return self.download_dir.expanduser()

    def expanded_log_dir(self) -> Path:
        return self.log_dir.expanduser()


def default_config_path() -> Path:
    return _DEFAULT_ROOT / "config.toml"


def load(path: Path | None = None) -> Config:
    """Carga config desde TOML. Si no existe el archivo, usa defaults + env."""
    path = (path or default_config_path()).expanduser()
    if not path.exists():
        return Config()
    try:
        with path.open("rb") as f:
            data: dict[str, Any] = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"Config inválida en '{path}': {exc}") from exc
    try:
        return Config(**data)
    except Exception as exc:
        raise ConfigError(f"Config inválida en '{path}': {exc}") from exc


def save(config: Config, path: Path | None = None) -> Path:
    """Serializa ``config`` a TOML. Crea directorios intermedios si faltan."""
    path = (path or default_config_path()).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    dump = config.model_dump(exclude={"HARD_MAX_CONCURRENT", "HARD_MAX_RATE_MBPS"})
    serializable: dict[str, Any] = {}
    for key, value in dump.items():
        serializable[key] = str(value) if isinstance(value, Path) else value
    with path.open("wb") as f:
        tomli_w.dump(serializable, f)
    return path
