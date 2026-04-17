"""Render de plantillas de nombre y sanitización cross-platform.

Aunque yt-dlp ya soporta su propio ``outtmpl`` con la misma sintaxis ``%(key)s``,
exponemos este módulo para (1) previsualizar nombres en la CLI antes de bajar y
(2) loguear el destino esperado en los JSONL.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import PurePosixPath

__all__ = ["DEFAULT_TEMPLATE", "render", "sanitize_component"]

DEFAULT_TEMPLATE = "%(uploader)s/%(upload_date)s - %(title)s [%(id)s].%(ext)s"

# Caracteres prohibidos en filenames Windows + control chars.
_FORBIDDEN_CHARS = re.compile(r'[\x00-\x1f<>:"/\\|?*]')
_MULTI_UNDERSCORE = re.compile(r"_{2,}")
_TOKEN_RE = re.compile(r"%\((?P<key>\w+)\)s")
_WINDOWS_RESERVED = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)

_MAX_COMPONENT_LEN = 200


def sanitize_component(raw: object, max_len: int = _MAX_COMPONENT_LEN) -> str:
    """Sanitiza UN componente del path (no separadores ``/``).

    - Normaliza a NFKC para evitar homógrafos.
    - Reemplaza chars prohibidos (``<>:"/\\|?*`` y control) por ``_``.
    - Colapsa guiones-bajos repetidos.
    - Recorta espacios y puntos al inicio/fin (Windows).
    - Evita nombres reservados de Windows.
    - Trunca a ``max_len``.
    - Si queda vacío, devuelve ``"_"``.
    """
    s = unicodedata.normalize("NFKC", str(raw))
    s = _FORBIDDEN_CHARS.sub("_", s)
    s = _MULTI_UNDERSCORE.sub("_", s)
    s = s.strip(" .")
    if s.upper().split(".")[0] in _WINDOWS_RESERVED:
        s = f"_{s}"
    if not s:
        return "_"
    return s[:max_len]


def render(template: str, values: dict[str, object]) -> PurePosixPath:
    """Renderiza ``template`` con ``values`` y devuelve un path POSIX relativo.

    Los valores se sanitizan antes de sustituir. Los segmentos se separan por
    ``/`` en el template; cada segmento se sanitiza independientemente tras el
    render para preservar el separador.

    Keys ausentes se reemplazan por ``"_"`` (para evitar filenames con ``%(x)s``
    literal).
    """
    safe: dict[str, str] = {k: sanitize_component(v) for k, v in values.items()}

    def _replace(match: re.Match[str]) -> str:
        key = match.group("key")
        return safe.get(key, "_")

    rendered = _TOKEN_RE.sub(_replace, template)
    parts = [sanitize_component(p) for p in rendered.split("/") if p]
    if not parts:
        return PurePosixPath("_")
    return PurePosixPath(*parts)
