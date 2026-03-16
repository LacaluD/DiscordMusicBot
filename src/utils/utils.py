"""Side module contains all helping funcs"""

import logging
import time
import asyncio
import random
import ctypes.util
import shutil
import os
from pathlib import Path
from typing import Dict, List, Optional, Any, Union

import discord
from discord import app_commands
from discord.ext import commands
from discord import VoiceChannel, VoiceClient

from src.utils.logger import MainLogger
from src.utils.constants import (
    CACHE_DIR,
    PLATFORM,
    YDL_SOLO,
    YDL_PLAYLISTS,
    MAX_QUEUE,
    CENTR_MESSAGES,
    EXTRACT_INFO_MAX_ATTEMPTS,
    EXTRACT_INFO_RETRY_DELAY_MIN,
    EXTRACT_INFO_RETRY_DELAY_MAX,
    _SYSTEM_DEPS
)


async def slash_check_guild_only(interaction: discord.Interaction) -> bool:
    """Allow command execution only inside a guild (server)."""
    if interaction.guild is None:
        raise app_commands.CheckFailure(CENTR_MESSAGES['only_on_server'])
    return True


async def slash_check_user_in_voice(interaction: discord.Interaction) -> bool:
    """Require the user to be connected to a voice channel."""
    member = interaction.user if isinstance(
        interaction.user, discord.Member) else None
    if member is None or member.voice is None or member.voice.channel is None:
        raise app_commands.CheckFailure(
            "⚠️ You need to be in a voice channel!")
    return True


async def slash_check_user_same_channel_as_bot(interaction: discord.Interaction) -> bool:
    """If bot is in voice, require user to be in the same voice channel."""
    if interaction.guild is None:
        raise app_commands.CheckFailure(CENTR_MESSAGES['only_on_server'])

    member = interaction.user if isinstance(
        interaction.user, discord.Member) else None
    if member is None or member.voice is None or member.voice.channel is None:
        raise app_commands.CheckFailure(
            "⚠️ You need to be in a voice channel!")

    vc = interaction.guild.voice_client
    if vc is not None and vc.channel is not None and member.voice.channel != vc.channel:
        raise app_commands.CheckFailure(
            "⚠️ You must be in the same voice channel as the bot!")

    return True


def create_loop_exception_handler(bot: commands.Bot, main_logger: MainLogger) -> callable:
    """Create exception handler for asyncio loop to handle voice 4017 errors"""
    def _handle_loop_exc(loop: asyncio.AbstractEventLoop, context: Dict[str, Any]) -> None:
        # context may contain 'exception' or 'message'
        exc = context.get('exception')
        if isinstance(exc, discord.errors.ConnectionClosed) and getattr(exc, 'code', None) == 4017:
            # schedule a reconnect attempt for each voice client
            async def _reconnect_all():
                main_logger.logger.warning(
                    "Detected voice websocket 4017; reconnecting voice clients")
                for vc in list(bot.voice_clients):
                    try:
                        await vc.disconnect(force=True)
                        # reconnect only if the user is still in the channel
                        if vc.channel and vc.channel.guild:
                            await vc.channel.connect()
                    except Exception as e:  # noqa: F841
                        main_logger.logger.debug(
                            f"reconnect attempt failed: {e}")
            asyncio.create_task(_reconnect_all())
        else:
            # fallback to default handler so other errors are reported normally
            loop.default_exception_handler(context)
    return _handle_loop_exc


def handle_restart_exception(e: BaseException, log: logging.Logger, restart_count: int) -> bool:
    """Handle exceptions in the restart loop, return True to restart, False to exit"""
    is_voice_4017 = False
    error_msg = str(e)
    error_type = type(e).__name__

    # Direct check for ConnectionClosed with code 4017
    if error_type == 'ConnectionClosed' and hasattr(e, 'code'):
        if e.code == 4017:
            is_voice_4017 = True

    # Check error message for 4017
    if '4017' in error_msg:
        is_voice_4017 = True

    if is_voice_4017:
        log.warning(
            f"Voice websocket 4017 detected (attempt {restart_count}); restarting in 2s…")
        time.sleep(2)
        return True
    else:
        log.error(
            f"Fatal error: {error_type}: {error_msg}", exc_info=True)
        return False



class Helpers:
    """
    Temporary utility class for helper functions.
    Will be refactored when the project grows.
    """

    def __init__(self, log: logging.Logger, m_logger: MainLogger) -> None:
        self.log = log
        self.main_logger = m_logger

    async def extract_info_with_retry(
            self,
            ydl_client: Any,
            url: str,
            max_attempts: int = EXTRACT_INFO_MAX_ATTEMPTS,
            min_delay: float = EXTRACT_INFO_RETRY_DELAY_MIN,
            max_delay: float = EXTRACT_INFO_RETRY_DELAY_MAX,
    ) -> Optional[Dict[str, Any]]:
        """Extract media metadata with retries for transient network/platform failures"""
        for attempt in range(1, max_attempts + 1):
            try:
                info = await asyncio.to_thread(
                    ydl_client.extract_info,
                    url,
                    download=False,
                )
                if isinstance(info, dict):
                    return info
                self.log.warning(
                    f"extract_info returned invalid payload type on attempt {attempt}/{max_attempts}: {type(info).__name__}"
                )
            except Exception as e:
                self.log.warning(
                    f"extract_info failed on attempt {attempt}/{max_attempts} for {url}: {e}"
                )

            if attempt < max_attempts:
                await asyncio.sleep(random.uniform(min_delay, max_delay))

        return None

    async def play_next(self, ctx: commands.Context, vc_queues: Dict[int, Any], bot: commands.Bot, curr_track: Dict[int, Dict[str, Any]]) -> None:
        guild_id = ctx.guild.id
        vc: Optional[VoiceClient] = ctx.voice_client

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

            # New format: (webpage_url, title, type[, duration])
            if len(item) >= 3 and item[2] in ('single', 'playlist'):
                webpage_url, title, track_type = item[:3]

                print(f"\n{'='*60}")
                print(f"Attempting to play: {title}")
                print(f"URL: {webpage_url}")
                print(f"{'='*60}\n")

                max_retries = EXTRACT_INFO_MAX_ATTEMPTS
                for attempt in range(max_retries):
                    try:
                        self.log.info(
                            f"Extraction attempt {attempt + 1}/{max_retries}")

                        # Extract FRESH stream URL right before playing
                        info = await self.extract_info_with_retry(
                            YDL_SOLO,
                            webpage_url,
                        )
                        if not isinstance(info, dict):
                            raise Exception(
                                "Failed to extract stream metadata after retries")
                        stream_url = info.get('url')
                        duration = info.get('duration')

                        if not stream_url:
                            raise Exception("No stream URL found in info")

                        self.log.info(
                            f"Stream URL obtained: {stream_url[:100]}...")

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

                            self.main_logger.log_exception_short(
                                e, level="error", limit=1)

                            # Skip to next track
                            await self.play_next(ctx, vc_queues, bot, curr_track)
                            return
                        else:
                            # Wait a bit before retry
                            await asyncio.sleep(random.uniform(EXTRACT_INFO_RETRY_DELAY_MIN, EXTRACT_INFO_RETRY_DELAY_MAX))
            else:
                # Old format (already created source)
                source, title = item

            tmp = {
                'source': source,
                'title': title,
                'duration': duration,
                'start_time': time.time()
            }

            # created tuple istead of dict. In Process of redoing
            curr_track[guild_id] = tmp

            def after_callback(error):
                if error:
                    self.log.error(f"Player error for '{title}': {error}")
                else:
                    # print(f"Finished playing: {title}")
                    self.log.info(f"Finished playing: {title}")

                self.after_playing(err=error, ctx=ctx, bot=bot,
                                   curr_track=curr_track, vc_q=vc_queues)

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

    def after_playing(self, err: Optional[Exception], guild_id: int, bot: commands.Bot, curr_track: Dict[int, Dict[str, Any]], vc_q: Dict[int, Any]) -> None:
        if err:
            self.log.error(f"Playback error: {err}")
        else:
            guild = bot.get_guild(guild_id)
            if guild is None:
                self.log.warning(
                    f"Guild {guild_id} not found in cache after playback; stopping queue chain")
                if guild_id in vc_q:
                    del vc_q[guild_id]
                if guild_id in curr_track:
                    del curr_track[guild_id]
                return

            vc: Optional[VoiceClient] = guild.voice_client
            if vc and vc.is_connected():
                # Voice after-callback can run off the main event-loop thread.
                # Use thread-safe scheduling to avoid un-awaited coroutine warnings.
                loop = getattr(bot, 'loop', None)
                if loop and loop.is_running() and not loop.is_closed():
                    asyncio.run_coroutine_threadsafe(
                        self.play_next_slash(
                            guild_id,
                            vc_queues=vc_q,
                            bot=bot,
                            curr_track=curr_track,
                        ),
                        loop,
                    )
                else:
                    self.log.debug(
                        f"Event loop is not running for guild {guild_id}; skipping next track scheduling")

    async def play_next_slash(self, guild_id: int, vc_queues: Dict[int, Any], bot: commands.Bot, curr_track: Dict[int, Dict[str, Any]]) -> None:
        # Defensive normalization in case a caller accidentally passes Interaction.
        if not isinstance(guild_id, int):
            normalized_guild_id = getattr(guild_id, 'guild_id', None)
            if isinstance(normalized_guild_id, int):
                guild_id = normalized_guild_id
            else:
                self.log.error(
                    f"Invalid guild_id type passed to play_next_slash: {type(guild_id).__name__}")
                return

        guild = bot.get_guild(guild_id)
        if guild is None:
            self.log.warning(
                f"Guild {guild_id} not found in cache during play_next_slash; cleaning playback state")
            if guild_id in vc_queues:
                del vc_queues[guild_id]
            if guild_id in curr_track:
                del curr_track[guild_id]
            return

        vc: Optional[VoiceClient] = guild.voice_client

        # if our voice client is gone we try to reconnect once (user might still be in channel)
        if not vc or not vc.is_connected():
            # For slash, we can't reconnect without interaction, so skip
            if guild_id in vc_queues:
                del vc_queues[guild_id]
            if guild_id in curr_track:
                del curr_track[guild_id]
            return

        if guild_id in vc_queues and vc_queues[guild_id]:
            item = vc_queues[guild_id].popleft()
            # print(item)     # ('https://soundcloud.com/pontiacmadeddg/rule-1-feat-lil-yachty', 'Rule #1 (feat. Lil Yachty)', 'single')

            # New format: (webpage_url, title, type[, duration])
            if len(item) >= 3 and item[2] in ('single', 'playlist'):
                webpage_url, title, track_type = item[:3]

                print(f"\n{'='*60}")
                print(f"Attempting to play: {title}")
                print(f"URL: {webpage_url}")
                print(f"{'='*60}\n")

                max_retries = EXTRACT_INFO_MAX_ATTEMPTS
                for attempt in range(max_retries):
                    try:
                        self.log.info(
                            f"Extraction attempt {attempt + 1}/{max_retries}")

                        # Extract FRESH stream URL right before playing
                        info = await self.extract_info_with_retry(
                            YDL_SOLO,
                            webpage_url,
                        )
                        if not isinstance(info, dict):
                            raise Exception(
                                "Failed to extract stream metadata after retries")
                        stream_url = info.get('url')
                        duration = info.get('duration')

                        if not stream_url:
                            raise Exception("No stream URL found in info")

                        self.log.info(
                            f"Stream URL obtained: {stream_url[:100]}...")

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
                            # Can't send message, skip
                            self.log.error(f"Full error for '{title}':")
                            self.main_logger.log_exception_short(
                                e, level="error", limit=1)
                            # Skip to next track
                            await self.play_next_slash(guild_id, vc_queues, bot, curr_track)
                            return
                        else:
                            # Wait a bit before retry
                            await asyncio.sleep(random.uniform(EXTRACT_INFO_RETRY_DELAY_MIN, EXTRACT_INFO_RETRY_DELAY_MAX))
            else:
                # Old format (already created source)
                source, title = item

            tmp = {
                'source': source,
                'title': title,
                'duration': duration,
                'start_time': time.time()
            }

            # created tuple istead of dict. In Process of redoing
            curr_track[guild_id] = tmp

            def after_callback(error):
                if error:
                    self.log.error(f"Player error for '{title}': {error}")
                else:
                    # print(f"Finished playing: {title}")
                    self.log.info(f"Finished playing: {title}")

                self.after_playing(err=error, guild_id=guild_id,
                                   bot=bot, curr_track=curr_track, vc_q=vc_queues)

            vc.play(source, after=after_callback)
            # Can't send message here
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
            # Can't send message

    def check_system_dependencies(self) -> bool:
        """Iterate over all required system dependencies, log their status and
        provide consistent per-platform install hints for any that are missing.

        Raises RuntimeError if any critical dependency cannot be found.
        Returns True when every dependency is present.
        """
        all_ok = True
        missing_critical: List[str] = []

        for dep in _SYSTEM_DEPS:
            dep_type: str = dep["type"]
            location: Optional[str] = None

            if dep_type == "binary":
                location = shutil.which(dep["name"])
            elif dep_type == "library":
                location = ctypes.util.find_library(dep["name"])
                # ctypes.util.find_library misses Homebrew (macOS) and some Linux paths;
                # fall back to checking known on-disk locations.
                if location is None:
                    for candidate in dep.get("fallback_paths", {}).get(PLATFORM, []):
                        if Path(candidate).exists():
                            location = candidate
                            break

            found = location is not None

            if found:
                try:
                    display_path = Path(location).relative_to(Path.cwd())
                except ValueError:
                    display_path = location
                self.log.success(
                    f"[Dependency] {dep['label']}: OK  ← {display_path}")
            else:
                all_ok = False
                hint: str = dep["install_hints"].get(
                    PLATFORM, "Install manually.")
                self.log.error(
                    f"[Dependency] {dep['label']}: NOT FOUND on {PLATFORM}")
                self.log.info(f"  → Install with: {hint}")
                if dep.get("critical"):
                    missing_critical.append(dep["label"])

        if missing_critical:
            raise RuntimeError(
                f"Missing critical system dependencies: {', '.join(missing_critical)}"
            )

        return all_ok

    def load_opus(self) -> bool:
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

        elif PLATFORM == "Windows":
            search_paths = [
                "C:\\msys64\\mingw64\\bin\\libopus-0.dll",
                "C:\\msys64\\usr\\bin\\libopus-0.dll",
                "C:\\msys2\\mingw64\\bin\\libopus-0.dll",
                "C:\\Progs\\msys2\\home\\User\\opus\\.libs\\libopus-0.dll",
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
                    self.log.debug(f"Opus loaded from: {path}")
                    return True
            except Exception:   # nosec: B112
                continue

        # Install hints are reported by check_system_dependencies(); just raise here.
        self.log.error(f"Failed to load Opus library on {PLATFORM}")
        raise RuntimeError("Could not load Opus library")

    def chechk_cache_dir_writable(self) -> bool:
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

    async def if_playlist_slash(self, interaction: discord.Interaction,
                                vc: Union[VoiceChannel, VoiceClient], bot: commands.Bot, current_track: Dict[int, Dict[str, Any]], vc_queues: Dict[int, Any], guild_id: int, url: str) -> None:
        # It's a playlist - get full info with YDL_PLAYLISTS
        await interaction.followup.send("🔄 Loading playlist...")
        info = await self.extract_info_with_retry(
            YDL_PLAYLISTS,
            url,
        )
        if not isinstance(info, dict):
            await interaction.followup.send(
                "⚠️ Could not load playlist metadata. Please try again shortly."
            )
            return

        entries = [e for e in info.get('entries', []) if e]
        total_tracks = len(entries)

        # Calculate how many tracks we can add
        current_queue_size = len(vc_queues[guild_id])
        available_slots = MAX_QUEUE - current_queue_size

        if available_slots <= 0:
            await interaction.followup.send("⚠️ Queue is full! Max 10 tracks.")
            return

        # Limit to available slots
        tracks_to_add = min(len(entries), available_slots)
        added_count = 0

        for entry in entries[:tracks_to_add]:
            try:
                entry_title = entry.get('title', 'Unknown')
                # Get webpage_url for later extraction
                entry_webpage_url = entry.get(
                    'webpage_url') or entry.get('url')
                entry_id = entry.get('id')

                # Construct proper URL if needed
                if not entry_webpage_url and entry_id:
                    if 'youtube' in url:
                        entry_webpage_url = f"https://www.youtube.com/watch?v={entry_id}"
                    elif 'soundcloud' in url:
                        entry_webpage_url = entry.get('url', entry_id)

                if not entry_webpage_url:
                    self.log.warning(
                        f"Skipping track without URL: {entry_title}")
                    continue

                print(f"Adding to queue: {entry_title} - {entry_webpage_url}")

                # Store webpage URL, title and known duration from playlist metadata.
                vc_queues[guild_id].append(
                    (entry_webpage_url, entry_title, 'playlist', entry.get('duration')))
                added_count += 1

            except Exception as e:
                # print(f"Error adding track: {e}")
                self.main_logger.log_exception_short(e, level="error", limit=1)
                continue

        # Send appropriate message
        if added_count > 0:
            if total_tracks > tracks_to_add:
                await interaction.followup.send(f"✅ Added {added_count} tracks from playlist "
                                                f"(limited to {MAX_QUEUE} max). {total_tracks - added_count} tracks were skipped.")
            else:
                await interaction.followup.send(f"✅ Added {added_count} tracks from playlist to queue.")

            # Start playing if not already playing
            if not vc.is_playing():
                await self.play_next_slash(guild_id, vc_queues=vc_queues, bot=bot, curr_track=current_track)
        else:
            await interaction.followup.send("⛔ Failed to add tracks from playlist.")

    async def handle_voice_conn(self, ctx: commands.Context) -> Optional[VoiceClient]:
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
                        raise discord.errors.ConnectionClosed(
                            vc.ws, shard_id=None, code=4017)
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

    async def handle_voice_conn_slash(self, interaction: discord.Interaction) -> Optional[VoiceClient]:
        # user must be in voice
        if not interaction.user.voice:
            await interaction.followup.send("⚠️ You need to be in a voice channel!")
            return None

        channel = interaction.user.voice.channel
        vc = interaction.guild.voice_client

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
                        raise discord.errors.ConnectionClosed(
                            vc.ws, shard_id=None, code=4017)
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
                await interaction.followup.send("⛔ Failed to connect to voice channel (timeout).")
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

                await interaction.followup.send(f"⛔ Voice connection error: {e}")
                return None

        # if we exit the loop without returning, connection attempts failed
        await interaction.followup.send("⛔ Voice connection failed after multiple attempts. Try again later.")
        return None

    async def if_single_track_slash(self, interaction: discord.Interaction, guild_id: int,
                                    bot: commands.Bot, current_track: Dict[int, Dict[str, Any]], vc_queues: Dict[int, Any],
                                    vc: Union[VoiceChannel, VoiceClient], url: str) -> None:
        # It's a single track
        await interaction.followup.send("🔄 Loading track...")
        info = await self.extract_info_with_retry(
            YDL_SOLO,
            url,
        )
        if not isinstance(info, dict):
            await interaction.followup.send(
                "⚠️ Could not load track metadata. The source may be temporarily unavailable."
            )
            return

        title = info.get('title', 'Unknown')
        webpage_url = info.get('webpage_url', url)

        # Check queue limit
        if len(vc_queues[guild_id]) >= MAX_QUEUE:
            await interaction.followup.send("⚠️ Queue is full! Max 10 tracks.")
            return

        # Store webpage URL, title and duration for queue stats.
        vc_queues[guild_id].append(
            (webpage_url, title, 'single', info.get('duration')))

        current_track[guild_id] = {}
        try:
            if not vc.is_playing():
                await self.play_next_slash(guild_id, vc_queues=vc_queues, bot=bot, curr_track=current_track)
            else:
                await interaction.followup.send(f"✅ Added to queue: {title}")
        except discord.errors.ClientException:
            await interaction.followup.send("⚠️ Already playing audio.")
            return
