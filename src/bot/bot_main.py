"""Main bot module"""

import asyncio
from collections import deque

import discord
import yt_dlp
from discord.ext import commands
from dotenv import load_dotenv

from src.utils.constants import MAX_QUEUE, YDL_PLAYLISTS, YDL_SOLO

# loading env
load_dotenv()


class DiscordBot(commands.Cog):
    def __init__(self, bot, helpers, m_logger):
        self.vc_queues = {}
        self.current_track = {}  # key = guild_id, value = (source, title)
        self.bot = bot

        self.helpers = helpers
        self.main_logger = m_logger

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

        # Checking if caller is in voice channel
        if not await self.helpers.check_if_in_same_channel(ctx):
            return

        # Check if url is in the !play cmd
        if not url or url.isspace():
            await ctx.send("❌ Paste the URL after `!play` command!")
            return

        # Handle voice connection
        try:
            if ctx.voice_client is None:
                # Bot not connected, try to connect
                if ctx.author.voice:
                    try:
                        vc = await asyncio.wait_for(
                            ctx.author.voice.channel.connect(),
                            timeout=10.0
                        )
                    except asyncio.TimeoutError:
                        await ctx.send("⛔ Failed to connect to voice channel (timeout). Please try again.")
                        return
                else:
                    await ctx.send("⚠️ You need to be in a voice channel!")
                    return
            elif ctx.voice_client.channel != ctx.author.voice.channel:
                # Bot is in different channel, move it
                await ctx.voice_client.move_to(ctx.author.voice.channel)
                vc = ctx.voice_client
            else:
                # Already in correct channel
                vc = ctx.voice_client
        except Exception as e:
            await ctx.send(f"⛔ Error connecting to voice channel: {e}")
            return

        guild_id = ctx.guild.id

        # Initializing queue for the server
        if guild_id not in self.vc_queues:
            self.vc_queues[guild_id] = deque()

        # Checking if bot still in voice channel
        if not vc or not vc.is_connected():
            await ctx.send("⛔ Bot is not connected to voice channel!")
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
                # It's a playlist - get full info with YDL_PLAYLISTS
                await ctx.send("🔄 Loading playlist...")
                info = await asyncio.to_thread(YDL_PLAYLISTS.extract_info, url, download=False)
                entries = [e for e in info.get('entries', []) if e]
                total_tracks = len(entries)

                # Calculate how many tracks we can add
                current_queue_size = len(self.vc_queues[guild_id])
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
                            print(f"Skipping track without URL: {entry_title}")
                            continue

                        print(f"Adding to queue: {entry_title} - {entry_webpage_url}")

                        # Store webpage URL and title (not stream URL!)
                        self.vc_queues[guild_id].append((entry_webpage_url, entry_title, 'playlist'))
                        added_count += 1

                    except Exception as e:
                        print(f"Error adding track: {e}")
                        self.main_logger.log_exception_short(e, level="error", limit=1)
                        continue

                # Send appropriate message
                if added_count > 0:
                    if total_tracks > tracks_to_add:
                        await ctx.send(f"✅ Added {added_count} tracks from playlist (limited to {MAX_QUEUE} max). {total_tracks - added_count} tracks were skipped.")
                    else:
                        await ctx.send(f"✅ Added {added_count} tracks from playlist to queue.")

                    # Start playing if not already playing
                    if not vc.is_playing():
                        await self.helpers.play_next(ctx, vc_queues=self.vc_queues, bot=self.bot, curr_track=self.current_track)
                else:
                    await ctx.send("⛔ Failed to add tracks from playlist.")

            else:
                # It's a single track
                info = await asyncio.to_thread(YDL_SOLO.extract_info, url, download=False)
                title = info.get('title', 'Unknown')
                webpage_url = info.get('webpage_url', url)

                # Check queue limit
                if len(self.vc_queues[guild_id]) >= MAX_QUEUE:
                    await ctx.send("⚠️ Queue is full! Max 10 tracks.")
                    return

                # Store webpage URL and title
                self.vc_queues[guild_id].append((webpage_url, title, 'single'))

                try:
                    if not vc.is_playing():
                        await self.helpers.play_next(ctx, vc_queues=self.vc_queues, bot=self.bot, curr_track=self.current_track)
                    else:
                        await ctx.send(f"✅ Added to queue: {title}")
                except discord.errors.ClientException:
                    await ctx.send("⚠️ Already playing audio.")
                    return

        except Exception as e:
            await ctx.send(f"⛔ Error during playback: {e}")
            print(f"Full error: {e}")
            self.main_logger.log_exception_short(e, level="error", limit=1)


    @commands.command()
    async def skip(self, ctx):
        vc = ctx.voice_client

        if not await self.helpers.check_if_in_same_channel(ctx):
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

        if not await self.helpers.check_if_in_same_channel(ctx):
            return

        if vc and vc.is_playing():
            vc.pause()
            await ctx.send("⏸️ Paused playback.")
        else:
            await ctx.send("ℹ️ Nothing is playing.")

    @commands.command()
    async def resume(self, ctx):
        vc = ctx.voice_client

        if not await self.helpers.check_if_in_same_channel(ctx):
            return

        if vc and vc.is_paused():
            vc.resume()
            await ctx.send("▶️ Resumed playback.")
        else:
            await ctx.send("ℹ️ Nothing to resume.")

    @commands.command()
    async def clearq(self, ctx):
        guild_id = ctx.guild.id
        if guild_id in self.vc_queues and self.vc_queues[guild_id]:
            self.vc_queues[guild_id].clear()
            await ctx.send("🧹 Cleared the queue.")
        else:
            await ctx.send("ℹ️ Queue is already empty.")

    @commands.command()
    async def now(self, ctx):
        guild_id = ctx.guild.id

        if guild_id in self.current_track:
            title = self.current_track[guild_id][1]
            await ctx.send(f"🎵 Currently playing: {title}")
        else:
            await ctx.send("ℹ️ Nothing is playing right now.")
