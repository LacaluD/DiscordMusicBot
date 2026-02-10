"""Entry point"""

import asyncio
import logging
import sys

import discord
from discord.ext import commands

from src.bot.bot_main import DiscordBot
from src.utils.constants import BOT_TOKEN, PYTHON_VERSION, OS_VERSION
from src.utils.logger import MainLogger
from src.utils.utils import Helpers

from version import __version__, __commit__, __build__


async def main():
    """Init point for Bot"""
    intents = discord.Intents.default()
    intents.message_content = True
    intents.voice_states = True
    bot = commands.Bot(command_prefix="!", intents=intents)

    logging.basicConfig(level=logging.INFO)

    # Registering Cog
    await bot.add_cog(DiscordBot(bot, helpers, main_logger))

    try:
        # Starting Bot
        await bot.start(BOT_TOKEN)
    finally:
        for vc in [vc for vc in bot.voice_clients]:
            await vc.disconnect()

if __name__ == "__main__":
    try:
        main_logger = MainLogger()
        log = main_logger.init_logger()

        # Init Helpers class
        helpers = Helpers(log=log, m_logger=main_logger)

        # log what version and build is currently running
        log.info(
            f"Starting bot {__version__} (build {__build__}, commit {__commit__})")

        log.info(
            f"Python: {PYTHON_VERSION} OS: {OS_VERSION}\n")

        # Load Opus
        helpers.load_opus()

        # Check if cache dir is writable
        if not helpers.chechk_cache_dir_writable():
            sys.exit(1)

        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("Recieved Ctrl+C Shuting Down!")

    # finally:
    #     pass