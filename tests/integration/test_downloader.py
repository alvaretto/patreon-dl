"""Tests del wrapper yt-dlp con mocks (sin red).

No usamos VCR.py porque para grabar cassettes reales habría que hacer
requests auténticos a Patreon, cosa que evitamos en CI. Mockear
``yt_dlp.YoutubeDL`` nos da cobertura suficiente de la lógica que nos
pertenece: construcción de opts, detección de DRM y mapeo de errores.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yt_dlp
from yt_dlp.utils import DownloadError

from patreon_dl.core import downloader as dl
from patreon_dl.core.config import Config
from patreon_dl.core.errors import (
    CookiesExpiredError,
    DRMProtectedError,
    NetworkError,
    NoAccessError,
    NotFoundError,
    RateLimitedError,
)

_FAKE_FILEPATH = "fake-download.mp4"


class _FakeYDL:
    """Reemplazo de yt_dlp.YoutubeDL que devuelve lo que se le indique."""

    def __init__(
        self,
        info: dict[str, Any] | None = None,
        raise_extract: Exception | None = None,
        raise_process: Exception | None = None,
    ) -> None:
        self._info = info
        self._raise_extract = raise_extract
        self._raise_process = raise_process
        self.opts_received: dict[str, Any] | None = None

    def extract_info(self, _url: str, download: bool = True) -> dict[str, Any] | None:
        _ = download
        if self._raise_extract is not None:
            raise self._raise_extract
        return self._info

    def process_ie_result(
        self,
        info: dict[str, Any],
        download: bool = True,
    ) -> dict[str, Any]:
        _ = download
        if self._raise_process is not None:
            raise self._raise_process
        return {**info, "filepath": _FAKE_FILEPATH}


class _FakeYDLContext:
    def __init__(self, instance: _FakeYDL) -> None:
        self.instance = instance

    def __enter__(self) -> _FakeYDL:
        return self.instance

    def __exit__(self, *exc: Any) -> None:
        return None


@pytest.fixture
def cfg(tmp_path: Path, valid_cookies: Path) -> Config:
    return Config(
        cookies_path=valid_cookies,
        download_dir=tmp_path / "downloads",
        log_dir=tmp_path / "logs",
    )


class TestBuildYDLOpts:
    def test_sets_cookiefile(self, cfg: Config) -> None:
        opts = dl.build_ydl_opts(cfg, cfg.expanded_download_dir())
        assert opts["cookiefile"] == str(cfg.expanded_cookies_path())

    def test_converts_rate_limit_to_bytes(self, cfg: Config) -> None:
        opts = dl.build_ydl_opts(cfg, cfg.expanded_download_dir())
        assert opts["ratelimit"] == int(cfg.rate_limit_mbps * 1024 * 1024)

    def test_no_retries_by_default(self, cfg: Config) -> None:
        opts = dl.build_ydl_opts(cfg, cfg.expanded_download_dir())
        assert opts["retries"] == 0

    def test_dry_run_sets_skip_download(self, cfg: Config) -> None:
        opts = dl.build_ydl_opts(cfg, cfg.expanded_download_dir(), dry_run=True)
        assert opts["skip_download"] is True

    def test_progress_hook_is_registered(self, cfg: Config) -> None:
        def h(_: dict[str, Any]) -> None:
            pass

        opts = dl.build_ydl_opts(cfg, cfg.expanded_download_dir(), progress_hook=h)
        assert opts["progress_hooks"] == [h]

    def test_geo_bypass_disabled(self, cfg: Config) -> None:
        opts = dl.build_ydl_opts(cfg, cfg.expanded_download_dir())
        assert opts["geo_bypass"] is False


class TestDetectDRM:
    def test_no_drm(self) -> None:
        assert dl._detect_drm({"formats": [{"protocol": "https"}]}) is False

    def test_has_drm_flag(self) -> None:
        assert dl._detect_drm({"_has_drm": True}) is True

    def test_format_with_drm_flag(self) -> None:
        assert dl._detect_drm({"formats": [{"has_drm": True}]}) is True

    def test_widevine_in_drm_str(self) -> None:
        assert dl._detect_drm({"formats": [{"_drm": "widevine-cenc"}]}) is True

    def test_empty(self) -> None:
        assert dl._detect_drm({}) is False


class TestErrorMapping:
    @pytest.mark.parametrize(
        ("raw", "expected_cls"),
        [
            ("HTTP Error 401: Unauthorized", CookiesExpiredError),
            ("Unauthorized", CookiesExpiredError),
            ("HTTP Error 403: Forbidden", NoAccessError),
            ("HTTP Error 404: Not Found", NotFoundError),
            ("HTTP Error 429: Too Many Requests", RateLimitedError),
            ("Connection timed out", NetworkError),
            ("unknown weirdness", NetworkError),  # default
        ],
    )
    def test_maps_known_strings(self, raw: str, expected_cls: type[Exception]) -> None:
        mapped = dl._map_error(RuntimeError(raw))
        assert isinstance(mapped, expected_cls)


class TestExtractInfoAndDownload:
    def test_extract_info_returns_dict(self, cfg: Config, monkeypatch: pytest.MonkeyPatch) -> None:
        fake = _FakeYDL(info={"id": "x", "formats": [{"protocol": "https"}]})
        monkeypatch.setattr(yt_dlp, "YoutubeDL", lambda *_a, **_k: _FakeYDLContext(fake))
        info = dl.extract_info("https://www.patreon.com/posts/1", cfg)
        assert info["id"] == "x"

    def test_extract_info_drm_raises(self, cfg: Config, monkeypatch: pytest.MonkeyPatch) -> None:
        fake = _FakeYDL(info={"_has_drm": True})
        monkeypatch.setattr(yt_dlp, "YoutubeDL", lambda *_a, **_k: _FakeYDLContext(fake))
        with pytest.raises(DRMProtectedError):
            dl.extract_info("https://www.patreon.com/posts/1", cfg)

    def test_extract_info_401_mapped(self, cfg: Config, monkeypatch: pytest.MonkeyPatch) -> None:
        fake = _FakeYDL(raise_extract=DownloadError("HTTP Error 401: Unauthorized"))
        monkeypatch.setattr(yt_dlp, "YoutubeDL", lambda *_a, **_k: _FakeYDLContext(fake))
        with pytest.raises(CookiesExpiredError):
            dl.extract_info("https://www.patreon.com/posts/1", cfg)

    def test_extract_info_403_mapped(self, cfg: Config, monkeypatch: pytest.MonkeyPatch) -> None:
        fake = _FakeYDL(raise_extract=DownloadError("HTTP Error 403: Forbidden"))
        monkeypatch.setattr(yt_dlp, "YoutubeDL", lambda *_a, **_k: _FakeYDLContext(fake))
        with pytest.raises(NoAccessError):
            dl.extract_info("https://www.patreon.com/posts/1", cfg)

    def test_extract_info_none_raises(self, cfg: Config, monkeypatch: pytest.MonkeyPatch) -> None:
        fake = _FakeYDL(info=None)
        monkeypatch.setattr(yt_dlp, "YoutubeDL", lambda *_a, **_k: _FakeYDLContext(fake))
        with pytest.raises(NetworkError):
            dl.extract_info("https://www.patreon.com/posts/1", cfg)

    def test_download_happy_path(self, cfg: Config, monkeypatch: pytest.MonkeyPatch) -> None:
        fake = _FakeYDL(info={"id": "x", "formats": [{"protocol": "https"}]})
        monkeypatch.setattr(yt_dlp, "YoutubeDL", lambda *_a, **_k: _FakeYDLContext(fake))
        result = dl.download("https://www.patreon.com/posts/1", cfg, cfg.expanded_download_dir())
        assert result["id"] == "x"
        assert result["filepath"] == _FAKE_FILEPATH

    def test_download_429_mapped(self, cfg: Config, monkeypatch: pytest.MonkeyPatch) -> None:
        fake = _FakeYDL(raise_extract=DownloadError("HTTP Error 429: Too Many Requests"))
        monkeypatch.setattr(yt_dlp, "YoutubeDL", lambda *_a, **_k: _FakeYDLContext(fake))
        with pytest.raises(RateLimitedError):
            dl.download("https://www.patreon.com/posts/1", cfg, cfg.expanded_download_dir())
