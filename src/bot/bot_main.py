"""Main bot module"""

import asyncio
import discord
from discord.ext import commands
from collections import deque

from src.utils import check_if_in_same_channel, play_next

from src.constants import FFMPEG_OPTIONS, MAX_QUEUE, YDL_SOLO


class DiscordBot(commands.Cog):
    def __init__(self, bot):
        self.vc_queues = {}
        self.current_track = {}  # key = guild_id, value = (source, title)
        self.bot = bot


    @commands.Cog.listener()
    async def on_ready(self):
        print(f"Logged in as {self.bot.user}")

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        if member == self.bot.user and before.channel and not after.channel:
            guild_id = before.channel.guild.id
            if guild_id in self.vc_queues:
                del self.vc_queues[guild_id]

    @commands.command()
    async def leave(self, ctx):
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
            await ctx.send("⚠️ Bot is not in voice chanel")

    @commands.command()
    async def play(self, ctx, url=None):
        # Check that cmd is used in server
        if ctx.guild is None:
            await ctx.send("⚠️ This command can only be used in a server!")
            return

        # Checking if caller is in voice chanel
        if not await check_if_in_same_channel(ctx):
            return

        # Check if url is in the !play cmd
        if not url or url.isspace():
            await ctx.send("❌ Paste the URL after `!play` command!")
            return

        # if bot is still not in the chanel, connecting
        if not ctx.voice_client:
            vc = await ctx.author.voice.channel.connect()
        else:
            vc = ctx.voice_client

        vc = ctx.voice_client
        guild_id = ctx.guild.id

        # Initializing queue for the server
        if guild_id not in self.vc_queues:
            self.vc_queues[guild_id] = deque()

        # Checking if bot still in voice chanel
        if not vc or not vc.is_connected():
                return

        try:
            info = await asyncio.to_thread(YDL_SOLO.extract_info, url, download=False)
            url2 = info['url']
            title = info['title']

            source = await discord.FFmpegOpusAudio.from_probe(url2, **FFMPEG_OPTIONS)

            # Adding limit on qty of tracks in queue (max=10)
            if len(self.vc_queues[guild_id]) >= MAX_QUEUE:
                await ctx.send("⚠️ Queue is full! Max 10 tracks.")
                return

            # Adding track to queue
            self.vc_queues[guild_id].append((source, title))

            if not vc.is_playing():
                await play_next(ctx, vc_queues=self.vc_queues, curr_track=self.current_track, bot=self.bot)

            else:
                await ctx.send(f"✅ Added to queue: {title}")

        except Exception as e:
            await ctx.send(f"⛔ Error during playback: {e}")


    @commands.command()
    async def skip(self, ctx):
        vc = ctx.voice_client

        if not await check_if_in_same_channel(ctx):
            return

        if vc and vc.is_playing():
            vc.stop()
            await ctx.send("⏩ Skipped current track.")
        else:
            await ctx.send("ℹ️ Nothing is playing.")

    @commands.command()
    async def queue(self, ctx):
        guild_id = ctx.guild.id
        vc = ctx.voice_client

        if not vc or guild_id not in self.vc_queues or not self.vc_queues[guild_id]:
            await ctx.send("ℹ️ Queue is empty.")
            return

        msg = ""
        if guild_id in self.current_track:
            msg += f"🎵 Now playing: **{self.current_track[guild_id][1]}**\n\n"

        remaining = list(self.vc_queues[guild_id])
        if remaining:
            msg += "⬇️ Up next:\n" + "\n".join(f"{i+1}. {t[1]}" for i, t in enumerate(remaining))
        else:
            msg += "🚫 No more tracks in queue."

        await ctx.send(msg)

    @commands.command()
    async def pause(self, ctx):
        vc = ctx.voice_client

        if not await check_if_in_same_channel(ctx):
            return

        if vc and vc.is_playing():
            vc.pause()
            await ctx.send("⏸️ Paused playback.")
        else:
            await ctx.send("ℹ️ Nothing is playing.")

    @commands.command()
    async def resume(self, ctx):
        vc = ctx.voice_client

        if not await check_if_in_same_channel(ctx):
            return

        if vc and vc.is_paused():
            vc.resume()
            await ctx.send("▶️ Resumed playback.")
        else:
            await ctx.send("ℹ️ Nothing to resume.")

    @commands.command()
    async def clear_queue(self, ctx):
        guild_id = ctx.guild.id
        if guild_id in self.vc_queues and self.vc_queues[guild_id]:
            self.vc_queues[guild_id].clear()
            await ctx.send("🧹 Cleared the queue.")
        else:
            await ctx.send("ℹ️ Queue is already empty.")

    @commands.command()
    async def nowplaying(self, ctx):
        guild_id = ctx.guild.id

        if guild_id in self.current_track:
            title = self.current_track[guild_id][1]
            await ctx.send(f"🎵 Currently playing: {title}")
        else:
            await ctx.send("ℹ️ Nothing is playing right now.")

    def main(self):
        """Main build/init point"""
        intents = discord.Intents.default()
        intents.message_content = True

        bot = commands.Bot(command_prefix="!", intents=intents)
        bot.add_cog(DiscordBot(bot))

        return bot
