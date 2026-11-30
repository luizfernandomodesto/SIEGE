@echo off
cd /d "%~dp0"
echo Instalando dependencias (so precisa fazer uma vez)...
python -m pip install --upgrade pip
python -m pip install --upgrade -r requirements.txt
if errorlevel 1 (
  echo.
  echo Falhou. Confira se o Python 3.10+ esta instalado com "Add python.exe to PATH" marcado.
  pause
  exit /b 1
)
echo.
echo Pronto! Agora de dois cliques em analisar.bat
pause
