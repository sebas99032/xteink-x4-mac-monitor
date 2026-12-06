# Instalador de X4 Monitor para Windows: prepara Python y ejecuta la instalacion guiada.
# Uso (PowerShell, en la carpeta del proyecto):
#   powershell -ExecutionPolicy Bypass -File instalar.ps1 --solo-panel
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$py = Get-Command py -ErrorAction SilentlyContinue
if ($py) { $base = @("py", "-3") }
elseif (Get-Command python -ErrorAction SilentlyContinue) { $base = @("python") }
else {
    Write-Host "Falta Python 3.9 o superior. Instalalo desde https://www.python.org/downloads/windows/"
    Write-Host "(marca 'Add python.exe to PATH') o con:  winget install Python.Python.3.12"
    exit 1
}
$exe = $base[0]; $extra = @($base | Select-Object -Skip 1)
& $exe @extra -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)"
if ($LASTEXITCODE -ne 0) { Write-Host "Se necesita Python 3.9 o superior."; exit 1 }

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "== Preparando entorno de Python (.venv) =="
    & $exe @extra -m venv .venv
}
$venv = ".venv\Scripts\python.exe"
& $venv -m pip install --quiet --upgrade pip
& $venv -m pip install --quiet -r requirements.txt
Write-Host "  OK Dependencias instaladas"

& $venv x4monitor.py instalar @args
exit $LASTEXITCODE
