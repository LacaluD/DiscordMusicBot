"""Application entrypoint for running the Discord music bot."""

from __future__ import annotations
from typing import TYPE_CHECKING

import asyncio
import logging
import sys

import discord
from discord import app_commands
from discord.ext import commands

if TYPE_CHECKING:
    from loguru import Logger

from src.utils.utils import Helpers
from src.utils.settings import settings
from src.bot.bot_state import BotState
from src.bot.bot_utils import BotUtils
from src.bot.cogs.voice_conn import VoiceCog
from src.bot.cogs.music import MusicCog
from src.utils.constants import PYTHON_VERSION, OS_VERSION
from src.utils.logger import MainLogger, log_exception_short
from src.bot.bot_runner import create_loop_exception_handler, handle_restart_exception
from src.utils.dependencies import (
    check_system_dependencies,
    check_cache_dir_writable,
    load_opus,
)

from version import __version__, __commit__, __build__


async def main(logger: Logger, helpers: Helpers) -> None:
    """Create and run the bot instance with all cogs and event handlers."""
    intents = discord.Intents.default()
    intents.message_content = True
    intents.voice_states = True
    bot = commands.Bot(command_prefix=commands.when_mentioned, intents=intents)
    bot_state = BotState()
    bot_utils = BotUtils(
        now_playing_messages=bot_state.now_playing_messages,
        vc_queues=bot_state.vc_queues,
        current_track=bot_state.current_track,
    )

    logging.basicConfig(level=logging.INFO)
    # voice_state can spam 4017 connection logs; only show warnings+ to keep console readable
    logging.getLogger("discord.voice_state").setLevel(logging.WARNING)

    # gracefully handle unexpected exceptions on the loop (voice errors in particular)
    _handle_loop_exc = create_loop_exception_handler(bot)

    # set exception handler on the currently running loop instead of accessing bot.loop,
    # newer discord.py versions prohibit bot.loop property usage
    loop = asyncio.get_running_loop()
    loop.set_exception_handler(_handle_loop_exc)

    @bot.event
    async def on_ready() -> None:
        """Synchronize slash commands and log startup metadata."""
        synced = await bot.tree.sync()
        logger.info(f"Synced {len(synced)} global commands")

        # Remove guild-scoped overrides so command list doesn't duplicate globals.
        for guild in bot.guilds:
            bot.tree.clear_commands(guild=guild)
            guild_synced = await bot.tree.sync(guild=guild)
            logger.info(
                f"Cleared guild-scoped commands for {guild.id} ({len(guild_synced)} remaining)"
            )

        logger.info("Slash commands setup complete")

        # Logging sucessfull logging in
        logger.success(f"Successfully Logged in as {bot.user}")

    @bot.event
    async def on_voice_state_update(
        member: discord.Member, before: discord.VoiceState, after: discord.VoiceState
    ) -> None:
        """Clear per-guild queue state when the bot disconnects from voice."""
        if member == bot.user and before.channel and not after.channel:
            guild_id = before.channel.guild.id
            if guild_id in bot_state.vc_queues:
                del bot_state.vc_queues[guild_id]

    @bot.tree.error
    async def on_app_command_error(
        interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        """Handle slash command errors and return user-friendly responses."""
        if isinstance(error, app_commands.CheckFailure):
            message = str(error) or "⚠️ You cannot use this command right now."
            if interaction.response.is_done():
                await interaction.followup.send(message, ephemeral=True)
            else:
                await interaction.response.send_message(message, ephemeral=True)
            return

        if isinstance(error, app_commands.CommandSignatureMismatch):
            log_exception_short(
                error,
                prefix="Command signature mismatch detected; re-syncing command tree",
                level="warning",
                limit=2,
            )
            if interaction.guild is not None:
                bot.tree.clear_commands(guild=interaction.guild)
                guild_synced = await bot.tree.sync(guild=interaction.guild)
                logger.info(
                    f"Cleared guild-scoped commands for {interaction.guild.id} after signature mismatch ({len(guild_synced)} remaining)"
                )

            synced = await bot.tree.sync()
            logger.info(
                f"Re-synced {len(synced)} global commands after signature mismatch"
            )

            retry_message = "⚠️ Commands were out of sync and have been refreshed. Please retry this command in a few seconds."
            if interaction.response.is_done():
                await interaction.followup.send(retry_message, ephemeral=True)
            else:
                await interaction.response.send_message(retry_message, ephemeral=True)
            return

        log_exception_short(
            error,
            prefix="Unhandled app command error",
            level="error",
            limit=2,
        )
        fallback_message = "⛔ Unexpected command error. Please try again."
        if interaction.response.is_done():
            await interaction.followup.send(fallback_message, ephemeral=True)
        else:
            await interaction.response.send_message(fallback_message, ephemeral=True)

    try:
        # Starting Bot and registering all Cogs
        async with bot:
            await bot.add_cog(VoiceCog(bot, bot_utils))
            await bot.load_extension("src.bot.cogs.fun")
            await bot.add_cog(MusicCog(bot, bot_utils, bot_state, helpers))
            await bot.start(settings.BOT_TOKEN)
    finally:
        for vc in [vc for vc in bot.voice_clients]:
            await vc.disconnect(force=True)


if __name__ == "__main__":
    # Init neccessesary classes
    logger = MainLogger().init_logger()
    helpers = Helpers()

    # log what version and build is currently running
    logger.info(f"Starting bot {__version__} (build {__build__}, commit {__commit__})")

    logger.info(f"Python: {PYTHON_VERSION} OS: {OS_VERSION}\n")

    # Check all system dependencies (ffmpeg, opus, etc.)
    check_system_dependencies()

    # Load Opus
    load_opus()

    # Check if cache dir is writable
    if not check_cache_dir_writable():
        sys.exit(1)

    # run the async entrypoint; restart on voice 4017 error
    restart_count = 0
    max_restarts = 10
    while restart_count < max_restarts:
        restart_count += 1
        if restart_count > 1:
            logger.info(f"Bot restart attempt #{restart_count}")
        try:
            asyncio.run(main(logger=logger, helpers=helpers))
            break  # normal exit

        except KeyboardInterrupt:
            logger.info("Shutting Down! Recieved Ctrl+C!")
            break

        except BaseException as e:
            if handle_restart_exception(e, restart_count):
                continue
            else:
                sys.exit(1)
