# Telegram media downloader bot

Python Telegram bot for public media links from YouTube, Instagram, X, Threads, TikTok, Facebook, and Reddit. It detects the media type, shows yt-dlp's available video qualities plus an audio-only option, and downloads all photos yt-dlp finds in a photo post.

Only download content you own or have permission to save. The bot does not log in to accounts or bypass private-post restrictions or DRM. Platform support can change.

## Quick setup on Ubuntu or Debian

Install system requirements:

```bash
sudo apt update
sudo apt install -y git python3 python3-venv ffmpeg
```

Clone the repository into `~/tg_bot`, then run setup:

```bash
git clone https://github.com/xauusd25/tg_bot.git ~/tg_bot
cd ~/tg_bot
bash setup.sh
```

Create a bot with Telegram's BotFather. Add its token to `.env`:

```bash
nano .env
```

Replace `put_your_bot_token_here` on the `TELEGRAM_BOT_TOKEN=` line. Save with **Ctrl+O**, press **Enter**, then exit with **Ctrl+X**. Keep `.env` private; it is excluded from Git.

Start the bot:

```bash
cd ~/tg_bot
./.venv/bin/python bot.py
```

Keep the terminal open. Stop the bot with **Ctrl+C**. For future starts, run `cd ~/tg_bot && ./.venv/bin/python bot.py`.

## Upload-size limits

The standard cloud Bot API accepts bot uploads up to 50 MB. This project defaults to 45 MiB to leave a buffer. Large videos need a lower selected quality or the optional local Bot API server below.

## Optional: use Telegram's local Bot API for large files

Telegram's local Bot API server supports uploads up to 2,000 MB. It is a separate program from this Python bot. The official server's build guide and API credential instructions are linked here:

- [Build and run the Telegram Bot API server](https://github.com/tdlib/telegram-bot-api)
- [Obtain an API ID and API hash](https://core.telegram.org/api/obtaining_api_id)

On Ubuntu/Debian, install build dependencies and build the official server:

```bash
sudo apt update
sudo apt install -y git g++ cmake zlib1g-dev libssl-dev gperf
mkdir -p ~/.local/src
cd ~/.local/src
git clone --recursive https://github.com/tdlib/telegram-bot-api.git
cd telegram-bot-api
mkdir build && cd build
cmake -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$HOME/.local" ..
cmake --build . --target install -- -j"$(nproc)"
```

Create an API ID and API hash at [my.telegram.org/apps](https://my.telegram.org/apps). Keep these credentials private. Stop the Python bot before moving it from Telegram's cloud Bot API. Call `logOut` on the cloud API once:

```bash
cd ~/tg_bot
./.venv/bin/python - <<'PY'
import asyncio
import os
from pathlib import Path
from dotenv import load_dotenv
from telegram import Bot

load_dotenv(Path("bot.py").resolve().with_name(".env"))

async def main():
    async with Bot(os.environ["TELEGRAM_BOT_TOKEN"]) as bot:
        print("Cloud logout:", await bot.log_out())

asyncio.run(main())
PY
```

Start the local API server in one terminal. It prompts for the API ID and hash without displaying the hash; leave this terminal running:

```bash
read -rp "Telegram API ID: " TELEGRAM_API_ID
read -rsp "Telegram API hash: " TELEGRAM_API_HASH
echo
export TELEGRAM_API_ID TELEGRAM_API_HASH
mkdir -p ~/telegram-bot-api-data
cd ~/telegram-bot-api-data
~/.local/bin/telegram-bot-api --local --http-port=8081
```

In a second terminal, configure the bot and run it:

```bash
cd ~/tg_bot
python3 - <<'PY'
from pathlib import Path

path = Path(".env")
lines = path.read_text().splitlines() if path.exists() else []
settings = {
    "TELEGRAM_LOCAL_API": "true",
    "TELEGRAM_LOCAL_API_URL": "http://127.0.0.1:8081",
    "MAX_FILE_SIZE_MB": "1900",
}
keys = set(settings)
lines = [line for line in lines if line.partition("=")[0] not in keys]
lines.extend(f"{key}={value}" for key, value in settings.items())
path.write_text("\n".join(lines) + "\n")
print("Local Bot API settings saved to .env")
PY
./.venv/bin/python bot.py
```

Keep both terminals open while the bot runs. Do not expose or forward port 8081 through your router. Switching the bot between cloud and local Bot API servers requires logging out from the server it currently uses first.

#### Wanna Restart Bot?

Close both terminals. & again open 2 terminals.
Pest this command on first one.(U need to give ur TG API & Hash again)

```bash
read -rp "Telegram API ID: " TELEGRAM_API_ID
read -rsp "Telegram API hash: " TELEGRAM_API_HASH
echo
export TELEGRAM_API_ID TELEGRAM_API_HASH
mkdir -p ~/telegram-bot-api-data
cd ~/telegram-bot-api-data
~/.local/bin/telegram-bot-api --local --http-port=8081
```

& This one on second one.

```bash
cd ~/tg_bot
./.venv/bin/python bot.py
```


## ZIP package

The repository also includes `tg_bot.zip`, containing the bot, setup script, requirements, example configuration, and this README. The archive does not include `.env` or `.venv`.
