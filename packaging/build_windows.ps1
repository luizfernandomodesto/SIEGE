# Gera o instalador no seu próprio Windows (o GitHub Actions faz o mesmo automaticamente).
# Precisa de Python 3.12 e Inno Setup 6 instalados. Rode na raiz do repositório:
#   powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller
& "$PSScriptRoot\fetch_tools.ps1"
pyinstaller --noconfirm --clean packaging\r6rounds.spec

$p = Start-Process -FilePath dist\R6Rounds\R6Rounds.exe -ArgumentList '--selftest', "$root\build\selftest.txt" -Wait -PassThru
Get-Content build\selftest.txt
if ($p.ExitCode -ne 0) { throw 'autoteste falhou' }

$version = python -c "import r6rounds; print(r6rounds.__version__)"
& "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" "/DAppVersion=$version" packaging\installer.iss
Write-Output "Instalador: build\installer\R6Rounds-Setup-$version.exe"
