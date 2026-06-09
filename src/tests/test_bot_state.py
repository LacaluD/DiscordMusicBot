from src.bot.bot_state import BotState


def test_bot_state_defaults_are_empty_collections():
    state = BotState()

    assert (
        state.vc_queues,
        state.current_track,
        state.now_playing_messages,
        state.deleted_messages,
        state.now_playing_tasks,
        state.pause_counts,
    ) == ({}, {}, {}, set(), {}, {})


def test_bot_state_instances_do_not_share_mutable_defaults():
    first = BotState()
    second = BotState()

    first.vc_queues[1] = "queue"

    assert second.vc_queues == {}


def test_bot_state_edge_mutation_roundtrip():
    state = BotState()
    state.pause_counts[1] = 3
    del state.pause_counts[1]

    assert state.pause_counts == {}
