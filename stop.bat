@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Остановка контейнеров MorphoSearch (данные сохраняются в томах Docker)...
docker compose stop
if errorlevel 1 (
  echo [Ошибка] Не удалось остановить контейнеры. Проверьте, что Docker Desktop запущен.
  pause
  exit /b 1
)
echo Готово.
timeout /t 3 >nul
