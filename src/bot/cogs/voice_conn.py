"""Voice connection commands for joining and leaving channels."""

from __future__ import annotations
from typing import TYPE_CHECKING, cast

import discord
from discord.ext import commands
from discord import app_commands

from loguru import logger

from src.utils.checks import (
    slash_check_guild_only,
    slash_check_user_in_voice,
    slash_check_user_same_channel_as_bot,
)
from src.utils.constants import CENTR_MESSAGES

if TYPE_CHECKING:
    from src.bot.bot_utils import BotUtils


class VoiceCog(commands.Cog):
    """Cog with commands for managing bot voice presence."""

    def __init__(self, bot: commands.Bot, bot_utils: BotUtils):
        """Initialize voice cog dependencies."""
        self.bot = bot
        self.bot_utils = bot_utils
        self.logger = logger

    @app_commands.command(name="leave", description="Bot leaves the channel")
    @app_commands.check(slash_check_guild_only)
    @app_commands.check(slash_check_user_in_voice)
    @app_commands.check(slash_check_user_same_channel_as_bot)
    async def leave(self, interaction: discord.Interaction) -> None:
        """Disconnect the bot from voice and clean guild playback state."""
        guild = cast(discord.Guild, interaction.guild)
        guild_id = guild.id
        if guild.voice_client:
            await guild.voice_client.disconnect(force=True)
            # clearing queue
            await self.bot_utils.cleanup_guild_state(
                guild_id=guild_id, clear_queue=True, clear_track=True
            )
            await interaction.response.send_message("Left the voice channel.")
        else:
            await interaction.response.send_message(CENTR_MESSAGES["not_in_voice_ch"])


async def setup(bot: commands.Bot, bot_utils: BotUtils) -> None:
    """Register the voice cog on bot startup."""
    await bot.add_cog(VoiceCog(bot, bot_utils))
