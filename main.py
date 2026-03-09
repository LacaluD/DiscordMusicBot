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
    # voice_state can spam 4017 connection logs; only show warnings+ to keep console readable
    logging.getLogger('discord.voice_state').setLevel(logging.WARNING)

    # gracefully handle unexpected exceptions on the loop (voice errors in particular)
    def _handle_loop_exc(loop, context):
        # context may contain 'exception' or 'message'
        exc = context.get('exception')
        if isinstance(exc, discord.errors.ConnectionClosed) and getattr(exc, 'code', None) == 4017:
            # schedule a reconnect attempt for each voice client
            async def _reconnect_all():
                main_logger.logger.warning("Detected voice websocket 4017; reconnecting voice clients")
                for vc in list(bot.voice_clients):
                    try:
                        await vc.disconnect(force=True)
                        # reconnect only if the user is still in the channel
                        if vc.channel and vc.channel.guild:
                            await vc.channel.connect()
                    except Exception as e:  # noqa: F841
                        main_logger.logger.debug(f"reconnect attempt failed: {e}")
            asyncio.create_task(_reconnect_all())
        else:
            # fallback to default handler so other errors are reported normally
            loop.default_exception_handler(context)

    # set exception handler on the currently running loop instead of accessing bot.loop,
    # newer discord.py versions prohibit bot.loop property usage
    loop = asyncio.get_running_loop()
    loop.set_exception_handler(_handle_loop_exc)

    # Registering Cog
    await bot.add_cog(DiscordBot(bot, helpers, main_logger))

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
            break

        except BaseException as e:
            # Check if this is a 4017 voice error in any form
            is_voice_4017 = False
            error_msg = str(e)
            error_type = type(e).__name__
            
            # Direct check for ConnectionClosed with code 4017
            if error_type == 'ConnectionClosed' and hasattr(e, 'code'):
                if e.code == 4017:
                    is_voice_4017 = True
            
            # Check error message for 4017
            if '4017' in error_msg:
                is_voice_4017 = True
            
            if is_voice_4017:
                log.warning(f"Voice websocket 4017 detected (attempt {restart_count}); restarting in 2s…")
                import time
                time.sleep(2)
                continue
            else:
                # Not a 4017, print full error and exit
                log.error(f"Fatal error: {error_type}: {error_msg}", exc_info=True)
                sys.exit(1)