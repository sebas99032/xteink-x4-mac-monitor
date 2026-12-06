#!/bin/bash
# Instalador de X4 Monitor: prepara Python y ejecuta la instalacion guiada.
set -e
cd "$(dirname "$0")"

# macOS y Linux (en Windows usa instalar.ps1)
SISTEMA="$(uname)"
if ! command -v python3 >/dev/null; then
  if [[ "$SISTEMA" == "Darwin" ]]; then
    echo "Falta Python 3. Instalalo con:  xcode-select --install   (o desde python.org)" >&2
  else
    echo "Falta Python 3. En Debian/Ubuntu:  sudo apt install python3 python3-venv" >&2
  fi
  exit 1
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' || {
  echo "Se necesita Python 3.9 o superior (tienes $(python3 --version))." >&2; exit 1; }

if [[ ! -x .venv/bin/python ]]; then
  echo "== Preparando entorno de Python (.venv) =="
  python3 -m venv .venv || {
    echo "No se pudo crear el entorno. En Debian/Ubuntu:  sudo apt install python3-venv" >&2; exit 1; }
fi
if [[ "$SISTEMA" == "Linux" ]] && ! id -nG | grep -qwE "dialout|uucp"; then
  echo "  ! Para usar el cable USB, agrega tu usuario al grupo del puerto serie y vuelve a iniciar sesion:"
  echo "      sudo usermod -aG dialout $USER     (Arch: uucp)"
fi
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r requirements.txt
echo "  ✓ Dependencias instaladas"

exec .venv/bin/python x4monitor.py instalar "$@"
