import asyncio
from collections import deque
from types import SimpleNamespace

import pytest

from src.utils.utils import Helpers


def _run(coro):
    return asyncio.run(coro)


def test_format_time_success_minutes_seconds():
    helper = Helpers()

    assert helper.format_time(125) == "2:05"


def test_format_time_failure_like_zero_returns_default():
    helper = Helpers()

    assert helper.format_time(0) == "0:00"


def test_format_time_edge_fractional_seconds_truncated():
    helper = Helpers()

    assert helper.format_time(9.8) == "0:09"


def test_extract_info_with_retry_success_first_attempt(mocker):
    helper = Helpers()
    mocker.patch("src.utils.utils.asyncio.to_thread", mocker.AsyncMock(return_value={"x": 1}))

    result = _run(helper.extract_info_with_retry(SimpleNamespace(extract_info=lambda *_: None), "u", max_attempts=3))

    assert result == {"x": 1}


def test_extract_info_with_retry_failure_then_success(mocker):
    helper = Helpers()
    sleep = mocker.patch("src.utils.utils.asyncio.sleep", mocker.AsyncMock())
    to_thread = mocker.AsyncMock(side_effect=[RuntimeError("boom"), {"ok": True}])
    mocker.patch("src.utils.utils.asyncio.to_thread", to_thread)

    result = _run(helper.extract_info_with_retry(SimpleNamespace(extract_info=lambda *_: None), "u", max_attempts=3))

    assert result == {"ok": True} and sleep.await_count == 1


def test_extract_info_with_retry_edge_invalid_payload_returns_none(mocker):
    helper = Helpers()
    mocker.patch("src.utils.utils.asyncio.to_thread", mocker.AsyncMock(return_value=[]))
    mocker.patch("src.utils.utils.asyncio.sleep", mocker.AsyncMock())

    result = _run(helper.extract_info_with_retry(SimpleNamespace(extract_info=lambda *_: None), "u", max_attempts=2))

    assert result is None


def test_after_playing_success_schedules_next_track_when_loop_running(mocker):
    helper = Helpers()
    helper.play_next_slash = mocker.AsyncMock()
    def _consume(coro, _loop):
        coro.close()
        return SimpleNamespace()

    run_threadsafe = mocker.patch("src.utils.utils.asyncio.run_coroutine_threadsafe", side_effect=_consume)
    loop = SimpleNamespace(is_running=lambda: True, is_closed=lambda: False)
    vc = SimpleNamespace(is_connected=lambda: True)
    guild = SimpleNamespace(voice_client=vc)
    bot = SimpleNamespace(get_guild=lambda _gid: guild, loop=loop)

    helper.after_playing(None, 1, 1, bot, {1: {}}, {1: deque()})

    assert run_threadsafe.call_count == 1


def test_after_playing_failure_branch_logs_error(mocker):
    helper = Helpers()
    err_log = mocker.patch.object(helper.logger, "error")

    helper.after_playing(Exception("x"), 1, 1, SimpleNamespace(get_guild=lambda _: None), {}, {})

    assert err_log.call_count == 1


def test_after_playing_edge_missing_guild_cleans_state():
    helper = Helpers()
    vc_q = {10: deque([1])}
    curr = {10: {"x": 1}}

    helper.after_playing(None, 1, 10, SimpleNamespace(get_guild=lambda _gid: None), curr, vc_q)

    assert 10 not in vc_q and 10 not in curr


def test_after_playing_edge_loop_not_running_logs_debug(mocker):
    helper = Helpers()
    debug = mocker.patch.object(helper.logger, "debug")
    loop = SimpleNamespace(is_running=lambda: False, is_closed=lambda: False)
    vc = SimpleNamespace(is_connected=lambda: True)
    bot = SimpleNamespace(get_guild=lambda _gid: SimpleNamespace(voice_client=vc), loop=loop)

    helper.after_playing(None, 1, 1, bot, {1: {}}, {1: deque()})

    assert debug.call_count == 1


def test_play_next_slash_failure_invalid_guild_id_type_returns(mocker):
    helper = Helpers()
    err = mocker.patch.object(helper.logger, "error")
    bot = SimpleNamespace(get_channel=lambda _: None, get_guild=lambda _: None)

    _run(helper.play_next_slash(SimpleNamespace(), {}, bot, 1, {}))

    assert err.call_count == 1


def test_play_next_slash_success_uses_normalized_guild_id(mocker):
    helper = Helpers()
    channel = SimpleNamespace(send=mocker.AsyncMock())
    vc = SimpleNamespace(is_connected=lambda: False)
    guild = SimpleNamespace(voice_client=vc)
    bot = SimpleNamespace(get_channel=lambda _: channel, get_guild=lambda _: guild)
    vc_q = {2: deque([1])}
    curr = {2: {"x": 1}}

    _run(helper.play_next_slash(SimpleNamespace(guild_id=2), vc_q, bot, 7, curr))

    assert 2 not in vc_q and 2 not in curr


def test_play_next_slash_failure_skip_limit_disconnects_and_cleans(mocker):
    helper = Helpers()
    channel = SimpleNamespace(send=mocker.AsyncMock())
    vc = SimpleNamespace(is_connected=lambda: True, disconnect=mocker.AsyncMock())
    guild = SimpleNamespace(voice_client=vc)
    bot = SimpleNamespace(get_channel=lambda _: channel, get_guild=lambda _: guild)
    vc_q = {1: deque([("u", "t", "single")])}
    curr = {1: {"title": "t"}}

    _run(helper.play_next_slash(1, vc_q, bot, 9, curr, skip_count=5))

    assert channel.send.await_count == 1 and vc.disconnect.await_count == 1


def test_play_next_slash_edge_missing_guild_cleans_and_returns(mocker):
    helper = Helpers()
    bot = SimpleNamespace(get_channel=lambda _: SimpleNamespace(send=mocker.AsyncMock()), get_guild=lambda _: None)
    vc_q = {1: deque([1])}
    curr = {1: {"x": 1}}

    _run(helper.play_next_slash(1, vc_q, bot, 1, curr))

    assert 1 not in vc_q and 1 not in curr


def test_play_next_slash_edge_empty_queue_leaves_channel(mocker):
    helper = Helpers()
    channel = SimpleNamespace(send=mocker.AsyncMock())
    vc = SimpleNamespace(is_connected=lambda: True, disconnect=mocker.AsyncMock())
    guild = SimpleNamespace(voice_client=vc)
    bot = SimpleNamespace(get_channel=lambda _: channel, get_guild=lambda _: guild)

    _run(helper.play_next_slash(1, {1: deque()}, bot, 9, {1: {"x": 1}}))

    assert channel.send.await_count == 1 and vc.disconnect.await_count == 1


def test_play_next_slash_legacy_item_format_handled(mocker):
    helper = Helpers()
    source = object()
    channel = SimpleNamespace(send=mocker.AsyncMock())
    vc = SimpleNamespace(is_connected=lambda: True, play=mocker.Mock())
    guild = SimpleNamespace(voice_client=vc)
    bot = SimpleNamespace(get_channel=lambda _: channel, get_guild=lambda _: guild)
    vc_q = {1: deque([(source, "legacy")])}
    curr = {}

    _run(helper.play_next_slash(1, vc_q, bot, 9, curr))

    assert vc.play.call_count == 1
    assert curr[1]["title"] == "legacy"
    assert curr[1]["duration"] is None
    assert curr[1]["source"] is source


def test_play_next_slash_failure_new_item_extract_retries_exhausted(mocker):
    helper = Helpers()
    channel = SimpleNamespace(send=mocker.AsyncMock())
    vc = SimpleNamespace(is_connected=lambda: True, play=mocker.Mock())
    guild = SimpleNamespace(voice_client=vc)
    bot = SimpleNamespace(get_channel=lambda _: channel, get_guild=lambda _: guild)
    mocker.patch.object(helper, "extract_info_with_retry", mocker.AsyncMock(return_value=None))
    recurse = mocker.patch.object(helper, "play_next_slash", mocker.AsyncMock())
    mocker.patch("src.utils.utils.asyncio.sleep", mocker.AsyncMock())

    _run(Helpers.play_next_slash(helper, 1, {1: deque([("url", "t", "single")])}, bot, 9, {}))

    assert channel.send.await_count >= 1 and recurse.await_count >= 1


def test_play_next_slash_edge_new_item_success_creates_source(mocker):
    helper = Helpers()
    channel = SimpleNamespace(send=mocker.AsyncMock())
    vc = SimpleNamespace(is_connected=lambda: True, play=mocker.Mock())
    guild = SimpleNamespace(voice_client=vc)
    bot = SimpleNamespace(get_channel=lambda _: channel, get_guild=lambda _: guild)
    mocker.patch.object(
        helper,
        "extract_info_with_retry",
        mocker.AsyncMock(return_value={"url": "stream-url", "duration": 10}),
    )
    ffmpeg = mocker.patch("src.utils.utils.discord.FFmpegPCMAudio", return_value="source")

    _run(helper.play_next_slash(1, {1: deque([("url", "t", "single")])}, bot, 9, {}))

    assert ffmpeg.call_count == 1 and vc.play.call_count == 1


def test_play_next_slash_edge_after_callback_logs_finished(mocker):
    helper = Helpers()
    info_log = mocker.patch.object(helper.logger, "info")
    channel = SimpleNamespace(send=mocker.AsyncMock())

    def _play(_source, after):
        after(None)

    vc = SimpleNamespace(is_connected=lambda: True, play=_play)
    guild = SimpleNamespace(voice_client=vc)
    bot = SimpleNamespace(get_channel=lambda _: channel, get_guild=lambda _: guild)
    mocker.patch.object(helper, "extract_info_with_retry", mocker.AsyncMock(return_value={"url": "stream-url", "duration": 10}))
    mocker.patch("src.utils.utils.discord.FFmpegPCMAudio", return_value="source")
    mocker.patch.object(helper, "after_playing")

    _run(helper.play_next_slash(1, {1: deque([("url", "t", "single")])}, bot, 9, {}))

    assert info_log.call_count >= 1


def test_play_next_slash_edge_after_callback_logs_error(mocker):
    helper = Helpers()
    err_log = mocker.patch.object(helper.logger, "error")
    channel = SimpleNamespace(send=mocker.AsyncMock())

    def _play(_source, after):
        after(RuntimeError("player-fail"))

    vc = SimpleNamespace(is_connected=lambda: True, play=_play)
    guild = SimpleNamespace(voice_client=vc)
    bot = SimpleNamespace(get_channel=lambda _: channel, get_guild=lambda _: guild)
    mocker.patch.object(helper, "extract_info_with_retry", mocker.AsyncMock(return_value={"url": "stream-url", "duration": 10}))
    mocker.patch("src.utils.utils.discord.FFmpegPCMAudio", return_value="source")
    mocker.patch.object(helper, "after_playing")

    _run(helper.play_next_slash(1, {1: deque([("url", "t", "single")])}, bot, 9, {}))

    assert err_log.call_count >= 1


def test_play_next_slash_edge_missing_stream_url_triggers_retry_path(mocker):
    helper = Helpers()
    channel = SimpleNamespace(send=mocker.AsyncMock())
    vc = SimpleNamespace(is_connected=lambda: True, play=mocker.Mock())
    guild = SimpleNamespace(voice_client=vc)
    bot = SimpleNamespace(get_channel=lambda _: channel, get_guild=lambda _: guild)
    mocker.patch.object(helper, "extract_info_with_retry", mocker.AsyncMock(return_value={"duration": 1}))
    recurse = mocker.patch.object(helper, "play_next_slash", mocker.AsyncMock())
    mocker.patch("src.utils.utils.asyncio.sleep", mocker.AsyncMock())

    _run(Helpers.play_next_slash(helper, 1, {1: deque([("url", "t", "single")])}, bot, 9, {}))

    assert recurse.await_count >= 1


def test_handle_voice_conn_slash_failure_user_not_in_voice(mocker):
    helper = Helpers()
    interaction = SimpleNamespace(
        user=SimpleNamespace(voice=None),
        guild=SimpleNamespace(voice_client=None),
        followup=SimpleNamespace(send=mocker.AsyncMock()),
    )

    result = _run(helper.handle_voice_conn_slash(interaction))

    assert result is None and interaction.followup.send.await_count == 1


def test_handle_voice_conn_slash_success_connects_when_not_connected(mocker):
    helper = Helpers()
    vc = SimpleNamespace(is_connected=lambda: True)
    channel = SimpleNamespace(connect=mocker.AsyncMock(return_value=vc))
    interaction = SimpleNamespace(
        user=SimpleNamespace(voice=SimpleNamespace(channel=channel)),
        guild=SimpleNamespace(voice_client=None),
        followup=SimpleNamespace(send=mocker.AsyncMock()),
    )
    mocker.patch("src.utils.utils.asyncio.sleep", mocker.AsyncMock())
    result = _run(helper.handle_voice_conn_slash(interaction))

    assert result is vc


def test_handle_voice_conn_slash_edge_moves_to_other_channel(mocker):
    helper = Helpers()
    channel = SimpleNamespace(id=2)
    vc = SimpleNamespace(channel=SimpleNamespace(id=1), move_to=mocker.AsyncMock())
    interaction = SimpleNamespace(
        user=SimpleNamespace(voice=SimpleNamespace(channel=channel)),
        guild=SimpleNamespace(voice_client=vc),
        followup=SimpleNamespace(send=mocker.AsyncMock()),
    )

    result = _run(helper.handle_voice_conn_slash(interaction))

    assert result is vc and vc.move_to.await_count == 1


def test_handle_voice_conn_slash_edge_already_connected_same_channel(mocker):
    helper = Helpers()
    shared = SimpleNamespace(id=1)
    vc = SimpleNamespace(channel=shared, move_to=mocker.AsyncMock())
    interaction = SimpleNamespace(
        user=SimpleNamespace(voice=SimpleNamespace(channel=shared)),
        guild=SimpleNamespace(voice_client=vc),
        followup=SimpleNamespace(send=mocker.AsyncMock()),
    )

    result = _run(helper.handle_voice_conn_slash(interaction))

    assert result is vc


def test_handle_voice_conn_slash_failure_timeout(mocker):
    helper = Helpers()
    channel = SimpleNamespace(connect=mocker.AsyncMock())
    interaction = SimpleNamespace(
        user=SimpleNamespace(voice=SimpleNamespace(channel=channel)),
        guild=SimpleNamespace(voice_client=None),
        followup=SimpleNamespace(send=mocker.AsyncMock()),
    )
    mocker.patch("src.utils.utils.asyncio.sleep", mocker.AsyncMock())

    async def _wait_for_timeout(awaitable, timeout):
        awaitable.close()
        raise asyncio.TimeoutError

    mocker.patch("src.utils.utils.asyncio.wait_for", side_effect=_wait_for_timeout)

    result = _run(helper.handle_voice_conn_slash(interaction))

    assert result is None


def test_handle_voice_conn_slash_edge_connection_closed_then_fails(mocker):
    helper = Helpers()

    class FakeConnClosed(Exception):
        def __init__(self):
            self.code = 4017

    mocker.patch("src.utils.utils.discord.errors.ConnectionClosed", FakeConnClosed)
    channel = SimpleNamespace(connect=mocker.AsyncMock(side_effect=FakeConnClosed()))
    interaction = SimpleNamespace(
        user=SimpleNamespace(voice=SimpleNamespace(channel=channel)),
        guild=SimpleNamespace(voice_client=None),
        followup=SimpleNamespace(send=mocker.AsyncMock()),
    )
    mocker.patch("src.utils.utils.asyncio.sleep", mocker.AsyncMock())

    result = _run(helper.handle_voice_conn_slash(interaction))

    assert result is None and interaction.followup.send.await_count == 1


def test_handle_voice_conn_slash_edge_generic_exception_reconnect_success(mocker):
    helper = Helpers()
    vc = SimpleNamespace(disconnect=mocker.AsyncMock())
    new_vc = SimpleNamespace()
    channel = SimpleNamespace(connect=mocker.AsyncMock(return_value=new_vc))
    interaction = SimpleNamespace(
        user=SimpleNamespace(voice=SimpleNamespace(channel=channel)),
        guild=SimpleNamespace(voice_client=vc),
        followup=SimpleNamespace(send=mocker.AsyncMock()),
    )
    mocker.patch("src.utils.utils.asyncio.sleep", mocker.AsyncMock())
    mocker.patch("src.utils.utils.asyncio.wait_for", mocker.AsyncMock(side_effect=RuntimeError("boom")))

    result = _run(helper.handle_voice_conn_slash(interaction))

    assert result is new_vc


def test_handle_voice_conn_slash_edge_ws_not_connected_retries_and_fails(mocker):
    helper = Helpers()

    class FakeConnClosed(Exception):
        def __init__(self, *args, **kwargs):
            self.code = 4017

    mocker.patch("src.utils.utils.discord.errors.ConnectionClosed", FakeConnClosed)
    vc = SimpleNamespace(is_connected=lambda: False, ws=SimpleNamespace(), disconnect=mocker.AsyncMock())
    channel = SimpleNamespace(connect=mocker.AsyncMock(return_value=vc))
    interaction = SimpleNamespace(
        user=SimpleNamespace(voice=SimpleNamespace(channel=channel)),
        guild=SimpleNamespace(voice_client=None),
        followup=SimpleNamespace(send=mocker.AsyncMock()),
    )
    mocker.patch("src.utils.utils.asyncio.sleep", mocker.AsyncMock())

    result = _run(helper.handle_voice_conn_slash(interaction))

    assert result is None and interaction.followup.send.await_count == 1


def test_handle_voice_conn_slash_edge_connclosed_disconnect_exception_is_swallowed(mocker):
    helper = Helpers()

    class FakeConnClosed(Exception):
        def __init__(self, *args, **kwargs):
            self.code = 4017

    class FakeClientException(Exception):
        pass

    mocker.patch("src.utils.utils.discord.errors.ConnectionClosed", FakeConnClosed)
    mocker.patch("src.utils.utils.discord.errors.ClientException", FakeClientException)
    vc = SimpleNamespace(is_connected=lambda: False, ws=SimpleNamespace(), disconnect=mocker.AsyncMock(side_effect=FakeClientException("x")))
    channel = SimpleNamespace(connect=mocker.AsyncMock(return_value=vc))
    interaction = SimpleNamespace(
        user=SimpleNamespace(voice=SimpleNamespace(channel=channel)),
        guild=SimpleNamespace(voice_client=None),
        followup=SimpleNamespace(send=mocker.AsyncMock()),
    )
    mocker.patch("src.utils.utils.asyncio.sleep", mocker.AsyncMock())

    result = _run(helper.handle_voice_conn_slash(interaction))

    assert result is None


def test_handle_voice_conn_slash_edge_generic_exception_reconnect_fails(mocker):
    helper = Helpers()
    vc = SimpleNamespace(disconnect=mocker.AsyncMock())
    channel = SimpleNamespace(connect=mocker.AsyncMock(side_effect=RuntimeError("second fail")))
    interaction = SimpleNamespace(
        user=SimpleNamespace(voice=SimpleNamespace(channel=channel)),
        guild=SimpleNamespace(voice_client=vc),
        followup=SimpleNamespace(send=mocker.AsyncMock()),
    )
    mocker.patch("src.utils.utils.asyncio.wait_for", mocker.AsyncMock(side_effect=RuntimeError("first fail")))
    mocker.patch("src.utils.utils.asyncio.sleep", mocker.AsyncMock())

    with pytest.raises(RuntimeError):
        _run(helper.handle_voice_conn_slash(interaction))

    assert channel.connect.await_count >= 1


def test_handle_voice_conn_slash_edge_reconnect_exception_sends_message(mocker):
    helper = Helpers()

    class FakeConnClosed(Exception):
        pass

    class FakeClientException(Exception):
        pass

    mocker.patch("src.utils.utils.discord.errors.ConnectionClosed", FakeConnClosed)
    mocker.patch("src.utils.utils.discord.errors.ClientException", FakeClientException)
    vc = SimpleNamespace(channel=SimpleNamespace(id=1), disconnect=mocker.AsyncMock())
    channel = SimpleNamespace(connect=mocker.AsyncMock(side_effect=FakeClientException("nope")))
    interaction = SimpleNamespace(
        user=SimpleNamespace(voice=SimpleNamespace(channel=channel)),
        guild=SimpleNamespace(voice_client=vc),
        followup=SimpleNamespace(send=mocker.AsyncMock()),
    )
    mocker.patch("src.utils.utils.asyncio.sleep", mocker.AsyncMock())

    result = _run(helper.handle_voice_conn_slash(interaction))

    assert result is None and interaction.followup.send.await_count == 1
import asyncio
from collections import deque
from types import SimpleNamespace

import pytest

from src.utils.utils import Helpers


def _run(coro):
    return asyncio.run(coro)


def test_format_time_success_regular_value():
    helper = Helpers()

    assert helper.format_time(125) == "2:05"


def test_format_time_failure_invalid_type_raises():
    helper = Helpers()

    with pytest.raises(ValueError):
        helper.format_time("bad")


def test_format_time_edge_zero_seconds():
    helper = Helpers()

    assert helper.format_time(0) == "0:00"


def test_extract_info_with_retry_success_first_attempt(mocker):
    helper = Helpers()
    ydl = SimpleNamespace(extract_info=mocker.Mock(return_value={"title": "ok"}))

    result = _run(helper.extract_info_with_retry(ydl_client=ydl, url="u", max_attempts=2))

    assert result == {"title": "ok"}


def test_extract_info_with_retry_failure_returns_none(mocker):
    helper = Helpers()
    ydl = SimpleNamespace(extract_info=mocker.Mock(side_effect=RuntimeError("boom")))
    sleep = mocker.patch("src.utils.utils.asyncio.sleep", new_callable=mocker.AsyncMock)

    result = _run(helper.extract_info_with_retry(ydl_client=ydl, url="u", max_attempts=2))

    assert result is None and sleep.await_count == 1


def test_extract_info_with_retry_edge_invalid_payload_then_success(mocker):
    helper = Helpers()
    ydl = SimpleNamespace(extract_info=mocker.Mock(side_effect=["bad", {"title": "ok"}]))
    mocker.patch("src.utils.utils.asyncio.sleep", new_callable=mocker.AsyncMock)

    result = _run(helper.extract_info_with_retry(ydl_client=ydl, url="u", max_attempts=2))

    assert result == {"title": "ok"}


def test_after_playing_success_schedules_next_track(mocker):
    helper = Helpers()
    loop = SimpleNamespace(is_running=lambda: True, is_closed=lambda: False)
    vc = SimpleNamespace(is_connected=lambda: True)
    guild = SimpleNamespace(voice_client=vc)
    bot = SimpleNamespace(get_guild=lambda _gid: guild, loop=loop)
    def _consume(coro, _loop):
        coro.close()
        return SimpleNamespace()

    run_threadsafe = mocker.patch("src.utils.utils.asyncio.run_coroutine_threadsafe", side_effect=_consume)
    mocker.patch.object(helper, "play_next_slash", new_callable=mocker.AsyncMock)

    helper.after_playing(err=None, channel_id=1, guild_id=10, bot=bot, curr_track={}, vc_q={})

    assert run_threadsafe.call_count == 1


def test_after_playing_failure_logs_error_branch(mocker):
    helper = Helpers()
    log_error = mocker.patch.object(helper.logger, "error")

    helper.after_playing(
        err=RuntimeError("x"),
        channel_id=1,
        guild_id=10,
        bot=SimpleNamespace(get_guild=lambda _: None, loop=None),
        curr_track={},
        vc_q={},
    )

    assert log_error.call_count == 1


def test_after_playing_edge_missing_guild_cleans_state():
    helper = Helpers()
    vc_q = {10: deque([1])}
    curr = {10: {"title": "x"}}
    bot = SimpleNamespace(get_guild=lambda _gid: None, loop=None)

    helper.after_playing(err=None, channel_id=1, guild_id=10, bot=bot, curr_track=curr, vc_q=vc_q)

    assert 10 not in vc_q and 10 not in curr


def test_play_next_slash_success_new_format_starts_playback(mocker):
    helper = Helpers()
    channel = SimpleNamespace(send=mocker.AsyncMock())
    vc = SimpleNamespace(is_connected=lambda: True, play=mocker.Mock(), disconnect=mocker.AsyncMock())
    guild = SimpleNamespace(voice_client=vc)
    bot = SimpleNamespace(get_channel=lambda _: channel, get_guild=lambda _: guild)
    mocker.patch("src.utils.utils.discord.FFmpegPCMAudio", return_value="SRC")
    mocker.patch.object(helper, "extract_info_with_retry", new_callable=mocker.AsyncMock, return_value={"url": "http://u", "duration": 9})

    q = {1: deque([("http://page", "T", "single", 9)])}
    curr = {}

    _run(helper.play_next_slash(guild_id=1, vc_queues=q, bot=bot, channel_id=1, curr_track=curr))

    assert vc.play.call_count == 1 and curr[1]["title"] == "T"


def test_play_next_slash_failure_invalid_guild_id_type(mocker):
    helper = Helpers()
    log_error = mocker.patch.object(helper.logger, "error")

    _run(helper.play_next_slash(guild_id=object(), vc_queues={}, bot=SimpleNamespace(get_channel=lambda _: None, get_guild=lambda _: None), channel_id=1, curr_track={}))

    assert log_error.call_count == 1


def test_play_next_slash_edge_skip_limit_disconnects_and_cleans(mocker):
    helper = Helpers()
    channel = SimpleNamespace(send=mocker.AsyncMock())
    vc = SimpleNamespace(is_connected=lambda: True, disconnect=mocker.AsyncMock())
    guild = SimpleNamespace(voice_client=vc)
    bot = SimpleNamespace(get_channel=lambda _: channel, get_guild=lambda _: guild)
    q = {1: deque([("a", "b", "single")])}
    curr = {1: {"title": "x"}}

    _run(helper.play_next_slash(guild_id=1, vc_queues=q, bot=bot, channel_id=1, curr_track=curr, skip_count=5))

    assert 1 not in q and 1 not in curr


def test_play_next_slash_edge_queue_empty_disconnects(mocker):
    helper = Helpers()
    channel = SimpleNamespace(send=mocker.AsyncMock())
    vc = SimpleNamespace(is_connected=lambda: True, disconnect=mocker.AsyncMock())
    guild = SimpleNamespace(voice_client=vc)
    bot = SimpleNamespace(get_channel=lambda _: channel, get_guild=lambda _: guild)

    _run(helper.play_next_slash(guild_id=1, vc_queues={1: deque()}, bot=bot, channel_id=1, curr_track={1: {"title": "x"}}))

    assert vc.disconnect.await_count == 1


def test_handle_voice_conn_slash_success_connect_new_client(mocker):
    helper = Helpers()
    vc = SimpleNamespace(is_connected=lambda: True)
    channel = SimpleNamespace(connect=mocker.AsyncMock(return_value=vc))
    member = SimpleNamespace(voice=SimpleNamespace(channel=channel))
    interaction = SimpleNamespace(user=member, guild=SimpleNamespace(voice_client=None), followup=SimpleNamespace(send=mocker.AsyncMock()))
    mocker.patch("src.utils.utils.asyncio.sleep", new_callable=mocker.AsyncMock)

    result = _run(helper.handle_voice_conn_slash(interaction))

    assert result is vc


def test_handle_voice_conn_slash_failure_when_user_not_in_voice(mocker):
    helper = Helpers()
    interaction = SimpleNamespace(user=SimpleNamespace(voice=None), guild=SimpleNamespace(voice_client=None), followup=SimpleNamespace(send=mocker.AsyncMock()))

    result = _run(helper.handle_voice_conn_slash(interaction))

    assert result is None and interaction.followup.send.await_count == 1


def test_handle_voice_conn_slash_edge_timeout_returns_none(mocker):
    helper = Helpers()
    channel = SimpleNamespace(connect=mocker.AsyncMock())
    member = SimpleNamespace(voice=SimpleNamespace(channel=channel))
    interaction = SimpleNamespace(user=member, guild=SimpleNamespace(voice_client=None), followup=SimpleNamespace(send=mocker.AsyncMock()))
    mocker.patch("src.utils.utils.asyncio.sleep", new_callable=mocker.AsyncMock)

    async def _wait_for_timeout(awaitable, timeout):
        awaitable.close()
        raise asyncio.TimeoutError

    mocker.patch("src.utils.utils.asyncio.wait_for", side_effect=_wait_for_timeout)

    result = _run(helper.handle_voice_conn_slash(interaction))

    assert result is None
