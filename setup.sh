#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3.10+ is required. On Ubuntu/Debian: sudo apt install python3 python3-venv" >&2
  exit 1
fi

if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
  echo "Python 3.10 or newer is required." >&2
  exit 1
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "FFmpeg is not installed. The bot can run, but audio conversion needs FFmpeg." >&2
  echo "Install it with: sudo apt install ffmpeg" >&2
fi

python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Created .env. Add your Telegram bot token before starting the bot."
else
  echo "Kept existing .env."
fi

echo "Setup complete. Start the bot with: ./.venv/bin/python bot.py"
