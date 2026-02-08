"""Storage module for constants"""

import os
import yt_dlp
from dotenv import load_dotenv

load_dotenv()

YDL_OPTIONS = {
    'format': 'bestaudio[ext=webm]/bestaudio/best',
    'noplaylist': True,
    'quiet': True,
    'ignoreerrors': True,
    'extract_flat': 'in_playlist',
    'no_warnings': True,
}

YDL = yt_dlp.YoutubeDL(YDL_OPTIONS)

FFMPEG_OPTIONS = {
    'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5',
    'options': '-vn -loglevel quiet -analyzeduration 0 -probesize 32'
}

MAX_QUEUE = 10

BOT_TOKEN = os.getenv('BOT_TOKEN')
