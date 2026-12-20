@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
title MorphoSearch

where docker >nul 2>nul
if errorlevel 1 (
  echo [Ошибка] Docker не найден. Установите Docker Desktop и перезапустите компьютер.
  goto :fail
)
docker info >nul 2>nul
if errorlevel 1 (
  echo [Ошибка] Docker Desktop не запущен. Запустите его, дождитесь статуса "Engine running" и повторите.
  goto :fail
)
docker compose version >nul 2>nul
if errorlevel 1 (
  echo [Ошибка] Не найден docker compose v2. Обновите Docker Desktop.
  goto :fail
)

if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo Создан файл .env из .env.example
)
if not exist "evaluation" mkdir "evaluation"

set "MS_PORT=8080"
for /f "usebackq tokens=1,* delims==" %%a in (".env") do (
  if /i "%%a"=="MS_PORT" set "MS_PORT=%%b"
)

echo Сборка и запуск контейнеров. Первый запуск требует интернета и занимает несколько минут...
docker compose up -d --build
if errorlevel 1 (
  echo [Ошибка] Не удалось запустить контейнеры.
  goto :logs
)

echo Ожидание готовности приложения на http://localhost:%MS_PORT% ...
set /a tries=0
:wait
set /a tries+=1
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 'http://127.0.0.1:%MS_PORT%/api/health'; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }"
if not errorlevel 1 goto :ready
if %tries% geq 120 goto :timeout
timeout /t 3 /nobreak >nul
goto :wait

:ready
echo.
echo MorphoSearch запущен: http://localhost:%MS_PORT%
echo Документация API:      http://localhost:%MS_PORT%/api/docs
echo Остановка: stop.bat. Журналы: logs.bat
start "" "http://localhost:%MS_PORT%"
timeout /t 5 >nul
exit /b 0

:timeout
echo [Ошибка] Приложение не ответило за 6 минут.
:logs
docker compose ps
docker compose logs --tail 80 backend
:fail
echo.
pause
exit /b 1
