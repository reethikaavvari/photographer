@echo off
cd /d "%~dp0backend"
if exist "C:\Users\SURESH\AppData\Local\Python\bin\python.exe" (
    "C:\Users\SURESH\AppData\Local\Python\bin\python.exe" app.py
) else (
    python app.py
)
pause
