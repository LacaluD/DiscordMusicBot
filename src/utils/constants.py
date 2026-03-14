"""Storage module for constants"""

import os
import sys
import platform
from pathlib import Path
from typing import Dict, Any

import yt_dlp
from dotenv import load_dotenv

load_dotenv()

OWNER_ID: str = os.getenv('OWNER_ID')

BOT_TOKEN: str = os.getenv('BOT_TOKEN')

BOT_NAME: str = "Discord Music Bot"
BOT_PURPOSE: str = "Brings your favorite tunes to Discord channels from a variety of platforms"

# Calculate and store python_version and OS_version as constant values
PLATFORM: str = platform.system()
OS_VERSION: str = f"({PLATFORM} {platform.release()} {platform.architecture()[0]})"
PYTHON_VERSION: str = sys.version.split()[0]

# Centralized bot messages
CENTR_MESSAGES: Dict[str, str] = {
    'skip': '⏩ Skipped current track.',
    'pause': '⏸️ Paused playback.',
    'resume': '▶️ Resumed playback.',
    'clearq': '🧹 Cleared the queue.',
    'empty_queue': 'ℹ️ Queue is empty.',
    'nothing_playing': 'ℹ️ Nothing is playing.',
    'nothing_to_resume': 'ℹ️ Nothing to resume.',
    'only_on_server': "⚠️ This command can only be used in a server!",
    'not_in_voice_ch': "⚠️ Bot is not in voice chanel",
    'no_url': "❌ Paste the URL after `/play` command!",
    'not_connected_to_chanel': "⛔ Bot is not connected to voice channel!"
}

YDL_OPTIONS_ONE_TRACK_ONLY: Dict[str, Any] = {
    'format': 'http-128-mp3/http-64-mp3/bestaudio[ext=mp3]/bestaudio',
    'noplaylist': True,
    'quiet': True,
    'ignoreerrors': True,
    'extract_flat': 'in_playlist',
    'no_warnings': True,
}

YDL_OPTIONS_PLAYLIST: Dict[str, Any] = {
    'format': 'http-128-mp3/http-64-mp3/bestaudio[ext=mp3]/bestaudio',
    'noplaylist': False,
    'quiet': True,
    'ignoreerrors': True,
    'no_warnings': True,
}

YDL_SOLO = yt_dlp.YoutubeDL(YDL_OPTIONS_ONE_TRACK_ONLY)
YDL_PLAYLISTS = yt_dlp.YoutubeDL(YDL_OPTIONS_PLAYLIST)

FFMPEG_OPTIONS: Dict[str, str] = {
    'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5 -re',
    'options': '-vn -bufsize 2048k -max_delay 5000000 -protocol_whitelist file,http,https,tcp,tls,crypto'
}

MAX_QUEUE: int = 10

EXTRACT_INFO_MAX_ATTEMPTS: int = 3
EXTRACT_INFO_RETRY_DELAY_MIN: float = 1.0
EXTRACT_INFO_RETRY_DELAY_MAX: float = 2.0

# Setting up regular filepathes
# Default path to the project base dir
BASE_DIR = Path(os.getcwd())

LOG_DIR_PATH = BASE_DIR / 'logs'
LOG_FILE_PATH = LOG_DIR_PATH / 'main_log.log'

CACHE_DIR = os.getenv("XDG_CACHE_HOME", os.path.expanduser("~/.cache/yt-dlp"))
