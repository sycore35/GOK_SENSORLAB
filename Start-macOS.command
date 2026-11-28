#!/usr/bin/env bash
# GÖK SENSORLAB - macOS çift tıklanabilir başlatıcı
# Kullanım: çift tıklayın veya ./Start-macOS.command   (PORT=8170 ./Start-macOS.command ile port değiştirilebilir)
cd "$(dirname "$0")" || exit 1
PORT="${PORT:-8000}"
HOST="127.0.0.1"

echo "====================================================="
echo "  GOK_SENSORLAB · 70 modül · 12 kategori (sanal donanım varsayılan)"
echo "====================================================="

command -v python3 >/dev/null 2>&1 || { echo "[HATA] python3 bulunamadı. Python 3.10+ kurun (https://www.python.org)."; exit 1; }

# Port dolu mu?
if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "[HATA] $PORT numaralı port başka bir işlem tarafından kullanılıyor."
    echo "       Başka port için:  PORT=8001 ./Start-macOS.command"
    read -r -p "Kapatmak için Enter'a basın..." _ ; exit 1
fi

# Sanal ortam: mevcut .venv çalışıyorsa kullan, bozuksa (başka makineden kopya) .venv-mac oluştur
VENV=".venv"
if [ ! -x "$VENV/bin/python" ] || ! "$VENV/bin/python" -c "import sys" >/dev/null 2>&1; then
    VENV=".venv-mac"
    if [ ! -x "$VENV/bin/python" ]; then
        echo "[BİLGİ] $VENV oluşturuluyor..."
        python3 -m venv "$VENV" || { echo "[HATA] Sanal ortam oluşturulamadı."; exit 1; }
    fi
fi
PY="$VENV/bin/python"

if ! "$PY" -c "import fastapi, uvicorn, numpy, scipy, serial" >/dev/null 2>&1; then
    echo "[BİLGİ] Bağımlılıklar kuruluyor (yalnızca proje içi $VENV)..."
    "$PY" -m pip install -q -r requirements.txt || { echo "[HATA] Kurulum başarısız. İnternet bağlantısını kontrol edin."; exit 1; }
fi
# İsteğe bağlı dışa aktarım kütüphaneleri (yoksa CSV çalışmaya devam eder)
"$PY" -c "import openpyxl, h5py" >/dev/null 2>&1 || "$PY" -m pip install -q openpyxl h5py >/dev/null 2>&1 || \
    echo "[UYARI] openpyxl/h5py kurulamadı: Excel/HDF5 dışa aktarımı kapalı, CSV çalışır."

URL="http://$HOST:$PORT"
"$PY" -m uvicorn backend.main:app --host "$HOST" --port "$PORT" --log-level warning &
SERVER_PID=$!
cleanup() { echo; echo "[BİLGİ] Sunucu kapatılıyor..."; kill "$SERVER_PID" 2>/dev/null; wait "$SERVER_PID" 2>/dev/null; exit 0; }
trap cleanup INT TERM

# Hazır olunca tarayıcıyı aç
for _ in $(seq 1 60); do
    if ! kill -0 "$SERVER_PID" 2>/dev/null; then echo "[HATA] Sunucu başlatılamadı."; exit 1; fi
    if curl -fs "$URL/api/system/status" >/dev/null 2>&1; then break; fi
    sleep 0.5
done
echo "[HAZIR] $URL  (durdurmak için Ctrl+C)"
open "$URL" 2>/dev/null || true
wait "$SERVER_PID"
