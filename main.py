"""Entry point"""

import asyncio
import logging
import sys

import discord
from discord import app_commands
from discord.ext import commands

from src.bot.bot_main import DiscordBot
from src.utils.constants import BOT_TOKEN, PYTHON_VERSION, OS_VERSION
from src.utils.logger import MainLogger
from src.utils.utils import Helpers, create_loop_exception_handler, handle_restart_exception

from version import __version__, __commit__, __build__


async def main() -> None:
    """Init point for Bot"""
    intents = discord.Intents.default()
    intents.message_content = True
    intents.voice_states = True
    bot = commands.Bot(command_prefix=commands.when_mentioned, intents=intents)
    discord_bot = DiscordBot(bot, helpers, main_logger)

    logging.basicConfig(level=logging.INFO)
    # voice_state can spam 4017 connection logs; only show warnings+ to keep console readable
    logging.getLogger('discord.voice_state').setLevel(logging.WARNING)

    # gracefully handle unexpected exceptions on the loop (voice errors in particular)
    _handle_loop_exc = create_loop_exception_handler(bot, main_logger)

    # set exception handler on the currently running loop instead of accessing bot.loop,
    # newer discord.py versions prohibit bot.loop property usage
    loop = asyncio.get_running_loop()
    loop.set_exception_handler(_handle_loop_exc)

    # Register app commands once; they are re-synced in on_ready.
    app_command_handlers = [
        discord_bot.leave, discord_bot.play, discord_bot.skip,
        discord_bot.queue, discord_bot.pause, discord_bot.resume,
        discord_bot.clearq, discord_bot.now, discord_bot.random_member_in_voice,
        discord_bot.separate_by_teams
    ]
    for cmd in app_command_handlers:
        cmd.binding = discord_bot
        bot.tree.add_command(cmd, override=True)

    @bot.event
    async def on_ready() -> None:
        synced = await bot.tree.sync()
        main_logger.logger.info(f"Synced {len(synced)} global commands")

        # Remove guild-scoped overrides so command list doesn't duplicate globals.
        for guild in bot.guilds:
            bot.tree.clear_commands(guild=guild)
            guild_synced = await bot.tree.sync(guild=guild)
            main_logger.logger.info(
                f"Cleared guild-scoped commands for {guild.id} ({len(guild_synced)} remaining)")

        # Logging sucessfull logging in
        main_logger.logger.success(
            f"Successfully Logged in as {bot.user}")

    @bot.event
    async def on_voice_state_update(member: discord.Member, before: discord.VoiceState, after: discord.VoiceState) -> None:
        if member == bot.user and before.channel and not after.channel:
            guild_id = before.channel.guild.id
            if guild_id in discord_bot.vc_queues:
                del discord_bot.vc_queues[guild_id]

    @bot.tree.error
    async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        if isinstance(error, app_commands.CheckFailure):
            message = str(error) or "⚠️ You cannot use this command right now."
            if interaction.response.is_done():
                await interaction.followup.send(message, ephemeral=True)
            else:
                await interaction.response.send_message(message, ephemeral=True)
            return

        if isinstance(error, app_commands.CommandSignatureMismatch):
            main_logger.log_exception_short(
                error,
                prefix="Command signature mismatch detected; re-syncing command tree",
                level="warning",
                limit=2,
            )
            if interaction.guild is not None:
                bot.tree.clear_commands(guild=interaction.guild)
                guild_synced = await bot.tree.sync(guild=interaction.guild)
                main_logger.logger.info(
                    f"Cleared guild-scoped commands for {interaction.guild.id} after signature mismatch ({len(guild_synced)} remaining)")

            synced = await bot.tree.sync()
            main_logger.logger.info(
                f"Re-synced {len(synced)} global commands after signature mismatch")

            retry_message = "⚠️ Commands were out of sync and have been refreshed. Please retry this command in a few seconds."
            if interaction.response.is_done():
                await interaction.followup.send(retry_message, ephemeral=True)
            else:
                await interaction.response.send_message(retry_message, ephemeral=True)
            return

        main_logger.log_exception_short(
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

    # Registering Bot instance
    # discord_bot = DiscordBot(bot, helpers, main_logger)

    try:
        # Starting Bot
        await bot.start(BOT_TOKEN)
    finally:
        for vc in [vc for vc in bot.voice_clients]:
            await vc.disconnect()

if __name__ == "__main__":
    main_logger = MainLogger()
    log = main_logger.init_logger()

    # Init Helpers class
    helpers = Helpers(log=log, m_logger=main_logger)

    # log what version and build is currently running
    log.info(
        f"Starting bot {__version__} (build {__build__}, commit {__commit__})")

    log.info(
        f"Python: {PYTHON_VERSION} OS: {OS_VERSION}\n")

    # Check all system dependencies (ffmpeg, opus, etc.)
    helpers.check_system_dependencies()

    # Load Opus
    helpers.load_opus()

    # Check if cache dir is writable
    if not helpers.chechk_cache_dir_writable():
        sys.exit(1)

    # run the async entrypoint; restart on voice 4017 error
    restart_count = 0
    max_restarts = 10
    while restart_count < max_restarts:
        restart_count += 1
        if restart_count > 1:
            log.info(f"Bot restart attempt #{restart_count}")
        try:
            asyncio.run(main())
            break  # normal exit

        except KeyboardInterrupt:
            log.info("Shutting Down! Recieved Ctrl+C!")
            break

        except BaseException as e:
            if handle_restart_exception(e, log, restart_count):
                continue
            else:
                sys.exit(1)
