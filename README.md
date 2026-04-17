# patreon-dl

> Descargador personal de video de Patreon. Envoltorio de `yt-dlp` con cola, rate-limits y UX clara.

## ⚠️ Aviso legal (lee antes de usar)

Esta herramienta es análoga a una grabadora de video. Te permite guardar **localmente** contenido de Patreon al que **ya tienes acceso legítimo como suscriptor pagado**, para tu uso personal offline.

**Tú** eres responsable de:

1. Cumplir los [Terms of Use de Patreon](https://www.patreon.com/policy/legal).
2. Respetar los términos del creador (algunos permiten descargas, otros no — si no lo sabes, asume que no).
3. Cumplir la ley de copyright de tu jurisdicción (en Colombia: Ley 23 de 1982; en EEUU: DMCA).
4. **No redistribuir** el contenido descargado.

Esta herramienta **NO**:
- Acepta email/password (solo cookies que tú exportas).
- Bypasea DRM.
- Scrapea contenido al que no estás suscrito.
- Envía telemetría.

Si tu uso no es para copia personal offline de contenido que ya pagas, este proyecto no es para ti.

---

## Requisitos

- Linux (probado en Manjaro/Arch, kernel 6.12). Windows/macOS por soporte no oficial.
- Python 3.11+ (recomendado 3.14)
- `ffmpeg` (`pacman -S ffmpeg` / `apt install ffmpeg`)

## Instalación

```bash
cd ~/Proyectos-2026/Proyectos-Varios/Emprendimientos/MiTercerMillon/patreon-dl
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Configurar cookies (obligatorio)

1. Instala en tu navegador la extensión **"Get cookies.txt LOCALLY"** (Chrome o Firefox).
2. Loguéate en patreon.com con la cuenta donde tienes las suscripciones.
3. En cualquier página de Patreon, click al icono de la extensión → "Export" → guarda como `cookies.txt`.
4. Muévelo a `~/.patreon-dl/cookies.txt` con permisos `600`:

```bash
mkdir -p ~/.patreon-dl
mv ~/Downloads/cookies.txt ~/.patreon-dl/cookies.txt
chmod 600 ~/.patreon-dl/cookies.txt
```

**Nunca** compartas este archivo — es equivalente a tus credenciales.

## Uso

```bash
# Un post
patreon-dl download "https://www.patreon.com/posts/123456"

# Modo dry-run (lista formatos sin bajar)
patreon-dl download "https://www.patreon.com/posts/123456" --dry-run

# Un creador completo (solo los posts a los que estás suscrito)
patreon-dl download "https://www.patreon.com/mi-creador-favorito"

# Varias URLs desde un archivo (una por línea, '#' = comentario)
patreon-dl batch urls.txt
patreon-dl batch urls.txt --dry-run

# Verificar que tus cookies funcionan
patreon-dl verify-cookies

# Gestión de config
patreon-dl config show                  # tabla con todos los valores
patreon-dl config init                  # crea ~/.patreon-dl/config.toml
patreon-dl config init --force          # sobrescribe
patreon-dl config purge --yes           # borra cookies, config y logs
```

### Códigos de salida

| Código | Significado                                         |
|--------|-----------------------------------------------------|
| 0      | OK                                                  |
| 1      | Algún job falló (403, 404, DRM, error de red, etc.) |
| 2      | Error de usuario (URL inválida, cookies faltantes)  |
| 4      | Cookies expiradas — re-exporta desde el navegador   |

## Estructura del proyecto

Ver [PLAN.md](./PLAN.md) para arquitectura, tabla de errores y decisiones de diseño.

## Desarrollo

```bash
# Lint + format
ruff check .
ruff format .

# Tipos
mypy src/

# Tests
pytest --cov=src/patreon_dl --cov-fail-under=80

# Todo junto
ruff check . && mypy src/ tests/ && pytest
```

## Build de binario standalone (Linux)

Para distribuir sin exigir Python instalado en la máquina destino:

```bash
pip install -e ".[build]"
pyinstaller patreon-dl.spec
./dist/patreon-dl --version
```

El binario queda en `dist/patreon-dl` (one-file, ~40-60 MB). `ffmpeg` **NO** se
bundlea — debe estar en el `PATH` del sistema destino.

## CI

El workflow en `.github/workflows/ci.yml` corre en cada push/PR a `main`:

1. **Lint + types + tests** contra Python 3.11, 3.12, 3.13 (matrix).
2. **Build de binario** en Linux tras tests verdes (solo push a `main`),
   publicado como artifact `patreon-dl-linux-x86_64` por 30 días.

Los gates locales deben pasar en verde antes de hacer push:

```bash
ruff check . && ruff format --check . && mypy src/ tests/ && pytest
```

## Licencia

MIT para el código — ver [LICENSE](./LICENSE). El contenido descargado no es cubierto por MIT; su uso se rige por la ley aplicable y los términos de Patreon y del creador.
