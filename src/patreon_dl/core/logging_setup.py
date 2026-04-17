"""Logging estructurado JSONL con rotación diaria.

Uso:
    from patreon_dl.core.logging_setup import setup_logging, get_logger

    setup_logging(Path("~/.patreon-dl/logs").expanduser())
    log = get_logger("downloader")
    log.info("started", extra={"url": url, "job_id": 42})
"""

from __future__ import annotations

import json
import logging
import logging.handlers
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

__all__ = ["JsonlFormatter", "get_logger", "setup_logging"]

_LOGGER_ROOT = "patreon_dl"

# Atributos estándar de logging.LogRecord — no los replicamos en el JSON.
_STANDARD_ATTRS = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "message",
        "module",
        "msecs",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
        "taskName",
    }
)


def _json_safe(value: Any) -> Any:
    try:
        json.dumps(value)
        return value
    except (TypeError, ValueError):
        return str(value)


class JsonlFormatter(logging.Formatter):
    """Serializa cada ``LogRecord`` como una línea JSON.

    Cualquier clave pasada en ``extra={...}`` se añade al objeto raíz,
    siempre que no colisione con los nombres estándar.
    """

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        for key, value in record.__dict__.items():
            if key in _STANDARD_ATTRS or key.startswith("_"):
                continue
            if key in payload:
                continue
            payload[key] = _json_safe(value)
        return json.dumps(payload, ensure_ascii=False, default=str)


def setup_logging(
    log_dir: Path,
    *,
    level: int = logging.INFO,
    retention_days: int = 30,
    also_stderr: bool = False,
) -> logging.Logger:
    """Configura el logger raíz ``patreon_dl`` de forma idempotente."""
    log_dir = log_dir.expanduser()
    log_dir.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger(_LOGGER_ROOT)
    logger.setLevel(level)
    logger.propagate = False

    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()

    file_handler = logging.handlers.TimedRotatingFileHandler(
        log_dir / "patreon-dl.jsonl",
        when="midnight",
        backupCount=retention_days,
        encoding="utf-8",
        utc=True,
    )
    file_handler.setFormatter(JsonlFormatter())
    logger.addHandler(file_handler)

    if also_stderr:
        stderr_handler = logging.StreamHandler()
        stderr_handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-5s %(name)s: %(message)s")
        )
        logger.addHandler(stderr_handler)

    return logger


def get_logger(name: str | None = None) -> logging.Logger:
    """Devuelve un logger hijo de ``patreon_dl``."""
    if name is None:
        return logging.getLogger(_LOGGER_ROOT)
    return logging.getLogger(f"{_LOGGER_ROOT}.{name}")
