@echo off
chcp 65001 >nul
title GÖK SENSORLAB - Başlatılıyor...
color 0B

echo =====================================================================
echo                GÖK SENSORLAB — BAŞLATMA BETİĞİ
echo     Hall Effect (DRV5055Z1) ve Piezoelektrik (NI USB-6009) DAQ
echo =====================================================================
echo.

:: 1. Python Kurulum Kontrolü
python --version >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [HATA] Python sistemde bulunamadi!
    echo Lutfen Python 3.10 veya daha guncel bir surum kurun ve PATH'e ekleyin.
    echo https://www.python.org/downloads/
    echo.
    pause
    exit /b 1
)

:: 2. Sanal Ortam (.venv) Kontrolü
if not exist ".venv\Scripts\activate.bat" (
    echo [BILGI] '.venv' sanal ortami bulunamadi. Yeni sanal ortam olusturuluyor...
    python -m venv .venv
    if %ERRORLEVEL% neq 0 (
        echo [HATA] Sanal ortam olusturulamadi!
        pause
        exit /b 1
    )
    echo [BILGI] Sanal ortam basariyla olusturuldu.
)

:: 3. Sanal Ortamı Aktif Et
call .venv\Scripts\activate.bat

:: 4. Bağımlılıkların Kontrolü ve Hızlı Başlatma
python -c "import uvicorn, fastapi, serial, numpy" >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [BILGI] Eksik paketler tespit edildi, yukleniyor...
    pip install -r requirements.txt
    if %ERRORLEVEL% neq 0 (
        echo [UYARI] Bazi paketlerin kurulumunda sorun yasandi.
    )
)

:: 5. Tarayıcıda Dashboard'u Başlat (1.5 saniye gecikmeli)
echo [BILGI] Dashboard adresi: http://127.0.0.1:8000
start "" cmd /c "timeout /t 2 /nobreak >nul & start http://127.0.0.1:8000"

:: 6. FastAPI / Uvicorn Sunucusunu Başlat
echo [BASARILI] Sunucu baslatiliyor... (Kapatmak icin Ctrl+C tusuna basin)
echo.
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --log-level info

if %ERRORLEVEL% neq 0 (
    echo.
    echo [HATA] Sunucu beklenmedik bir sekilde sonlandi!
    pause
)

