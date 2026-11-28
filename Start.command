#!/usr/bin/env bash
# GOK_SENSORLAB — çift tıklanabilir başlatıcı (macOS). Port: PORT=8001 ./Start.command
cd "$(dirname "$0")" || exit 1
exec ./Start-macOS.command "$@"
