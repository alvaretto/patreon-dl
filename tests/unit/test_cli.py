from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from patreon_dl import __version__
from patreon_dl.cli.main import app
from patreon_dl.core.config import Config
from patreon_dl.core.errors import (
    CookiesExpiredError,
    InvalidURLError,
    NoAccessError,
    NotFoundError,
)
from patreon_dl.core.queue import Job
from patreon_dl.core.urls import parse as parse_url


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture(autouse=True)
def _patch_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, valid_cookies: Path) -> Config:
    """Forza que ``config.load()`` devuelva una Config segura para tests."""
    cfg = Config(
        cookies_path=valid_cookies,
        download_dir=tmp_path / "downloads",
        log_dir=tmp_path / "logs",
    )
    monkeypatch.setattr("patreon_dl.cli.main.config_mod.load", lambda: cfg)
    monkeypatch.setattr(
        "patreon_dl.cli.main.config_mod.default_config_path",
        lambda: tmp_path / ".patreon-dl" / "config.toml",
    )
    return cfg


class TestVersion:
    def test_version_flag(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["--version"])
        assert result.exit_code == 0
        assert __version__ in result.output

    def test_version_subcommand(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["version"])
        assert result.exit_code == 0
        assert __version__ in result.output

    def test_help_shows_all_commands(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["--help"])
        assert result.exit_code == 0
        for cmd in ("download", "batch", "verify-cookies", "config", "version"):
            assert cmd in result.output


class TestVerifyCookies:
    def test_valid(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["verify-cookies"])
        assert result.exit_code == 0
        assert "cookies para patreon.com" in result.output

    def test_missing_cookies_exits_2(
        self, runner: CliRunner, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setattr(
            "patreon_dl.cli.main.config_mod.load",
            lambda: Config(
                cookies_path=tmp_path / "nope.txt",
                download_dir=tmp_path / "d",
                log_dir=tmp_path / "l",
            ),
        )
        result = runner.invoke(app, ["verify-cookies"])
        assert result.exit_code == 2


class TestDownloadDryRun:
    def test_dry_run_prints_formats(
        self, runner: CliRunner, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        info = {
            "title": "Mi video",
            "uploader": "Creator",
            "id": "42",
            "formats": [
                {"format_id": "720p", "ext": "mp4", "resolution": "1280x720"},
                {"format_id": "1080p", "ext": "mp4", "resolution": "1920x1080"},
            ],
        }
        monkeypatch.setattr("patreon_dl.cli.main.extract_info", lambda _u, _c: info)
        result = runner.invoke(app, ["download", "https://www.patreon.com/posts/42", "--dry-run"])
        assert result.exit_code == 0
        assert "Mi video" in result.output
        assert "720p" in result.output
        assert "1080p" in result.output

    def test_invalid_url_exit_2(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["download", "not-a-url", "--dry-run"])
        assert result.exit_code == 2
        assert "URL inválida" in result.output

    def test_dry_run_auth_expired_exit_4(
        self, runner: CliRunner, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def boom(*_a: Any, **_k: Any) -> dict[str, Any]:
            raise CookiesExpiredError("expiradas")

        monkeypatch.setattr("patreon_dl.cli.main.extract_info", boom)
        result = runner.invoke(app, ["download", "https://www.patreon.com/posts/42", "--dry-run"])
        assert result.exit_code == 4

    def test_dry_run_no_access_exit_1(
        self, runner: CliRunner, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def boom(*_a: Any, **_k: Any) -> dict[str, Any]:
            raise NoAccessError("403")

        monkeypatch.setattr("patreon_dl.cli.main.extract_info", boom)
        result = runner.invoke(app, ["download", "https://www.patreon.com/posts/42", "--dry-run"])
        assert result.exit_code == 1


class TestDownloadReal:
    def test_download_happy_path(
        self,
        runner: CliRunner,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        async def fake_run(urls: list[str], _cfg: Config) -> list[Job]:
            return [Job(url=urls[0], status="completed", info={"id": "x"})]

        monkeypatch.setattr("patreon_dl.cli.main._run_download_queue", fake_run)
        result = runner.invoke(app, ["download", "https://www.patreon.com/posts/42"])
        assert result.exit_code == 0
        assert "1 OK" in result.output

    def test_download_mixed_exits_1(
        self, runner: CliRunner, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def fake_run(urls: list[str], _cfg: Config) -> list[Job]:
            return [Job(url=urls[0], status="failed", error=NotFoundError("404"))]

        monkeypatch.setattr("patreon_dl.cli.main._run_download_queue", fake_run)
        result = runner.invoke(app, ["download", "https://www.patreon.com/posts/42"])
        assert result.exit_code == 1
        assert "404" in result.output or "NOT_FOUND" in result.output


class TestBatch:
    def test_batch_dry_run(
        self,
        runner: CliRunner,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        urls_file = tmp_path / "urls.txt"
        urls_file.write_text(
            "# comentario\nhttps://www.patreon.com/posts/1\n\nhttps://www.patreon.com/posts/2\n",
            encoding="utf-8",
        )
        info = {"title": "x", "uploader": "u", "id": "1", "formats": []}
        monkeypatch.setattr("patreon_dl.cli.main.extract_info", lambda _u, _c: info)
        result = runner.invoke(app, ["batch", str(urls_file), "--dry-run"])
        assert result.exit_code == 0

    def test_batch_empty_file_exit_2(self, runner: CliRunner, tmp_path: Path) -> None:
        empty = tmp_path / "empty.txt"
        empty.write_text("# only comments\n\n", encoding="utf-8")
        result = runner.invoke(app, ["batch", str(empty)])
        assert result.exit_code == 2

    def test_batch_nonexistent_file_exit_2(self, runner: CliRunner, tmp_path: Path) -> None:
        result = runner.invoke(app, ["batch", str(tmp_path / "nope.txt")])
        assert result.exit_code == 2

    def test_batch_invalid_url_in_file(self, runner: CliRunner, tmp_path: Path) -> None:
        urls_file = tmp_path / "urls.txt"
        urls_file.write_text(
            "https://www.patreon.com/posts/1\nnot-a-url-at-all\n",
            encoding="utf-8",
        )
        result = runner.invoke(app, ["batch", str(urls_file)])
        assert result.exit_code == 2


class TestConfigSubapp:
    def test_config_show(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["config", "show"])
        assert result.exit_code == 0
        assert "concurrent" in result.output

    def test_config_init_creates_file(
        self, runner: CliRunner, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        dest = tmp_path / "config.toml"
        monkeypatch.setattr("patreon_dl.cli.main.config_mod.default_config_path", lambda: dest)
        result = runner.invoke(app, ["config", "init"])
        assert result.exit_code == 0
        assert dest.exists()

    def test_config_init_refuses_overwrite(
        self, runner: CliRunner, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        dest = tmp_path / "config.toml"
        dest.write_text("existing = true", encoding="utf-8")
        monkeypatch.setattr("patreon_dl.cli.main.config_mod.default_config_path", lambda: dest)
        result = runner.invoke(app, ["config", "init"])
        assert result.exit_code == 2

    def test_config_init_force_overwrites(
        self, runner: CliRunner, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        dest = tmp_path / "config.toml"
        dest.write_text("existing = true", encoding="utf-8")
        monkeypatch.setattr("patreon_dl.cli.main.config_mod.default_config_path", lambda: dest)
        result = runner.invoke(app, ["config", "init", "--force"])
        assert result.exit_code == 0
        assert "cookies_path" in dest.read_text(encoding="utf-8")

    def test_config_purge_noop_when_missing(
        self, runner: CliRunner, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setattr(
            "patreon_dl.cli.main.config_mod.default_config_path",
            lambda: tmp_path / "nope" / "config.toml",
        )
        result = runner.invoke(app, ["config", "purge", "--yes"])
        assert result.exit_code == 0

    def test_config_purge_with_yes(
        self, runner: CliRunner, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        root = tmp_path / "pdl-home"
        root.mkdir()
        (root / "cookies.txt").write_text("x", encoding="utf-8")
        monkeypatch.setattr(
            "patreon_dl.cli.main.config_mod.default_config_path",
            lambda: root / "config.toml",
        )
        result = runner.invoke(app, ["config", "purge", "--yes"])
        assert result.exit_code == 0
        assert not root.exists()


class TestURLValidation:
    def test_parse_raises_invalid_url(self) -> None:
        with pytest.raises(InvalidURLError):
            parse_url("https://evil.example.com/posts/1")
