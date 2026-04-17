from __future__ import annotations

import warnings
from pathlib import Path

import pytest

from patreon_dl.core import config as config_mod
from patreon_dl.core.config import Config, load, save
from patreon_dl.core.errors import ConfigError


def test_defaults() -> None:
    c = Config()
    assert c.concurrent == 2
    assert c.rate_limit_mbps == 2.0
    assert c.request_delay_s == 1.0
    assert c.name_template.endswith(".%(ext)s")


def test_concurrent_clamped_to_2() -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        c = Config(concurrent=99)
    assert c.concurrent == 2
    assert any("concurrent" in str(w.message) for w in caught)


def test_rate_limit_clamped_to_5() -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        c = Config(rate_limit_mbps=999.0)
    assert c.rate_limit_mbps == 5.0
    assert any("rate_limit_mbps" in str(w.message) for w in caught)


def test_request_delay_clamped_to_1() -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        c = Config(request_delay_s=0.1)
    assert c.request_delay_s == 1.0
    assert any("request_delay_s" in str(w.message) for w in caught)


def test_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATREON_DL_CONCURRENT", "1")
    monkeypatch.setenv("PATREON_DL_RATE_LIMIT_MBPS", "3.5")
    c = Config()
    assert c.concurrent == 1
    assert c.rate_limit_mbps == 3.5


def test_toml_roundtrip(tmp_path: Path) -> None:
    original = Config(
        cookies_path=tmp_path / "cookies.txt",
        download_dir=tmp_path / "downloads",
        log_dir=tmp_path / "logs",
        concurrent=1,
        rate_limit_mbps=3.0,
    )
    path = tmp_path / "config.toml"
    save(original, path)
    assert path.exists()
    loaded = load(path)
    assert loaded.concurrent == 1
    assert loaded.rate_limit_mbps == 3.0
    assert loaded.cookies_path == (tmp_path / "cookies.txt")


def test_load_missing_returns_defaults(tmp_path: Path) -> None:
    c = load(tmp_path / "nope.toml")
    assert c.concurrent == 2


def test_load_invalid_toml_raises(tmp_path: Path) -> None:
    p = tmp_path / "bad.toml"
    p.write_text("not = valid = toml", encoding="utf-8")
    with pytest.raises(ConfigError):
        load(p)


def test_load_invalid_values_raises(tmp_path: Path) -> None:
    p = tmp_path / "bad.toml"
    p.write_text('concurrent = "not-a-number"\n', encoding="utf-8")
    with pytest.raises(ConfigError):
        load(p)


def test_default_config_path_is_under_home() -> None:
    p = config_mod.default_config_path()
    assert p.parts[-1] == "config.toml"
    assert ".patreon-dl" in p.parts


def test_expanded_paths_resolve_tilde() -> None:
    c = Config(cookies_path=Path("~/x.txt"), download_dir=Path("~/vids"))
    assert str(c.expanded_cookies_path()).startswith(str(Path.home()))
    assert str(c.expanded_download_dir()).startswith(str(Path.home()))
