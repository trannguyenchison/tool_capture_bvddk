@echo off
chcp 65001 >nul
setlocal

echo ==============================================================
echo   BUILD APP WINDOWS - PHONG KHAM DA KHOA TRUNG CANG
echo ==============================================================

:: Kiem tra Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [LOI] Khong tim thay Python. Hay cai Python 3.11+ tu python.org
    echo va nho tich chon "Add Python to PATH" khi cai dat.
    pause
    exit /b 1
)

:: Tao moi truong ao rieng cho Windows neu chua co
if not exist ".venv_win\Scripts\python.exe" (
    echo [1/4] Dang tao moi truong ao .venv_win ...
    python -m venv .venv_win
    if errorlevel 1 (
        echo [LOI] Khong the tao moi truong ao.
        pause
        exit /b 1
    )
)

echo [2/4] Dang cai dat thu vien va PyInstaller ...
.venv_win\Scripts\python.exe -m pip install --upgrade pip
.venv_win\Scripts\pip.exe install -r requirements.txt pyinstaller
if errorlevel 1 (
    echo [LOI] Cai dat thu vien that bai.
    pause
    exit /b 1
)

echo [3/4] Dang dong goi thanh ung dung Windows (.exe) ...
.venv_win\Scripts\pyinstaller.exe ^
    --noconfirm ^
    --clean ^
    --onedir ^
    --windowed ^
    --name "TrungCang_Capture" ^
    --icon "assets\app_icon.ico" ^
    --add-data "assets;assets" ^
    --collect-all customtkinter ^
    --collect-all imageio_ffmpeg ^
    --collect-all _sounddevice_data ^
    --hidden-import PIL._tkinter_finder ^
    main.py

if errorlevel 1 (
    echo [LOI] Dong goi PyInstaller that bai.
    pause
    exit /b 1
)

echo [4/4] HOAN TAT!
echo File chay nam tai: dist\TrungCang_Capture\TrungCang_Capture.exe
echo (Khi copy sang may Windows khac, hay copy NGUYEN THU MUC dist\TrungCang_Capture)
echo.
explorer "dist\TrungCang_Capture"
pause
