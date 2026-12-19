#!/bin/sh
set -eu

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

mkdir -p data logs modules

if [ ! -f ".env" ] && [ -f "../.env" ]; then
  cp "../.env" ".env"
fi

export PATH="$HOME/.local/bin:$PATH"

echo "[Athenaa] Memeriksa lingkungan Python, davey (<0.2.0), Deno, yt-dlp, dan FFmpeg..."
python3 --version
python3 -m pip install --quiet "davey>=0.1.6,<0.2.0" || true
python3 -m pip uninstall -y bgutil-ytdlp-pot-provider >/dev/null 2>&1 || true
python3 -m pip install --quiet --upgrade "yt-dlp[default]" deno || true
yt-dlp --version || true
deno --version | head -n 1 || true
if command -v ffmpeg >/dev/null 2>&1; then
  ffmpeg -version | head -n 1
else
  echo "[PERINGATAN] FFmpeg belum ditemukan di PATH. Pemutaran voice Discord memerlukan FFmpeg."
fi

export WEB_HOST="${WEB_HOST:-0.0.0.0}"
export WEB_PORT="${SERVER_PORT:-${WEB_PORT:-10031}}"

echo "[Athenaa] Menjalankan aplikasi pada ${WEB_HOST}:${WEB_PORT}..."
exec python3 -m app.main
