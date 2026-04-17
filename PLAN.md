# patreon-dl — PLAN de implementación

> Herramienta personal de escritorio para descargar, **a una máquina local y para uso exclusivamente personal offline**, videos de Patreon a los que el usuario tiene acceso legítimo como suscriptor pagado, conforme a los Terms of Use de Patreon.

- **Caso de uso declarado:** (B) Suscriptor pagado con copia offline personal.
- **Ruta:** `/home/bootcamp/Proyectos-2026/Proyectos-Varios/Emprendimientos/MiTercerMillon/patreon-dl/`
- **Stack verificado en la máquina:**
  - Python `3.14.3`
  - yt-dlp `2026.03.13` (extractores `patreon`, `patreon:campaign` presentes)
  - ffmpeg `n8.0.1`

> **Nota v0.1.0:** scope reducido a **solo CLI** (sin GUI). La arquitectura deja el hueco limpio para añadir una GUI en v0.2 sin tocar `core/`.

---

## 1. Alcance y límites duros

### Qué SÍ hace
1. Recibe una URL de un post Patreon con video (`patreon.com/posts/<id>` o `/<slug>-<id>`) o una URL de campaña/creator (`patreon.com/<creator>`) a la que el usuario está suscrito.
2. Delega al extractor oficial de yt-dlp usando **cookies de sesión del propio usuario**, exportadas manualmente desde su navegador.
3. Descarga a carpeta local con plantilla de nombre estable.
4. Orquesta una cola con concurrencia limitada y rate-limit de bytes+requests.
5. Registra cada descarga en logs JSONL locales.

### Qué NO hace (límites duros, reforzados en código)
- **NO** acepta email/password — solo `cookies.txt`.
- **NO** intenta bypassear DRM. Si el formato está protegido (widevine, playready) → abortar con mensaje claro y loggear.
- **NO** scrapea perfiles a los que el usuario no está suscrito (yt-dlp reportará 403 → no-retry).
- **NO** hace concurrencia > 2, ni rate-limit > 5 MB/s (techo codificado).
- **NO** redistribuye ni sube a ningún lado. Zero telemetría, zero network fuera de `patreon.com`, su CDN y (para el extractor) `youtube.com` cuando el post embebe YT.
- **NO** persiste credenciales del usuario en ningún formato distinto del `cookies.txt` que él mismo provee.

---

## 2. Arquitectura de módulos

```
patreon-dl/
├── PLAN.md
├── README.md                         # aviso legal + guía de cookies
├── LICENSE                           # MIT o 0BSD (uso personal)
├── pyproject.toml                    # deps pineadas + [project.scripts]
├── ruff.toml
├── .gitignore                        # ignora cookies.txt, downloads/, logs/
├── .github/workflows/ci.yml
├── tests/
│   ├── conftest.py                   # fixtures + VCR cassettes path
│   ├── fixtures/
│   │   ├── cookies_valid.txt
│   │   ├── cookies_expired.txt
│   │   └── cassettes/*.yaml          # VCR.py fixtures grabados
│   ├── unit/
│   │   ├── test_url_parser.py
│   │   ├── test_auth.py
│   │   ├── test_config.py
│   │   ├── test_name_template.py
│   │   └── test_queue.py
│   └── integration/
│       ├── test_downloader_vcr.py
│       └── test_cli.py
└── src/patreon_dl/
    ├── __init__.py                   # __version__
    ├── __main__.py                   # entrypoint: python -m patreon_dl
    ├── core/
    │   ├── __init__.py
    │   ├── urls.py                   # parse / validar URLs Patreon
    │   ├── auth.py                   # carga y valida cookies.txt
    │   ├── config.py                 # pydantic-settings + TOML
    │   ├── errors.py                 # jerarquía de excepciones
    │   ├── logging_setup.py          # JSONL rotado
    │   ├── name_template.py          # render plantilla de nombres
    │   ├── downloader.py             # wrapper yt-dlp (sync, aislado)
    │   └── queue.py                  # AsyncQueue con rate-limit y cancel
    └── cli/
        ├── __init__.py
        └── main.py                   # typer app
```

### Separación de responsabilidades (reglas duras)

- `core/` **no importa** nada de `cli/`. Puro dominio + I/O.
- `cli/` es el único frontend en v0.1.0; v0.2+ podrá añadir GUI sin tocar `core/`.
- `downloader.py` es la **única** puerta a yt-dlp. Tests mockean este módulo, no yt-dlp.
- `queue.py` es async (`asyncio`), pero corre descargas en `run_in_executor` (yt-dlp es sync).

---

## 3. Dependencias pineadas (propuesta)

```toml
[project]
name = "patreon-dl"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "yt-dlp>=2026.03.13",
    "typer==0.24.0",
    "pydantic==2.11.4",
    "pydantic-settings==2.13.1",
    "rich==14.2.0",
    "tomli-w==1.2.0",
    "python-dateutil==2.9.0",
]

[project.optional-dependencies]
dev = [
    "pytest==8.4.2",
    "pytest-cov==7.0.0",
    "pytest-asyncio==1.2.0",
    "vcrpy==7.0.0",
    "ruff==0.14.2",
    "mypy==1.18.2",
    "types-python-dateutil",
]
build = ["pyinstaller==6.14.2"]

[project.scripts]
patreon-dl = "patreon_dl.cli.main:app"
```

> Las versiones exactas se validarán en el Paso 2 contra PyPI vigente; si alguna no existe, se ajusta al patch más cercano y se documenta.

---

## 4. Flujo de una descarga (diagrama)

```mermaid
flowchart TD
    A[Usuario: URL + Enter] --> B{urls.parse}
    B -->|inválida| ERR1[[UserError: URL no soportada]]
    B -->|post o campaña| C[auth.load_cookies]
    C -->|cookies.txt ausente/mal formado| ERR2[[AuthError: cookies inválidas]]
    C -->|OK| D[queue.enqueue]
    D --> E{rate-limit token?}
    E -->|espera| E
    E -->|OK| F[downloader.run]
    F --> G[yt-dlp.extract_info]
    G -->|401| ERR3[[CookiesExpired: re-exportar]]
    G -->|403| ERR4[[NoAccess: saltar post]]
    G -->|429| H[backoff exponencial + jitter, max 3]
    H -->|OK| G
    H -->|agotado| ERR5[[RateLimited: pausar cola]]
    G -->|DRM| ERR6[[DRMProtected: abortar item]]
    G -->|OK| I[yt-dlp.download con progress_hook]
    I --> J[ffmpeg remux/merge]
    J --> K[rename según plantilla]
    K --> L[logs JSONL: success]
    ERR3 & ERR4 & ERR5 & ERR6 --> M[logs JSONL: error estructurado]
```

### Notas del flujo
- El `progress_hook` de yt-dlp emite callbacks al queue, que los reenvía a la CLI (rich) via `asyncio.Queue`.
- La plantilla de nombre se aplica **después** de la descarga (no se confía en `outtmpl` para evitar carreras con el hook).
- Logs JSONL permiten que el usuario haga `jq 'select(.level=="error")' logs/*.jsonl` sin instalar nada extra.

---

## 5. Tabla de errores y manejo

| Código / situación | Detección | Comportamiento | Mensaje al usuario |
|---|---|---|---|
| URL no reconocida | `urls.parse` regex falla | Rechazar antes de encolar | "URL no soportada. Formatos: `patreon.com/posts/<id>` o `patreon.com/<creator>`" |
| `cookies.txt` ausente | `Path.is_file() == False` | Abortar con exit code 2 | "No encontré cookies en `{path}`. Exporta desde tu navegador (ver README §Auth)." |
| `cookies.txt` mal formado | parser Netscape falla | Abortar | "Archivo de cookies inválido (no es formato Netscape)." |
| 401 Unauthorized | yt-dlp raise `DownloadError` con `401` | **No-retry**, marcar cookies_expired=True en config, abortar cola | "Cookies expiradas. Re-exporta `cookies.txt` mientras estés logueado en Patreon." |
| 403 Forbidden | yt-dlp `DownloadError` con `403` | **No-retry**, saltar ítem, continuar cola | "No tienes acceso a este post. Saltando. ¿Estás suscrito al tier requerido?" |
| 404 Not Found | yt-dlp `DownloadError` con `404` | No-retry, saltar ítem | "Post no encontrado o eliminado." |
| 429 Too Many Requests | header `Retry-After` o `DownloadError` | Backoff exponencial con jitter, max 3 retries, luego pausar cola 5 min | "Patreon nos pidió bajar el ritmo. Esperando…" |
| Red caída (DNS / timeout) | `OSError`, `TimeoutError` | Pausar cola, reintentar cada 30 s hasta recuperar | "Sin red. Reintentando en 30 s." |
| DRM detectado | `info['_has_drm']` o formato con protección | Abortar ítem, loggear, no-retry | "Video con DRM. No se puede descargar." |
| Disco lleno | `OSError(ENOSPC)` | Pausar cola inmediatamente | "Disco lleno en `{path}`. Libera espacio y reanuda." |
| Hash/integridad falla | comparación tras descarga | Reintentar 1 vez, si falla → marcar corrupto | "Integridad no válida. Reintentando." |
| Crash interno | excepción no capturada | Captura global, loggear traceback, exit 1 | "Error inesperado. Revisa `~/.patreon-dl/logs/`." |

### Jerarquía de excepciones (`core/errors.py`)

```
PatreonDLError (base)
├── UserError              # problema de input del usuario
│   ├── InvalidURLError
│   ├── ConfigError
│   └── CookiesFileError
├── AuthError              # problema con la sesión
│   ├── CookiesMissingError
│   └── CookiesExpiredError
├── AccessError            # Patreon niega acceso
│   ├── NoAccessError      # 403
│   └── NotFoundError      # 404
├── RateLimitedError       # 429 agotados
├── DRMProtectedError
└── NetworkError           # red caída, timeouts
```

Cada excepción lleva un `error_code` corto (`AUTH_EXPIRED`, `ACCESS_DENIED`, etc.) que se escribe en el JSONL.

---

## 6. Configuración (`~/.patreon-dl/config.toml`)

```toml
# Generado en el primer arranque con valores por defecto
cookies_path     = "~/.patreon-dl/cookies.txt"
download_dir     = "~/Videos/Patreon"
name_template    = "%(uploader)s/%(upload_date)s - %(title)s [%(id)s].%(ext)s"
concurrent       = 2            # hard-cap en 2
rate_limit_mbps  = 2            # hard-cap en 5
request_delay_s  = 1.0          # mínimo 1 req/seg a endpoints Patreon
max_retries_429  = 3
log_dir          = "~/.patreon-dl/logs"
log_retention_d  = 30           # días; rotación diaria
```

- Overridable via env vars con prefijo `PATREON_DL_` (pydantic-settings).
- Valores fuera de rango se clampan con warning (no raise) — mejor UX que romper.

---

## 7. Cumplimiento legal y ético — checklist

Cada ítem se valida en el código o en el README, no solo en este documento.

- [x] **ToS Patreon:** El README abre con aviso legal explícito: herramienta para contenido al que el usuario tiene acceso legítimo; el usuario es responsable de cumplir el contrato con cada creador.
- [x] **Autenticación por cookies propias:** El código rechaza cualquier intento de login con credenciales (no existe un campo de password).
- [x] **Sin bypass DRM:** Detectar `info['_has_drm']` y abortar. Cualquier PR que intente añadir soporte DRM se rechaza.
- [x] **Sin scraping masivo:** `request_delay_s >= 1.0` (no bajable), `concurrent <= 2`, honrar `robots.txt`.
- [x] **Uso personal:** README prohíbe explícitamente redistribución; LICENSE añade cláusula de "personal, non-commercial use of downloaded content" sobre la licencia de código MIT.
- [x] **Copyright Colombia (Ley 23/1982, art. 37) / DMCA §512:** El usuario mantiene responsabilidad última. El tool es como una grabadora — legal como herramienta, cuyo uso depende del usuario.
- [x] **Sin telemetría:** Cero llamadas de red fuera de `patreon.com`, su CDN y (opcional, para embebidos) `youtube.com`. Validado con un test que inspecciona el allow-list en `downloader.py`.
- [x] **Datos sensibles:** Las cookies son tratadas como secretos. `.gitignore` las excluye. Logs JSONL nunca contienen valores de cookies.
- [x] **Borrado:** `patreon-dl config --purge` elimina cookies, cache y logs.

---

## 8. Estrategia de tests

### Unit (`tests/unit/`)
- `test_url_parser.py`: ~12 casos (post id numérico, slug+id, campaña, URL mal formada, trailing slash, query strings, mayúsculas, subdominios).
- `test_auth.py`: cookies válidas, archivo ausente, formato no Netscape, cookies sin `session_id`, permisos del archivo (warn si no es 600).
- `test_config.py`: defaults, override por env, TOML roundtrip, clamping de valores fuera de rango.
- `test_name_template.py`: render con datos válidos, sanitización de caracteres ilegales en filenames por OS.
- `test_queue.py`: FIFO, rate-limit de bytes, concurrencia máxima, cancelación, pausar/reanudar.

### Integración (`tests/integration/`)
- `test_downloader_vcr.py`: usa `vcrpy` con cassettes grabados previamente (con datos sanitizados) para simular respuestas Patreon. Cubre flujos 200/401/403/429/DRM. **Las cassettes no contienen cookies reales** — se reemplazan con tokens dummy al grabar.
- `test_cli.py`: `typer.testing.CliRunner` para cada subcomando.

### Cobertura
- Gate en CI: `pytest --cov=src/patreon_dl --cov-fail-under=80`.
- `core/` target: 90%+ realista.

---

## 9. Criterios de éxito verificables (copy/paste runnable)

```bash
# 1. Tooling limpio
ruff check . && ruff format --check .
mypy --strict src/

# 2. Tests + cobertura
pytest --cov=src/patreon_dl --cov-fail-under=80 -q

# 3. CLI funcional contra post propio (manual)
patreon-dl download "https://www.patreon.com/posts/<MI_POST>" --dry-run
# debe listar formatos sin descargar

# 4. Auth fail UX
rm -f ~/.patreon-dl/cookies.txt
patreon-dl download "https://www.patreon.com/posts/123"
# debe salir con código 2 y mensaje "No encontré cookies…"

# 5. Binario standalone
pyinstaller pyinstaller.spec
./dist/patreon-dl --help   # debe arrancar sin Python del sistema

# 6. Pipeline CI
# .github/workflows/ci.yml pasa en verde en push
```

---

## 10. Plan de ejecución por lotes (tareas ya creadas)

| # | Tarea | Gate de cierre |
|---|---|---|
| 1 | PLAN.md + aprobación | **ESTE documento + tu OK** |
| 2 | Bootstrap (pyproject.toml, venv, estructura, ruff, mypy, .gitignore) | `pip install -e .[dev]` sin error |
| 3 | Capa `core/` + tests | criterios §9.1 y §9.2 |
| 4 | CLI con typer + tests | `patreon-dl --help` + tests CliRunner verdes |
| 5 | README + LICENSE + CI + PyInstaller | §9.5 y §9.6 |

Entre lote y lote reporto resultado de los criterios aplicables y espero luz verde.

---

## 11. Riesgos conocidos y mitigación

| Riesgo | Probabilidad | Mitigación |
|---|---|---|
| Patreon cambia su API → extractor de yt-dlp deja de funcionar | Media | Pin a `yt-dlp>=2026.03.13` con `--upgrade` documentado. Test de regresión con cassette fijo. |
| Cookies expiran con frecuencia | Alta | UX clara + `verify-cookies` subcomando que prueba un endpoint liviano. |
| Rate-limit más agresivo que 1 req/s | Media | Config ajustable por env var; por defecto conservador. |
| Falsos positivos DRM | Baja | Log explícito del formato detectado para debug. |
| Licencias de creadores (algunos prohíben download incluso para suscriptores) | Alta (externa) | README deja claro que esa responsabilidad es del usuario; el tool no puede verificarlo técnicamente. |

---

## 12. Fuera de alcance (v0.1.0)

- GUI (customtkinter) — v0.2.
- Descarga de audio-only podcasts de Patreon (posible v0.2).
- Auto-sync de nuevos posts de un creador (posible v0.3 con cron).
- Integración con Plex/Jellyfin (posible v0.4).
- Windows/macOS builds en CI (Linux-first, cross-compile más tarde).
- Traducción de UI a otros idiomas (solo español en v0.1).

---

## 13. Qué necesito de ti ahora

1. ✅ Confirmar que este PLAN refleja lo que quieres.
2. ⚠️ Cualquier ajuste en: dependencias, plantilla de nombres por defecto, rate-limits, carpeta de descarga, si prefieres **solo CLI** (sin GUI) para reducir superficie.
3. 🟢 Decir "OK Lote 2" o equivalente para que arranque el bootstrap.

Si tienes feedback en cualquier sección, dímelo y lo ajusto antes de tocar código.
