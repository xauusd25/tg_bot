"""Telegram media downloader for links the user is allowed to download."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)
from telegram.error import BadRequest, TimedOut
from telegram.request import HTTPXRequest
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

load_dotenv(Path(__file__).resolve().with_name(".env"))
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
LOCAL_BOT_API = os.getenv("TELEGRAM_LOCAL_API", "false").strip().lower() in {"1", "true", "yes", "on"}
LOCAL_BOT_API_URL = os.getenv("TELEGRAM_LOCAL_API_URL", "http://127.0.0.1:8081").rstrip("/")
MAX_BYTES = int(os.getenv("MAX_FILE_SIZE_MB", "1900" if LOCAL_BOT_API else "45")) * 1024 * 1024
URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
ALLOWED_HOSTS = {
    "youtube.com", "youtu.be", "instagram.com", "instagr.am", "x.com",
    "twitter.com", "threads.net", "tiktok.com", "vm.tiktok.com",
    "facebook.com", "fb.watch", "reddit.com", "redd.it",
}
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("media_bot")


def is_supported_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower().rstrip(".")
    return any(host == domain or host.endswith("." + domain) for domain in ALLOWED_HOSTS)


def inspect_media(url: str) -> tuple[str, list[int]]:
    """Detect a link's media kind and inspect its actual video heights with yt-dlp."""
    opts = {
        "skip_download": True,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 25,
        "retries": 2,
    }
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    formats = info.get("formats") or []
    video_formats = [fmt for fmt in formats if fmt.get("vcodec") not in (None, "none")]
    heights = {
        int(fmt["height"])
        for fmt in video_formats
        if fmt.get("height") and 0 < int(fmt["height"]) <= 2160
    }
    if video_formats:
        return "video", sorted(heights, reverse=True)

    image_extensions = {"jpg", "jpeg", "png", "webp", "avif"}
    if (info.get("ext") or "").lower() in image_extensions or any(
        (fmt.get("ext") or "").lower() in image_extensions for fmt in formats
    ):
        return "photo", []
    if any(fmt.get("acodec") not in (None, "none") for fmt in formats):
        return "audio", []
    raise DownloadError("No supported video, photo, or audio stream was found.")


def download_media(url: str, mode: str, folder: Path, quality: int | None = None) -> tuple[list[Path], str]:
    """Download one item. yt-dlp handles supported public post formats."""
    if mode == "audio":
        fmt = "bestaudio/best"
        postprocessors = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}]
    elif mode == "photo":
        fmt = "best[height<=2160]/best"
        postprocessors = []
    else:
        height = quality or 1080
        fmt = (
            f"bestvideo[height={height}][ext=mp4]+bestaudio[ext=m4a]/"
            f"bestvideo[height={height}]+bestaudio/"
            f"best[height={height}][ext=mp4]/best[height={height}]"
        )
        postprocessors = []

    opts = {
        "format": fmt,
        "outtmpl": str(folder / "%(title).80s-%(id)s.%(ext)s"),
        "noplaylist": mode != "photo",
        "quiet": True,
        "no_warnings": True,
        "restrictfilenames": True,
        "max_filesize": MAX_BYTES,
        "postprocessors": postprocessors,
        "socket_timeout": 25,
        "retries": 2,
    }
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        title = info.get("title") or "Your media"
        if mode == "photo":
            image_extensions = {".jpg", ".jpeg", ".png", ".webp", ".avif"}
            files = sorted(
                p for p in folder.iterdir()
                if p.is_file() and p.suffix.lower() in image_extensions
            )
        else:
            requested = info.get("requested_downloads") or []
            candidates = [Path(x["filepath"]) for x in requested if x.get("filepath")]
            if not candidates:
                candidates = list(folder.iterdir())
            files = [p for p in candidates if p.exists() and p.is_file()]
            if not files:
                files = [p for p in folder.iterdir() if p.is_file()]
        if not files:
            raise DownloadError("The site did not provide a downloadable media file.")
        # Merged/postprocessed outputs are usually the newest files in the job folder.
        if mode != "photo":
            files = [max(files, key=lambda p: p.stat().st_mtime)]
        return files, title


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Send a public post or video link from YouTube, Instagram, X, Threads, "
        "TikTok, Facebook, or Reddit. I’ll detect whether it contains video, "
        "a photo, or audio. For videos, I’ll show the available qualities.\n\n"
        "Only download content you own or have permission to save. Private, "
        "login-only, and DRM-protected content is not supported."
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await start(update, context)


async def receive_link(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text or ""
    match = URL_RE.search(text)
    if not match:
        await update.message.reply_text("Please send a link from one of the supported sites.")
        return
    url = match.group(0).rstrip(".,!?)]}")
    if not is_supported_url(url):
        await update.message.reply_text("That site is not supported. Send a link from one of the sites listed in /start.")
        return
    context.user_data["media_url"] = url
    context.user_data.pop("video_qualities", None)
    status = await update.message.reply_text("Checking the link’s media…")
    try:
        mode, qualities = await asyncio.to_thread(inspect_media, url)
    except Exception:
        log.exception("Could not inspect linked media")
        await status.edit_text("I couldn't identify downloadable media at that link. It may be private, unavailable, or unsupported.")
        context.user_data.pop("media_url", None)
        return

    if mode == "video":
        context.user_data["video_qualities"] = qualities
        quality_buttons = [
            InlineKeyboardButton(f"{height}p", callback_data=f"quality_{height}")
            for height in qualities
        ]
        keyboard = [quality_buttons[i:i + 3] for i in range(0, len(quality_buttons), 3)]
        keyboard.append([InlineKeyboardButton("🎵 Audio only", callback_data="audio_only")])
        await status.edit_text(
            "Choose an available video quality or audio only:",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )
        return

    await status.edit_text(f"Downloading {mode}…")
    await download_and_send(context, status, url, mode)


async def choose_format(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    url = context.user_data.get("media_url")
    if not url:
        await query.edit_message_text("Please send the link again.")
        return
    if query.data == "audio_only":
        await query.edit_message_text("Getting the audio… this may take a little while.")
        await download_and_send(context, query.message, url, "audio")
        return
    quality = int(query.data.removeprefix("quality_"))
    if quality not in context.user_data.get("video_qualities", []):
        await query.edit_message_text("That quality is no longer available. Send the link again and check qualities.")
        return
    await query.edit_message_text("Getting the media… this may take a little while.")
    await download_and_send(context, query.message, url, "video", quality)


async def download_and_send(
    context: ContextTypes.DEFAULT_TYPE,
    status_message,
    url: str,
    mode: str,
    quality: int | None = None,
) -> None:
    chat = status_message.chat
    await context.bot.send_chat_action(chat.id, ChatAction.UPLOAD_DOCUMENT)
    temp_dir = Path(tempfile.mkdtemp(prefix="telegram-media-"))
    try:
        files, title = await asyncio.to_thread(download_media, url, mode, temp_dir, quality)
        size = sum(file.stat().st_size for file in files)
        if mode != "photo" and size > MAX_BYTES:
            message = (
                f"That {mode} file is {size // (1024 * 1024)} MiB, above the "
                f"{MAX_BYTES // (1024 * 1024)} MiB upload limit."
            )
            if mode == "video":
                message += " Send the link again and choose a lower quality, such as 720p or 480p."
            await status_message.edit_text(message)
            return
        caption = title[:900]
        if mode == "photo":
            skipped = 0
            for index, file in enumerate(files):
                if file.stat().st_size > MAX_BYTES:
                    skipped += 1
                    continue
                item_caption = caption if index == 0 else None
                try:
                    await context.bot.send_photo(chat.id, photo=str(file.resolve()), caption=item_caption)
                except BadRequest:
                    await context.bot.send_document(chat.id, document=str(file.resolve()), caption=item_caption)
            if skipped:
                await context.bot.send_message(
                    chat.id,
                    f"Skipped {skipped} photo(s) that individually exceed the {MAX_BYTES // (1024 * 1024)} MiB upload limit.",
                )
        else:
            if mode == "video":
                await context.bot.send_video(chat.id, video=str(files[0].resolve()), caption=caption, supports_streaming=True)
            else:
                await context.bot.send_audio(chat.id, audio=str(files[0].resolve()), title=caption[:250])
        try:
            await status_message.delete()
        except Exception:
            log.warning("Media sent, but the progress message could not be deleted", exc_info=True)
    except DownloadError as exc:
        log.info("Downloader rejected or could not fetch a link: %s", exc)
        await status_message.edit_text("I couldn't download that link. It may be private, unavailable, or unsupported by the site's current format.")
    except TimedOut:
        log.warning("Telegram timed out while uploading media")
        await status_message.edit_text("Telegram timed out while uploading that file. Try a smaller file or a faster connection.")
    except Exception:
        log.exception("Unexpected download/send failure")
        await status_message.edit_text("Something went wrong while downloading or sending the file. Try another link or a smaller format.")
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
        context.user_data.pop("media_url", None)
        context.user_data.pop("video_qualities", None)


def main() -> None:
    if not TOKEN:
        raise SystemExit("Set TELEGRAM_BOT_TOKEN in a .env file (see .env.example).")
    upload_request = HTTPXRequest(
        connect_timeout=30,
        read_timeout=1800 if LOCAL_BOT_API else 60,
        write_timeout=30,
        media_write_timeout=1800 if LOCAL_BOT_API else 300,
        pool_timeout=30,
    )
    builder = Application.builder().token(TOKEN).request(upload_request)
    if LOCAL_BOT_API:
        builder = (
            builder.base_url(f"{LOCAL_BOT_API_URL}/bot")
            .base_file_url(f"{LOCAL_BOT_API_URL}/file/bot")
            .local_mode(True)
        )
    app = builder.build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CallbackQueryHandler(choose_format, pattern="^(quality_\\d+|audio_only)$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, receive_link))
    if LOCAL_BOT_API:
        log.info("Using local Telegram Bot API at %s", LOCAL_BOT_API_URL)
    else:
        log.info("Using Telegram's cloud Bot API (50 MB upload limit)")
    log.info("Bot is running")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
