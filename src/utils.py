"""Side module contains all helping funcs"""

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


async def play_next(ctx, vc_queues, bot, curr_track:dict):
    guild_id = ctx.guild.id
    vc = ctx.voice_client

    if guild_id in vc_queues and vc_queues[guild_id]:
        source, title = vc_queues[guild_id].popleft()
        curr_track[guild_id] = (source, title)  # saving current track
        vc.play(source, after=lambda e: after_playing(err=e, ctx=ctx, bot=bot, curr_track=curr_track, vc_q=vc_queues))
        await ctx.send(f"🎵 Now playing: {title}")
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

def after_playing(err, ctx, bot, curr_track, vc_q):
    if err:
        print(f"⛔ Playback error: {err}")
    else:
        vc = ctx.voice_client
        if vc and vc.is_connected():
            bot.loop.create_task(play_next(ctx, vc_queues=vc_q, bot=bot, curr_track=curr_track))