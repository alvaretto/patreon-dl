from __future__ import annotations

import json
import logging
from pathlib import Path

from patreon_dl.core.logging_setup import JsonlFormatter, get_logger, setup_logging


def _read_lines(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def test_jsonl_line_has_core_fields(tmp_path: Path) -> None:
    setup_logging(tmp_path / "logs", level=logging.DEBUG)
    log = get_logger("test")
    log.info("hola", extra={"url": "http://x", "job_id": 7})
    for handler in logging.getLogger("patreon_dl").handlers:
        handler.flush()

    records = _read_lines(tmp_path / "logs" / "patreon-dl.jsonl")
    assert len(records) == 1
    rec = records[0]
    assert rec["level"] == "INFO"
    assert rec["msg"] == "hola"
    assert rec["url"] == "http://x"
    assert rec["job_id"] == 7
    assert rec["logger"] == "patreon_dl.test"
    assert "ts" in rec


def test_setup_is_idempotent(tmp_path: Path) -> None:
    setup_logging(tmp_path / "logs")
    setup_logging(tmp_path / "logs")
    logger = logging.getLogger("patreon_dl")
    # Debe haber exactamente 1 handler (file) — no 2.
    assert len(logger.handlers) == 1


def test_exception_is_serialized(tmp_path: Path) -> None:
    setup_logging(tmp_path / "logs")
    log = get_logger("test")
    try:
        raise ValueError("boom")
    except ValueError:
        log.exception("oops")
    for handler in logging.getLogger("patreon_dl").handlers:
        handler.flush()
    records = _read_lines(tmp_path / "logs" / "patreon-dl.jsonl")
    assert any("boom" in str(r.get("exc", "")) for r in records)


def test_non_json_serializable_extra_falls_back_to_str(tmp_path: Path) -> None:
    setup_logging(tmp_path / "logs")
    log = get_logger("test")

    class Opaque:
        def __repr__(self) -> str:
            return "<Opaque>"

    log.info("x", extra={"obj": Opaque()})
    for handler in logging.getLogger("patreon_dl").handlers:
        handler.flush()
    records = _read_lines(tmp_path / "logs" / "patreon-dl.jsonl")
    assert records[-1]["obj"] == "<Opaque>"


def test_formatter_direct() -> None:
    rec = logging.LogRecord(
        name="patreon_dl.x",
        level=logging.INFO,
        pathname="x.py",
        lineno=1,
        msg="hi",
        args=(),
        exc_info=None,
    )
    rec.url = "http://y"
    out = JsonlFormatter().format(rec)
    data = json.loads(out)
    assert data["msg"] == "hi"
    assert data["url"] == "http://y"
