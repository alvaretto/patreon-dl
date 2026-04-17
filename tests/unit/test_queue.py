from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from patreon_dl.core.config import Config
from patreon_dl.core.errors import (
    CookiesExpiredError,
    DRMProtectedError,
    NetworkError,
    NoAccessError,
    NotFoundError,
    RateLimitedError,
)
from patreon_dl.core.queue import DownloadQueue, Job

pytestmark = pytest.mark.asyncio


def _cfg(tmp_path: Path, valid_cookies: Path, **overrides: Any) -> Config:
    """Build a ``Config`` for tests con valores seguros (no tope clampado)."""
    return Config(
        cookies_path=valid_cookies,
        download_dir=tmp_path / "downloads",
        log_dir=tmp_path / "logs",
        concurrent=overrides.get("concurrent", 2),
        rate_limit_mbps=overrides.get("rate_limit_mbps", 1.0),
        request_delay_s=overrides.get("request_delay_s", 1.0),
        max_retries_429=overrides.get("max_retries_429", 2),
    )


@pytest.fixture(autouse=True)
def _instant_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reemplaza ``_sleep`` del módulo queue por un no-op.

    Parchear ``asyncio.sleep`` globalmente rompe pytest-asyncio, por eso
    existe la indirección ``_sleep`` en ``queue.py``.
    """

    async def fast(_seconds: float) -> None:
        await asyncio.sleep(0)

    monkeypatch.setattr("patreon_dl.core.queue._sleep", fast)


async def test_successful_download(tmp_path: Path, valid_cookies: Path) -> None:
    calls: list[str] = []

    def fake_downloader(url: str, _cfg: Config, _out: Path, _hook: Any) -> dict[str, Any]:
        calls.append(url)
        return {"id": "x", "title": "ok"}

    q = DownloadQueue(_cfg(tmp_path, valid_cookies), downloader_fn=fake_downloader)
    job = q.enqueue("https://www.patreon.com/posts/1")
    await q.run()
    assert job.status == "completed"
    assert job.info == {"id": "x", "title": "ok"}
    assert calls == ["https://www.patreon.com/posts/1"]


async def test_no_access_is_fatal_for_job_but_not_queue(
    tmp_path: Path, valid_cookies: Path
) -> None:
    def fake(url: str, *_a: Any, **_k: Any) -> dict[str, Any]:
        if "bad" in url:
            raise NoAccessError("403")
        return {"id": "ok"}

    q = DownloadQueue(_cfg(tmp_path, valid_cookies), downloader_fn=fake)
    bad = q.enqueue("https://www.patreon.com/posts/bad-1")
    good = q.enqueue("https://www.patreon.com/posts/2")
    await q.run()
    assert bad.status == "failed"
    assert isinstance(bad.error, NoAccessError)
    assert good.status == "completed"


async def test_not_found_is_fatal_per_job(tmp_path: Path, valid_cookies: Path) -> None:
    def fake(*_a: Any, **_k: Any) -> dict[str, Any]:
        raise NotFoundError("404")

    q = DownloadQueue(_cfg(tmp_path, valid_cookies), downloader_fn=fake)
    job = q.enqueue("https://www.patreon.com/posts/1")
    await q.run()
    assert job.status == "failed"
    assert isinstance(job.error, NotFoundError)


async def test_drm_is_fatal_per_job(tmp_path: Path, valid_cookies: Path) -> None:
    def fake(*_a: Any, **_k: Any) -> dict[str, Any]:
        raise DRMProtectedError("widevine")

    q = DownloadQueue(_cfg(tmp_path, valid_cookies), downloader_fn=fake)
    job = q.enqueue("https://www.patreon.com/posts/1")
    await q.run()
    assert job.status == "failed"
    assert isinstance(job.error, DRMProtectedError)


async def test_rate_limit_retries_then_fails(tmp_path: Path, valid_cookies: Path) -> None:
    count = {"n": 0}

    def fake(*_a: Any, **_k: Any) -> dict[str, Any]:
        count["n"] += 1
        raise RateLimitedError("429")

    cfg = _cfg(tmp_path, valid_cookies, max_retries_429=2)
    q = DownloadQueue(cfg, downloader_fn=fake)
    job = q.enqueue("https://www.patreon.com/posts/1")
    await q.run()
    assert job.status == "failed"
    assert isinstance(job.error, RateLimitedError)
    # 1 intento inicial + max_retries reintentos
    assert count["n"] == cfg.max_retries_429 + 1


async def test_cookies_expired_halts_queue(tmp_path: Path, valid_cookies: Path) -> None:
    call_log: list[str] = []

    def fake(url: str, *_a: Any, **_k: Any) -> dict[str, Any]:
        call_log.append(url)
        raise CookiesExpiredError("401")

    q = DownloadQueue(_cfg(tmp_path, valid_cookies, concurrent=1), downloader_fn=fake)
    first = q.enqueue("https://www.patreon.com/posts/1")
    second = q.enqueue("https://www.patreon.com/posts/2")
    await q.run()
    assert first.status == "failed"
    assert isinstance(first.error, CookiesExpiredError)
    # Segunda debe quedar cancelada
    assert second.status == "cancelled"
    assert call_log == ["https://www.patreon.com/posts/1"]


async def test_network_error_retries_then_fails(tmp_path: Path, valid_cookies: Path) -> None:
    n = {"c": 0}

    def fake(*_a: Any, **_k: Any) -> dict[str, Any]:
        n["c"] += 1
        raise NetworkError("dns fail")

    q = DownloadQueue(_cfg(tmp_path, valid_cookies), downloader_fn=fake)
    job = q.enqueue("https://www.patreon.com/posts/1")
    await q.run()
    assert job.status == "failed"
    assert isinstance(job.error, NetworkError)
    # 1 inicial + 3 reintentos = 4
    assert n["c"] == 4


async def test_progress_cb_invoked(tmp_path: Path, valid_cookies: Path) -> None:
    seen: list[tuple[Job, dict[str, Any]]] = []

    def cb(job: Job, hook: dict[str, Any]) -> None:
        seen.append((job, hook))

    def fake(_url: str, _cfg: Config, _out: Path, hook: Any) -> dict[str, Any]:
        hook({"status": "downloading", "downloaded_bytes": 100, "total_bytes": 200})
        return {"id": "ok"}

    q = DownloadQueue(_cfg(tmp_path, valid_cookies), progress_cb=cb, downloader_fn=fake)
    q.enqueue("https://www.patreon.com/posts/1")
    await q.run()
    assert len(seen) == 1
    assert seen[0][1]["status"] == "downloading"
