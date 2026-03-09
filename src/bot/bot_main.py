"""Main bot module"""

import asyncio
import time
from collections import deque

import yt_dlp
import itertools
from dotenv import load_dotenv
import discord
from discord.ext import commands, tasks
from discord import Embed

from src.utils.utils import Helpers
from src.utils.logger import MainLogger
from src.utils.constants import YDL_SOLO


# loading env
load_dotenv()


class DiscordBot(commands.Cog):
    def __init__(self, bot:commands.Bot, helpers: Helpers, m_logger: MainLogger):
        self.vc_queues = {}
        self.current_track = {}  # key = guild_id, value = (source, title)
        self.now_playing_messages = {} # {guild_id: [message1, message2, ...]}
        self.MAX_EMBEDS_PER_GUILD = 3  # Max Embeds qty per server
        self.deleted_messages = set()
        self.now_playing_tasks = {}  # {guild_id: task}
        self.pause_counts = {}  # {guild_id: int}

        self.bot = bot
        self.helpers = helpers
        self.main_logger= m_logger

        self.voice_lock = asyncio.Lock()

        # Centralized bot messages
        self.MESSAGES = {
            'skip': '⏩ Skipped current track.',
            'pause': '⏸️ Paused playback.',
            'resume': '▶️ Resumed playback.',
            'clearq': '🧹 Cleared the queue.',
            'empty_queue': 'ℹ️ Queue is empty.',
            'nothing_playing': 'ℹ️ Nothing is playing.',
            'nothing_to_resume': 'ℹ️ Nothing to resume.',
            'only_on_server': "⚠️ This command can only be used in a server!",
            'not_in_voice_ch': "⚠️ Bot is not in voice chanel",
            'no_url': "❌ Paste the URL after `!play` command!",
            'not_connected_to_chanel': "⛔ Bot is not connected to voice channel!"
        }


    @tasks.loop(seconds=5.0)
    async def _update_now_playing(self, guild_id: int, message: discord.Message, initial_title: str, start_update_count: int):
        """Background task to update now playing embed"""
        update_count = start_update_count
        max_updates = 30

        while update_count < max_updates:
            update_count += 1

            # Check if message was deleted
            if message.id in self.deleted_messages:
                break

            vc = discord.utils.get(self.bot.voice_clients, guild__id=guild_id)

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
                self.pause_counts[guild_id] = self.pause_counts.get(guild_id, 0) + 1
                if self.pause_counts[guild_id] > 3:
                    try:
                        embed = await self._create_now_playing_embed(guild_id)
                        footer = embed.footer.text if embed.footer else ""
                        embed.set_footer(text=f"{footer} • Updates stopped (paused)")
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
                print(f"[ERROR] Failed to update now playing: {e}")
                break

        # Cleanup
        if guild_id in self.now_playing_tasks:
            del self.now_playing_tasks[guild_id]


    @commands.Cog.listener()
    async def on_ready(self):
        self.main_logger.logger.success(f"Successfully Logged in as {self.bot.user}")

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        if member == self.bot.user and before.channel and not after.channel:
            guild_id = before.channel.guild.id
            if guild_id in self.vc_queues:
                del self.vc_queues[guild_id]

    @commands.command()
    async def leave(self, ctx:commands.Context):
        """Bot leaves the chanel"""
        guild_id = ctx.guild.id
        if ctx.voice_client:
            await ctx.voice_client.disconnect()
            # clearing queue
            if guild_id in self.vc_queues:
                self.vc_queues[guild_id].clear()
            # Clearing current track
            if guild_id in self.current_track:
                del self.current_track[guild_id]
            # Removing all embeds
            if guild_id in self.now_playing_messages:
                print(f"[DEBUG] Удаляем {len(self.now_playing_messages[guild_id])} embed при stop")
                for msg in self.now_playing_messages[guild_id]:
                    try:
                        await msg.delete()
                    except Exception as e:
                        print(f"[DEBUG] Не удалось удалить: {e}")
                self.now_playing_messages[guild_id].clear()
        else:
            await ctx.send(self.MESSAGES['not_in_voice_ch'])

    @commands.cooldown(1, 3, commands.BucketType.user)
    @commands.command()
    async def play(self, ctx:commands.Context, url=None):
        """Plays track/playlist in discord voice chanel.
        Attributes

        url: platform url."""
        # Check that cmd is used in server
        if ctx.guild is None:
            await ctx.send(self.MESSAGES['only_on_server'])
            return

        # Check if url is in the !play cmd
        if not url or url.isspace():
            await ctx.send(self.MESSAGES['no_url'])
            return

        # Handle voice connection
        async with self.voice_lock:
            vc = await self.helpers.handle_voice_conn(ctx)

            if vc is None:
                return

        guild_id = ctx.guild.id

        # Initializing queue for the server
        if guild_id not in self.vc_queues:
            self.vc_queues[guild_id] = deque()

        # Checking if bot still in voice channel
        if not vc or not vc.is_connected():
            await ctx.send(self.MESSAGES['not_connected_to_chanel'])
            return

        try:
            # First, check if it's a playlist using extract_flat
            # check_info = await asyncio.to_thread(
            #     yt_dlp.YoutubeDL({'quiet': True, 'no_warnings': True}).extract_info,
            #     url,
            #     download=False
            # )

            # Should be more optimized by calls (~30 ms per call.)
            check_info = await asyncio.to_thread(
                YDL_SOLO.extract_info,
                url,
                download=False
            )

            is_playlist = 'entries' in check_info and check_info['entries']

            if is_playlist:
                await self.helpers.if_playlist(ctx=ctx, vc=vc, bot=self.bot,
                    current_track=self.current_track,vc_queues=self.vc_queues, guild_id=guild_id, url=url)

            else:
                # It's a single track
                await self.helpers.if_single_track(ctx=ctx, guild_id=guild_id, bot=self.bot,
                    current_track=self.current_track,vc_queues=self.vc_queues, vc=vc, url=url)


        except Exception as e:
            await ctx.send(f"⛔ Error during playback: {e}")    # Remove when in prod or not on own server
            self.main_logger.log_exception_short(e, level="error", limit=1)

    @commands.cooldown(1, 2, commands.BucketType.user)  # 1 раз в 2 секунды на пользователя
    @commands.command()
    async def skip(self, ctx:commands.Context):
        """Skips currently playing track"""
        vc = ctx.voice_client

        if vc and vc.is_playing():
            vc.stop()
            await ctx.send(self.MESSAGES['skip'])
        else:
            await ctx.send(self.MESSAGES['nothing_playing'])

    @commands.command(aliases=['q'])
    async def queue(self, ctx:commands.Context):
        """Shows queue of tracks.
        Expected structure: {687033302153953306: {'source': <discord.player.FFmpegPCMAudio object at 0x108a0f700>,
        'title': 'Rule #1 (feat. Lil Yachty)', 'duration': 154.741}}"""
        guild_id = ctx.guild.id
        queue = self._get_queue(guild_id)

        if not queue and guild_id not in self.current_track:
            await ctx.send(self.MESSAGES['empty_queue'])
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
            # queue_list = list(queue)
            # islice should be more optimized
            queue_list = itertools.islice(queue, 10)

            queue_text = "\n".join(
                f"`{i+1}.` {track[1]}"
                for i, track in enumerate(queue_list)
            )
            embed.add_field(
                name="Up Next",
                value=queue_text,
                inline=False
            )
            embed.set_footer(text=f"Total: {len(queue)} track(s)")

        await ctx.send(embed=embed)

    @commands.cooldown(1, 2, commands.BucketType.user)
    @commands.command()
    async def pause(self, ctx: commands.Context):
        """Pause playback"""
        vc = ctx.voice_client
        guild_id = ctx.guild.id

        if vc.is_playing():
            vc.pause()

            if guild_id in self.current_track:
                track = self.current_track[guild_id]
                if 'start_time' in track:
                    elapsed = time.time() - track['start_time']
                    track['paused_at'] = elapsed

            await ctx.send("⏸️ Paused playback. Progress bar will freeze until resumed.")
        else:
            await ctx.send(self.MESSAGES['nothing_playing'])

    @commands.cooldown(1, 2, commands.BucketType.user)  # 1 раз в 2 секунды на пользователя
    @commands.command()
    async def resume(self, ctx: commands.Context):
        """Resume playback"""
        vc = ctx.voice_client
        guild_id = ctx.guild.id

        if vc.is_paused():
            vc.resume()

            # Пересчитываем start_time с учётом паузы
            if guild_id in self.current_track:
                track = self.current_track[guild_id]
                paused_duration = track.get('paused_at', 0)
                track['start_time'] = time.time() - paused_duration  # Корректируем время старта
                if 'paused_at' in track:
                    del track['paused_at']  # Удаляем метку паузы

            await ctx.send(self.MESSAGES['resume'])
        else:
            await ctx.send(self.MESSAGES['nothing_to_resume'])

    @commands.cooldown(1, 5, commands.BucketType.guild)
    @commands.command(aliases=['cq'])
    async def clearq(self, ctx: commands.Context):
        """Clear the queue of tracks"""
        guild_id = ctx.guild.id
        queue = self._get_queue(guild_id)

        if queue:
            count = len(queue)
            self.vc_queues[guild_id].clear()
            await ctx.send(f"🧹 Cleared **{count}** track(s) from queue.")
        else:
            await ctx.send(self.MESSAGES['empty_queue'])

    @commands.cooldown(1, 2, commands.BucketType.user)
    @commands.command(aliases=['np', 'playing'])
    async def now(self, ctx: commands.Context):
        """Shows currently playing track with live progress updates"""
        guild_id = ctx.guild.id

        if guild_id not in self.current_track:
            await ctx.send(self.MESSAGES['nothing_playing'])
            return

        # Инициализируем список сообщений для гильдии
        if guild_id not in self.now_playing_messages:
            self.now_playing_messages[guild_id] = []

        current_count = len(self.now_playing_messages[guild_id])
        # print(f"[DEBUG] Текущее количество embed для guild {guild_id}: {current_count}/{self.MAX_EMBEDS_PER_GUILD}")

        # Проверяем лимит embed
        if current_count >= self.MAX_EMBEDS_PER_GUILD:
            # print(f"[DEBUG] Лимит достигнут! Удаляем старый embed")
            oldest_message = self.now_playing_messages[guild_id].pop(0)

            # КРИТИЧНО: Помечаем сообщение как удалённое
            self.deleted_messages.add(oldest_message.id)

            try:
                await oldest_message.delete()
                # print(f"[DEBUG] Старый embed удалён успешно")
            except Exception as e:
                print(f"[DEBUG] Could not delete oldest embed: {e}")

        embed = await self._create_now_playing_embed(guild_id)
        message = await ctx.send(embed=embed)

        # Добавляем новое сообщение в список
        self.now_playing_messages[guild_id].append(message)
        # print(f"[DEBUG] Новый embed добавлен. Всего embed: {len(self.now_playing_messages[guild_id])}")

        initial_track = self.current_track[guild_id].get('title')
        # print(f"[DEBUG] Отслеживаем трек: {initial_track}")

        # Настройки обновления
        UPDATE_INTERVAL = 5
        MAX_UPDATES = 30
        pause_count = 0

        # Функция для удаления и очистки
        async def cleanup_message():
            # print(f"[DEBUG] cleanup_message вызвана для сообщения {message.id}")
            try:
                await message.delete()
                # print(f"[DEBUG] Сообщение {message.id} удалено из Discord")

                # Помечаем как удалённое
                self.deleted_messages.add(message.id)

                if guild_id in self.now_playing_messages:
                    if message in self.now_playing_messages[guild_id]:
                        self.now_playing_messages[guild_id].remove(message)
                        # print(f"[DEBUG] Сообщение удалено из списка. Осталось: {len(self.now_playing_messages[guild_id])}")
                        self.main_logger.logger.debug(f"Message removed from list. Remaining: {len(self.now_playing_messages[guild_id])}")
            except Exception as e:
                print(f"[DEBUG] Cleanup error: {e}")

        # Start background update task
        task = self._update_now_playing.start(guild_id, message, initial_track, 0)
        self.now_playing_tasks[guild_id] = task

    async def _create_now_playing_embed(self, guild_id):
        """Создаёт embed для now playing"""
        track = self.current_track[guild_id]
        title = track.get('title', 'Unknown')
        duration = track.get('duration', 0)
        url = track.get('url', '')
        thumbnail = track.get('thumbnail')

        # Проверяем статус воспроизведения
        vc = discord.utils.get(self.bot.voice_clients, guild__id=guild_id)
        is_paused = vc and vc.is_paused()

        # Emoji в зависимости от статуса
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
            footer_parts.append(f"Requested by {track['requested_by'].display_name}")

        if not is_paused:
            footer_parts.append("🔄 Auto-updating every 5s")

        if footer_parts:
            embed.set_footer(text=" • ".join(footer_parts))

        return embed

    async def cleanup_guild_messages(self, guild_id):
        """Очищает все now playing сообщения для гильдии"""
        if guild_id in self.now_playing_messages:
            for message in self.now_playing_messages[guild_id]:
                try:
                    await message.delete()
                except:
                    pass
            self.now_playing_messages[guild_id].clear()

    def format_time(self, seconds:float):
        """Formatting seconds in MM:SS"""
        if not seconds:
            return "0:00"
        seconds = int(seconds)
        minutes, secs = divmod(seconds, 60)
        return f"{minutes}:{secs:02d}"

    def create_progress_bar(self, percentage, length=25):
        """Creating animated progress-bar"""
        percentage = max(0, min(100, percentage))
        filled = int(length * percentage / 100)

        # Разные эмодзи для разных состояний
        if percentage < 5:
            return '▱' * length
        elif percentage > 95:
            return '▰' * length
        else:
            # Используем разные символы для плавности
            bar_parts = []
            for i in range(length):
                if i < filled - 1:
                    bar_parts.append('▰')
                elif i == filled - 1:
                    bar_parts.append('🔘')  # Головка ползунка
                else:
                    bar_parts.append('▱')
            return ''.join(bar_parts)

    def get_playback_progress(self, guild_id):
        """Получить прогресс воспроизведения"""
        if guild_id not in self.current_track:
            return None

        track = self.current_track[guild_id]
        start_time = track.get('start_time')
        duration = track.get('duration')

        if not start_time or not duration or duration == 0:
            return None

        # Проверяем паузу
        vc = discord.utils.get(self.bot.voice_clients, guild__id=guild_id)
        if vc and vc.is_paused() and 'paused_at' in track:
            # Если на паузе, используем сохранённое время
            elapsed = track['paused_at']
        else:
            # Вычисляем прошедшее время
            elapsed = time.time() - start_time

        # Ограничиваем elapsed длительностью трека
        elapsed = min(elapsed, duration)

        return {
            'elapsed': elapsed,
            'duration': duration,
            'percentage': (elapsed / duration) * 100
        }


    def _get_queue(self, guild_id: int) -> list:
        """Safety get guild_id"""
        return self.vc_queues.get(guild_id, [])

    async def cog_command_error(self, ctx: commands.Context, error):
        """Processing all Errors"""

        # Processing cooldown
        if isinstance(error, commands.CommandOnCooldown):
            await ctx.send(f"⏱️ Slow down! Try again in {error.retry_after:.1f}s")
            return    # Stoping processing other cmds

        # Обрабатываем отсутствие прав. Will be used in future
        # Need to create rights to call cmds
        # elif isinstance(error, commands.MissingPermissions):
        #     await ctx.send("❌ You don't have permission to use this command.")
        #     return

        # Processing check errors
        elif isinstance(error, commands.CheckFailure):
            # Already processing it in cog_check
            return

        # Для всех остальных ошибок логируем
        else:
            print(f"[ERROR] Command {ctx.command} failed: {error}")
            # Можно добавить:
            # await ctx.send("❌ An error occurred.")
            self.main_logger.logger.error(f"[ERROR] Command {ctx.command} failed: {error}")

    @commands.command()
    async def voicetest(self, ctx: commands.Context):
        """Test voice connection and report status"""
        if not ctx.author.voice:
            await ctx.send("⚠️ You must be in a voice channel to test!")
            return

        guild_id = ctx.guild.id
        channel = ctx.author.voice.channel

        embed = Embed(title="🔊 Voice Connection Diagnostic", color=0x3498db)
        
        # Try to connect
        try:
            embed.add_field(name="Status", value="🔄 Attempting connection…", inline=False)
            msg = await ctx.send(embed=embed)
            
            vc = await self.helpers.handle_voice_conn(ctx)
            
            if vc and vc.is_connected():
                embed.clear_fields()
                embed.color = 0x2ecc71
                embed.add_field(name="Status", value="✅ Connected successfully", inline=False)
                embed.add_field(name="Channel", value=f"{channel.name}", inline=True)
                embed.add_field(name="Guild ID", value=f"{guild_id}", inline=True)
                embed.add_field(name="Latency", value=f"{vc.latency*1000:.1f}ms", inline=True)
                
                # Clean up
                await vc.disconnect()
            else:
                embed.clear_fields()
                embed.color = 0xe74c3c
                embed.add_field(name="Status", value="❌ Connection failed", inline=False)
                embed.add_field(name="Details", value="Voice client could not establish websocket", inline=False)
        
        except Exception as e:
            embed.clear_fields()
            embed.color = 0xe74c3c
            embed.add_field(name="Status", value="❌ Test failed with exception", inline=False)
            embed.add_field(name="Error", value=f"`{type(e).__name__}: {str(e)[:100]}`", inline=False)
        
        await msg.edit(embed=embed)

    # Calling automaticly on every cmd
    async def cog_check(self, ctx: commands.Context) -> bool:
        """This check will be called with every command"""

        # this cmds will be as exceptions fot the check
        bypass_commands = ['play', 'leave']
        if ctx.command and ctx.command.name in bypass_commands:
            return True

        # For all other cmds will run this check
        if not ctx.voice_client:
            await ctx.send("❌ Bot is not in a voice channel.")
            return False

        if not await self.helpers.check_if_in_same_channel(ctx):
            return False

        return True