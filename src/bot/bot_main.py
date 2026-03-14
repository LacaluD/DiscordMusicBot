"""Main bot module"""

import asyncio
import random
import time
from collections import deque
from typing import Deque, Dict, Set, Optional, Any, List

import itertools
import discord
from discord import app_commands
from discord.ext import tasks, commands
from discord.voice_client import VoiceClient
from discord import Embed

from src.utils.utils import (
    Helpers,
    slash_check_guild_only,
    slash_check_user_in_voice,
    slash_check_user_same_channel_as_bot,
)
from src.utils.logger import MainLogger
from src.utils.constants import YDL_SOLO, CENTR_MESSAGES


class DiscordBot:
    def __init__(self, bot: commands.Bot, helpers: Helpers, m_logger: MainLogger):
        # key = guild_id, value = (source, title)
        self.vc_queues: Dict[int, Deque[Any]] = {}

        # {guild_id: [message1, message2, ...]}
        self.current_track: Dict[int, Dict[str, Any]] = {}

        self.now_playing_messages: Dict[int, List[discord.Message]] = {}
        self.MAX_EMBEDS_PER_GUILD: int = 3  # Max Embeds qty per server
        self.deleted_messages: Set[int] = set()
        self.now_playing_tasks: Dict[int, tasks.Loop] = {}  # {guild_id: task}
        self.pause_counts: Dict[int, int] = {}  # {guild_id: int}

        self.bot: commands.Bot = bot
        self.helpers: Helpers = helpers
        self.main_logger: MainLogger = m_logger

        self.voice_lock: asyncio.Lock = asyncio.Lock()

        self.setup_commands()

    def setup_commands(self) -> None:
        self.main_logger.logger.info("Setting up slash commands")
        # Commands will be added in on_ready
        self.main_logger.logger.info("Commands setup complete")

    @tasks.loop(seconds=5.0)
    async def _update_now_playing(self, guild_id: int, message: discord.Message, initial_title: str, start_update_count: int) -> None:
        """Background task to update now playing embed"""
        update_count = start_update_count
        max_updates = 30

        while update_count < max_updates:
            update_count += 1

            # Check if message was deleted
            if message.id in self.deleted_messages:
                break

            vc: Optional[VoiceClient] = discord.utils.get(
                self.bot.voice_clients, guild__id=guild_id)

            # Check connection
            if not vc or not vc.is_connected():
                try:
                    await message.delete()
                except:
                    pass
                if guild_id in self.now_playing_messages and message in self.now_playing_messages[guild_id]:
                    self.now_playing_messages[guild_id].remove(message)
                break

            # Check if track changed
            if guild_id not in self.current_track:
                try:
                    await message.delete()
                except:
                    pass
                if guild_id in self.now_playing_messages and message in self.now_playing_messages[guild_id]:
                    self.now_playing_messages[guild_id].remove(message)
                break

            current_title = self.current_track[guild_id].get('title')
            if current_title != initial_title:
                try:
                    await message.delete()
                except:
                    pass
                if guild_id in self.now_playing_messages and message in self.now_playing_messages[guild_id]:
                    self.now_playing_messages[guild_id].remove(message)
                break

            # Check if track ended
            progress = self.get_playback_progress(guild_id)
            if progress:
                if not (vc and vc.is_paused()):
                    if progress['percentage'] >= 99 or progress['elapsed'] >= progress['duration']:
                        try:
                            await message.delete()
                        except:
                            pass
                        if guild_id in self.now_playing_messages and message in self.now_playing_messages[guild_id]:
                            self.now_playing_messages[guild_id].remove(message)
                        break

            # Handle pause
            if vc and vc.is_paused():
                self.pause_counts[guild_id] = self.pause_counts.get(
                    guild_id, 0) + 1
                if self.pause_counts[guild_id] > 3:
                    try:
                        embed = await self._create_now_playing_embed(guild_id)
                        footer = embed.footer.text if embed.footer else ""
                        embed.set_footer(
                            text=f"{footer} • Updates stopped (paused)")
                        await message.edit(embed=embed)
                    except:
                        pass
                    break
            else:
                if guild_id in self.pause_counts:
                    del self.pause_counts[guild_id]

            # Update embed
            try:
                embed = await self._create_now_playing_embed(guild_id)
                await message.edit(embed=embed)
            except discord.NotFound:
                break
            except discord.Forbidden:
                break
            except Exception as e:
                self.main_logger.logger.error(
                    f"Failed to update now playing: {e}")
                break

        # Cleanup
        if guild_id in self.now_playing_tasks:
            del self.now_playing_tasks[guild_id]

    @app_commands.command(name="random", description="Choses random voice chat member")
    @app_commands.check(slash_check_guild_only)
    @app_commands.check(slash_check_user_in_voice)
    @app_commands.check(slash_check_user_same_channel_as_bot)
    async def random_member_in_voice(self, interaction: discord.Interaction) -> None:
        """Joke method to choose one voice chat memeber out of all members in voice chat"""
        voice_channel = interaction.user.voice.channel

        # Exclude command caller; prefer non-bots.
        candidates = [
            member for member in voice_channel.members
            if member.id != interaction.user.id and not member.bot
        ]

        if not candidates:
            await interaction.response.send_message(
                "⚠️ No non-bot members in voice except caller.",
                ephemeral=True,
            )
            return

        member_names = [member.display_name for member in candidates]

        # Roulette animation with easing: updates slow down toward the end.
        frame_count = 12
        start_delay = 0.08
        end_delay = 0.32

        await interaction.response.send_message("🎡 Spinning the wheel...")
        response_message = await interaction.original_response()

        last_candidate = member_names[0]
        for i in range(frame_count):
            candidate = random.choice(member_names)
            last_candidate = candidate
            dots = "." * ((i % 3) + 1)
            await response_message.edit(
                content=f"🎡 Spinning{dots} **{candidate}**"
            )
            progress = i / (frame_count - 1)
            delay = start_delay + (end_delay - start_delay) * progress
            await asyncio.sleep(delay)

        await response_message.edit(
            content=f"🏆 Randomly chosen member: **{last_candidate}**"
        )

    @app_commands.command(name="leave", description="Bot leaves the channel")
    @app_commands.check(slash_check_guild_only)
    @app_commands.check(slash_check_user_same_channel_as_bot)
    async def leave(self, interaction: discord.Interaction) -> None:
        """Bot leaves the chanel"""
        guild_id = interaction.guild.id
        if interaction.guild.voice_client:
            await interaction.guild.voice_client.disconnect()
            # clearing queue
            if guild_id in self.vc_queues:
                self.vc_queues[guild_id].clear()
            # Clearing current track
            if guild_id in self.current_track:
                del self.current_track[guild_id]
            # Removing all embeds
            if guild_id in self.now_playing_messages:
                self.main_logger.logger.debug(
                    f"Deleting {len(self.now_playing_messages[guild_id])} embed due to stop")
                for msg in self.now_playing_messages[guild_id]:
                    try:
                        await msg.delete()
                    except Exception as e:
                        self.main_logger.logger.debug(f"Cannot delete: {e}")
                self.now_playing_messages[guild_id].clear()
            await interaction.response.send_message("Left the voice channel.")
        else:
            await interaction.response.send_message(CENTR_MESSAGES['not_in_voice_ch'])

    @app_commands.command(name="play", description="Plays track/playlist in discord voice channel")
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
            await interaction.followup.send(CENTR_MESSAGES['no_url'])
            return

        # Handle voice connection
        async with self.voice_lock:
            vc = await self.helpers.handle_voice_conn_slash(interaction)

            if vc is None:
                return

        guild_id = interaction.guild.id

        # Initializing queue for the server
        if guild_id not in self.vc_queues:
            self.vc_queues[guild_id] = deque()

        # Checking if bot still in voice channel
        if not vc or not vc.is_connected():
            await interaction.followup.send(CENTR_MESSAGES['not_connected_to_chanel'])
            return

        try:
            # Should be more optimized by calls (~30 ms per call.)
            check_info = await asyncio.to_thread(
                YDL_SOLO.extract_info,
                url,
                download=False
            )

            is_playlist = 'entries' in check_info and check_info['entries']

            if is_playlist:
                await self.helpers.if_playlist_slash(interaction=interaction, vc=vc, bot=self.bot,
                                                     current_track=self.current_track, vc_queues=self.vc_queues, guild_id=guild_id, url=url)

            else:
                # It's a single track
                await self.helpers.if_single_track_slash(interaction=interaction, guild_id=guild_id, bot=self.bot,
                                                         current_track=self.current_track, vc_queues=self.vc_queues, vc=vc, url=url)

        except Exception as e:
            # Remove when in prod or not on own server
            await interaction.followup.send(f"⛔ Error during playback: {e}")
            self.main_logger.log_exception_short(e, level="error", limit=1)

    @app_commands.command(name="skip", description="Skips currently playing track")
    @app_commands.check(slash_check_guild_only)
    @app_commands.check(slash_check_user_same_channel_as_bot)
    async def skip(self, interaction: discord.Interaction) -> None:
        """Skips currently playing track"""
        vc: Optional[VoiceClient] = interaction.guild.voice_client

        if vc and vc.is_playing():
            vc.stop()
            await interaction.response.send_message(CENTR_MESSAGES['skip'])
        else:
            await interaction.response.send_message(CENTR_MESSAGES['nothing_playing'])

    @app_commands.command(name="queue", description="Shows queue of tracks")
    @app_commands.check(slash_check_guild_only)
    async def queue(self, interaction: discord.Interaction) -> None:
        """Shows queue of tracks.
        Expected structure: {687033302153953306: {'source': <discord.player.FFmpegPCMAudio object at 0x108a0f700>,
        'title': 'Rule #1 (feat. Lil Yachty)', 'duration': 154.741}}"""
        guild_id = interaction.guild.id
        queue = self._get_queue(guild_id)

        if not queue and guild_id not in self.current_track:
            await interaction.response.send_message(CENTR_MESSAGES['empty_queue'])
            return

        embed = Embed(
            title="🎵 Music Queue",
            color=0xf39c12
        )

        if guild_id in self.current_track:
            current = self.current_track[guild_id].get('title')
            if current:
                embed.add_field(
                    name="Now Playing",
                    value=f"🎶 **{current}**",
                    inline=False
                )

        if queue:
            queue_list = itertools.islice(queue, 10)

            queue_text = "\n".join(
                f"`{i+1}.` {track[1]} ({self.format_time(float(track[3]))})"
                if len(track) >= 4 and isinstance(track[3], (int, float))
                else f"`{i+1}.` {track[1]}"
                for i, track in enumerate(queue_list)
            )
            embed.add_field(
                name="Up Next",
                value=queue_text,
                inline=False
            )

            footer_text = f"Total: {len(queue)} track(s)\n"
            if len(queue) > 1:
                queue_duration = sum(
                    float(track[3])
                    for track in queue
                    if len(track) >= 4 and isinstance(track[3], (int, float))
                )
                footer_text += f"Queue time: {self.format_time(queue_duration)}"

            embed.set_footer(text=footer_text)

        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="pause", description="Pause playback")
    @app_commands.check(slash_check_guild_only)
    @app_commands.check(slash_check_user_same_channel_as_bot)
    async def pause(self, interaction: discord.Interaction) -> None:
        """Pause playback"""
        vc: Optional[VoiceClient] = interaction.guild.voice_client
        guild_id = interaction.guild.id

        if vc.is_playing():
            vc.pause()

            if guild_id in self.current_track:
                track = self.current_track[guild_id]
                if 'start_time' in track:
                    elapsed = time.time() - track['start_time']
                    track['paused_at'] = elapsed

            await interaction.response.send_message("⏸️ Paused playback. Progress bar will freeze until resumed.")
        else:
            await interaction.response.send_message(CENTR_MESSAGES['nothing_playing'])

    @app_commands.command(name="resume", description="Resume playback")
    @app_commands.check(slash_check_guild_only)
    @app_commands.check(slash_check_user_same_channel_as_bot)
    async def resume(self, interaction: discord.Interaction) -> None:
        """Resume playback"""
        vc: Optional[VoiceClient] = interaction.guild.voice_client
        guild_id = interaction.guild.id

        if vc.is_paused():
            vc.resume()

            # Recounting start_time with pause
            if guild_id in self.current_track:
                track = self.current_track[guild_id]
                paused_duration = track.get('paused_at', 0)
                # Correcting start time
                track['start_time'] = time.time() - paused_duration
                if 'paused_at' in track:
                    del track['paused_at']  # Удаляем метку паузы

            await interaction.response.send_message(CENTR_MESSAGES['resume'])
        else:
            await interaction.response.send_message(CENTR_MESSAGES['nothing_to_resume'])

    @app_commands.command(name="clearqueue", description="Clear the queue of tracks")
    @app_commands.check(slash_check_guild_only)
    async def clearq(self, interaction: discord.Interaction) -> None:
        """Clear the queue of tracks"""
        guild_id = interaction.guild.id
        queue = self._get_queue(guild_id)

        if queue:
            count = len(queue)
            self.vc_queues[guild_id].clear()
            await interaction.response.send_message(f"🧹 Cleared **{count}** track(s) from queue.")
        else:
            await interaction.response.send_message(CENTR_MESSAGES['empty_queue'])

    @app_commands.command(name="nowplaying", description="Shows currently playing track with live progress updates")
    @app_commands.check(slash_check_guild_only)
    async def now(self, interaction: discord.Interaction) -> None:
        """Shows currently playing track with live progress updates"""
        guild_id = interaction.guild.id

        if guild_id not in self.current_track:
            await interaction.response.send_message(CENTR_MESSAGES['nothing_playing'])
            return

        # Initializing msg list for guild
        if guild_id not in self.now_playing_messages:
            self.now_playing_messages[guild_id] = []

        current_count = len(self.now_playing_messages[guild_id])
        self.main_logger.logger.debug(
            f"Current number of embed for guild: {guild_id}: {current_count}/{self.MAX_EMBEDS_PER_GUILD}")

        # Checking embed limit
        if current_count >= self.MAX_EMBEDS_PER_GUILD:
            self.main_logger.logger.debug(
                f"The limit has been reached! Deleting the old embed")
            oldest_message = self.now_playing_messages[guild_id].pop(0)

            # Mark msg as deleted
            self.deleted_messages.add(oldest_message.id)

            try:
                await oldest_message.delete()
                self.main_logger.logger.debug(
                    f"Old embed deleted successfully")
            except Exception as e:
                self.main_logger.logger.debug(
                    f"Could not delete oldest embed: {e}")

        embed = await self._create_now_playing_embed(guild_id)
        await interaction.response.send_message(embed=embed)
        message = await interaction.original_response()

        # Adding new msg to list
        self.now_playing_messages[guild_id].append(message)
        self.main_logger.logger.debug(
            f"New embed added. Total embed quantity: {len(self.now_playing_messages[guild_id])}")

        initial_track = self.current_track[guild_id].get('title')
        self.main_logger.logger.debug(f"Tracking track: {initial_track}")

        # Start background update task
        task = self._update_now_playing.start(
            guild_id, message, initial_track, 0)
        self.now_playing_tasks[guild_id] = task

    async def _create_now_playing_embed(self, guild_id: int) -> Embed:
        """Создаёт embed для now playing"""
        track = self.current_track[guild_id]
        title = track.get('title', 'Unknown')
        duration = track.get('duration', 0)
        url = track.get('url', '')
        thumbnail = track.get('thumbnail')

        # Check playing status
        vc: Optional[VoiceClient] = discord.utils.get(
            self.bot.voice_clients, guild__id=guild_id)
        is_paused = vc and vc.is_paused()

        # Emoji depends on status
        status_emoji = "⏸️" if is_paused else "🎵"

        embed = Embed(
            title=f"{status_emoji} Now Playing",  # ← Динамический emoji
            description=f"### **[{title}]({url})**" if url else f"### **{title}**",
            color=0xf39c12 if is_paused else 0x1db954  # Оранжевый при паузе
        )

        if thumbnail:
            embed.set_image(url=thumbnail)

        progress = self.get_playback_progress(guild_id)
        if progress and duration > 0:
            elapsed_str = self.format_time(progress['elapsed'])
            duration_str = self.format_time(progress['duration'])
            bar = self.create_progress_bar(progress['percentage'], length=25)

            # Добавляем индикатор паузы
            # Adding pause indicator
            pause_indicator = " **(PAUSED)**" if is_paused else ""

            embed.add_field(
                name="",
                value=f"**`{elapsed_str}`** {bar} **`{duration_str}`**{pause_indicator}",
                inline=False
            )

        # Footer
        queue = self._get_queue(guild_id)
        footer_parts = []

        if queue:
            footer_parts.append(f"📋 {len(queue)} track(s) in queue")

        if track.get('requested_by'):
            footer_parts.append(
                f"Requested by {track['requested_by'].display_name}")

        if not is_paused:
            footer_parts.append("🔄 Auto-updating every 5s")

        if footer_parts:
            embed.set_footer(text=" • ".join(footer_parts))

        return embed

    async def cleanup_guild_messages(self, guild_id: int) -> None:
        """Очищает все now playing сообщения для гильдии"""
        if guild_id in self.now_playing_messages:
            for message in self.now_playing_messages[guild_id]:
                try:
                    await message.delete()
                except:
                    pass
            self.now_playing_messages[guild_id].clear()

    def format_time(self, seconds: float) -> str:
        """Formatting seconds in MM:SS"""
        if not seconds:
            return "0:00"
        seconds = int(seconds)
        minutes, secs = divmod(seconds, 60)
        return f"{minutes}:{secs:02d}"

    def create_progress_bar(self, percentage: float, length: int = 25) -> str:
        """Creating animated progress-bar"""
        percentage = max(0, min(100, percentage))
        filled = int(length * percentage / 100)

        # Different emojis depends on condition
        if percentage < 5:
            return '▱' * length
        elif percentage > 95:
            return '▰' * length
        else:
            # Используем разные символы для плавности
            # Using different symbols to create more smoothness moves
            bar_parts = []
            for i in range(length):
                if i < filled - 1:
                    bar_parts.append('▰')
                elif i == filled - 1:
                    bar_parts.append('🔘')
                else:
                    bar_parts.append('▱')
            return ''.join(bar_parts)

    def get_playback_progress(self, guild_id: int) -> Optional[Dict[str, float]]:
        """Получить прогресс воспроизведения"""
        if guild_id not in self.current_track:
            return None

        track = self.current_track[guild_id]
        start_time = track.get('start_time')
        duration = track.get('duration')

        if not start_time or not duration or duration == 0:
            return None

        # Check pause
        vc: Optional[VoiceClient] = discord.utils.get(
            self.bot.voice_clients, guild__id=guild_id)
        if vc and vc.is_paused() and 'paused_at' in track:
            # If paused, using saved time
            elapsed = track['paused_at']
        else:
            # Calculate the elapsed time
            elapsed = time.time() - start_time

        # Limit the elapsed track duration
        elapsed = min(elapsed, duration)

        return {
            'elapsed': elapsed,
            'duration': duration,
            'percentage': (elapsed / duration) * 100
        }

    def _get_queue(self, guild_id: int) -> List[Any]:
        """Safety get guild_id"""
        return self.vc_queues.get(guild_id, [])
