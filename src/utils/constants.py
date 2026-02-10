"""Storage module for constants"""

import os
import sys
import platform
from pathlib import Path

import yt_dlp
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv('BOT_TOKEN')

BOT_NAME = "Discord Music Bot"
BOT_PURPOSE = "Brings your favorite tunes to Discord channels from a variety of platforms"

# Calculate and store python_version and OS_version as constant values
PLATFORM = platform.system()
OS_VERSION = f"({PLATFORM} {platform.release()} {platform.architecture()[0]})"
PYTHON_VERSION = sys.version.split()[0]


YDL_OPTIONS_ONE_TRACK_ONLY = {
    'format': 'http-128-mp3/http-64-mp3/bestaudio[ext=mp3]/bestaudio',
    'noplaylist': True,
    'quiet': True,
    'ignoreerrors': True,
    'extract_flat': 'in_playlist',
    'no_warnings': True,
}

YDL_OPTIONS_PLAYLIST = {
    'format': 'http-128-mp3/http-64-mp3/bestaudio[ext=mp3]/bestaudio',
    'noplaylist': False,
    'quiet': True,
    'ignoreerrors': True,
    'no_warnings': True,
}

YDL_SOLO = yt_dlp.YoutubeDL(YDL_OPTIONS_ONE_TRACK_ONLY)
YDL_PLAYLISTS = yt_dlp.YoutubeDL(YDL_OPTIONS_PLAYLIST)

FFMPEG_OPTIONS = {
    'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5 -re',
    'options': '-vn -bufsize 2048k -max_delay 5000000 -protocol_whitelist file,http,https,tcp,tls,crypto'
}

MAX_QUEUE = 10

# Setting up regular filepathes
# Default path to the project base dir
BASE_DIR = Path(os.getcwd())

LOG_DIR_PATH = BASE_DIR / 'logs'
LOG_FILE_PATH = LOG_DIR_PATH / 'main_log.log'

CACHE_DIR = os.getenv("XDG_CACHE_HOME", os.path.expanduser("~/.cache/yt-dlp"))
