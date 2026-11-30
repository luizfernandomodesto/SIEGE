@echo off
cd /d "%~dp0"
python -m r6rounds %*
if not "%~1"=="" pause
