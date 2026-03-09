"""Side module contains all helping funcs"""

import logging
import time
import asyncio
import ctypes.util
import os
from pathlib import Path

import discord
from discord.ext import commands
from discord import VoiceChannel, VoiceClient

from src.utils.logger import MainLogger
from src.utils.constants import CACHE_DIR, PLATFORM, YDL_SOLO, YDL_PLAYLISTS, MAX_QUEUE


class Helpers:
    """
    Temporary utility class for helper functions.
    Will be refactored when the project grows.
    """
    def __init__(self, log: logging.Logger, m_logger: MainLogger):
        self.log = log
        self.main_logger = m_logger

    async def check_if_in_same_channel(self, ctx:commands.Context):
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


    async def play_next(self, ctx:commands.Context, vc_queues, bot, curr_track: dict):
        guild_id = ctx.guild.id
        vc = ctx.voice_client

        # if our voice client is gone we try to reconnect once (user might still be in channel)
        if not vc or not vc.is_connected():
            vc = await self.handle_voice_conn(ctx)
            if not vc or not vc.is_connected():
                # unable to reconnect - clear state to avoid infinite loop
                if guild_id in vc_queues:
                    del vc_queues[guild_id]
                if guild_id in curr_track:
                    del curr_track[guild_id]
                return

        if guild_id in vc_queues and vc_queues[guild_id]:
            item = vc_queues[guild_id].popleft()
            # print(item)     # ('https://soundcloud.com/pontiacmadeddg/rule-1-feat-lil-yachty', 'Rule #1 (feat. Lil Yachty)', 'single')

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
                        duration = info.get('duration')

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

                            self.main_logger.log_exception_short(e, level="error", limit=1)

                            # Skip to next track
                            await self.play_next(ctx, vc_queues, bot, curr_track)
                            return
                        else:
                            # Wait a bit before retry
                            await asyncio.sleep(1)
            else:
                # Old format (already created source)
                source, title = item

            tmp = {
                'source': source,
                'title': title,
                'duration': duration,
                'start_time': time.time()
            }

            curr_track[guild_id] = tmp # created tuple istead of dict. In Process of redoing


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


    def after_playing(self, err, ctx:commands.Context, bot, curr_track, vc_q):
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
                if PLATFORM == "Windows":
                    discord.opus.load_opus("C:\\Progs\\msys2\\home\\User\\opus\\.libs\\libopus-0.dll")
                else:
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
        elif PLATFORM == "Windows":
            self.log.info("Install opus library")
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

    async def if_playlist(self, ctx:commands.Context,
            vc:VoiceChannel | VoiceClient, bot,current_track:dict, vc_queues:dict, guild_id:int, url:str):
        # It's a playlist - get full info with YDL_PLAYLISTS
        await ctx.send("🔄 Loading playlist...")
        info = await asyncio.to_thread(YDL_PLAYLISTS.extract_info, url, download=False)
        entries = [e for e in info.get('entries', []) if e]
        total_tracks = len(entries)

        # Calculate how many tracks we can add
        current_queue_size = len(vc_queues[guild_id])
        available_slots = MAX_QUEUE - current_queue_size

        if available_slots <= 0:
            await ctx.send("⚠️ Queue is full! Max 10 tracks.")
            return

        # Limit to available slots
        tracks_to_add = min(len(entries), available_slots)
        added_count = 0

        for entry in entries[:tracks_to_add]:
            try:
                entry_title = entry.get('title', 'Unknown')
                # Get webpage_url for later extraction
                entry_webpage_url = entry.get('webpage_url') or entry.get('url')
                entry_id = entry.get('id')

                # Construct proper URL if needed
                if not entry_webpage_url and entry_id:
                    if 'youtube' in url:
                        entry_webpage_url = f"https://www.youtube.com/watch?v={entry_id}"
                    elif 'soundcloud' in url:
                        entry_webpage_url = entry.get('url', entry_id)

                if not entry_webpage_url:
                    self.log.warning(f"Skipping track without URL: {entry_title}")
                    continue

                print(f"Adding to queue: {entry_title} - {entry_webpage_url}")

                # Store webpage URL and title (not stream URL!)
                vc_queues[guild_id].append((entry_webpage_url, entry_title, 'playlist'))
                added_count += 1

            except Exception as e:
                # print(f"Error adding track: {e}")
                self.main_logger.log_exception_short(e, level="error", limit=1)
                continue

        # Send appropriate message
        if added_count > 0:
            if total_tracks > tracks_to_add:
                await ctx.send(f"✅ Added {added_count} tracks from playlist "
                    f"(limited to {MAX_QUEUE} max). {total_tracks - added_count} tracks were skipped.")
            else:
                await ctx.send(f"✅ Added {added_count} tracks from playlist to queue.")

            # Start playing if not already playing
            if not vc.is_playing():
                await self.play_next(ctx, vc_queues=vc_queues, bot=bot, curr_track=current_track)
        else:
            await ctx.send("⛔ Failed to add tracks from playlist.")

    async def handle_voice_conn(self, ctx: commands.Context):
        # user must be in voice
        if not ctx.author.voice:
            await ctx.send("⚠️ You need to be in a voice channel!")
            return None

        channel = ctx.author.voice.channel
        vc = ctx.guild.voice_client

        # try a handful of times in case voice websocket dies (4017 etc.)
        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            try:
                # bot not connected
                if vc is None:
                    await asyncio.sleep(1)
                    vc = await asyncio.wait_for(
                        channel.connect(),
                        timeout=10.0
                    )
                    # give the websocket a moment to complete handshake; if it fails
                    # the voice client will disconnect almost immediately
                    await asyncio.sleep(1)
                    if not vc.is_connected():
                        # raise to trigger retry logic
                        raise discord.errors.ConnectionClosed(vc.ws, shard_id=None, code=4017)
                    return vc

                # bot in different channel
                if vc.channel != channel:
                    await vc.move_to(channel)
                    return vc

                # already connected
                return vc

            except discord.errors.ConnectionClosed as exc:
                # most common re‑connectable error during handshake
                self.log.warning(
                    f"voice websocket closed on attempt {attempt}/{max_attempts} "
                    f"(code={getattr(exc, 'code', 'unknown')}); retrying"
                )
                if vc:
                    try:
                        await vc.disconnect(force=True)
                    except Exception:
                        pass
                    vc = None
                await asyncio.sleep(1)
                continue

            except asyncio.TimeoutError:
                await ctx.send("⛔ Failed to connect to voice channel (timeout).")
                return None

            except Exception as e:
                # force reconnect if session broken
                if vc:
                    try:
                        await vc.disconnect(force=True)
                        await asyncio.sleep(1)
                        vc = await channel.connect()
                        return vc
                    except Exception:
                        pass

                await ctx.send(f"⛔ Voice connection error: {e}")
                return None

        # if we exit the loop without returning, connection attempts failed
        await ctx.send("⛔ Voice connection failed after multiple attempts. Try again later.")
        return None


    async def if_single_track(self, ctx:commands.Context, guild_id:int,
            bot, current_track:dict, vc_queues:dict, vc:VoiceChannel | VoiceClient, url:str):
        # It's a single track
        info = await asyncio.to_thread(YDL_SOLO.extract_info, url, download=False)
        title = info.get('title', 'Unknown')
        webpage_url = info.get('webpage_url', url)

        # Check queue limit
        if len(vc_queues[guild_id]) >= MAX_QUEUE:
            await ctx.send("⚠️ Queue is full! Max 10 tracks.")
            return

        # Store webpage URL and title
        vc_queues[guild_id].append((webpage_url, title, 'single'))

        current_track[guild_id] = {}
        try:
            if not vc.is_playing():
                await self.play_next(ctx, vc_queues=vc_queues, bot=bot, curr_track=current_track)
            else:
                await ctx.send(f"✅ Added to queue: {title}")
        except discord.errors.ClientException:
            await ctx.send("⚠️ Already playing audio.")
            return
