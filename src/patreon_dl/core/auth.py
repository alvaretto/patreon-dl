"""Validación de ``cookies.txt`` formato Netscape.

No parseamos los valores de las cookies — yt-dlp se encarga vía ``cookiefile``.
Aquí solo verificamos que el archivo:
1. Exista y sea legible.
2. Contenga al menos una cookie cuyo dominio sea de patreon.com.
3. Tenga permisos restrictivos (warning si es world-readable).
"""

from __future__ import annotations

import stat
from dataclasses import dataclass
from pathlib import Path

from patreon_dl.core.errors import CookiesFileError, CookiesMissingError

__all__ = ["CookiesStatus", "check_cookies"]

_PATREON_DOMAINS = frozenset({".patreon.com", "patreon.com", "www.patreon.com"})
# Cualquiera de estas cookies basta para considerar la sesión "plausible".
_SESSION_COOKIE_HINTS = frozenset(
    {"session_id", "patreon_device_id", "_session_id", "patreon_session_id"}
)
_NETSCAPE_FIELDS = 7  # domain, flag, path, secure, expires, name, value


@dataclass(frozen=True)
class CookiesStatus:
    path: Path
    cookies_for_patreon: int
    has_session_hint: bool
    world_readable: bool


def check_cookies(path: Path) -> CookiesStatus:
    """Valida el archivo de cookies. Lanza excepción si es inválido."""
    resolved = path.expanduser()
    if not resolved.exists():
        raise CookiesMissingError(
            f"No encontré cookies en '{resolved}'. "
            "Exporta desde tu navegador (ver README §Configurar cookies)."
        )
    if not resolved.is_file():
        raise CookiesFileError(f"'{resolved}' no es un archivo regular.")

    try:
        raw = resolved.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise CookiesFileError(f"No pude leer '{resolved}' como UTF-8: {exc}") from exc

    patreon_cookies: list[str] = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        fields = stripped.split("\t")
        if len(fields) != _NETSCAPE_FIELDS:
            continue
        domain, _flag, _path, _secure, _expires, name, _value = fields
        if domain.lower() in _PATREON_DOMAINS:
            patreon_cookies.append(name.lower())

    if not patreon_cookies:
        raise CookiesFileError(
            f"'{resolved}' no contiene cookies para patreon.com. "
            "Re-exporta mientras estés logueado en patreon.com."
        )

    has_session = any(name in _SESSION_COOKIE_HINTS for name in patreon_cookies)

    mode = resolved.stat().st_mode
    world_readable = bool(mode & (stat.S_IRGRP | stat.S_IROTH | stat.S_IWGRP | stat.S_IWOTH))

    return CookiesStatus(
        path=resolved,
        cookies_for_patreon=len(patreon_cookies),
        has_session_hint=has_session,
        world_readable=world_readable,
    )
