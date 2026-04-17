"""Parser de URLs de Patreon.

Formatos soportados:
- ``https://www.patreon.com/posts/<id>``              → PostURL
- ``https://www.patreon.com/posts/<slug>-<id>``       → PostURL (con slug)
- ``https://www.patreon.com/<creator>``               → CampaignURL
- ``https://www.patreon.com/<creator>/posts``         → CampaignURL
- ``https://www.patreon.com/c/<creator>``             → CampaignURL (formato nuevo)

Tolera trailing slashes y query strings; rechaza dominios que no sean patreon.com.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse

from patreon_dl.core.errors import InvalidURLError

__all__ = ["CampaignURL", "PatreonURL", "PostURL", "parse"]


@dataclass(frozen=True)
class PatreonURL:
    raw: str
    kind: str


@dataclass(frozen=True)
class PostURL(PatreonURL):
    post_id: str
    slug: str | None

    def __init__(self, raw: str, post_id: str, slug: str | None) -> None:
        object.__setattr__(self, "raw", raw)
        object.__setattr__(self, "kind", "post")
        object.__setattr__(self, "post_id", post_id)
        object.__setattr__(self, "slug", slug)


@dataclass(frozen=True)
class CampaignURL(PatreonURL):
    creator: str

    def __init__(self, raw: str, creator: str) -> None:
        object.__setattr__(self, "raw", raw)
        object.__setattr__(self, "kind", "campaign")
        object.__setattr__(self, "creator", creator)


_CREATOR_RE = re.compile(r"^[A-Za-z0-9_\-.]{1,64}$")
_POST_TRAILING_ID_RE = re.compile(r"^(?P<slug>.+?)-(?P<id>\d+)$")
_MIN_SEGMENTS_FOR_POSTS = 2
_MIN_SEGMENTS_FOR_CAMPAIGN_C = 2
_RESERVED_SEGMENTS = frozenset(
    {
        "",
        "posts",
        "home",
        "login",
        "logout",
        "signup",
        "explore",
        "search",
        "settings",
        "messages",
        "bell",
        "help",
        "legal",
        "policy",
        "about",
        "redeem",
        "checkout",
        "api",
        "join",
        "pricing",
    }
)


def parse(url: str) -> PatreonURL:
    """Parsea una URL Patreon o lanza ``InvalidURLError``."""
    if not isinstance(url, str) or not url.strip():
        raise InvalidURLError("URL vacía o no es string.")
    raw = url.strip()
    parsed = urlparse(raw)

    if parsed.scheme not in ("http", "https"):
        raise InvalidURLError(
            f"Esquema no soportado: {parsed.scheme!r}. Usa https://www.patreon.com/..."
        )

    host = (parsed.netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host != "patreon.com":
        raise InvalidURLError(f"Dominio no soportado: {parsed.netloc!r}. Debe ser patreon.com.")

    segments = [s for s in parsed.path.split("/") if s]
    if not segments:
        raise InvalidURLError("URL sin path: ¿un post o creador?")

    # --- Posts ---
    if segments[0].lower() == "posts" and len(segments) >= _MIN_SEGMENTS_FOR_POSTS:
        tail = segments[1]
        if tail.isdigit():
            return PostURL(raw=raw, post_id=tail, slug=None)
        match = _POST_TRAILING_ID_RE.match(tail)
        if match:
            return PostURL(
                raw=raw,
                post_id=match.group("id"),
                slug=match.group("slug") or None,
            )
        raise InvalidURLError(f"Post sin ID numérico al final: {tail!r}.")

    # --- Campaign formato nuevo: /c/<creator> ---
    if segments[0].lower() == "c" and len(segments) >= _MIN_SEGMENTS_FOR_CAMPAIGN_C:
        creator = segments[1]
        if not _CREATOR_RE.match(creator):
            raise InvalidURLError(f"Nombre de creador inválido: {creator!r}.")
        return CampaignURL(raw=raw, creator=creator)

    # --- Campaign formato viejo: /<creator> o /<creator>/posts ---
    creator = segments[0]
    if creator.lower() in _RESERVED_SEGMENTS:
        raise InvalidURLError(f"Segmento reservado: {creator!r}. ¿Te falta el ID del post?")
    if not _CREATOR_RE.match(creator):
        raise InvalidURLError(f"Nombre de creador inválido: {creator!r}.")
    return CampaignURL(raw=raw, creator=creator)
