"""Wrapper aislado de yt-dlp. Es la **única** puerta a yt-dlp en el proyecto.

Responsabilidades:
- Construir ``ydl_opts`` consistentes con ``Config``.
- Detectar DRM antes de descargar.
- Mapear errores HTTP/yt-dlp a nuestras excepciones (``errors.py``).
- Exponer ``extract_info`` (dry-run) y ``download`` (real).

Todo lo que NO está en este módulo debe ser agnóstico de yt-dlp.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import yt_dlp
from yt_dlp.utils import DownloadError

from patreon_dl.core.config import Config
from patreon_dl.core.errors import (
    CookiesExpiredError,
    DRMProtectedError,
    NetworkError,
    NoAccessError,
    NotFoundError,
    PatreonDLError,
    RateLimitedError,
)
from patreon_dl.core.logging_setup import get_logger

__all__ = ["ProgressHook", "build_ydl_opts", "download", "extract_info"]

log = get_logger("downloader")

ProgressHook = Callable[[dict[str, Any]], None]


def _map_error(exc: Exception) -> PatreonDLError:
    """Traduce excepciones de yt-dlp / red a nuestra jerarquía."""
    msg = str(exc).lower()

    if "http error 401" in msg or "unauthorized" in msg:
        return CookiesExpiredError(
            "Cookies expiradas. Re-exporta `cookies.txt` mientras estés logueado en Patreon.",
            details={"cause": str(exc)},
        )
    if "http error 403" in msg or "forbidden" in msg or "no tienes acceso" in msg:
        return NoAccessError(
            "No tienes acceso a este post. ¿Estás suscrito al tier requerido?",
            details={"cause": str(exc)},
        )
    if "http error 404" in msg or "not found" in msg:
        return NotFoundError(
            "Post no encontrado o eliminado.",
            details={"cause": str(exc)},
        )
    if "http error 429" in msg or "too many requests" in msg or "rate" in msg:
        return RateLimitedError(
            "Patreon nos pidió bajar el ritmo.",
            details={"cause": str(exc)},
        )
    if (
        "timed out" in msg
        or "timeout" in msg
        or "connection" in msg
        or "dns" in msg
        or "network" in msg
    ):
        return NetworkError(
            f"Problema de red: {exc}",
            details={"cause": str(exc)},
        )
    # Default: envolver genérico
    return NetworkError(f"Error de yt-dlp: {exc}", details={"cause": str(exc)})


def _detect_drm(info: dict[str, Any]) -> bool:
    """True si el info dict indica DRM en el stream principal o algún formato."""
    if info.get("_has_drm"):
        return True
    for fmt in info.get("formats") or []:
        if not isinstance(fmt, dict):
            continue
        if fmt.get("has_drm"):
            return True
        drm_str = str(fmt.get("_drm") or "").lower()
        if "widevine" in drm_str or "playready" in drm_str or "fairplay" in drm_str:
            return True
    return False


def build_ydl_opts(
    config: Config,
    output_dir: Path,
    progress_hook: ProgressHook | None = None,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Construye las opciones de yt-dlp a partir de ``Config``."""
    output_dir = output_dir.expanduser()
    output_dir.mkdir(parents=True, exist_ok=True)

    # ``outtmpl`` ya lleva la ruta absoluta; no se pasa ``paths`` para evitar
    # el warning "--paths is ignored since an absolute path is given in
    # output template".
    opts: dict[str, Any] = {
        "cookiefile": str(config.expanded_cookies_path()),
        "outtmpl": str(output_dir / config.name_template),
        "restrictfilenames": False,
        "windowsfilenames": True,
        "noprogress": True,
        "quiet": True,
        "no_warnings": False,
        "continuedl": True,
        "retries": 0,  # retries los maneja queue.py
        "fragment_retries": 2,
        "ratelimit": int(config.rate_limit_mbps * 1024 * 1024),
        "sleep_interval_requests": config.request_delay_s,
        "concurrent_fragment_downloads": 1,
        "overwrites": False,
        "nocheckcertificate": False,
        "prefer_free_formats": False,
        "skip_download": dry_run,
        # seguridad / privacidad
        "source_address": None,
        "geo_bypass": False,
    }
    if progress_hook is not None:
        opts["progress_hooks"] = [progress_hook]
    return opts


def extract_info(url: str, config: Config) -> dict[str, Any]:
    """Sólo metadata (no descarga). Útil para dry-run y listar formatos."""
    opts = build_ydl_opts(config, config.expanded_download_dir(), dry_run=True)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except DownloadError as exc:
        raise _map_error(exc) from exc
    if not isinstance(info, dict):
        raise NetworkError("yt-dlp no devolvió metadata.")
    if _detect_drm(info):
        raise DRMProtectedError(f"Video con DRM: {url}")
    return info


def download(
    url: str,
    config: Config,
    output_dir: Path,
    progress_hook: ProgressHook | None = None,
) -> dict[str, Any]:
    """Descarga real. Devuelve el info dict tras éxito."""
    opts = build_ydl_opts(config, output_dir, progress_hook=progress_hook)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if not isinstance(info, dict):
                raise NetworkError("yt-dlp no devolvió metadata.")
            if _detect_drm(info):
                raise DRMProtectedError(f"Video con DRM: {url}")
            log.info("download_start", extra={"url": url, "id": info.get("id")})
            result = ydl.process_ie_result(info, download=True)
    except DownloadError as exc:
        raise _map_error(exc) from exc
    if not isinstance(result, dict):
        raise NetworkError("yt-dlp no devolvió resultado tras descargar.")
    log.info(
        "download_ok",
        extra={"url": url, "id": result.get("id"), "filepath": result.get("filepath")},
    )
    return result
