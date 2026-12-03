@echo off
setlocal
cd /d "%~dp0"

if "%STOW_PORT%"=="" set "STOW_PORT=8080"

where docker >nul 2>nul
if errorlevel 1 (
  echo Docker is required. Install Docker Desktop first.
  start "" "https://www.docker.com/products/docker-desktop/"
  exit /b 1
)

docker compose up -d --build
if errorlevel 1 (
  echo.
  echo Stow could not start. Run: docker compose logs stow
  pause
  exit /b 1
)

echo Waiting for Stow...
timeout /t 3 /nobreak >nul
start "" "http://127.0.0.1:%STOW_PORT%"
