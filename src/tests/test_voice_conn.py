import asyncio
from types import SimpleNamespace

import pytest

from src.bot.cogs.voice_conn import VoiceCog, setup


def _run(coro):
    return asyncio.run(coro)


def test_leave_success_disconnects_and_cleans_state(mocker):
    bot_utils = SimpleNamespace(cleanup_guild_state=mocker.AsyncMock())
    voice_client = SimpleNamespace(disconnect=mocker.AsyncMock())
    response = SimpleNamespace(send_message=mocker.AsyncMock())
    guild = SimpleNamespace(id=1, voice_client=voice_client)
    interaction = SimpleNamespace(guild=guild, response=response)
    cog = VoiceCog(SimpleNamespace(), bot_utils)

    _run(cog.leave.callback(cog, interaction))

    assert voice_client.disconnect.await_count == 1


def test_leave_failure_when_bot_not_in_voice(mocker):
    bot_utils = SimpleNamespace(cleanup_guild_state=mocker.AsyncMock())
    response = SimpleNamespace(send_message=mocker.AsyncMock())
    guild = SimpleNamespace(id=1, voice_client=None)
    interaction = SimpleNamespace(guild=guild, response=response)
    cog = VoiceCog(SimpleNamespace(), bot_utils)

    _run(cog.leave.callback(cog, interaction))

    assert response.send_message.await_count == 1


def test_leave_edge_calls_cleanup_with_expected_flags(mocker):
    cleanup = mocker.AsyncMock()
    bot_utils = SimpleNamespace(cleanup_guild_state=cleanup)
    voice_client = SimpleNamespace(disconnect=mocker.AsyncMock())
    response = SimpleNamespace(send_message=mocker.AsyncMock())
    guild = SimpleNamespace(id=77, voice_client=voice_client)
    interaction = SimpleNamespace(guild=guild, response=response)
    cog = VoiceCog(SimpleNamespace(), bot_utils)

    _run(cog.leave.callback(cog, interaction))

    assert cleanup.await_args.kwargs == {
        "guild_id": 77,
        "clear_queue": True,
        "clear_track": True,
    }


def test_setup_success_adds_voice_cog(mocker):
    add_cog = mocker.AsyncMock()
    bot = SimpleNamespace(add_cog=add_cog)
    bot_utils = SimpleNamespace()

    _run(setup(bot, bot_utils))

    assert add_cog.await_count == 1


def test_setup_failure_bubbles_up_add_cog_error(mocker):
    add_cog = mocker.AsyncMock(side_effect=RuntimeError("no add"))
    bot = SimpleNamespace(add_cog=add_cog)

    with pytest.raises(RuntimeError):
        _run(setup(bot, SimpleNamespace()))


def test_setup_edge_passes_voicecog_instance(mocker):
    add_cog = mocker.AsyncMock()
    bot = SimpleNamespace(add_cog=add_cog)
    bot_utils = SimpleNamespace()

    _run(setup(bot, bot_utils))

    assert isinstance(add_cog.await_args.args[0], VoiceCog)
