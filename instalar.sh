#!/bin/bash
# Instalador de X4 Monitor: prepara Python y ejecuta la instalacion guiada.
set -e
cd "$(dirname "$0")"

if [[ "$(uname)" != "Darwin" ]]; then
  echo "X4 Monitor por ahora solo funciona en macOS." >&2
  exit 1
fi
if ! command -v python3 >/dev/null; then
  echo "Falta Python 3. Instalalo con:  xcode-select --install   (o desde python.org)" >&2
  exit 1
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' || {
  echo "Se necesita Python 3.9 o superior (tienes $(python3 --version))." >&2; exit 1; }

if [[ ! -x .venv/bin/python ]]; then
  echo "== Preparando entorno de Python (.venv) =="
  python3 -m venv .venv
fi
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r requirements.txt
echo "  ✓ Dependencias instaladas"

exec .venv/bin/python x4monitor.py instalar "$@"
