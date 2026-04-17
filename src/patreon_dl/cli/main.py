"""CLI de patreon-dl con ``typer``.

Subcomandos:
- ``download <url> [--dry-run]``  — descarga un post o campaña.
- ``batch <file> [--dry-run]``    — descarga URLs desde un archivo (una por línea).
- ``verify-cookies``              — valida el archivo de cookies.
- ``config {show|init|purge}``    — gestiona config y limpieza.
- ``version``                     — muestra la versión.

Códigos de salida:
- 0  OK
- 1  Error en descarga (algún job falló)
- 2  Error de usuario (URL/config/cookies inválidas)
- 4  Error de autenticación (cookies expiradas)
"""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console
from rich.progress import (
    BarColumn,
    DownloadColumn,
    Progress,
    TaskID,
    TextColumn,
    TimeRemainingColumn,
    TransferSpeedColumn,
)
from rich.table import Table

from patreon_dl import __version__
from patreon_dl.core import auth, logging_setup, urls
from patreon_dl.core import config as config_mod
from patreon_dl.core.config import Config
from patreon_dl.core.downloader import extract_info
from patreon_dl.core.errors import (
    AuthError,
    CookiesExpiredError,
    CookiesMissingError,
    PatreonDLError,
    UserError,
)
from patreon_dl.core.queue import DownloadQueue, Job

# --- Apps typer ---

app = typer.Typer(
    name="patreon-dl",
    help="Personal-use Patreon video downloader (wraps yt-dlp).",
    no_args_is_help=True,
    add_completion=True,
    rich_markup_mode="rich",
)

config_app = typer.Typer(
    name="config",
    help="Gestionar configuración y limpieza.",
    no_args_is_help=True,
)
app.add_typer(config_app, name="config")

# --- Consoles ---

console = Console()
err_console = Console(stderr=True)

# --- Exit codes ---

EXIT_OK = 0
EXIT_GENERIC = 1
EXIT_USER = 2
EXIT_AUTH = 4


# --- Callback global ---


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"patreon-dl {__version__}")
        raise typer.Exit


@app.callback()
def _main(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-V",
            callback=_version_callback,
            is_eager=True,
            help="Muestra la versión y sale.",
        ),
    ] = False,
) -> None:
    """Patreon video downloader (uso personal, solo con cookies propias)."""
    # typer lee el tipo para el parser; ``version`` no se usa dentro del cuerpo.
    _ = version


# --- Helpers ---


def _load_config_or_exit() -> Config:
    try:
        return config_mod.load()
    except PatreonDLError as exc:
        err_console.print(f"[red]Config inválida:[/red] {exc.message}")
        raise typer.Exit(EXIT_USER) from exc


def _setup_logging(cfg: Config) -> None:
    logging_setup.setup_logging(
        cfg.expanded_log_dir(),
        retention_days=cfg.log_retention_d,
    )


def _check_cookies_or_exit(cfg: Config) -> auth.CookiesStatus:
    try:
        status = auth.check_cookies(cfg.expanded_cookies_path())
    except CookiesMissingError as exc:
        err_console.print(f"[red]{exc.message}[/red]")
        raise typer.Exit(EXIT_USER) from exc
    except AuthError as exc:
        err_console.print(f"[red]{exc.message}[/red]")
        raise typer.Exit(EXIT_AUTH) from exc
    except UserError as exc:
        err_console.print(f"[red]{exc.message}[/red]")
        raise typer.Exit(EXIT_USER) from exc
    if status.world_readable:
        err_console.print(
            f"[yellow]Aviso: {status.path} es world-readable. "
            f"Ejecuta: chmod 600 {status.path}[/yellow]"
        )
    return status


def _validate_url_or_exit(url: str) -> None:
    try:
        urls.parse(url)
    except UserError as exc:
        err_console.print(f"[red]URL inválida:[/red] {exc.message}")
        raise typer.Exit(EXIT_USER) from exc


def _print_job_error(job: Job) -> None:
    if job.error is None:
        return
    code = job.error.error_code
    err_console.print(f"[red]x[/red] {job.url}  [dim]({code})[/dim]  {job.error.message}")


# --- Comandos ---


@app.command()
def download(
    url: Annotated[str, typer.Argument(help="URL del post o campaña Patreon.")],
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Lista formatos sin descargar."),
    ] = False,
) -> None:
    """Descarga un post o todos los posts accesibles de un creador."""
    cfg = _load_config_or_exit()
    _setup_logging(cfg)
    _validate_url_or_exit(url)
    _check_cookies_or_exit(cfg)

    if dry_run:
        _dry_run(url, cfg)
        return

    jobs = asyncio.run(_run_download_queue([url], cfg))
    _print_summary(jobs)
    if any(j.status != "completed" for j in jobs):
        raise typer.Exit(EXIT_GENERIC)


@app.command()
def batch(
    file: Annotated[
        Path,
        typer.Argument(
            exists=True,
            dir_okay=False,
            readable=True,
            help="Archivo con una URL por línea. Líneas vacías y '#…' se ignoran.",
        ),
    ],
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Lista formatos sin descargar."),
    ] = False,
) -> None:
    """Descarga múltiples URLs desde un archivo."""
    cfg = _load_config_or_exit()
    _setup_logging(cfg)

    url_list: list[str] = []
    for raw_line in file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        url_list.append(line)

    if not url_list:
        err_console.print("[red]El archivo no contiene URLs.[/red]")
        raise typer.Exit(EXIT_USER)

    for u in url_list:
        _validate_url_or_exit(u)

    _check_cookies_or_exit(cfg)

    if dry_run:
        for u in url_list:
            _dry_run(u, cfg)
        return

    jobs = asyncio.run(_run_download_queue(url_list, cfg))
    _print_summary(jobs)
    if any(j.status != "completed" for j in jobs):
        raise typer.Exit(EXIT_GENERIC)


@app.command("verify-cookies")
def verify_cookies() -> None:
    """Valida el archivo de cookies.txt configurado."""
    cfg = _load_config_or_exit()
    status = _check_cookies_or_exit(cfg)
    console.print(
        f"[green]OK[/green] {status.cookies_for_patreon} cookies para patreon.com "
        f"en [cyan]{status.path}[/cyan]"
    )
    if status.has_session_hint:
        console.print("[green]OK[/green] Cookie de sesión detectada")
    else:
        console.print(
            "[yellow]Aviso: no se detectó una cookie de sesión estándar "
            "(puede seguir funcionando).[/yellow]"
        )


@app.command(name="version")
def version_cmd() -> None:
    """Muestra la versión instalada."""
    console.print(f"patreon-dl {__version__}")


# --- Config subapp ---


@config_app.command("show")
def config_show() -> None:
    """Muestra la configuración actual."""
    cfg = _load_config_or_exit()
    table = Table(title="patreon-dl configuración", show_header=True)
    table.add_column("Clave", style="cyan")
    table.add_column("Valor", style="white")
    for field, value in cfg.model_dump(
        exclude={"HARD_MAX_CONCURRENT", "HARD_MAX_RATE_MBPS"}
    ).items():
        table.add_row(field, str(value))
    table.add_row("__config_path__", str(config_mod.default_config_path()))
    console.print(table)


@config_app.command("init")
def config_init(
    force: Annotated[
        bool,
        typer.Option("--force", help="Sobrescribe si ya existe."),
    ] = False,
) -> None:
    """Genera ``~/.patreon-dl/config.toml`` con valores por defecto."""
    path = config_mod.default_config_path()
    if path.exists() and not force:
        err_console.print(f"[yellow]Ya existe {path}. Usa --force para sobrescribir.[/yellow]")
        raise typer.Exit(EXIT_USER)
    config_mod.save(Config(), path)
    console.print(f"[green]OK[/green] Config escrita en [cyan]{path}[/cyan]")


@config_app.command("purge")
def config_purge(
    yes: Annotated[
        bool,
        typer.Option("--yes", "-y", help="No pide confirmación."),
    ] = False,
) -> None:
    """Elimina cookies, config y logs de ``~/.patreon-dl/``."""
    root = config_mod.default_config_path().parent
    if not root.exists():
        console.print(f"[dim]No hay nada que borrar en {root}.[/dim]")
        return
    if not yes:
        confirm = typer.confirm(f"Voy a borrar {root} (cookies, config y logs). ¿Continuar?")
        if not confirm:
            console.print("Cancelado.")
            raise typer.Exit(EXIT_OK)
    shutil.rmtree(root)
    console.print(f"[green]OK[/green] {root} eliminado.")


# --- Internals ---


def _dry_run(url: str, cfg: Config) -> None:
    try:
        info = extract_info(url, cfg)
    except CookiesExpiredError as exc:
        err_console.print(f"[red]{exc.message}[/red]")
        raise typer.Exit(EXIT_AUTH) from exc
    except PatreonDLError as exc:
        err_console.print(f"[red]{exc.error_code}:[/red] {exc.message}")
        raise typer.Exit(EXIT_GENERIC) from exc

    console.print(f"[bold cyan]{info.get('title', '(sin título)')}[/bold cyan]")
    console.print(f"Uploader: {info.get('uploader', '?')}")
    console.print(f"ID: {info.get('id', '?')}")
    formats = info.get("formats") or []
    if formats:
        table = Table(title="Formatos disponibles", show_header=True)
        table.add_column("format_id")
        table.add_column("ext")
        table.add_column("resolución")
        table.add_column("nota")
        for fmt in formats:
            if not isinstance(fmt, dict):
                continue
            table.add_row(
                str(fmt.get("format_id", "?")),
                str(fmt.get("ext", "?")),
                str(fmt.get("resolution") or fmt.get("height") or "?"),
                str(fmt.get("format_note") or ""),
            )
        console.print(table)


async def _run_download_queue(url_list: list[str], cfg: Config) -> list[Job]:
    """Ejecuta la cola de descargas con barra de progreso rich."""
    with Progress(
        TextColumn("[cyan]{task.fields[label]}"),
        BarColumn(bar_width=30),
        DownloadColumn(),
        TransferSpeedColumn(),
        TimeRemainingColumn(),
        console=console,
        transient=False,
    ) as progress:
        tasks_by_job: dict[int, TaskID] = {}

        def _as_int(v: Any) -> int:
            return int(v) if isinstance(v, (int, float)) else 0

        def cb(job: Job, hook: dict[str, Any]) -> None:
            status = hook.get("status")
            downloaded = _as_int(hook.get("downloaded_bytes"))
            total = _as_int(hook.get("total_bytes") or hook.get("total_bytes_estimate"))
            job_key = id(job)
            if job_key not in tasks_by_job:
                tasks_by_job[job_key] = progress.add_task(
                    job.url,
                    label=_short_label(job.url),
                    total=total or None,
                )
            task_id = tasks_by_job[job_key]
            progress.update(
                task_id,
                completed=downloaded,
                total=total or None,
            )
            if status == "finished":
                progress.update(task_id, completed=total or downloaded)

        q = DownloadQueue(cfg, progress_cb=cb)
        for u in url_list:
            q.enqueue(u)
        return await q.run()


def _short_label(url: str, max_len: int = 40) -> str:
    if len(url) <= max_len:
        return url
    return "…" + url[-(max_len - 1) :]


def _print_summary(jobs: list[Job]) -> None:
    ok = sum(1 for j in jobs if j.status == "completed")
    failed = sum(1 for j in jobs if j.status == "failed")
    cancelled = sum(1 for j in jobs if j.status == "cancelled")
    console.print(
        f"\n[bold]Resumen[/bold]: "
        f"[green]{ok} OK[/green]  "
        f"[red]{failed} fallidos[/red]  "
        f"[yellow]{cancelled} cancelados[/yellow]"
    )
    for j in jobs:
        if j.status != "completed":
            _print_job_error(j)


if __name__ == "__main__":
    app()
