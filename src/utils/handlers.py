"""Queue handling helpers for slash commands in the music cog."""

from collections.abc import Awaitable
from typing import Dict, Any, Union, Callable

import discord
from discord.ext import commands
from discord import VoiceChannel, VoiceClient

from loguru import logger

from src.utils.constants import YDL_SOLO, MAX_QUEUE, YDL_PLAYLISTS
from src.utils.logger import log_exception_short


async def if_single_track_slash(
    interaction: discord.Interaction,
    guild_id: int,
    bot: commands.Bot,
    current_track: Dict[int, Dict[str, Any]],
    vc_queues: Dict[int, Any],
    vc: VoiceClient,
    url: str,
    extract_info_with_retry: Callable[..., Awaitable[Dict[str, Any] | None]],
    play_next_slash: Callable[..., Awaitable[None]],
) -> None:
    """Handle queueing and optional immediate playback for a single track URL."""
    # It's a single track
    await interaction.followup.send("🔄 Loading track...")
    info = await extract_info_with_retry(
        YDL_SOLO,
        url,
    )
    if not isinstance(info, dict):
        await interaction.followup.send(
            "⚠️ Could not load track metadata. The source may be temporarily unavailable."
        )
        return

    title = info.get("title", "Unknown")
    webpage_url = info.get("webpage_url", url)

    # Check queue limit
    if len(vc_queues[guild_id]) >= MAX_QUEUE:
        await interaction.followup.send("⚠️ Queue is full! Max 10 tracks.")
        return

    # Store webpage URL, title and duration for queue stats.
    vc_queues[guild_id].append((webpage_url, title, "single", info.get("duration")))

    current_track[guild_id] = {}
    try:
        if not vc.is_playing():
            await play_next_slash(
                guild_id=guild_id,
                channel_id=interaction.channel_id,
                vc_queues=vc_queues,
                bot=bot,
                curr_track=current_track,
            )
        else:
            await interaction.followup.send(f"✅ Added to queue: {title}")
    except discord.errors.ClientException:
        await interaction.followup.send("⚠️ Already playing audio.")
        return


async def if_playlist_slash(
    interaction: discord.Interaction,
    vc: VoiceClient,
    bot: commands.Bot,
    current_track: Dict[int, Dict[str, Any]],
    vc_queues: Dict[int, Any],
    guild_id: int,
    url: str,
    extract_info_with_retry: Callable[..., Awaitable[Dict[str, Any] | None]],
    play_next_slash: Callable[..., Awaitable[None]],
) -> None:
    """Handle playlist expansion, queue insertion, and playback bootstrap."""
    # It's a playlist - get full info with YDL_PLAYLISTS
    await interaction.followup.send("🔄 Loading playlist...")
    info = await extract_info_with_retry(
        YDL_PLAYLISTS,
        url,
    )
    if not isinstance(info, dict):
        await interaction.followup.send(
            "⚠️ Could not load playlist metadata. Please try again shortly."
        )
        return

    entries = [e for e in info.get("entries", []) if e]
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
            entry_title = entry.get("title", "Unknown")
            # Get webpage_url for later extraction
            entry_webpage_url = entry.get("webpage_url") or entry.get("url")
            entry_id = entry.get("id")

            # Construct proper URL if needed
            if not entry_webpage_url and entry_id:
                if "youtube" in url:
                    entry_webpage_url = f"https://www.youtube.com/watch?v={entry_id}"
                elif "soundcloud" in url:
                    entry_webpage_url = entry.get("url", entry_id)

            if not entry_webpage_url:
                logger.warning(f"Skipping track without URL: {entry_title}")
                continue

            print(f"Adding to queue: {entry_title} - {entry_webpage_url}")

            # Store webpage URL, title and known duration from playlist metadata.
            vc_queues[guild_id].append(
                (entry_webpage_url, entry_title, "playlist", entry.get("duration"))
            )
            added_count += 1

        except Exception as e:
            # print(f"Error adding track: {e}")
            log_exception_short(e, level="error", limit=1)
            continue

    # Send appropriate message
    if added_count > 0:
        if total_tracks > tracks_to_add:
            await interaction.followup.send(
                f"✅ Added {added_count} tracks from playlist "
                f"(limited to {MAX_QUEUE} max). {total_tracks - added_count} tracks were skipped."
            )
        else:
            await interaction.followup.send(
                f"✅ Added {added_count} tracks from playlist to queue."
            )

        # Start playing if not already playing
        if not vc.is_playing():
            await play_next_slash(
                guild_id=guild_id,
                channel_id=interaction.channel_id,
                vc_queues=vc_queues,
                bot=bot,
                curr_track=current_track,
            )
    else:
        await interaction.followup.send("⛔ Failed to add tracks from playlist.")
