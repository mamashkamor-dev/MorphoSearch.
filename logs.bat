@echo off
chcp 65001 >nul
cd /d "%~dp0"
docker compose ps
echo.
echo Журналы (Ctrl+C для выхода):
docker compose logs --tail 200 -f
pause
