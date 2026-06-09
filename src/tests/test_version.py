import importlib
import sys


def _reload_version_module():
    sys.modules.pop("version", None)
    return importlib.import_module("version")


def test_version_reads_git_metadata_success(mocker):
    mocker.patch("subprocess.check_output", side_effect=[b"42\n", b"abc123\n"])

    module = _reload_version_module()

    assert (module.__build__, module.__commit__) == ("42", "abc123")


def test_version_falls_back_to_dev_on_error(mocker):
    mocker.patch("subprocess.check_output",
                 side_effect=RuntimeError("git unavailable"))

    module = _reload_version_module()

    assert (module.__build__, module.__commit__) == ("__dev__", "__dev__")


def test_version_strips_whitespace_from_git_output(mocker):
    mocker.patch("subprocess.check_output",
                 side_effect=[b" 9 \n", b" 1a2b \n"])

    module = _reload_version_module()

    assert (module.__build__, module.__commit__) == ("9", "1a2b")
