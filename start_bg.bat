@echo off
chcp 65001 >nul
cd /d "%~dp0"
start "" pythonw.exe app.py
timeout /t 1 /nobreak >nul
start "" http://127.0.0.1:8765
