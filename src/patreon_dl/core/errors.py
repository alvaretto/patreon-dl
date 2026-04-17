"""Jerarquía de excepciones de patreon-dl.

Cada excepción lleva un ``error_code`` corto que se usa en logs JSONL.
"""

from __future__ import annotations

from typing import Any


class PatreonDLError(Exception):
    """Base de todas las excepciones del proyecto."""

    error_code: str = "UNKNOWN"

    def __init__(
        self,
        message: str,
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details: dict[str, Any] = details or {}

    def __str__(self) -> str:
        return self.message


class UserError(PatreonDLError):
    """Input del usuario es inválido."""


class InvalidURLError(UserError):
    error_code = "INVALID_URL"


class ConfigError(UserError):
    error_code = "CONFIG_INVALID"


class CookiesFileError(UserError):
    error_code = "COOKIES_FILE_INVALID"


class AuthError(PatreonDLError):
    """Problemas con la sesión autenticada."""


class CookiesMissingError(AuthError):
    error_code = "COOKIES_MISSING"


class CookiesExpiredError(AuthError):
    error_code = "AUTH_EXPIRED"


class AccessError(PatreonDLError):
    """Patreon responde negando acceso al recurso."""


class NoAccessError(AccessError):
    error_code = "ACCESS_DENIED"


class NotFoundError(AccessError):
    error_code = "NOT_FOUND"


class RateLimitedError(PatreonDLError):
    error_code = "RATE_LIMITED"


class DRMProtectedError(PatreonDLError):
    error_code = "DRM_PROTECTED"


class NetworkError(PatreonDLError):
    error_code = "NETWORK_ERROR"


class DiskFullError(PatreonDLError):
    error_code = "DISK_FULL"
