"""Cola asíncrona de descargas con rate-limit y manejo de errores.

Diseño:
- Semáforo con ``config.concurrent`` permisos (tope duro 2).
- Throttle global: ``request_delay_s`` entre entradas al downloader.
- Retries: 429 → backoff exponencial con jitter (máx ``max_retries_429``),
  NetworkError → 30 s x 3 reintentos.
- Fatales: NoAccess, NotFound, DRM, cookies expiradas → no retry.
- Cookies expiradas → pausa la cola completa y aborta pendientes.
"""

from __future__ import annotations

import asyncio
import random
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from patreon_dl.core import downloader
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

__all__ = ["DownloadQueue", "Job", "JobStatus"]

log = get_logger("queue")

_MAX_NETWORK_RETRIES = 3
_NETWORK_RETRY_DELAY_S = 30.0


# Indirección para sleep: los tests parchean ``patreon_dl.core.queue._sleep``
# sin tocar ``asyncio.sleep`` globalmente (que rompería pytest-asyncio).
async def _sleep(seconds: float) -> None:
    await asyncio.sleep(seconds)


JobStatus = str  # "pending" | "running" | "completed" | "failed" | "cancelled"


@dataclass
class Job:
    url: str
    status: JobStatus = "pending"
    error: PatreonDLError | None = None
    info: dict[str, Any] | None = None
    retries_429: int = 0
    retries_network: int = 0
    progress: dict[str, Any] = field(default_factory=dict)


ProgressCallback = Callable[["Job", dict[str, Any]], None]


class DownloadQueue:
    def __init__(
        self,
        config: Config,
        *,
        progress_cb: ProgressCallback | None = None,
        downloader_fn: Callable[..., dict[str, Any]] | None = None,
    ) -> None:
        self.config = config
        self._progress_cb = progress_cb
        self._downloader_fn = downloader_fn or downloader.download
        self._semaphore = asyncio.Semaphore(config.concurrent)
        self._jobs: list[Job] = []
        self._paused = asyncio.Event()
        self._paused.set()  # set = NOT paused
        self._halted = asyncio.Event()  # set = stop all workers
        self._throttle_lock = asyncio.Lock()
        self._last_request_ts: float = 0.0

    # --- API pública ---

    @property
    def jobs(self) -> list[Job]:
        return list(self._jobs)

    def enqueue(self, url: str) -> Job:
        job = Job(url=url)
        self._jobs.append(job)
        log.debug("enqueued", extra={"url": url})
        return job

    def pause(self) -> None:
        self._paused.clear()
        log.info("queue_paused")

    def resume(self) -> None:
        self._paused.set()
        log.info("queue_resumed")

    async def run(self) -> list[Job]:
        tasks = [asyncio.create_task(self._run_job(j)) for j in self._jobs]
        await asyncio.gather(*tasks, return_exceptions=False)
        return self._jobs

    # --- Internals ---

    async def _throttle(self) -> None:
        async with self._throttle_lock:
            loop = asyncio.get_running_loop()
            now = loop.time()
            wait = self.config.request_delay_s - (now - self._last_request_ts)
            if wait > 0:
                await _sleep(wait)
            self._last_request_ts = loop.time()

    def _on_progress(self, job: Job, hook: dict[str, Any]) -> None:
        job.progress = {
            "status": hook.get("status"),
            "downloaded_bytes": hook.get("downloaded_bytes"),
            "total_bytes": hook.get("total_bytes") or hook.get("total_bytes_estimate"),
            "speed": hook.get("speed"),
            "eta": hook.get("eta"),
        }
        if self._progress_cb is not None:
            try:
                self._progress_cb(job, hook)
            except Exception as exc:
                # No queremos que un bug en la UI tumbe la cola.
                log.warning("progress_cb_failed", extra={"cause": str(exc)})

    async def _run_job(self, job: Job) -> None:  # noqa: PLR0911, PLR0912
        # La máquina de estados de reintentos es inherentemente ramificada:
        # 6 tipos de excepcion x (retry | fatal | halt).
        async with self._semaphore:
            while True:
                if self._halted.is_set() or job.status == "cancelled":
                    if job.status == "pending":
                        job.status = "cancelled"
                    return
                await self._paused.wait()
                if self._halted.is_set() or job.status == "cancelled":
                    if job.status == "pending":
                        job.status = "cancelled"
                    return
                await self._throttle()
                job.status = "running"
                try:
                    loop = asyncio.get_running_loop()
                    info = await loop.run_in_executor(
                        None,
                        self._invoke_downloader,
                        job,
                    )
                except CookiesExpiredError as exc:
                    job.error = exc
                    job.status = "failed"
                    log.error(
                        "cookies_expired_halt",
                        extra={"url": job.url, "error_code": exc.error_code},
                    )
                    self._halt()
                    return
                except (NoAccessError, NotFoundError, DRMProtectedError) as exc:
                    job.error = exc
                    job.status = "failed"
                    log.warning(
                        "job_skipped",
                        extra={"url": job.url, "error_code": exc.error_code},
                    )
                    return
                except RateLimitedError as exc:
                    if job.retries_429 >= self.config.max_retries_429:
                        job.error = exc
                        job.status = "failed"
                        log.error(
                            "rate_limit_exhausted",
                            extra={"url": job.url, "retries": job.retries_429},
                        )
                        self._halt()
                        return
                    job.retries_429 += 1
                    # Jitter no-cripto: solo añade dispersión al backoff.
                    delay = min(60.0, 2**job.retries_429 + random.uniform(0, 1))  # noqa: S311
                    log.warning(
                        "rate_limited_retry",
                        extra={"url": job.url, "delay_s": delay, "attempt": job.retries_429},
                    )
                    await _sleep(delay)
                    continue
                except NetworkError as exc:
                    if job.retries_network >= _MAX_NETWORK_RETRIES:
                        job.error = exc
                        job.status = "failed"
                        return
                    job.retries_network += 1
                    log.warning(
                        "network_retry",
                        extra={"url": job.url, "attempt": job.retries_network},
                    )
                    await _sleep(_NETWORK_RETRY_DELAY_S)
                    continue
                except PatreonDLError as exc:
                    job.error = exc
                    job.status = "failed"
                    return
                else:
                    job.info = info
                    job.status = "completed"
                    return

    def _invoke_downloader(self, job: Job) -> dict[str, Any]:
        return self._downloader_fn(
            job.url,
            self.config,
            self.config.expanded_download_dir(),
            lambda hook: self._on_progress(job, hook),
        )

    def _halt(self) -> None:
        """Detiene toda la cola y marca pendientes como cancelados."""
        self._halted.set()
        self._paused.set()  # desbloquea a los workers esperando
        for job in self._jobs:
            if job.status == "pending":
                job.status = "cancelled"
