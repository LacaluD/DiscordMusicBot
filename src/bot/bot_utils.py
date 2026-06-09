"""Utilities for cross-cog guild state cleanup and message management."""

import discord
from collections.abc import MutableMapping
from typing import Any

from loguru import logger


class BotUtils:
    """Container for helper operations shared between cogs."""

    def __init__(
        self,
        now_playing_messages: MutableMapping[int, list[discord.Message]],
        vc_queues: MutableMapping[int, Any],
        current_track: MutableMapping[int, dict[str, Any]],
    ) -> None:
        """Store references to shared bot state collections."""
        self.logger = logger

        self.now_playing_messages = now_playing_messages
        self.vc_queues = vc_queues
        self.current_track = current_track

    async def cleanup_guild_state(
        self,
        guild_id: int,
        clear_queue: bool = False,
        clear_track: bool = False,
    ) -> None:
        """Delete now-playing messages and optionally clear queue and current track."""
        if guild_id not in self.now_playing_messages:
            return
        for message in self.now_playing_messages[guild_id]:
            try:
                await message.delete()
            except discord.NotFound:
                pass
            except discord.HTTPException as e:
                self.logger.debug(f"Failed to delete message: {e}")
        self.now_playing_messages[guild_id].clear()

        if clear_queue and guild_id in self.vc_queues:
            self.vc_queues[guild_id].clear()

        if clear_track and guild_id in self.current_track:
            del self.current_track[guild_id]
