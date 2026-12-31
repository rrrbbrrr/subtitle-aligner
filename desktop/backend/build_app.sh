#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
npm --prefix ../frontend run build
../../.venv/bin/python -m PyInstaller --noconfirm 音頻對齊字幕系統.spec
echo "打包完成 desktop/backend/dist/音頻對齊字幕系統.app"
