import asyncio

from src.bot.bot_utils import BotUtils


class FakeNotFound(Exception):
    pass


class FakeHTTPException(Exception):
    pass


def _run(coro):
    return asyncio.run(coro)


def test_cleanup_guild_state_success_clears_messages_queue_and_track():
    class Msg:
        async def delete(self):
            return None

    msg = Msg()
    now_playing = {1: [msg]}
    queues = {1: ["a"]}
    tracks = {1: {"title": "x"}}
    helper = BotUtils(now_playing, queues, tracks)

    _run(helper.cleanup_guild_state(guild_id=1, clear_queue=True, clear_track=True))

    assert now_playing[1] == [] and queues[1] == [] and 1 not in tracks


def test_cleanup_guild_state_failure_http_exception_is_logged(mocker):
    mocker.patch("src.bot.bot_utils.discord.NotFound", FakeNotFound)
    mocker.patch("src.bot.bot_utils.discord.HTTPException", FakeHTTPException)

    class Msg:
        async def delete(self):
            raise FakeHTTPException("http")

    debug_log = mocker.patch("src.bot.bot_utils.logger.debug")

    now_playing = {1: [Msg()]}
    helper = BotUtils(now_playing, {1: []}, {})
    _run(helper.cleanup_guild_state(guild_id=1))

    assert debug_log.call_count == 1


def test_cleanup_guild_state_edge_missing_guild_is_noop():
    now_playing = {}
    helper = BotUtils(now_playing, {}, {})

    _run(helper.cleanup_guild_state(
        guild_id=999, clear_queue=True, clear_track=True))

    assert now_playing == {}


def test_cleanup_guild_state_edge_notfound_exception_is_ignored(mocker):
    mocker.patch("src.bot.bot_utils.discord.NotFound", FakeNotFound)

    class Msg:
        async def delete(self):
            raise FakeNotFound("gone")

    helper = BotUtils({1: [Msg()]}, {1: []}, {})
    _run(helper.cleanup_guild_state(guild_id=1))

    assert helper.now_playing_messages[1] == []
