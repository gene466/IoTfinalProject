@echo off
setlocal
cd /d "%~dp0" || exit /b 1
call flutter run -d chrome --web-port=5050 --dart-define-from-file=aws-demo.json
if errorlevel 1 (
    pause
    exit /b 1
)
