"""Helper utilities for playback control, retries, and voice connection flow."""

import asyncio
import secrets
import time
from typing import Any, Dict, Optional, cast

import discord
from discord import VoiceClient
from discord.ext import commands
from loguru import logger

from src.utils.constants import (
    EXTRACT_INFO_MAX_ATTEMPTS,
    EXTRACT_INFO_RETRY_DELAY_MAX,
    EXTRACT_INFO_RETRY_DELAY_MIN,
    MAX_SKIPS,
    YDL_SOLO,
)
from src.utils.logger import log_exception_short


class Helpers:
    """Helper methods reused across cogs for playback and voice management."""

    def __init__(
        self,
    ) -> None:
        """Initialize logger binding used by helper methods."""
        self.logger = logger
        self._rng = secrets.SystemRandom()

    def format_time(self, seconds: float) -> str:
        """Format a duration in seconds as MM:SS."""
        if not seconds:
            return "0:00"
        seconds = int(seconds)
        minutes, secs = divmod(seconds, 60)
        return f"{minutes}:{secs:02d}"

    async def extract_info_with_retry(
        self,
        ydl_client: Any,
        url: str,
        max_attempts: int = EXTRACT_INFO_MAX_ATTEMPTS,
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
                self.logger.warning(
                    f"extract_info returned invalid payload type on attempt {attempt}/{max_attempts}: {type(info).__name__}"
                )
            except Exception as e:
                self.logger.warning(
                    f"extract_info failed on attempt {attempt}/{max_attempts} for {url}: {e}"
                )

            if attempt < max_attempts:
                await asyncio.sleep(
                    self._rng.uniform(
                        EXTRACT_INFO_RETRY_DELAY_MIN, EXTRACT_INFO_RETRY_DELAY_MAX
                    )
                )

        return None

    def after_playing(
        self,
        err: Optional[Exception],
        channel_id: int,
        guild_id: int,
        bot: commands.Bot,
        curr_track: Dict[int, Dict[str, Any]],
        vc_q: Dict[int, Any],
    ) -> None:
        """Handle post-track callback and schedule the next item when possible."""
        if err:
            self.logger.error(f"Playback error: {err}")
        else:
            guild = bot.get_guild(guild_id)
            if guild is None:
                self.logger.warning(
                    f"Guild {guild_id} not found in cache after playback; stopping queue chain"
                )
                if guild_id in vc_q:
                    del vc_q[guild_id]
                if guild_id in curr_track:
                    del curr_track[guild_id]
                return

            vc: Optional[VoiceClient] = cast(Optional[VoiceClient], guild.voice_client)

            if vc and vc.is_connected():
                # Voice after-callback can run off the main event-loop thread.
                # Use thread-safe scheduling to avoid un-awaited coroutine warnings.
                loop = getattr(bot, "loop", None)
                if loop and loop.is_running() and not loop.is_closed():
                    asyncio.run_coroutine_threadsafe(
                        self.play_next_slash(
                            guild_id,
                            vc_queues=vc_q,
                            bot=bot,
                            curr_track=curr_track,
                            channel_id=channel_id,
                        ),
                        loop,
                    )
                else:
                    self.logger.debug(
                        f"Event loop is not running for guild {guild_id}; skipping next track scheduling"
                    )

    async def play_next_slash(
        self,
        guild_id: Any,
        vc_queues: Dict[int, Any],
        bot: commands.Bot,
        channel_id: int,
        curr_track: Dict[int, Dict[str, Any]],
        skip_count: int = 0,
    ) -> None:
        """Play the next track for a guild and handle retry or cleanup scenarios."""
        # Defensive normalization in case a caller accidentally passes Interaction.
        if not isinstance(guild_id, int):
            normalized_guild_id = getattr(guild_id, "guild_id", None)
            if isinstance(normalized_guild_id, int):
                guild_id = normalized_guild_id
            else:
                self.logger.error(
                    f"Invalid guild_id type passed to play_next_slash: {type(guild_id).__name__}"
                )
                return

        channel = cast(discord.abc.Messageable, bot.get_channel(channel_id))
        guild = bot.get_guild(guild_id)
        if guild is None:
            self.logger.warning(
                f"Guild {guild_id} not found in cache during play_next_slash; cleaning playback state"
            )
            if guild_id in vc_queues:
                del vc_queues[guild_id]
            if guild_id in curr_track:
                del curr_track[guild_id]
            return

        vc: Optional[VoiceClient] = cast(Optional[VoiceClient], guild.voice_client)

        # if our voice client is gone we try to reconnect once (user might still be in channel)
        if not vc or not vc.is_connected():
            # For slash, we can't reconnect without interaction, so skip
            if guild_id in vc_queues:
                del vc_queues[guild_id]
            if guild_id in curr_track:
                del curr_track[guild_id]
            return

        # If too many tracks fail in a row, reset playback state and leave voice.
        if skip_count >= MAX_SKIPS:
            self.logger.error(
                f"Too many consecutive failures for guild {guild_id}, stopping playback"
            )
            await channel.send("🚨 Error happened in backend! Try again later!")
            vc_queues.pop(guild_id, None)
            curr_track.pop(guild_id, None)
            if guild and guild.voice_client:
                await guild.voice_client.disconnect(force=True)
            return

        if guild_id in vc_queues and vc_queues[guild_id]:
            item = vc_queues[guild_id].popleft()
            # print(item)     # ('https://soundcloud.com/pontiacmadeddg/rule-1-feat-lil-yachty', 'Rule #1 (feat. Lil Yachty)', 'single')

            # New format: (webpage_url, title, type[, duration])
            if len(item) >= 3 and item[2] in ("single", "playlist"):
                webpage_url, title, track_type = item[:3]

                print(f"\n{'='*60}")
                print(f"Attempting to play: {title}")
                print(f"URL: {webpage_url}")
                print(f"{'='*60}\n")

                max_retries = EXTRACT_INFO_MAX_ATTEMPTS
                for attempt in range(max_retries):
                    try:
                        self.logger.info(
                            f"Extraction attempt {attempt + 1}/{max_retries}"
                        )

                        # Extract FRESH stream URL right before playing
                        info = await self.extract_info_with_retry(
                            YDL_SOLO,
                            webpage_url,
                        )
                        if not isinstance(info, dict):
                            raise Exception(
                                "Failed to extract stream metadata after retries"
                            )
                        stream_url = info.get("url")
                        duration = info.get("duration")

                        if not stream_url:
                            raise Exception("No stream URL found in info")

                        self.logger.info(f"Stream URL obtained: {stream_url[:100]}...")

                        # Create source with fresh URL - use FFmpegPCMAudio for better stability
                        source = discord.FFmpegPCMAudio(
                            stream_url,
                            before_options="-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5 -re",
                            options="-vn -bufsize 2048k -max_delay 5000000",
                        )

                        self.logger.debug("Source created successfully")
                        break  # Success, exit retry loop

                    except Exception as e:
                        self.logger.warning(f"Attempt {attempt + 1} failed: {e}")

                        if attempt == max_retries - 1:
                            # Last attempt failed
                            self.logger.error(f"Full error for '{title}':")
                            await channel.send(
                                f"⛔ Failed to load '{title}' after {max_retries} attempts. Skipping..."
                            )
                            log_exception_short(e, level="error", limit=1)

                            # Skip to next track
                            await self.play_next_slash(
                                guild_id=guild_id,
                                vc_queues=vc_queues,
                                bot=bot,
                                channel_id=channel_id,
                                curr_track=curr_track,
                                skip_count=skip_count + 1,
                            )
                            return
                        else:
                            # Wait a bit before retry
                            await asyncio.sleep(
                                self._rng.uniform(
                                    EXTRACT_INFO_RETRY_DELAY_MIN,
                                    EXTRACT_INFO_RETRY_DELAY_MAX,
                                )
                            )
            else:
                # Old format (already created source)
                source, title = item
                duration = None

            tmp = {
                "source": source,
                "title": title,
                "duration": duration,
                "start_time": time.time(),
            }

            # Stored as dict for now; queue item shape migration is incremental.
            curr_track[guild_id] = tmp

            def after_callback(error: Optional[Exception]) -> None:
                """Run after each track and continue queue processing."""
                if error:
                    self.logger.error(f"Player error for '{title}': {error}")
                else:
                    self.logger.info(f"Finished playing: {title}")

                self.after_playing(
                    err=error,
                    guild_id=guild_id,
                    bot=bot,
                    curr_track=curr_track,
                    vc_q=vc_queues,
                    channel_id=channel_id,
                )

            vc.play(source, after=after_callback)
            # Can't send message here
            await channel.send(f"♫ Started playback: {title}")
            self.logger.debug(f"Started playback: {title}\n")

        else:
            await channel.send("👋 Queue ended, leaving voice channel")
            # Queue has ended
            if guild_id in vc_queues:
                del vc_queues[guild_id]
            if guild_id in curr_track:
                del curr_track[guild_id]
            # Checking if bot is connected
            if vc and vc.is_connected():
                await vc.disconnect(force=True)

    async def handle_voice_conn_slash(
        self, interaction: discord.Interaction
    ) -> Optional[VoiceClient]:
        """Connect or move the bot to the user's voice channel with retries."""
        member = cast(discord.Member, interaction.user)
        guild = cast(discord.Guild, interaction.guild)

        # user must be in voice
        if not member.voice:
            await interaction.followup.send("⚠️ You need to be in a voice channel!")
            return None

        channel = cast(
            discord.VoiceChannel | discord.StageChannel, member.voice.channel
        )
        vc: Optional[VoiceClient] = cast(Optional[VoiceClient], guild.voice_client)

        # try 3 times in case voice websocket dies (error-4017 etc.)
        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            try:
                # bot not connected
                if vc is None:
                    await asyncio.sleep(1)
                    vc = cast(
                        VoiceClient,
                        await asyncio.wait_for(channel.connect(), timeout=10.0),
                    )
                    # give the websocket a moment to complete handshake; if it fails
                    # the voice client will disconnect almost immediately
                    await asyncio.sleep(1)
                    if not vc.is_connected():
                        # raise to trigger retry logic
                        ws = cast(Any, vc).ws
                        raise discord.errors.ConnectionClosed(
                            ws, shard_id=None, code=4017
                        )
                    return vc

                # bot in different channel
                if vc.channel != channel:
                    await vc.move_to(channel)
                    return vc

                # already connected
                return vc

            except discord.errors.ConnectionClosed as exc:
                # most common re‑connectable error during handshake
                self.logger.warning(
                    f"voice websocket closed on attempt {attempt}/{max_attempts} "
                    f"(code={getattr(exc, 'code', 'unknown')}); retrying"
                )
                if vc:
                    try:
                        await vc.disconnect(force=True)
                    except (
                        discord.errors.ConnectionClosed,
                        discord.errors.ClientException,
                    ):
                        pass
                    vc = None
                await asyncio.sleep(1)
                continue

            except asyncio.TimeoutError:
                await interaction.followup.send(
                    "⛔ Failed to connect to voice channel (timeout)."
                )
                return None

            except Exception as e:
                # force reconnect if session broken
                if vc:
                    try:
                        await vc.disconnect(force=True)
                        await asyncio.sleep(1)
                        vc = cast(VoiceClient, await channel.connect())
                        return vc
                    except (
                        discord.errors.ConnectionClosed,
                        discord.errors.ClientException,
                    ):
                        pass

                await interaction.followup.send(f"⛔ Voice connection error: {e}")
                return None

        # if we exit the loop without returning, connection attempts failed
        await interaction.followup.send(
            "⛔ Voice connection failed after multiple attempts. Try again later."
        )
        return None
