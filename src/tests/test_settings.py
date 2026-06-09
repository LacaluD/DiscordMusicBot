import pytest

from src.utils import settings as settings_module


def test_settings_tz_success_for_valid_timezone():
    s = settings_module.Settings(BOT_TOKEN="x", OWNER_ID=1, timezone="UTC")

    assert str(s.tz) == "UTC"


def test_settings_tz_failure_for_invalid_timezone():
    s = settings_module.Settings(
        BOT_TOKEN="x", OWNER_ID=1, timezone="Bad/Timezone")

    with pytest.raises(Exception):
        _ = s.tz


def test_settings_tz_edge_default_timezone_used():
    s = settings_module.Settings(BOT_TOKEN="x", OWNER_ID=1)

    assert str(s.tz) == "UTC"


def test_get_settings_returns_cached_instance():
    settings_module.get_settings.cache_clear()

    first = settings_module.get_settings()
    second = settings_module.get_settings()

    assert first is second


def test_get_settings_builds_settings_object():
    settings_module.get_settings.cache_clear()

    instance = settings_module.get_settings()

    assert isinstance(instance, settings_module.Settings)


def test_get_settings_edge_cache_clear_returns_new_instance():
    settings_module.get_settings.cache_clear()
    first = settings_module.get_settings()
    settings_module.get_settings.cache_clear()
    second = settings_module.get_settings()

    assert first is not second
