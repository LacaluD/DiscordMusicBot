"""Storage module for constants"""

import os
import yt_dlp
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv('BOT_TOKEN')

YDL_OPTIONS_ONE_TRACK_ONLY = {
    'format': 'bestaudio/best',
    'noplaylist': True,
    'quiet': True,
    'ignoreerrors': True,
    'extract_flat': 'in_playlist',
    'no_warnings': True,
}

# YDL_OPTIONS_PLAYLIST = {
#     'format': 'bestaudio/best',
#     'noplaylist': False,
#     'quiet': True,
#     'ignoreerrors': True,
#     'no_warnings': True,
# }


YDL_SOLO = yt_dlp.YoutubeDL(YDL_OPTIONS_ONE_TRACK_ONLY)
# YDL_PLAYLISTS = yt_dlp.YoutubeDL(YDL_OPTIONS_PLAYLIST)

FFMPEG_OPTIONS = {
    'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5',
    'options': '-vn -loglevel quiet -analyzeduration 0 -probesize 32'
}

MAX_QUEUE = 10

# Setting up regular filepathes
# Default path to the project base dir
BASE_DIR = Path(__file__).parent.parent

LOG_DIR_PATH = BASE_DIR / 'logs'
LOG_FILE_PATH = LOG_DIR_PATH / 'main_log.log'