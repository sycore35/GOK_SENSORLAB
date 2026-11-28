#!/usr/bin/env bash
# README ekran görüntüleri: ayrı portta sunucu + GSL1 emülatörü (GOK DAQ kartı taklidi), Chrome headless ile çeker.
set -e
cd "$(dirname "$0")/.."
PORT=8124; OUT=docs/screenshots; mkdir -p "$OUT"
CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port $PORT --log-level warning & SRV=$!
.venv/bin/python tools/gsl_emulator.py --seconds 300 > /tmp/gok_emu_$$.log 2>&1 & EMU=$!
trap 'kill $SRV $EMU 2>/dev/null' EXIT
for i in $(seq 1 30); do curl -sf http://127.0.0.1:$PORT/api/suite/catalog >/dev/null && break; sleep 0.5; done
sleep 1; TTY=$(grep -o '/dev/ttys[0-9]*' /tmp/gok_emu_$$.log | head -1)
curl -sf -X POST http://127.0.0.1:$PORT/api/lab/hardware/gokdaq/connect -H 'Content-Type: application/json' \
  -d "{\"port\":\"$TTY\",\"baud_rate\":921600}" >/dev/null
sleep 4
shot() { "$CHROME" --headless=new --disable-gpu --hide-scrollbars --force-device-scale-factor=1 --window-size=${3:-1440,1000} \
  --virtual-time-budget=${4:-9000} --screenshot="$OUT/$1.png" "http://127.0.0.1:$PORT/$2" >/dev/null 2>&1; echo "$1"; }
shot scope "?lang=tr&trig=normal&tdiv=0.005#/scope" 1440,960
shot scope_en "?lang=en&trig=normal&tdiv=0.005#/scope" 1440,960
shot multimeter "?lang=tr#/multimetre" 1440,760
shot fft "?lang=tr#/fft" 1440,1000
shot sources "?lang=tr#/kaynak" 1440,1000
shot hardware "?lang=tr#/donanim-kod" 1440,1150
shot datalogger "?lang=tr#/kayit" 1440,820
shot dashboard "?lang=tr#/m/dashboard" 1440,1000
