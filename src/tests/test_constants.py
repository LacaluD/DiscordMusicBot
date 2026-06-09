from src.utils import constants


def test_constants_message_keys_are_present():
    required = {"skip", "pause", "resume", "empty_queue", "no_url"}

    assert required.issubset(constants.CENTR_MESSAGES.keys())


def test_constants_edge_max_queue_is_positive():
    assert constants.MAX_QUEUE > 0


def test_constants_ffmpeg_options_contain_required_keys():
    assert {"before_options", "options"}.issubset(constants.FFMPEG_OPTIONS)
