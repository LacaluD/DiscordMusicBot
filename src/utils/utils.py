"""Side module contains all helping funcs"""

import asyncio
import ctypes.util
import os
from pathlib import Path

import discord

from src.utils.constants import CACHE_DIR, PLATFORM, YDL_SOLO


class Helpers:
    """
    Temporary utility class for helper functions.
    Will be refactored when the project grows.
    """
    def __init__(self, log, m_logger):
        self.log = log
        self.main_logger = m_logger

    async def check_if_in_same_channel(self, ctx):
        # Checking ig caller is in voice chanel
        author_ch = getattr(ctx.author.voice, 'channel', None)
        if not author_ch:
            await ctx.send("⚠️ You must be in a voice channel!")
            return False

        # Checking if bot is connected and in the same chanel
        vc = ctx.voice_client
        if vc and author_ch != vc.channel:
            await ctx.send("⚠️ You must be in the same voice channel as the bot!")
            return False

        return True


    async def play_next(self, ctx, vc_queues, bot, curr_track: dict):
        guild_id = ctx.guild.id
        vc = ctx.voice_client

        if not vc or not vc.is_connected():
            return

        if guild_id in vc_queues and vc_queues[guild_id]:
            item = vc_queues[guild_id].popleft()

            # New format: (webpage_url, title, type)
            if len(item) == 3 and item[2] in ('single', 'playlist'):
                webpage_url, title, track_type = item

                print(f"\n{'='*60}")
                print(f"Attempting to play: {title}")
                print(f"URL: {webpage_url}")
                print(f"{'='*60}\n")

                max_retries = 2
                for attempt in range(max_retries):
                    try:
                        self.log.info(f"Extraction attempt {attempt + 1}/{max_retries}")

                        # Extract FRESH stream URL right before playing
                        info = await asyncio.to_thread(YDL_SOLO.extract_info, webpage_url, download=False)
                        stream_url = info.get('url')

                        if not stream_url:
                            raise Exception("No stream URL found in info")

                        self.log.info(f"Stream URL obtained: {stream_url[:100]}...")

                        # Create source with fresh URL - use FFmpegPCMAudio for better stability
                        source = discord.FFmpegPCMAudio(
                            stream_url,
                            before_options='-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5 -re',
                            options='-vn -bufsize 2048k -max_delay 5000000'
                        )

                        self.log.debug("Source created successfully")
                        break  # Success, exit retry loop

                    except Exception as e:
                        self.log.warning(f"Attempt {attempt + 1} failed: {e}")

                        if attempt == max_retries - 1:
                            # Last attempt failed
                            await ctx.send(f"⛔ Failed to load '{title}' after {max_retries} attempts. Skipping...")
                            self.log.error(f"Full error for '{title}':")

                            self.log.log_exception_short(e, level="error", limit=1)

                            # Skip to next track
                            await self.play_next(ctx, vc_queues, bot, curr_track)
                            return
                        else:
                            # Wait a bit before retry
                            await asyncio.sleep(1)
            else:
                # Old format (already created source)
                source, title = item

            curr_track[guild_id] = (source, title)

            def after_callback(error):
                if error:
                    self.log.error(f"Player error for '{title}': {error}")
                else:
                    # print(f"Finished playing: {title}")
                    self.log.info(f"Finished playing: {title}")

                self.after_playing(err=error, ctx=ctx, bot=bot, curr_track=curr_track, vc_q=vc_queues)

            vc.play(source, after=after_callback)
            await ctx.send(f"🎵 Now playing: {title}")
            self.log.debug(f"Started playback: {title}\n")

        else:
            # Queue has ended
            if guild_id in vc_queues:
                del vc_queues[guild_id]
            if guild_id in curr_track:
                del curr_track[guild_id]
            # Checking if bot is connected
            if vc and vc.is_connected():
                await vc.disconnect()
            await ctx.send("👋 Queue ended, leaving voice channel.")


    def after_playing(self, err, ctx, bot, curr_track, vc_q):
        if err:
            self.log.error(f"Playback error: {err}")
        else:
            vc = ctx.voice_client
            if vc and vc.is_connected():
                bot.loop.create_task(self.play_next(ctx, vc_queues=vc_q, bot=bot, curr_track=curr_track))


    def load_opus(self):
        if discord.opus.is_loaded():
            return True

        # Paths depends on OS
        search_paths = []

        if PLATFORM == "Darwin":  # macOS
            search_paths = [
                "/opt/homebrew/opt/opus/lib/libopus.dylib",
                "/usr/local/opt/opus/lib/libopus.dylib"
            ]

        elif PLATFORM == "Linux":  # Linux (include Docker)
            search_paths = [
                "/usr/lib/x86_64-linux-gnu/libopus.so.0",
                "/usr/lib/x86_64-linux-gnu/libopus.so",
                "/usr/local/lib/libopus.so.0",
                "/usr/local/lib/libopus.so"
            ]

        # Trying autodetect via ctypes
        found_by_ctypes = ctypes.util.find_library("opus")
        if found_by_ctypes:
            search_paths.append(found_by_ctypes)

        # Trying with standart System loader
        search_paths.append("opus")

        # Deleting duplicates
        search_paths = list(dict.fromkeys(search_paths))

        # trying to load
        for path in search_paths:
            try:
                discord.opus.load_opus(path)
                if discord.opus.is_loaded():
                    self.log.success(f"Opus loaded successfully from: {path}")
                    return True
            except Exception:   # nosec: B112
                continue

        # If not found sending Error
        self.log.error("Failed to load Opus library on system:", PLATFORM)
        if PLATFORM == "Darwin":
            self.log.info("Install with: brew install opus")
        elif PLATFORM == "Linux":
            print("Install with: apt-get install libopus0 libopus-dev")
            self.log.info("Install with: apt-get install libopus0 libopus-dev")
        else:
            self.log.info("Unknown OS — install libopus manually.")

        raise RuntimeError("Could not load Opus library")


    def chechk_cache_dir_writable(self):
        exists = Path(CACHE_DIR).exists()
        writable = os.access(CACHE_DIR, os.W_OK)

        # Path to cache dir
        self.log.info(f"Cache directory: {CACHE_DIR}")

        if exists and writable:
            self.log.success(f"Exists: {exists}. Writable: {writable}")
        else:
            self.log.info(f"Exists: {exists}. Writable: {writable}")

        # Trying to create test file
        test_file = Path(CACHE_DIR) / "test.tmp"
        try:
            test_file.parent.mkdir(parents=True, exist_ok=True)
            test_file.touch(exist_ok=True)
            test_file.unlink()  # Del test file

            return True
        except Exception as e:
            self.log.warning(f"Cannot write to cache directory: {e}")
            return False