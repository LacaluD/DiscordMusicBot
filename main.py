"""Entry point"""

import logging
import asyncio
import discord
from discord.ext import commands

from src.bot.bot_main import DiscordBot
from src.logger import MainLogger

from src.constants import BOT_TOKEN


async def main():
    """Init point for Bot"""
    intents = discord.Intents.default()
    intents.message_content = True
    intents.voice_states = True
    bot = commands.Bot(command_prefix="!", intents=intents)

    logging.basicConfig(level=logging.INFO)

    # Registering Cog
    await bot.add_cog(DiscordBot(bot))

    try:
        # Starting Bot
        await bot.start(BOT_TOKEN)
    finally:
        for vc in [vc for vc in bot.voice_clients]:
            await vc.disconnect()

if __name__ == "__main__":
    try:
        # Initializing logger
        main_logger = MainLogger(log=None)
        log = main_logger.init_logger()
        main_logger.log = log

        asyncio.run(main())
    except KeyboardInterrupt:
        print("Bot stopped manually!")

    # finally:
    #     pass