@echo off
REM Dong goi ung dung thanh file .exe bang PyInstaller
cd /d "%~dp0"
call .venv\Scripts\activate.bat
pip install -r requirements-dev.txt
pyinstaller --noconfirm --clean --windowed --name WinITSupport ^
  --collect-submodules app ^
  --hidden-import win32api ^
  app\main.py
echo.
echo Hoan tat: dist\WinITSupport\WinITSupport.exe
pause
