"""Main bot module"""

import asyncio
from collections import deque

import yt_dlp
from dotenv import load_dotenv
from discord.ext import commands
from discord import Embed

from src.utils.utils import Helpers
from src.utils.logger import MainLogger


# loading env
load_dotenv()


class DiscordBot(commands.Cog):
    def __init__(self, bot:commands.Bot, helpers: Helpers, m_logger: MainLogger):
        self.vc_queues = {}
        self.current_track = {}  # key = guild_id, value = (source, title)
        self.bot = bot

        self.helpers = helpers
        self.main_logger= m_logger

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
        else:
            await ctx.send(self.MESSAGES['not_in_voice_ch'])


    @commands.command()
    async def play(self, ctx:commands.Context, url=None):
        """Plays track/playlist in discord voice chanel.
        Attributes

        url: platform url."""
        # Check that cmd is used in server
        if ctx.guild is None:
            await ctx.send(self.MESSAGES['only_on_server'])
            return

        # Checking if caller is in voice channel
        if not await self.helpers.check_if_in_same_channel(ctx):
            return

        # Check if url is in the !play cmd
        if not url or url.isspace():
            await ctx.send(self.MESSAGES['no_url'])
            return

        # Handle voice connection
        vc = await self.helpers.handle_voice_conn(ctx=ctx)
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
            check_info = await asyncio.to_thread(
                yt_dlp.YoutubeDL({'extract_flat': True, 'quiet': True}).extract_info,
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


    @commands.command()
    async def skip(self, ctx:commands.Context):
        """Skips currently playing track"""
        vc = ctx.voice_client

        if not await self.helpers.check_if_in_same_channel(ctx):
            return

        if vc and vc.is_playing():
            vc.stop()
            await ctx.send(self.MESSAGES['skip'])
        else:
            await ctx.send(self.MESSAGES['nothing_playing'])

    @commands.command()
    async def queue(self, ctx:commands.Context):
        """Shows queue of tracks"""
        guild_id = ctx.guild.id
        queue = self._get_queue(guild_id)

        if not queue and guild_id not in self.current_track:
            await ctx.send(self.MESSAGES['empty_queue'])
            return

        embed = Embed(
            title="🎵 Music Queue",
            color=0x3498db
        )

        # msg = ""

        if guild_id in self.current_track:
            current = self.current_track[guild_id][1]
            embed.add_field(
                name="Now Playing",
                value=f"🎶 **{current}**",
                inline=False
            )

        # remaining = list(queue)

        if queue:
            queue_list = list(queue)
            queue_text = "\n".join(
                f"`{i+1}.` {track[1]}"
                for i, track in enumerate(queue_list[:10])
            )
            embed.add_field(
                name="Up Next",
                value=queue_text,
                inline=False
            )
            embed.set_footer(text=f"Total: {len(queue)} track(s)")

        await ctx.send(embed=embed)

    @commands.command()
    async def pause(self, ctx:commands.Context):
        """Pause playback"""
        vc = ctx.voice_client

        if not await self.helpers.check_if_in_same_channel(ctx):
            return

        if vc and vc.is_playing():
            vc.pause()
            await ctx.send(self.MESSAGES['pause'])
        else:
            await ctx.send(self.MESSAGES['nothing_playing'])

    @commands.command()
    async def resume(self, ctx:commands.Context):
        """Resume playback"""
        vc = ctx.voice_client

        if not await self.helpers.check_if_in_same_channel(ctx):
            return

        if vc and vc.is_paused():
            vc.resume()
            await ctx.send(self.MESSAGES['resume'])
        else:
            await ctx.send(self.MESSAGES['nothing_to_resume'])

    @commands.command()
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

    @commands.command()
    async def now(self, ctx:commands.Context):
        """Shows currently playing track"""
        guild_id = ctx.guild.id

        if guild_id in self.current_track:
            title = self.current_track[guild_id][1]
            await ctx.send(f"🎵 Currently playing: {title}")
        else:
            await ctx.send(self.MESSAGES['nothing_playing'])


    def _get_queue(self, guild_id: int) -> list:
        """Безопасное получение очереди гильдии"""
        return self.vc_queues.get(guild_id, [])