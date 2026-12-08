@echo off
where py >nul 2>nul
if errorlevel 1 (
    python -B -X utf8 "%~dp0activate.py" restore
) else (
    py -3 -B -X utf8 "%~dp0activate.py" restore
)
if errorlevel 1 (
    echo Restore failed. Keep the mod folder and its backup.
    pause
    exit /b 1
)
pause
