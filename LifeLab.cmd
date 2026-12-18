@echo off
cd /d "%~dp0"
python -m town.server --open
if errorlevel 1 pause
