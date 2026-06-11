import asyncio
from collections import deque
from types import SimpleNamespace

import discord

from src.utils import handlers


def _run(coro):
    return asyncio.run(coro)


def test_if_single_track_slash_success_adds_track_and_starts_playback(mocker):
    interaction = SimpleNamespace(
        channel_id=10,
        followup=SimpleNamespace(send=mocker.AsyncMock()),
    )
    vc = SimpleNamespace(is_playing=mocker.Mock(return_value=False))
    extract = mocker.AsyncMock(
        return_value={"title": "T", "webpage_url": "u", "duration": 5})
    play_next = mocker.AsyncMock()
    queue = {1: deque()}
    current = {}

    _run(
        handlers.if_single_track_slash(
            interaction=interaction,
            guild_id=1,
            bot=SimpleNamespace(),
            current_track=current,
            vc_queues=queue,
            vc=vc,
            url="url",
            extract_info_with_retry=extract,
            play_next_slash=play_next,
        )
    )

    assert len(queue[1]) == 1 and play_next.await_count == 1


def test_if_single_track_slash_failure_when_metadata_invalid(mocker):
    interaction = SimpleNamespace(
        channel_id=10,
        followup=SimpleNamespace(send=mocker.AsyncMock()),
    )
    vc = SimpleNamespace(is_playing=mocker.Mock(return_value=False))

    _run(
        handlers.if_single_track_slash(
            interaction=interaction,
            guild_id=1,
            bot=SimpleNamespace(),
            current_track={},
            vc_queues={1: deque()},
            vc=vc,
            url="url",
            extract_info_with_retry=mocker.AsyncMock(return_value=None),
            play_next_slash=mocker.AsyncMock(),
        )
    )

    assert interaction.followup.send.await_count == 2


def test_if_single_track_slash_edge_when_already_playing_sends_queue_message(mocker):
    interaction = SimpleNamespace(
        channel_id=10,
        followup=SimpleNamespace(send=mocker.AsyncMock()),
    )
    vc = SimpleNamespace(is_playing=mocker.Mock(return_value=True))
    vc_queues = {1: deque()}

    _run(
        handlers.if_single_track_slash(
            interaction=interaction,
            guild_id=1,
            bot=SimpleNamespace(),
            current_track={},
            vc_queues=vc_queues,
            vc=vc,
            url="url",
            extract_info_with_retry=mocker.AsyncMock(
                return_value={"title": "T", "webpage_url": "u"}),
            play_next_slash=mocker.AsyncMock(),
        )
    )

    queue = vc_queues[1]
    assert len(queue) == 1
    assert queue[0][1] == "T"  # title
    assert queue[0][0] == "u"  # webpage_url
    assert interaction.followup.send.called  # просто что что-то отправили


def test_if_single_track_slash_failure_when_queue_full(mocker):
    interaction = SimpleNamespace(
        channel_id=10, followup=SimpleNamespace(send=mocker.AsyncMock()))
    vc = SimpleNamespace(is_playing=mocker.Mock(return_value=True))
    queue = {1: deque([(1, 2, 3)] * handlers.MAX_QUEUE)}

    _run(
        handlers.if_single_track_slash(
            interaction=interaction,
            guild_id=1,
            bot=SimpleNamespace(),
            current_track={},
            vc_queues=queue,
            vc=vc,
            url="url",
            extract_info_with_retry=mocker.AsyncMock(
                return_value={"title": "T", "webpage_url": "u"}),
            play_next_slash=mocker.AsyncMock(),
        )
    )

    assert any("Queue is full" in str(
        c.args[0]) for c in interaction.followup.send.await_args_list)


def test_if_single_track_slash_edge_client_exception_branch(mocker):
    interaction = SimpleNamespace(
        channel_id=10, followup=SimpleNamespace(send=mocker.AsyncMock()))
    vc = SimpleNamespace(is_playing=mocker.Mock(return_value=False))
    queue = {1: deque()}

    _run(
        handlers.if_single_track_slash(
            interaction=interaction,
            guild_id=1,
            bot=SimpleNamespace(),
            current_track={},
            vc_queues=queue,
            vc=vc,
            url="url",
            extract_info_with_retry=mocker.AsyncMock(
                return_value={"title": "T", "webpage_url": "u"}),
            play_next_slash=mocker.AsyncMock(
                side_effect=discord.errors.ClientException("busy")),
        )
    )

    assert any("Already playing audio" in str(
        c.args[0]) for c in interaction.followup.send.await_args_list)


def test_if_playlist_slash_success_adds_entries_and_starts_playing(mocker):
    interaction = SimpleNamespace(
        channel_id=10, followup=SimpleNamespace(send=mocker.AsyncMock()))
    vc = SimpleNamespace(is_playing=mocker.Mock(return_value=False))
    play_next = mocker.AsyncMock()
    queue = {1: deque()}
    info = {
        "entries": [
            {"title": "A", "webpage_url": "url-a", "duration": 1},
            {"title": "B", "webpage_url": "url-b", "duration": 2},
        ]
    }

    _run(
        handlers.if_playlist_slash(
            interaction=interaction,
            vc=vc,
            bot=SimpleNamespace(),
            current_track={},
            vc_queues=queue,
            guild_id=1,
            url="https://youtube.com/playlist",
            extract_info_with_retry=mocker.AsyncMock(return_value=info),
            play_next_slash=play_next,
        )
    )

    assert len(queue[1]) == 2 and play_next.await_count == 1


def test_if_playlist_slash_failure_when_metadata_invalid(mocker):
    interaction = SimpleNamespace(
        channel_id=10, followup=SimpleNamespace(send=mocker.AsyncMock()))

    _run(
        handlers.if_playlist_slash(
            interaction=interaction,
            vc=SimpleNamespace(is_playing=mocker.Mock(return_value=False)),
            bot=SimpleNamespace(),
            current_track={},
            vc_queues={1: deque()},
            guild_id=1,
            url="https://youtube.com/playlist",
            extract_info_with_retry=mocker.AsyncMock(return_value=None),
            play_next_slash=mocker.AsyncMock(),
        )
    )

    assert interaction.followup.send.await_count == 2


def test_if_playlist_slash_edge_skips_tracks_without_url_and_reports_failure(mocker):
    interaction = SimpleNamespace(
        channel_id=10, followup=SimpleNamespace(send=mocker.AsyncMock()))
    queue = {1: deque()}

    _run(
        handlers.if_playlist_slash(
            interaction=interaction,
            vc=SimpleNamespace(is_playing=mocker.Mock(return_value=False)),
            bot=SimpleNamespace(),
            current_track={},
            vc_queues=queue,
            guild_id=1,
            url="https://example.com/pl",
            extract_info_with_retry=mocker.AsyncMock(
                return_value={"entries": [{"title": "No URL"}]}),
            play_next_slash=mocker.AsyncMock(),
        )
    )

    assert len(queue[1]) == 0


def test_if_playlist_slash_failure_when_queue_already_full(mocker):
    interaction = SimpleNamespace(
        channel_id=10, followup=SimpleNamespace(send=mocker.AsyncMock()))
    queue = {1: deque([(1, 2, 3)] * handlers.MAX_QUEUE)}

    _run(
        handlers.if_playlist_slash(
            interaction=interaction,
            vc=SimpleNamespace(is_playing=mocker.Mock(return_value=False)),
            bot=SimpleNamespace(),
            current_track={},
            vc_queues=queue,
            guild_id=1,
            url="https://youtube.com/playlist",
            extract_info_with_retry=mocker.AsyncMock(
                return_value={"entries": [{"title": "A", "url": "u"}]}),
            play_next_slash=mocker.AsyncMock(),
        )
    )

    assert any("Queue is full" in str(
        c.args[0]) for c in interaction.followup.send.await_args_list)


def test_if_playlist_slash_edge_constructs_youtube_url_from_id(mocker):
    interaction = SimpleNamespace(
        channel_id=10, followup=SimpleNamespace(send=mocker.AsyncMock()))
    queue = {1: deque()}

    _run(
        handlers.if_playlist_slash(
            interaction=interaction,
            vc=SimpleNamespace(is_playing=mocker.Mock(return_value=True)),
            bot=SimpleNamespace(),
            current_track={},
            vc_queues=queue,
            guild_id=1,
            url="https://youtube.com/playlist",
            extract_info_with_retry=mocker.AsyncMock(
                return_value={"entries": [{"title": "A", "id": "xyz"}]}),
            play_next_slash=mocker.AsyncMock(),
        )
    )

    assert queue[1][0][0].endswith("watch?v=xyz")


def test_if_playlist_slash_edge_constructs_soundcloud_url_from_id(mocker):
    interaction = SimpleNamespace(
        channel_id=10, followup=SimpleNamespace(send=mocker.AsyncMock()))
    queue = {1: deque()}

    _run(
        handlers.if_playlist_slash(
            interaction=interaction,
            vc=SimpleNamespace(is_playing=mocker.Mock(return_value=True)),
            bot=SimpleNamespace(),
            current_track={},
            vc_queues=queue,
            guild_id=1,
            url="https://soundcloud.com/playlist",
            extract_info_with_retry=mocker.AsyncMock(
                return_value={"entries": [{"title": "A", "id": "xyz", "url": "sc-url"}]}),
            play_next_slash=mocker.AsyncMock(),
        )
    )

    assert queue[1][0][0] == "sc-url"


def test_if_playlist_slash_edge_constructs_soundcloud_fallback_from_id(mocker):
    interaction = SimpleNamespace(
        channel_id=10, followup=SimpleNamespace(send=mocker.AsyncMock()))
    queue = {1: deque()}

    _run(
        handlers.if_playlist_slash(
            interaction=interaction,
            vc=SimpleNamespace(is_playing=mocker.Mock(return_value=True)),
            bot=SimpleNamespace(),
            current_track={},
            vc_queues=queue,
            guild_id=1,
            url="https://soundcloud.com/playlist",
            extract_info_with_retry=mocker.AsyncMock(
                return_value={"entries": [{"title": "A", "id": "track-id"}]}),
            play_next_slash=mocker.AsyncMock(),
        )
    )

    assert queue[1][0][0] == "track-id"


def test_if_playlist_slash_edge_entry_exception_is_logged_and_continues(mocker):
    interaction = SimpleNamespace(
        channel_id=10, followup=SimpleNamespace(send=mocker.AsyncMock()))
    queue = {1: deque()}

    class BadEntry(dict):
        def get(self, *args, **kwargs):
            raise RuntimeError("bad")

    bad_entry = BadEntry({"x": 1})
    log_exc = mocker.patch("src.utils.handlers.log_exception_short")

    _run(
        handlers.if_playlist_slash(
            interaction=interaction,
            vc=SimpleNamespace(is_playing=mocker.Mock(return_value=True)),
            bot=SimpleNamespace(),
            current_track={},
            vc_queues=queue,
            guild_id=1,
            url="https://example.com/pl",
            extract_info_with_retry=mocker.AsyncMock(
                return_value={"entries": [bad_entry, {"title": "A", "webpage_url": "u"}]}),
            play_next_slash=mocker.AsyncMock(),
        )
    )

    assert log_exc.call_count == 1 and len(queue[1]) == 1


def test_if_playlist_slash_edge_reports_skipped_tracks_when_playlist_exceeds_capacity(mocker):
    interaction = SimpleNamespace(
        channel_id=10, followup=SimpleNamespace(send=mocker.AsyncMock()))
    queue = {1: deque([(1, 2, 3)] * (handlers.MAX_QUEUE - 1))}
    entries = [{"title": f"T{i}", "webpage_url": f"u{i}"} for i in range(3)]

    _run(
        handlers.if_playlist_slash(
            interaction=interaction,
            vc=SimpleNamespace(is_playing=mocker.Mock(return_value=True)),
            bot=SimpleNamespace(),
            current_track={},
            vc_queues=queue,
            guild_id=1,
            url="https://youtube.com/playlist",
            extract_info_with_retry=mocker.AsyncMock(
                return_value={"entries": entries}),
            play_next_slash=mocker.AsyncMock(),
        )
    )

    assert any("tracks were skipped" in str(
        c.args[0]) for c in interaction.followup.send.await_args_list)
