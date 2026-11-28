#!/usr/bin/env bash
# GÖK SENSORLAB - macOS / Linux Launch Script

set -e

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$SCRIPT_DIR"

echo "====================================================================="
echo "                GÖK SENSORLAB — BAŞLATMA BETİĞİ"
echo "     Hall Effect (DRV5055Z1) ve Piezoelektrik (NI USB-6009) DAQ"
echo "====================================================================="
echo ""

# 1. Check Python
if ! command -v python3 &> /dev/null; then
    echo "[HATA] python3 bulunamadı! Lütfen Python 3.10+ kurun."
    exit 1
fi

# 2. Check virtual environment
if [ ! -d ".venv" ]; then
    echo "[BİLGİ] .venv sanal ortamı oluşturuluyor..."
    python3 -m venv .venv
fi

# 3. Activate venv
source .venv/bin/activate

# 4. Check dependencies
echo "[BİLGİ] Bağımlılıklar doğrulanıyor..."
python3 -c "import uvicorn, fastapi, serial, numpy" &> /dev/null || pip install -r requirements.txt

# 5. Open browser in background
echo "[BİLGİ] Dashboard adresi: http://127.0.0.1:8000"
(sleep 1.5 && (open "http://127.0.0.1:8000" || xdg-open "http://127.0.0.1:8000" || true)) &

# 6. Launch Uvicorn
echo "[BAŞARILI] Uvicorn sunucusu başlatılıyor..."
exec python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --log-level info

