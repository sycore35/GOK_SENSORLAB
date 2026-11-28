@echo off
chcp 65001 >nul
title GÖK SENSORLAB - Kurulum & Bağımlılık Yöneticisi
color 0A

echo =====================================================================
echo                GÖK SENSORLAB — SİSTEM KURULUMU
echo =====================================================================
echo.

python --version
if %ERRORLEVEL% neq 0 (
    echo [HATA] Python bulunamadi! Python kurup tekrar deneyin.
    pause
    exit /b 1
)

echo [1/3] Sanal ortam olusturuluyor (.venv)...
python -m venv .venv

echo [2/3] Pip guncelleniyor...
.venv\Scripts\python.exe -m pip install --upgrade pip

echo [3/3] requirements.txt icindeki paketler kuruluyor...
.venv\Scripts\pip.exe install -r requirements.txt

echo.
echo =====================================================================
echo [TAMAMLANDI] Kurulum basariyla tamamlandi.
echo Sistemi baslatmak icin START.BAT dosyasini calistirabilirsiniz.
echo =====================================================================
echo.
pause

