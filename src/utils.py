"""Side module contains all helping funcs"""

import asyncio
import discord

from src.constants import YDL_SOLO

async def check_if_in_same_channel(ctx):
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


async def play_next(ctx, vc_queues, bot, curr_track: dict):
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
            print(f"{'='*60}")

            max_retries = 2
            for attempt in range(max_retries):
                try:
                    print(f"Extraction attempt {attempt + 1}/{max_retries}")

                    # Extract FRESH stream URL right before playing
                    info = await asyncio.to_thread(YDL_SOLO.extract_info, webpage_url, download=False)
                    stream_url = info.get('url')

                    if not stream_url:
                        raise Exception("No stream URL found in info")

                    print(f"Stream URL obtained: {stream_url[:100]}...")

                    # Create source with fresh URL - use FFmpegPCMAudio for better stability
                    source = discord.FFmpegPCMAudio(
                        stream_url,
                        before_options='-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5 -re',
                        options='-vn -bufsize 2048k -max_delay 5000000'
                    )

                    print(f"✓ Source created successfully")
                    break  # Success, exit retry loop

                except Exception as e:
                    print(f"✗ Attempt {attempt + 1} failed: {e}")

                    if attempt == max_retries - 1:
                        # Last attempt failed
                        await ctx.send(f"⛔ Failed to load '{title}' after {max_retries} attempts. Skipping...")
                        print(f"Full error for '{title}':")
                        import traceback
                        traceback.print_exc()
                        # Skip to next track
                        await play_next(ctx, vc_queues, bot, curr_track)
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
                print(f"Player error for '{title}': {error}")
            else:
                print(f"Finished playing: {title}")

            after_playing(err=error, ctx=ctx, bot=bot, curr_track=curr_track, vc_q=vc_queues)

        vc.play(source, after=after_callback)
        await ctx.send(f"🎵 Now playing: {title}")
        print(f"Started playback: {title}\n")

    else:
        # Queue has ended
        print("Queue is empty, disconnecting...")
        if guild_id in vc_queues:
            del vc_queues[guild_id]
        if guild_id in curr_track:
            del curr_track[guild_id]
        # Checking if bot is connected
        if vc and vc.is_connected():
            await vc.disconnect()
        await ctx.send("👋 Queue ended, leaving voice channel.")


def after_playing(err, ctx, bot, curr_track, vc_q):
    if err:
        print(f"⛔ Playback error: {err}")
    else:
        vc = ctx.voice_client
        if vc and vc.is_connected():
            bot.loop.create_task(play_next(ctx, vc_queues=vc_q, bot=bot, curr_track=curr_track))