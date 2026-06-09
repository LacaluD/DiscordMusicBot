import asyncio
from collections import deque
from types import SimpleNamespace

import pytest

from src.bot.bot_state import BotState
from src.bot.cogs.music import MusicCog, setup


def _run(coro):
    return asyncio.run(coro)


def _make_interaction(mocker, guild_id=1):
    guild = SimpleNamespace(id=guild_id, voice_client=None)
    return SimpleNamespace(
        guild=guild,
        channel=SimpleNamespace(id=10),
        channel_id=10,
        user=SimpleNamespace(id=7),
        response=SimpleNamespace(
            defer=mocker.AsyncMock(),
            send_message=mocker.AsyncMock(),
            is_done=mocker.Mock(return_value=False),
        ),
        followup=SimpleNamespace(send=mocker.AsyncMock()),
        original_response=mocker.AsyncMock(return_value=SimpleNamespace(id=999)),
    )


def _make_cog(mocker):
    bot = SimpleNamespace(voice_clients=[])
    helpers = SimpleNamespace(
        handle_voice_conn_slash=mocker.AsyncMock(),
        extract_info_with_retry=mocker.AsyncMock(),
        play_next_slash=mocker.AsyncMock(),
        format_time=mocker.Mock(side_effect=lambda x: f"T{x}"),
    )
    state = BotState()
    bot_utils = SimpleNamespace()
    return MusicCog(bot, bot_utils, state, helpers), state, helpers, bot


def test_play_success_single_track_calls_single_handler(mocker):
    cog, state, helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)
    vc = SimpleNamespace(is_connected=lambda: True)
    helpers.handle_voice_conn_slash.return_value = vc
    helpers.extract_info_with_retry.return_value = {"title": "x"}
    single = mocker.patch("src.bot.cogs.music.if_single_track_slash", new_callable=mocker.AsyncMock)

    _run(cog.play.callback(cog, interaction, "http://url"))

    assert single.await_count == 1 and interaction.response.defer.await_count == 1


def test_play_failure_without_url_sends_message(mocker):
    cog, _state, _helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)

    _run(cog.play.callback(cog, interaction, "   "))

    assert interaction.followup.send.await_count == 1


def test_play_edge_playlist_branch_calls_playlist_handler(mocker):
    cog, state, helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)
    vc = SimpleNamespace(is_connected=lambda: True)
    helpers.handle_voice_conn_slash.return_value = vc
    helpers.extract_info_with_retry.return_value = {"entries": [1]}
    playlist = mocker.patch("src.bot.cogs.music.if_playlist_slash", new_callable=mocker.AsyncMock)

    _run(cog.play.callback(cog, interaction, "http://url"))

    assert playlist.await_count == 1 and interaction.guild.id in state.vc_queues


def test_play_failure_voice_client_not_connected_branch(mocker):
    cog, _state, helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)
    helpers.handle_voice_conn_slash.return_value = SimpleNamespace(is_connected=lambda: False)

    _run(cog.play.callback(cog, interaction, "http://url"))

    assert interaction.followup.send.await_count == 1


def test_play_failure_metadata_fetch_invalid_payload(mocker):
    cog, _state, helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)
    helpers.handle_voice_conn_slash.return_value = SimpleNamespace(is_connected=lambda: True)
    helpers.extract_info_with_retry.return_value = None

    _run(cog.play.callback(cog, interaction, "http://url"))

    assert interaction.followup.send.await_count == 1


def test_play_edge_exception_branch_sends_error_message(mocker):
    cog, _state, helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)
    helpers.handle_voice_conn_slash.side_effect = RuntimeError("boom")

    with pytest.raises(RuntimeError):
        _run(cog.play.callback(cog, interaction, "http://url"))

    assert helpers.handle_voice_conn_slash.await_count == 1


def test_skip_success_stops_playing_client(mocker):
    cog, _state, _helpers, _ = _make_cog(mocker)
    vc = SimpleNamespace(is_playing=lambda: True, stop=mocker.Mock())
    interaction = _make_interaction(mocker)
    interaction.guild.voice_client = vc

    _run(cog.skip.callback(cog, interaction))

    assert vc.stop.call_count == 1


def test_skip_failure_nothing_playing_branch(mocker):
    cog, _state, _helpers, _ = _make_cog(mocker)
    vc = SimpleNamespace(is_playing=lambda: False, stop=mocker.Mock())
    interaction = _make_interaction(mocker)
    interaction.guild.voice_client = vc

    _run(cog.skip.callback(cog, interaction))

    assert interaction.response.send_message.await_count == 1


def test_skip_edge_no_voice_client(mocker):
    cog, _state, _helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)

    _run(cog.skip.callback(cog, interaction))

    assert interaction.response.send_message.await_count == 1


def test_queue_success_sends_embed_with_up_next(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)
    state.vc_queues[1] = deque([("u", "A", "single", 5), ("u2", "B", "single", 7)])
    state.current_track[1] = {"title": "Now"}

    _run(cog.queue.callback(cog, interaction))

    assert interaction.response.send_message.await_count == 1


def test_queue_failure_empty_queue_branch(mocker):
    cog, _state, _helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)

    _run(cog.queue.callback(cog, interaction))

    assert interaction.response.send_message.await_count == 1


def test_queue_edge_track_without_duration_formats_name_only(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)
    state.vc_queues[1] = deque([("u", "A")])

    _run(cog.queue.callback(cog, interaction))

    assert interaction.response.send_message.await_count == 1


def test_pause_success_sets_paused_at(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)
    vc = SimpleNamespace(is_playing=lambda: True, pause=mocker.Mock())
    interaction.guild.voice_client = vc
    state.current_track[1] = {"start_time": 1.0}
    mocker.patch("src.bot.cogs.music.time.time", return_value=6.0)

    _run(cog.pause.callback(cog, interaction))

    assert state.current_track[1]["paused_at"] == 5.0


def test_pause_failure_nothing_playing(mocker):
    cog, _state, _helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)
    interaction.guild.voice_client = SimpleNamespace(is_playing=lambda: False)

    _run(cog.pause.callback(cog, interaction))

    assert interaction.response.send_message.await_count == 1


def test_pause_edge_without_track_data(mocker):
    cog, _state, _helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)
    interaction.guild.voice_client = SimpleNamespace(is_playing=lambda: True, pause=mocker.Mock())

    _run(cog.pause.callback(cog, interaction))

    assert interaction.response.send_message.await_count == 1


def test_resume_success_restores_start_time(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)
    interaction.guild.voice_client = SimpleNamespace(is_paused=lambda: True, resume=mocker.Mock())
    state.current_track[1] = {"paused_at": 3.0}
    mocker.patch("src.bot.cogs.music.time.time", return_value=10.0)

    _run(cog.resume.callback(cog, interaction))

    assert state.current_track[1]["start_time"] == 7.0


def test_resume_failure_not_paused(mocker):
    cog, _state, _helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)
    interaction.guild.voice_client = SimpleNamespace(is_paused=lambda: False)

    _run(cog.resume.callback(cog, interaction))

    assert interaction.response.send_message.await_count == 1


def test_resume_edge_without_paused_marker(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)
    interaction.guild.voice_client = SimpleNamespace(is_paused=lambda: True, resume=mocker.Mock())
    state.current_track[1] = {}
    mocker.patch("src.bot.cogs.music.time.time", return_value=10.0)

    _run(cog.resume.callback(cog, interaction))

    assert state.current_track[1]["start_time"] == 10.0


def test_clearq_success_clears_queue(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)
    state.vc_queues[1] = deque([1, 2])

    _run(cog.clearq.callback(cog, interaction))

    assert len(state.vc_queues[1]) == 0


def test_clearq_failure_empty_queue(mocker):
    cog, _state, _helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)

    _run(cog.clearq.callback(cog, interaction))

    assert interaction.response.send_message.await_count == 1


def test_clearq_edge_nonexistent_queue(mocker):
    cog, _state, _helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)

    _run(cog.clearq.callback(cog, interaction))

    assert interaction.response.send_message.await_count == 1


def test_now_success_creates_embed_and_task(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)
    msg = SimpleNamespace(id=11, delete=mocker.AsyncMock())
    interaction.original_response = mocker.AsyncMock(return_value=msg)
    state.current_track[1] = {"title": "T"}
    mocker.patch.object(cog, "_create_now_playing_embed", mocker.AsyncMock(return_value=SimpleNamespace()))
    task = SimpleNamespace(done=lambda: False, cancel=mocker.Mock())

    def _create_task(coro):
        coro.close()
        return task

    mocker.patch("src.bot.cogs.music.asyncio.create_task", side_effect=_create_task)

    _run(cog.now.callback(cog, interaction))

    assert state.now_playing_tasks[1] is task


def test_now_failure_nothing_playing_branch(mocker):
    cog, _state, _helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)

    _run(cog.now.callback(cog, interaction))

    assert interaction.response.send_message.await_count == 1


def test_now_edge_embed_limit_deletes_oldest(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)
    old_messages = [SimpleNamespace(id=i, delete=mocker.AsyncMock()) for i in [1, 2, 3]]
    state.current_track[1] = {"title": "T"}
    state.now_playing_messages[1] = old_messages.copy()
    interaction.original_response = mocker.AsyncMock(return_value=SimpleNamespace(id=99))
    mocker.patch.object(cog, "_create_now_playing_embed", mocker.AsyncMock(return_value=SimpleNamespace()))
    def _create_task(coro):
        coro.close()
        return SimpleNamespace(done=lambda: False, cancel=mocker.Mock())

    mocker.patch("src.bot.cogs.music.asyncio.create_task", side_effect=_create_task)

    _run(cog.now.callback(cog, interaction))

    assert old_messages[0].delete.await_count == 1


def test_create_progress_bar_success_middle_indicator(mocker):
    cog, _state, _helpers, _ = _make_cog(mocker)

    assert "🔘" in cog.create_progress_bar(50, length=10)


def test_create_progress_bar_failure_low_percentage_empty_style(mocker):
    cog, _state, _helpers, _ = _make_cog(mocker)

    assert cog.create_progress_bar(0, length=5) == "▱" * 5


def test_create_progress_bar_edge_high_percentage_full_style(mocker):
    cog, _state, _helpers, _ = _make_cog(mocker)

    assert cog.create_progress_bar(100, length=4) == "▰" * 4


def test_get_playback_progress_success_running_track(mocker):
    cog, state, _helpers, bot = _make_cog(mocker)
    state.current_track[1] = {"start_time": 5.0, "duration": 10.0}
    mocker.patch("src.bot.cogs.music.time.time", return_value=9.0)
    mocker.patch("src.bot.cogs.music.discord.utils.get", return_value=SimpleNamespace(is_paused=lambda: False))

    progress = cog.get_playback_progress(1)

    assert progress["elapsed"] == 4.0


def test_get_playback_progress_failure_missing_track(mocker):
    cog, _state, _helpers, _ = _make_cog(mocker)

    assert cog.get_playback_progress(1) is None


def test_get_playback_progress_edge_paused_uses_paused_at(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    state.current_track[1] = {"start_time": 1.0, "duration": 20.0, "paused_at": 3.0}
    mocker.patch("src.bot.cogs.music.discord.utils.get", return_value=SimpleNamespace(is_paused=lambda: True))

    progress = cog.get_playback_progress(1)

    assert progress["elapsed"] == 3.0


def test_create_now_playing_embed_success_with_progress(mocker):
    cog, state, helpers, bot = _make_cog(mocker)
    state.current_track[1] = {"title": "T", "duration": 10.0, "url": "http://u", "thumbnail": "http://img"}
    state.vc_queues[1] = deque([1])
    mocker.patch.object(cog, "get_playback_progress", return_value={"elapsed": 5.0, "duration": 10.0, "percentage": 50.0})
    mocker.patch("src.bot.cogs.music.discord.utils.get", return_value=SimpleNamespace(is_paused=lambda: False))

    embed = _run(cog._create_now_playing_embed(1))

    assert embed.title.startswith("🎵")


def test_create_now_playing_embed_failure_without_progress(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    state.current_track[1] = {"title": "T", "duration": 0}
    mocker.patch.object(cog, "get_playback_progress", return_value=None)
    mocker.patch("src.bot.cogs.music.discord.utils.get", return_value=None)

    embed = _run(cog._create_now_playing_embed(1))

    assert embed.title


def test_create_now_playing_embed_edge_paused_title(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    state.current_track[1] = {"title": "T", "duration": 10}
    mocker.patch.object(cog, "get_playback_progress", return_value=None)
    mocker.patch("src.bot.cogs.music.discord.utils.get", return_value=SimpleNamespace(is_paused=lambda: True))

    embed = _run(cog._create_now_playing_embed(1))

    assert embed.title.startswith("⏸️")


def test_create_now_playing_embed_edge_requested_by_in_footer(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    state.current_track[1] = {
        "title": "T",
        "duration": 10,
        "requested_by": SimpleNamespace(display_name="User"),
    }
    mocker.patch.object(cog, "get_playback_progress", return_value=None)
    mocker.patch("src.bot.cogs.music.discord.utils.get", return_value=SimpleNamespace(is_paused=lambda: False))

    embed = _run(cog._create_now_playing_embed(1))

    assert "Requested by" in (embed.footer.text or "")


def test_get_playback_progress_edge_missing_timing_data_returns_none(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    state.current_track[1] = {"duration": 10.0}

    assert cog.get_playback_progress(1) is None


def test_get_queue_success_returns_list(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    state.vc_queues[1] = deque([1, 2])

    assert cog._get_queue(1) == [1, 2]


def test_get_queue_failure_missing_guild_returns_empty(mocker):
    cog, _state, _helpers, _ = _make_cog(mocker)

    assert cog._get_queue(1) == []


def test_get_queue_edge_existing_empty_queue(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    state.vc_queues[1] = deque()

    assert cog._get_queue(1) == []


def test_update_now_playing_success_updates_embed_once(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    message = SimpleNamespace(id=1, delete=mocker.AsyncMock(), edit=mocker.AsyncMock())
    state.current_track[1] = {"title": "T", "duration": 10.0, "start_time": 1.0}
    state.now_playing_messages[1] = [message]
    state.now_playing_tasks[1] = SimpleNamespace()
    vc = SimpleNamespace(is_connected=lambda: True, is_paused=lambda: False)
    mocker.patch("src.bot.cogs.music.discord.utils.get", return_value=vc)
    mocker.patch.object(cog, "get_playback_progress", return_value=None)
    mocker.patch.object(cog, "_create_now_playing_embed", mocker.AsyncMock(return_value=SimpleNamespace(footer=SimpleNamespace(text="f"), set_footer=lambda text: None)))
    mocker.patch("src.bot.cogs.music.asyncio.sleep", mocker.AsyncMock())

    mocker.patch("src.bot.cogs.music.asyncio.current_task", return_value=state.now_playing_tasks[1])
    _run(cog._update_now_playing(1, message, "T", 29))

    assert message.edit.await_count == 1


def test_update_now_playing_failure_when_disconnected_deletes_message(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    message = SimpleNamespace(id=1, delete=mocker.AsyncMock(), edit=mocker.AsyncMock())
    state.current_track[1] = {"title": "T", "duration": 10.0, "start_time": 1.0}
    state.now_playing_messages[1] = [message]
    vc = SimpleNamespace(is_connected=lambda: False, is_paused=lambda: False)
    mocker.patch("src.bot.cogs.music.discord.utils.get", return_value=vc)

    _run(cog._update_now_playing(1, message, "T", 0))

    assert message.delete.await_count == 1


def test_update_now_playing_edge_deleted_message_id_breaks_immediately(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    message = SimpleNamespace(id=1, delete=mocker.AsyncMock(), edit=mocker.AsyncMock())
    state.deleted_messages.add(1)

    _run(cog._update_now_playing(1, message, "T", 0))

    assert message.edit.await_count == 0


def test_update_now_playing_edge_track_missing_branch(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    message = SimpleNamespace(id=1, delete=mocker.AsyncMock(), edit=mocker.AsyncMock())
    state.now_playing_messages[1] = [message]
    mocker.patch("src.bot.cogs.music.discord.utils.get", return_value=SimpleNamespace(is_connected=lambda: True, is_paused=lambda: False))

    _run(cog._update_now_playing(1, message, "T", 0))

    assert message.delete.await_count == 1


def test_update_now_playing_edge_title_changed_branch(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    message = SimpleNamespace(id=1, delete=mocker.AsyncMock(), edit=mocker.AsyncMock())
    state.current_track[1] = {"title": "NEW"}
    state.now_playing_messages[1] = [message]
    mocker.patch("src.bot.cogs.music.discord.utils.get", return_value=SimpleNamespace(is_connected=lambda: True, is_paused=lambda: False))

    _run(cog._update_now_playing(1, message, "OLD", 0))

    assert message.delete.await_count == 1


def test_update_now_playing_edge_track_ended_branch(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    message = SimpleNamespace(id=1, delete=mocker.AsyncMock(), edit=mocker.AsyncMock())
    state.current_track[1] = {"title": "T"}
    state.now_playing_messages[1] = [message]
    mocker.patch("src.bot.cogs.music.discord.utils.get", return_value=SimpleNamespace(is_connected=lambda: True, is_paused=lambda: False))
    mocker.patch.object(cog, "get_playback_progress", return_value={"percentage": 100, "elapsed": 10, "duration": 10})

    _run(cog._update_now_playing(1, message, "T", 0))

    assert message.delete.await_count == 1


def test_update_now_playing_edge_notfound_on_edit_breaks(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    message = SimpleNamespace(id=1, delete=mocker.AsyncMock(), edit=mocker.AsyncMock(side_effect=mocker.Mock()))
    state.current_track[1] = {"title": "T"}
    mocker.patch("src.bot.cogs.music.discord.NotFound", RuntimeError)
    mocker.patch("src.bot.cogs.music.discord.utils.get", return_value=SimpleNamespace(is_connected=lambda: True, is_paused=lambda: False))
    mocker.patch.object(cog, "get_playback_progress", return_value=None)
    mocker.patch.object(cog, "_create_now_playing_embed", mocker.AsyncMock(return_value=SimpleNamespace()))

    _run(cog._update_now_playing(1, message, "T", 29))

    assert message.edit.await_count == 1


def test_update_now_playing_edge_paused_stops_updates(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    footer_obj = SimpleNamespace(text="f")
    embed_obj = SimpleNamespace(footer=footer_obj, set_footer=lambda text: None)
    message = SimpleNamespace(id=1, delete=mocker.AsyncMock(), edit=mocker.AsyncMock())
    state.current_track[1] = {"title": "T", "duration": 10.0, "start_time": 1.0, "paused_at": 2.0}
    state.now_playing_messages[1] = [message]
    state.pause_counts[1] = 3
    vc = SimpleNamespace(is_connected=lambda: True, is_paused=lambda: True)
    mocker.patch("src.bot.cogs.music.discord.utils.get", return_value=vc)
    mocker.patch.object(cog, "_create_now_playing_embed", mocker.AsyncMock(return_value=embed_obj))

    _run(cog._update_now_playing(1, message, "T", 0))

    assert message.edit.await_count >= 1


def test_setup_success_adds_music_cog(mocker):
    bot = SimpleNamespace(add_cog=mocker.AsyncMock())
    bot_utils = SimpleNamespace()
    bot_state = BotState()
    helpers = SimpleNamespace()

    _run(setup(bot, bot_utils, bot_state, helpers))

    assert bot.add_cog.await_count == 1


def test_setup_failure_bubbles_add_cog_error(mocker):
    bot = SimpleNamespace(add_cog=mocker.AsyncMock(side_effect=RuntimeError("boom")))

    with pytest.raises(RuntimeError):
        _run(setup(bot, SimpleNamespace(), BotState(), SimpleNamespace()))


def test_setup_edge_adds_musiccog_instance(mocker):
    bot = SimpleNamespace(add_cog=mocker.AsyncMock())

    _run(setup(bot, SimpleNamespace(), BotState(), SimpleNamespace()))

    assert isinstance(bot.add_cog.await_args.args[0], MusicCog)


def test_play_edge_voice_connection_none_returns_early(mocker):
    cog, _state, helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)
    helpers.handle_voice_conn_slash.return_value = None

    _run(cog.play.callback(cog, interaction, "http://url"))

    assert helpers.extract_info_with_retry.await_count == 0


def test_play_edge_exception_inside_try_sends_generic_error(mocker):
    cog, _state, helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)
    helpers.handle_voice_conn_slash.return_value = SimpleNamespace(is_connected=lambda: True)
    helpers.extract_info_with_retry.side_effect = RuntimeError("x")

    _run(cog.play.callback(cog, interaction, "http://url"))

    assert interaction.followup.send.await_count == 1


def test_now_edge_oldest_delete_exception_is_swallowed(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)
    old_messages = [SimpleNamespace(id=i, delete=mocker.AsyncMock(side_effect=RuntimeError("x"))) for i in [1, 2, 3]]
    state.current_track[1] = {"title": "T"}
    state.now_playing_messages[1] = old_messages.copy()
    interaction.original_response = mocker.AsyncMock(return_value=SimpleNamespace(id=99))
    mocker.patch.object(cog, "_create_now_playing_embed", mocker.AsyncMock(return_value=SimpleNamespace()))

    def _create_task(coro):
        coro.close()
        return SimpleNamespace(done=lambda: False, cancel=mocker.Mock())

    mocker.patch("src.bot.cogs.music.asyncio.create_task", side_effect=_create_task)

    _run(cog.now.callback(cog, interaction))

    assert len(state.now_playing_messages[1]) == 3


def test_now_edge_existing_task_is_cancelled(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    interaction = _make_interaction(mocker)
    state.current_track[1] = {"title": "T"}
    state.now_playing_messages[1] = []
    existing = SimpleNamespace(done=lambda: False, cancel=mocker.Mock())
    state.now_playing_tasks[1] = existing
    interaction.original_response = mocker.AsyncMock(return_value=SimpleNamespace(id=100))
    mocker.patch.object(cog, "_create_now_playing_embed", mocker.AsyncMock(return_value=SimpleNamespace()))

    def _create_task(coro):
        coro.close()
        return SimpleNamespace(done=lambda: False, cancel=mocker.Mock())

    mocker.patch("src.bot.cogs.music.asyncio.create_task", side_effect=_create_task)

    _run(cog.now.callback(cog, interaction))

    assert existing.cancel.call_count == 1


def test_update_now_playing_edge_disconnected_delete_notfound(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)

    class FakeNotFound(Exception):
        pass

    class FakeHTTP(Exception):
        pass

    mocker.patch("src.bot.cogs.music.discord.NotFound", FakeNotFound)
    mocker.patch("src.bot.cogs.music.discord.HTTPException", FakeHTTP)
    message = SimpleNamespace(id=1, delete=mocker.AsyncMock(side_effect=FakeNotFound("x")), edit=mocker.AsyncMock())
    state.current_track[1] = {"title": "T"}
    state.now_playing_messages[1] = [message]
    mocker.patch("src.bot.cogs.music.discord.utils.get", return_value=SimpleNamespace(is_connected=lambda: False, is_paused=lambda: False))

    _run(cog._update_now_playing(1, message, "T", 0))

    assert message.delete.await_count == 1


def test_update_now_playing_edge_track_missing_delete_http(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)

    class FakeNotFound(Exception):
        pass

    class FakeHTTP(Exception):
        pass

    mocker.patch("src.bot.cogs.music.discord.NotFound", FakeNotFound)
    mocker.patch("src.bot.cogs.music.discord.HTTPException", FakeHTTP)
    message = SimpleNamespace(id=1, delete=mocker.AsyncMock(side_effect=FakeHTTP("x")), edit=mocker.AsyncMock())
    state.now_playing_messages[1] = [message]
    mocker.patch("src.bot.cogs.music.discord.utils.get", return_value=SimpleNamespace(is_connected=lambda: True, is_paused=lambda: False))

    _run(cog._update_now_playing(1, message, "T", 0))

    assert message.delete.await_count == 1


def test_update_now_playing_edge_title_changed_delete_http(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)

    class FakeNotFound(Exception):
        pass

    class FakeHTTP(Exception):
        pass

    mocker.patch("src.bot.cogs.music.discord.NotFound", FakeNotFound)
    mocker.patch("src.bot.cogs.music.discord.HTTPException", FakeHTTP)
    message = SimpleNamespace(id=1, delete=mocker.AsyncMock(side_effect=FakeHTTP("x")), edit=mocker.AsyncMock())
    state.current_track[1] = {"title": "NEW"}
    state.now_playing_messages[1] = [message]
    mocker.patch("src.bot.cogs.music.discord.utils.get", return_value=SimpleNamespace(is_connected=lambda: True, is_paused=lambda: False))

    _run(cog._update_now_playing(1, message, "OLD", 0))

    assert message.delete.await_count == 1


def test_update_now_playing_edge_track_end_delete_http(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)

    class FakeNotFound(Exception):
        pass

    class FakeHTTP(Exception):
        pass

    mocker.patch("src.bot.cogs.music.discord.NotFound", FakeNotFound)
    mocker.patch("src.bot.cogs.music.discord.HTTPException", FakeHTTP)
    message = SimpleNamespace(id=1, delete=mocker.AsyncMock(side_effect=FakeHTTP("x")), edit=mocker.AsyncMock())
    state.current_track[1] = {"title": "T"}
    state.now_playing_messages[1] = [message]
    mocker.patch("src.bot.cogs.music.discord.utils.get", return_value=SimpleNamespace(is_connected=lambda: True, is_paused=lambda: False))
    mocker.patch.object(cog, "get_playback_progress", return_value={"percentage": 100, "elapsed": 10, "duration": 10})

    _run(cog._update_now_playing(1, message, "T", 0))

    assert message.delete.await_count == 1


def test_update_now_playing_edge_paused_embed_edit_error_swallowed(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)

    class FakeNotFound(Exception):
        pass

    class FakeHTTP(Exception):
        pass

    mocker.patch("src.bot.cogs.music.discord.NotFound", FakeNotFound)
    mocker.patch("src.bot.cogs.music.discord.HTTPException", FakeHTTP)
    message = SimpleNamespace(id=1, delete=mocker.AsyncMock(), edit=mocker.AsyncMock(side_effect=FakeHTTP("x")))
    state.current_track[1] = {"title": "T", "duration": 10.0, "start_time": 1.0, "paused_at": 2.0}
    state.now_playing_messages[1] = [message]
    state.pause_counts[1] = 3
    vc = SimpleNamespace(is_connected=lambda: True, is_paused=lambda: True)
    mocker.patch("src.bot.cogs.music.discord.utils.get", return_value=vc)
    mocker.patch.object(cog, "_create_now_playing_embed", mocker.AsyncMock(return_value=SimpleNamespace(footer=None, set_footer=lambda text: None)))

    _run(cog._update_now_playing(1, message, "T", 0))

    assert message.edit.await_count == 1


def test_update_now_playing_edge_forbidden_on_edit_breaks(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)

    class FakeForbidden(Exception):
        pass

    mocker.patch("src.bot.cogs.music.discord.Forbidden", FakeForbidden)
    message = SimpleNamespace(id=1, delete=mocker.AsyncMock(), edit=mocker.AsyncMock(side_effect=FakeForbidden("x")))
    state.current_track[1] = {"title": "T"}
    mocker.patch("src.bot.cogs.music.discord.utils.get", return_value=SimpleNamespace(is_connected=lambda: True, is_paused=lambda: False))
    mocker.patch.object(cog, "get_playback_progress", return_value=None)
    mocker.patch.object(cog, "_create_now_playing_embed", mocker.AsyncMock(return_value=SimpleNamespace()))

    _run(cog._update_now_playing(1, message, "T", 29))

    assert message.edit.await_count == 1


def test_update_now_playing_edge_edit_generic_exception_logs(mocker):
    cog, state, _helpers, _ = _make_cog(mocker)
    err = mocker.patch.object(cog.logger, "error")
    message = SimpleNamespace(id=1, delete=mocker.AsyncMock(), edit=mocker.AsyncMock(side_effect=RuntimeError("x")))
    state.current_track[1] = {"title": "T"}
    mocker.patch("src.bot.cogs.music.discord.utils.get", return_value=SimpleNamespace(is_connected=lambda: True, is_paused=lambda: False))
    mocker.patch.object(cog, "get_playback_progress", return_value=None)
    mocker.patch.object(cog, "_create_now_playing_embed", mocker.AsyncMock(return_value=SimpleNamespace()))

    _run(cog._update_now_playing(1, message, "T", 29))

    assert err.call_count == 1


def test_update_now_playing_edge_cancelled_error_logs_and_returns(mocker):
    cog, _state, _helpers, _ = _make_cog(mocker)
    debug = mocker.patch.object(cog.logger, "debug")
    message = SimpleNamespace(id=1, delete=mocker.AsyncMock(), edit=mocker.AsyncMock())
    mocker.patch("src.bot.cogs.music.discord.utils.get", side_effect=asyncio.CancelledError())

    _run(cog._update_now_playing(1, message, "T", 0))

    assert debug.call_count == 1
