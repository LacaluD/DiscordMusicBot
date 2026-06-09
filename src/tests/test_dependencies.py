from pathlib import Path

import pytest

from src.utils import dependencies


def test_check_system_dependencies_success_all_found(mocker):
    deps = [
        {
            "name": "ffmpeg",
            "label": "FFmpeg",
            "type": "binary",
            "critical": True,
            "install_hints": {"Darwin": "brew install ffmpeg"},
        }
    ]
    mocker.patch("src.utils.dependencies._SYSTEM_DEPS", deps)
    mocker.patch("src.utils.dependencies.shutil.which",
                 return_value="/usr/bin/ffmpeg")

    assert dependencies.check_system_dependencies() is True


def test_check_system_dependencies_failure_noncritical_missing_returns_false(mocker):
    deps = [
        {
            "name": "x",
            "label": "X",
            "type": "binary",
            "critical": False,
            "install_hints": {"Darwin": "install"},
        }
    ]
    mocker.patch("src.utils.dependencies._SYSTEM_DEPS", deps)
    mocker.patch("src.utils.dependencies.shutil.which", return_value=None)

    assert dependencies.check_system_dependencies() is False


def test_check_system_dependencies_edge_raises_for_missing_critical(mocker):
    deps = [
        {
            "name": "x",
            "label": "CriticalX",
            "type": "binary",
            "critical": True,
            "install_hints": {"Darwin": "install"},
        }
    ]
    mocker.patch("src.utils.dependencies._SYSTEM_DEPS", deps)
    mocker.patch("src.utils.dependencies.shutil.which", return_value=None)

    with pytest.raises(RuntimeError):
        dependencies.check_system_dependencies()


def test_check_system_dependencies_library_fallback_path_success(mocker, tmp_path):
    lib_file = tmp_path / "libopus.so"
    lib_file.write_text("x")
    deps = [
        {
            "name": "opus",
            "label": "Opus",
            "type": "library",
            "critical": True,
            "install_hints": {"Darwin": "install"},
            "fallback_paths": {dependencies.PLATFORM: [str(lib_file)]},
        }
    ]
    mocker.patch("src.utils.dependencies._SYSTEM_DEPS", deps)
    mocker.patch("src.utils.dependencies.ctypes.util.find_library",
                 return_value=None)

    assert dependencies.check_system_dependencies() is True


def test_load_opus_success_when_already_loaded(mocker):
    mocker.patch("src.utils.dependencies.discord.opus.is_loaded",
                 return_value=True)
    load = mocker.patch("src.utils.dependencies.discord.opus.load_opus")

    assert dependencies.load_opus() is True and load.call_count == 0


def test_load_opus_success_after_loading_candidate(mocker):
    state = {"loaded": False}

    def fake_load(_path):
        state["loaded"] = True

    def fake_is_loaded():
        return state["loaded"]

    mocker.patch("src.utils.dependencies.discord.opus.load_opus",
                 side_effect=fake_load)
    mocker.patch("src.utils.dependencies.discord.opus.is_loaded",
                 side_effect=fake_is_loaded)
    mocker.patch("src.utils.dependencies.ctypes.util.find_library",
                 return_value="libopus.so")

    assert dependencies.load_opus() is True


def test_load_opus_failure_raises_when_all_candidates_fail(mocker):
    mocker.patch("src.utils.dependencies.discord.opus.is_loaded",
                 return_value=False)
    mocker.patch(
        "src.utils.dependencies.discord.opus.load_opus",
        side_effect=RuntimeError("cannot load"),
    )
    mocker.patch("src.utils.dependencies.ctypes.util.find_library",
                 return_value=None)

    with pytest.raises(RuntimeError):
        dependencies.load_opus()


def test_load_opus_edge_linux_path_branch(mocker):
    mocker.patch("src.utils.dependencies.PLATFORM", "Linux")
    state = {"loaded": False}

    def fake_load(_):
        state["loaded"] = True

    mocker.patch("src.utils.dependencies.discord.opus.load_opus",
                 side_effect=fake_load)
    mocker.patch(
        "src.utils.dependencies.discord.opus.is_loaded",
        side_effect=lambda: state["loaded"],
    )
    mocker.patch("src.utils.dependencies.ctypes.util.find_library",
                 return_value=None)

    assert dependencies.load_opus() is True


def test_load_opus_edge_windows_path_branch(mocker):
    mocker.patch("src.utils.dependencies.PLATFORM", "Windows")
    state = {"loaded": False}

    def fake_load(_):
        state["loaded"] = True

    mocker.patch("src.utils.dependencies.discord.opus.load_opus",
                 side_effect=fake_load)
    mocker.patch(
        "src.utils.dependencies.discord.opus.is_loaded",
        side_effect=lambda: state["loaded"],
    )
    mocker.patch("src.utils.dependencies.ctypes.util.find_library",
                 return_value=None)

    assert dependencies.load_opus() is True


def test_check_cache_dir_writable_success(mocker, tmp_path):
    cache_dir = tmp_path / "cache"
    mocker.patch("src.utils.dependencies.CACHE_DIR", str(cache_dir))
    mocker.patch("src.utils.dependencies.os.access", return_value=True)

    assert dependencies.check_cache_dir_writable() is True


def test_check_cache_dir_writable_failure_when_touch_fails(mocker, tmp_path):
    cache_dir = tmp_path / "cache"
    mocker.patch("src.utils.dependencies.CACHE_DIR", str(cache_dir))
    mocker.patch("src.utils.dependencies.os.access", return_value=True)
    mocker.patch("pathlib.Path.touch", side_effect=PermissionError("denied"))

    assert dependencies.check_cache_dir_writable() is False


def test_check_cache_dir_writable_edge_warns_when_dir_unavailable(mocker, tmp_path):
    cache_dir = tmp_path / "cache"
    warning = mocker.patch("src.utils.dependencies.logger.warning")
    mocker.patch("src.utils.dependencies.CACHE_DIR", str(cache_dir))
    mocker.patch("src.utils.dependencies.os.access", return_value=False)

    result = dependencies.check_cache_dir_writable()

    assert result is True and warning.call_count >= 1
