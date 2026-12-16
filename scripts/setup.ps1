$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$py312 = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (!(Test-Path $py312)) {
  Write-Error "Python 3.12 not found at $py312"
}

Push-Location "$root\backend"
if (!(Test-Path ".venv")) {
  & $py312 -m venv .venv
}
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\alembic.exe upgrade head
Pop-Location

Push-Location "$root\frontend"
npm install
Pop-Location
Write-Host "Setup complete."
