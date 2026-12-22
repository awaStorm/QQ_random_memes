@echo off
cd /d "%~dp0"
where pythonw >nul 2>&1
if %ERRORLEVEL%==0 (
  start "" pythonw "qq_random_memes_app.pyw"
) else (
  start "" python "qq_random_memes_app.pyw"
)
