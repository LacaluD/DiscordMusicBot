"""Helpers for loop-level exception handling and restart decisions."""

import asyncio
import time
from typing import Dict, Any, Callable, cast

import discord
from discord.ext import commands

from loguru import logger


def create_loop_exception_handler(
    bot: commands.Bot,
) -> Callable[[asyncio.AbstractEventLoop, Dict[str, Any]], None]:
    """Create an asyncio loop exception handler for recoverable voice errors."""

    def _handle_loop_exc(
        loop: asyncio.AbstractEventLoop, context: Dict[str, Any]
    ) -> None:
        """Reconnect voice clients after known transient loop-level failures."""
        # context may contain 'exception' or 'message'
        exc = context.get("exception")
        if (
            isinstance(exc, discord.errors.ConnectionClosed)
            and getattr(exc, "code", None) == 4017
        ):
            # schedule a reconnect attempt for each voice client
            async def _reconnect_all() -> None:
                """Reconnect every active voice client after a 4017 disconnect."""
                logger.warning(
                    "Detected voice websocket 4017; reconnecting voice clients"
                )
                for vc in list(bot.voice_clients):
                    try:
                        await vc.disconnect(force=True)
                        # reconnect only if the user is still in the channel
                        channel = cast(discord.abc.Connectable | None, vc.channel)
                        if channel is not None:
                            await channel.connect()
                    except Exception as e:  # noqa: F841
                        logger.debug(f"reconnect attempt failed: {e}")

            asyncio.create_task(_reconnect_all())
        else:
            # fallback to default handler so other errors are reported normally
            loop.default_exception_handler(context)

    return _handle_loop_exc


def handle_restart_exception(e: BaseException, restart_count: int) -> bool:
    """Handle restart-loop exceptions and return whether a restart should occur."""
    is_voice_4017 = False
    error_msg = str(e)
    error_type = type(e).__name__

    # Direct check for ConnectionClosed with code 4017
    if error_type == "ConnectionClosed" and hasattr(e, "code"):
        if e.code == 4017:
            is_voice_4017 = True

    # Check error message for 4017
    if "4017" in error_msg:
        is_voice_4017 = True

    if is_voice_4017:
        logger.warning(
            f"Voice websocket 4017 detected (attempt {restart_count}); restarting in 2s…"
        )
        time.sleep(2)
        return True
    else:
        logger.error(f"Fatal error: {error_type}: {error_msg}", exc_info=True)
        return False
