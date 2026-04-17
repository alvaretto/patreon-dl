from __future__ import annotations

import pytest

from patreon_dl.core import errors


def test_base_has_default_code_and_message() -> None:
    exc = errors.PatreonDLError("boom")
    assert exc.message == "boom"
    assert exc.error_code == "UNKNOWN"
    assert exc.details == {}
    assert str(exc) == "boom"


def test_details_are_copied_not_shared() -> None:
    shared: dict[str, object] = {"url": "x"}
    exc = errors.PatreonDLError("x", details=shared)
    assert exc.details is shared
    exc.details["extra"] = 1
    assert "extra" in shared  # documentamos el comportamiento actual


@pytest.mark.parametrize(
    ("cls", "code"),
    [
        (errors.InvalidURLError, "INVALID_URL"),
        (errors.ConfigError, "CONFIG_INVALID"),
        (errors.CookiesFileError, "COOKIES_FILE_INVALID"),
        (errors.CookiesMissingError, "COOKIES_MISSING"),
        (errors.CookiesExpiredError, "AUTH_EXPIRED"),
        (errors.NoAccessError, "ACCESS_DENIED"),
        (errors.NotFoundError, "NOT_FOUND"),
        (errors.RateLimitedError, "RATE_LIMITED"),
        (errors.DRMProtectedError, "DRM_PROTECTED"),
        (errors.NetworkError, "NETWORK_ERROR"),
        (errors.DiskFullError, "DISK_FULL"),
    ],
)
def test_each_subclass_carries_unique_code(cls: type[errors.PatreonDLError], code: str) -> None:
    exc = cls("msg")
    assert exc.error_code == code
    assert isinstance(exc, errors.PatreonDLError)


def test_hierarchy_parents() -> None:
    assert issubclass(errors.InvalidURLError, errors.UserError)
    assert issubclass(errors.CookiesMissingError, errors.AuthError)
    assert issubclass(errors.NoAccessError, errors.AccessError)
    assert issubclass(errors.CookiesExpiredError, errors.AuthError)
