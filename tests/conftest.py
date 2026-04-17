"""Fixtures compartidos."""

from __future__ import annotations

from pathlib import Path

import pytest

from patreon_dl.core.config import Config

_NETSCAPE_HEADER = (
    "# Netscape HTTP Cookie File\n"
    "# http://curl.haxx.se/rfc/cookie_spec.html\n"
    "# This is a generated file!  Do not edit.\n\n"
)

_VALID_COOKIES = (
    _NETSCAPE_HEADER
    + ".patreon.com\tTRUE\t/\tTRUE\t9999999999\tsession_id\tdeadbeef1234\n"
    + ".patreon.com\tTRUE\t/\tTRUE\t9999999999\tpatreon_device_id\tabc123\n"
)

_EXPIRED_COOKIES = _NETSCAPE_HEADER + ".patreon.com\tTRUE\t/\tTRUE\t1\tsession_id\texpired\n"

_NOT_PATREON_COOKIES = _NETSCAPE_HEADER + ".google.com\tTRUE\t/\tTRUE\t9999999999\tfoo\tbar\n"


@pytest.fixture
def valid_cookies(tmp_path: Path) -> Path:
    p = tmp_path / "cookies.txt"
    p.write_text(_VALID_COOKIES, encoding="utf-8")
    p.chmod(0o600)
    return p


@pytest.fixture
def expired_cookies(tmp_path: Path) -> Path:
    p = tmp_path / "cookies.txt"
    p.write_text(_EXPIRED_COOKIES, encoding="utf-8")
    p.chmod(0o600)
    return p


@pytest.fixture
def not_patreon_cookies(tmp_path: Path) -> Path:
    p = tmp_path / "cookies.txt"
    p.write_text(_NOT_PATREON_COOKIES, encoding="utf-8")
    p.chmod(0o600)
    return p


@pytest.fixture
def malformed_cookies(tmp_path: Path) -> Path:
    p = tmp_path / "cookies.txt"
    p.write_text("not a netscape file at all\nsome random junk\n", encoding="utf-8")
    return p


@pytest.fixture
def test_config(tmp_path: Path, valid_cookies: Path) -> Config:
    return Config(
        cookies_path=valid_cookies,
        download_dir=tmp_path / "downloads",
        log_dir=tmp_path / "logs",
        concurrent=1,
        rate_limit_mbps=1.0,
        request_delay_s=1.0,
        max_retries_429=1,
    )
