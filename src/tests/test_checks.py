import asyncio
from types import SimpleNamespace

import pytest
from discord import app_commands

from src.utils import checks


class FakeMember:
    def __init__(self, voice):
        self.voice = voice


def _run(coro):
    return asyncio.run(coro)


def test_slash_check_guild_only_success():
    interaction = SimpleNamespace(guild=object())

    assert _run(checks.slash_check_guild_only(interaction)) is True


def test_slash_check_guild_only_failure_without_guild():
    interaction = SimpleNamespace(guild=None)

    with pytest.raises(app_commands.CheckFailure):
        _run(checks.slash_check_guild_only(interaction))


def test_slash_check_guild_only_edge_truthy_guild_object():
    interaction = SimpleNamespace(guild=SimpleNamespace(id=123))

    assert _run(checks.slash_check_guild_only(interaction)) is True


def test_slash_check_user_in_voice_success(mocker):
    mocker.patch("src.utils.checks.discord.Member", FakeMember)
    interaction = SimpleNamespace(
        user=FakeMember(voice=SimpleNamespace(channel=SimpleNamespace(id=1)))
    )

    assert _run(checks.slash_check_user_in_voice(interaction)) is True


def test_slash_check_user_in_voice_failure_non_member(mocker):
    mocker.patch("src.utils.checks.discord.Member", FakeMember)
    interaction = SimpleNamespace(user=object())

    with pytest.raises(app_commands.CheckFailure):
        _run(checks.slash_check_user_in_voice(interaction))


def test_slash_check_user_in_voice_edge_missing_channel(mocker):
    mocker.patch("src.utils.checks.discord.Member", FakeMember)
    interaction = SimpleNamespace(user=FakeMember(
        voice=SimpleNamespace(channel=None)))

    with pytest.raises(app_commands.CheckFailure):
        _run(checks.slash_check_user_in_voice(interaction))


def test_slash_check_user_same_channel_as_bot_success_when_matching(mocker):
    mocker.patch("src.utils.checks.discord.Member", FakeMember)
    shared_channel = SimpleNamespace(id=10)
    interaction = SimpleNamespace(
        guild=SimpleNamespace(
            voice_client=SimpleNamespace(channel=shared_channel)),
        user=FakeMember(voice=SimpleNamespace(channel=shared_channel)),
    )

    assert _run(checks.slash_check_user_same_channel_as_bot(
        interaction)) is True


def test_slash_check_user_same_channel_as_bot_failure_without_guild(mocker):
    mocker.patch("src.utils.checks.discord.Member", FakeMember)
    interaction = SimpleNamespace(guild=None, user=FakeMember(voice=None))

    with pytest.raises(app_commands.CheckFailure):
        _run(checks.slash_check_user_same_channel_as_bot(interaction))


def test_slash_check_user_same_channel_as_bot_edge_user_not_in_same_channel(mocker):
    mocker.patch("src.utils.checks.discord.Member", FakeMember)
    interaction = SimpleNamespace(
        guild=SimpleNamespace(voice_client=SimpleNamespace(
            channel=SimpleNamespace(id=1))),
        user=FakeMember(voice=SimpleNamespace(channel=SimpleNamespace(id=2))),
    )

    with pytest.raises(app_commands.CheckFailure):
        _run(checks.slash_check_user_same_channel_as_bot(interaction))


def test_slash_check_user_same_channel_as_bot_failure_when_user_not_in_voice(mocker):
    mocker.patch("src.utils.checks.discord.Member", FakeMember)
    interaction = SimpleNamespace(
        guild=SimpleNamespace(voice_client=SimpleNamespace(
            channel=SimpleNamespace(id=1))),
        user=FakeMember(voice=None),
    )

    with pytest.raises(app_commands.CheckFailure):
        _run(checks.slash_check_user_same_channel_as_bot(interaction))
