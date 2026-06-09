"""Slash-command checks used by music and utility cogs."""

import discord
from discord import app_commands

from src.utils.constants import CENTR_MESSAGES


async def slash_check_guild_only(interaction: discord.Interaction) -> bool:
    """Allow command execution only inside a guild (server)."""
    if interaction.guild is None:
        raise app_commands.CheckFailure(CENTR_MESSAGES["only_on_server"])
    return True


async def slash_check_user_in_voice(interaction: discord.Interaction) -> bool:
    """Require the user to be connected to a voice channel."""
    member = interaction.user if isinstance(interaction.user, discord.Member) else None
    if member is None or member.voice is None or member.voice.channel is None:
        raise app_commands.CheckFailure("⚠️ You need to be in a voice channel!")
    return True


async def slash_check_user_same_channel_as_bot(
    interaction: discord.Interaction,
) -> bool:
    """If bot is in voice, require user to be in the same voice channel."""
    if interaction.guild is None:
        raise app_commands.CheckFailure(CENTR_MESSAGES["only_on_server"])

    member = interaction.user if isinstance(interaction.user, discord.Member) else None
    if member is None or member.voice is None or member.voice.channel is None:
        raise app_commands.CheckFailure("⚠️ You need to be in a voice channel!")

    vc = interaction.guild.voice_client
    if vc is not None and vc.channel is not None and member.voice.channel != vc.channel:
        raise app_commands.CheckFailure(
            "⚠️ You must be in the same voice channel as the bot!"
        )

    return True
