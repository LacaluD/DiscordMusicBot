"""Music playback slash commands and live now-playing embed logic."""

from __future__ import annotations
from typing import Optional, List, Any, Dict, TYPE_CHECKING, cast

import time
import asyncio
import itertools

import discord
from loguru import logger
from discord import Embed
from collections import deque
from discord.ext import commands
from discord import app_commands
from discord.voice_client import VoiceClient

from src.utils.logger import log_exception_short
from src.utils.handlers import if_single_track_slash, if_playlist_slash
from src.utils.checks import (
    slash_check_guild_only,
    slash_check_user_in_voice,
    slash_check_user_same_channel_as_bot,
)
from src.utils.constants import (
    CENTR_MESSAGES,
    YDL_SOLO,
    EXTRACT_INFO_MAX_ATTEMPTS,
    MAX_EMBEDS_PER_GUILD,
)

if TYPE_CHECKING:
    from src.bot.bot_utils import BotUtils
    from src.bot.bot_state import BotState
    from src.utils.utils import Helpers


class MusicCog(commands.Cog):
    """Cog that manages playback, queueing, and progress display commands."""

    def __init__(
        self,
        bot: commands.Bot,
        bot_utils: BotUtils,
        bot_state: BotState,
        helpers: Helpers,
    ):
        """Initialize dependencies and synchronization primitives for playback."""
        self.bot = bot
        self.bot_utils = bot_utils
        self.bot_state = bot_state
        self.helpers = helpers
        self.logger = logger

        self.voice_lock: asyncio.Lock = asyncio.Lock()

    @app_commands.command(
        name="play", description="Plays track/playlist in discord voice channel"
    )
    @app_commands.describe(url="platform url")
    @app_commands.check(slash_check_guild_only)
    @app_commands.check(slash_check_user_in_voice)
    async def play(self, interaction: discord.Interaction, url: str) -> None:
        """Plays track/playlist in discord voice chanel.
        Attributes

        url: platform url."""
        await interaction.response.defer()

        # Check if url is provided
        if not url or url.isspace():
            await interaction.followup.send(CENTR_MESSAGES["no_url"])
            return

        # Handle voice connection
        async with self.voice_lock:
            vc = await self.helpers.handle_voice_conn_slash(interaction)

            if vc is None:
                return

        guild = cast(discord.Guild, interaction.guild)
        guild_id = guild.id

        # Initializing queue for the server
        if guild_id not in self.bot_state.vc_queues:
            self.bot_state.vc_queues[guild_id] = deque()

        # Checking if bot still in voice channel
        if not vc or not vc.is_connected():
            await interaction.followup.send(CENTR_MESSAGES["not_connected_to_chanel"])
            return

        try:
            # Should be more optimized by calls (~30 ms per call.)
            check_info = await self.helpers.extract_info_with_retry(
                ydl_client=YDL_SOLO,
                url=url,
                max_attempts=EXTRACT_INFO_MAX_ATTEMPTS,
            )

            if not isinstance(check_info, dict):
                await interaction.followup.send(
                    "⚠️ Could not fetch track metadata right now. The source may be temporarily unavailable. Please retry in a moment."
                )
                return

            is_playlist = "entries" in check_info and check_info["entries"]

            if is_playlist:
                await if_playlist_slash(
                    interaction=interaction,
                    vc=vc,
                    bot=self.bot,
                    current_track=self.bot_state.current_track,
                    vc_queues=self.bot_state.vc_queues,
                    guild_id=guild_id,
                    url=url,
                    extract_info_with_retry=self.helpers.extract_info_with_retry,
                    play_next_slash=self.helpers.play_next_slash,
                )

            else:
                # It's a single track
                await if_single_track_slash(
                    interaction=interaction,
                    guild_id=guild_id,
                    bot=self.bot,
                    current_track=self.bot_state.current_track,
                    vc_queues=self.bot_state.vc_queues,
                    vc=vc,
                    url=url,
                    extract_info_with_retry=self.helpers.extract_info_with_retry,
                    play_next_slash=self.helpers.play_next_slash,
                )

        except Exception as e:
            # Remove when in prod or not on own server
            await interaction.followup.send(
                "⛔ Error during playback. Please try again later!"
            )
            log_exception_short(e, level="error", limit=1)

    @app_commands.command(name="skip", description="Skips currently playing track")
    @app_commands.check(slash_check_guild_only)
    @app_commands.check(slash_check_user_same_channel_as_bot)
    async def skip(self, interaction: discord.Interaction) -> None:
        """Skips currently playing track"""
        guild = cast(discord.Guild, interaction.guild)
        vc: Optional[VoiceClient] = cast(Optional[VoiceClient], guild.voice_client)

        if vc and vc.is_playing():
            vc.stop()
            await interaction.response.send_message(CENTR_MESSAGES["skip"])
        else:
            await interaction.response.send_message(CENTR_MESSAGES["nothing_playing"])

    @app_commands.command(name="queue", description="Shows queue of tracks")
    @app_commands.check(slash_check_guild_only)
    async def queue(self, interaction: discord.Interaction) -> None:
        """Shows queue of tracks.
        Expected structure: {687033302153953306: {'source': <discord.player.FFmpegPCMAudio object at 0x108a0f700>,
        'title': 'Rule #1 (feat. Lil Yachty)', 'duration': 154.741}}"""
        guild = cast(discord.Guild, interaction.guild)
        guild_id = guild.id
        queue = self._get_queue(guild_id)

        if not queue and guild_id not in self.bot_state.current_track:
            await interaction.response.send_message(CENTR_MESSAGES["empty_queue"])
            return

        embed = Embed(title="🎵 Music Queue", color=0xF39C12)

        if guild_id in self.bot_state.current_track:
            current = self.bot_state.current_track[guild_id].get("title")
            if current:
                embed.add_field(
                    name="Now Playing", value=f"🎶 **{current}**", inline=False
                )

        if queue:
            queue_list = itertools.islice(queue, 10)

            queue_text = "\n".join(
                (
                    f"`{i+1}.` {track[1]} ({self.helpers.format_time(float(track[3]))})"
                    if len(track) >= 4 and isinstance(track[3], (int, float))
                    else f"`{i+1}.` {track[1]}"
                )
                for i, track in enumerate(queue_list)
            )
            embed.add_field(name="Up Next", value=queue_text, inline=False)

            footer_text = f"Total: {len(queue)} track(s)\n"
            if len(queue) > 1:
                queue_duration = sum(
                    float(track[3])
                    for track in queue
                    if len(track) >= 4 and isinstance(track[3], (int, float))
                )
                footer_text += f"Queue time: {self.helpers.format_time(queue_duration)}"

            embed.set_footer(text=footer_text)

        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="pause", description="Pause playback")
    @app_commands.check(slash_check_guild_only)
    @app_commands.check(slash_check_user_same_channel_as_bot)
    async def pause(self, interaction: discord.Interaction) -> None:
        """Pause playback"""
        guild = cast(discord.Guild, interaction.guild)
        vc: Optional[VoiceClient] = cast(Optional[VoiceClient], guild.voice_client)
        guild_id = guild.id

        if vc and vc.is_playing():
            vc.pause()

            if guild_id in self.bot_state.current_track:
                track = self.bot_state.current_track[guild_id]
                if "start_time" in track:
                    elapsed = time.time() - track["start_time"]
                    track["paused_at"] = elapsed

            await interaction.response.send_message(
                "⏸️ Paused playback. Progress bar will freeze until resumed."
            )
        else:
            await interaction.response.send_message(CENTR_MESSAGES["nothing_playing"])

    @app_commands.command(name="resume", description="Resume playback")
    @app_commands.check(slash_check_guild_only)
    @app_commands.check(slash_check_user_same_channel_as_bot)
    async def resume(self, interaction: discord.Interaction) -> None:
        """Resume playback"""
        guild = cast(discord.Guild, interaction.guild)
        vc: Optional[VoiceClient] = cast(Optional[VoiceClient], guild.voice_client)
        guild_id = guild.id

        if vc and vc.is_paused():
            vc.resume()

            # Recounting start_time with pause
            if guild_id in self.bot_state.current_track:
                track = self.bot_state.current_track[guild_id]
                paused_duration = track.get("paused_at", 0)
                # Correcting start time
                track["start_time"] = time.time() - paused_duration
                if "paused_at" in track:
                    del track["paused_at"]  # Remove pause marker.

            await interaction.response.send_message(CENTR_MESSAGES["resume"])
        else:
            await interaction.response.send_message(CENTR_MESSAGES["nothing_to_resume"])

    @app_commands.command(name="clearqueue", description="Clear the queue of tracks")
    @app_commands.check(slash_check_guild_only)
    async def clearq(self, interaction: discord.Interaction) -> None:
        """Clear the queue of tracks"""
        guild = cast(discord.Guild, interaction.guild)
        guild_id = guild.id
        queue = self._get_queue(guild_id)

        if queue:
            count = len(queue)
            self.bot_state.vc_queues[guild_id].clear()
            await interaction.response.send_message(
                f"🧹 Cleared **{count}** track(s) from queue."
            )
        else:
            await interaction.response.send_message(CENTR_MESSAGES["empty_queue"])

    @app_commands.checks.cooldown(1, 5.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.command(
        name="nowplaying",
        description="Shows currently playing track with live progress updates",
    )
    @app_commands.check(slash_check_guild_only)
    async def now(self, interaction: discord.Interaction) -> None:
        """Shows currently playing track with live progress updates"""
        guild = cast(discord.Guild, interaction.guild)
        guild_id = guild.id

        if guild_id not in self.bot_state.current_track:
            await interaction.response.send_message(CENTR_MESSAGES["nothing_playing"])
            return

        # Initializing msg list for guild
        if guild_id not in self.bot_state.now_playing_messages:
            self.bot_state.now_playing_messages[guild_id] = []

        current_count = len(self.bot_state.now_playing_messages[guild_id])
        self.logger.debug(
            f"Current number of embed for guild: {guild_id}: {current_count}/{MAX_EMBEDS_PER_GUILD}"
        )

        # Checking embed limit
        if current_count >= MAX_EMBEDS_PER_GUILD:
            self.logger.debug(f"The limit has been reached! Deleting the old embed")
            oldest_message = self.bot_state.now_playing_messages[guild_id].pop(0)

            # Mark msg as deleted
            self.bot_state.deleted_messages.add(oldest_message.id)

            try:
                await oldest_message.delete()
                self.logger.debug(f"Old embed deleted successfully")
            except Exception as e:
                self.logger.debug(f"Could not delete oldest embed: {e}")

        embed = await self._create_now_playing_embed(guild_id)
        await interaction.response.send_message(embed=embed)
        message = await interaction.original_response()

        # Adding new msg to list
        self.bot_state.now_playing_messages[guild_id].append(message)
        self.logger.debug(
            f"New embed added. Total embed quantity: {len(self.bot_state.now_playing_messages[guild_id])}"
        )

        initial_track = str(
            self.bot_state.current_track[guild_id].get("title", "Unknown")
        )
        self.logger.debug(f"Tracking track: {initial_track}")

        # Start background update task
        existing_task = self.bot_state.now_playing_tasks.get(guild_id)
        if existing_task and not existing_task.done():
            existing_task.cancel()

        task = asyncio.create_task(
            self._update_now_playing(guild_id, message, initial_track, 0)
        )
        self.bot_state.now_playing_tasks[guild_id] = task

    async def _create_now_playing_embed(self, guild_id: int) -> Embed:
        """Build a now-playing embed reflecting current status and progress."""
        track = self.bot_state.current_track[guild_id]
        title = track.get("title", "Unknown")
        duration = track.get("duration", 0)
        url = track.get("url", "")
        thumbnail = track.get("thumbnail")

        # Check playing status
        vc: Optional[VoiceClient] = cast(
            Optional[VoiceClient],
            discord.utils.get(self.bot.voice_clients, guild__id=guild_id),
        )
        is_paused = vc and vc.is_paused()

        # Emoji depends on status
        status_emoji = "⏸️" if is_paused else "🎵"

        embed = Embed(
            # Dynamic emoji based on playback state.
            title=f"{status_emoji} Now Playing",
            description=f"### **[{title}]({url})**" if url else f"### **{title}**",
            color=0xF39C12 if is_paused else 0x1DB954,  # Orange when paused.
        )

        if thumbnail:
            embed.set_image(url=thumbnail)

        progress = self.get_playback_progress(guild_id)
        if progress and duration > 0:
            elapsed_str = self.helpers.format_time(progress["elapsed"])
            duration_str = self.helpers.format_time(progress["duration"])
            bar = self.create_progress_bar(progress["percentage"], length=25)

            # Add a pause marker to the progress line when playback is paused.
            pause_indicator = " **(PAUSED)**" if is_paused else ""

            embed.add_field(
                name="",
                value=f"**`{elapsed_str}`** {bar} **`{duration_str}`**{pause_indicator}",
                inline=False,
            )

        # Footer
        queue = self._get_queue(guild_id)
        footer_parts = []

        if queue:
            footer_parts.append(f"📋 {len(queue)} track(s) in queue")

        if track.get("requested_by"):
            footer_parts.append(f"Requested by {track['requested_by'].display_name}")

        if not is_paused:
            footer_parts.append("🔄 Auto-updating every 5s")

        if footer_parts:
            embed.set_footer(text=" • ".join(footer_parts))

        return embed

    def create_progress_bar(self, percentage: float, length: int = 25) -> str:
        """Create a unicode progress bar with a moving indicator."""
        percentage = max(0, min(100, percentage))
        filled = int(length * percentage / 100)

        # Different emojis depends on condition
        if percentage < 5:
            return "▱" * length
        elif percentage > 95:
            return "▰" * length
        else:
            # Use mixed symbols to make movement appear smoother.
            bar_parts = []
            for i in range(length):
                if i < filled - 1:
                    bar_parts.append("▰")
                elif i == filled - 1:
                    bar_parts.append("🔘")
                else:
                    bar_parts.append("▱")
            return "".join(bar_parts)

    def get_playback_progress(self, guild_id: int) -> Optional[Dict[str, float]]:
        """Return elapsed time and percentage for the current guild track."""
        if guild_id not in self.bot_state.current_track:
            return None

        track = self.bot_state.current_track[guild_id]
        start_time = track.get("start_time")
        duration = track.get("duration")

        if not start_time or not duration or duration == 0:
            return None

        # Check pause
        vc: Optional[VoiceClient] = cast(
            Optional[VoiceClient],
            discord.utils.get(self.bot.voice_clients, guild__id=guild_id),
        )
        if vc and vc.is_paused() and "paused_at" in track:
            # If paused, using saved time
            elapsed = track["paused_at"]
        else:
            # Calculate the elapsed time
            elapsed = time.time() - start_time

        # Limit the elapsed track duration
        elapsed = min(elapsed, duration)

        return {
            "elapsed": elapsed,
            "duration": duration,
            "percentage": (elapsed / duration) * 100,
        }

    def _get_queue(self, guild_id: int) -> List[Any]:
        """Safely return the queue for a guild as a list-like object."""
        return list(self.bot_state.vc_queues.get(guild_id, []))

    async def _update_now_playing(
        self,
        guild_id: int,
        message: discord.Message,
        initial_title: str,
        start_update_count: int,
    ) -> None:
        """Background task to update now playing embed"""
        update_count = start_update_count
        max_updates = 30

        try:
            while update_count < max_updates:
                update_count += 1

                # Check if message was deleted
                if message.id in self.bot_state.deleted_messages:
                    break

                vc: Optional[VoiceClient] = cast(
                    Optional[VoiceClient],
                    discord.utils.get(self.bot.voice_clients, guild__id=guild_id),
                )

                # Check connection
                if not vc or not vc.is_connected():
                    try:
                        await message.delete()
                    except (discord.NotFound, discord.HTTPException):
                        pass
                    if (
                        guild_id in self.bot_state.now_playing_messages
                        and message in self.bot_state.now_playing_messages[guild_id]
                    ):
                        self.bot_state.now_playing_messages[guild_id].remove(message)
                    break

                # Check if track changed
                if guild_id not in self.bot_state.current_track:
                    try:
                        await message.delete()
                    except (discord.NotFound, discord.HTTPException):
                        pass
                    if (
                        guild_id in self.bot_state.now_playing_messages
                        and message in self.bot_state.now_playing_messages[guild_id]
                    ):
                        self.bot_state.now_playing_messages[guild_id].remove(message)
                    break

                current_title = self.bot_state.current_track[guild_id].get("title")
                if current_title != initial_title:
                    try:
                        await message.delete()
                    except (discord.NotFound, discord.HTTPException):
                        pass
                    if (
                        guild_id in self.bot_state.now_playing_messages
                        and message in self.bot_state.now_playing_messages[guild_id]
                    ):
                        self.bot_state.now_playing_messages[guild_id].remove(message)
                    break

                # Check if track ended
                progress = self.get_playback_progress(guild_id)
                if progress:
                    if not (vc and vc.is_paused()):
                        if (
                            progress["percentage"] >= 99
                            or progress["elapsed"] >= progress["duration"]
                        ):
                            try:
                                await message.delete()
                            except (discord.NotFound, discord.HTTPException):
                                pass
                            if (
                                guild_id in self.bot_state.now_playing_messages
                                and message
                                in self.bot_state.now_playing_messages[guild_id]
                            ):
                                self.bot_state.now_playing_messages[guild_id].remove(
                                    message
                                )
                            break

                # Handle pause
                if vc and vc.is_paused():
                    self.bot_state.pause_counts[guild_id] = (
                        self.bot_state.pause_counts.get(guild_id, 0) + 1
                    )
                    if self.bot_state.pause_counts[guild_id] > 3:
                        try:
                            embed = await self._create_now_playing_embed(guild_id)
                            footer = embed.footer.text if embed.footer else ""
                            embed.set_footer(
                                text=f"{footer} • Updates stopped (paused)"
                            )
                            await message.edit(embed=embed)
                        except (discord.NotFound, discord.HTTPException):
                            pass
                        break
                else:
                    if guild_id in self.bot_state.pause_counts:
                        del self.bot_state.pause_counts[guild_id]

                # Update embed
                try:
                    embed = await self._create_now_playing_embed(guild_id)
                    await message.edit(embed=embed)
                except discord.NotFound:
                    break
                except discord.Forbidden:
                    break
                except Exception as e:
                    self.logger.error(f"Failed to update now playing: {e}")
                    break

                await asyncio.sleep(5.0)
        except asyncio.CancelledError:
            self.logger.debug(f"Now playing updater cancelled for guild {guild_id}")
            return
        finally:
            current_task = self.bot_state.now_playing_tasks.get(guild_id)
            if current_task is asyncio.current_task():
                del self.bot_state.now_playing_tasks[guild_id]


async def setup(
    bot: commands.Bot, bot_utils: BotUtils, bot_state: BotState, helpers: Helpers
) -> None:
    """Register the music cog on bot startup."""
    await bot.add_cog(MusicCog(bot, bot_utils, bot_state, helpers))
