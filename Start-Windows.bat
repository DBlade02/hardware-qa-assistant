@echo off
cd /d "%~dp0"
python -B hardware.py
if errorlevel 1 echo Check Python installation at https://www.python.org/downloads/
pause
