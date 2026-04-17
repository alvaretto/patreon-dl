from __future__ import annotations

from pathlib import Path

import pytest

from patreon_dl.core.auth import check_cookies
from patreon_dl.core.errors import CookiesFileError, CookiesMissingError


def test_valid_cookies(valid_cookies: Path) -> None:
    status = check_cookies(valid_cookies)
    assert status.cookies_for_patreon >= 1
    assert status.has_session_hint is True
    assert status.world_readable is False


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(CookiesMissingError):
        check_cookies(tmp_path / "does-not-exist.txt")


def test_directory_instead_of_file_raises(tmp_path: Path) -> None:
    d = tmp_path / "actually_a_dir"
    d.mkdir()
    with pytest.raises(CookiesFileError):
        check_cookies(d)


def test_non_patreon_cookies_raise(not_patreon_cookies: Path) -> None:
    with pytest.raises(CookiesFileError, match=r"patreon\.com"):
        check_cookies(not_patreon_cookies)


def test_malformed_raises(malformed_cookies: Path) -> None:
    with pytest.raises(CookiesFileError):
        check_cookies(malformed_cookies)


def test_world_readable_flag(valid_cookies: Path) -> None:
    valid_cookies.chmod(0o644)
    status = check_cookies(valid_cookies)
    assert status.world_readable is True


def test_without_session_cookie(tmp_path: Path) -> None:
    p = tmp_path / "cookies.txt"
    p.write_text(
        "# Netscape HTTP Cookie File\n"
        ".patreon.com\tTRUE\t/\tTRUE\t9999999999\tsome_other_name\tvalue\n",
        encoding="utf-8",
    )
    p.chmod(0o600)
    status = check_cookies(p)
    assert status.cookies_for_patreon == 1
    assert status.has_session_hint is False
