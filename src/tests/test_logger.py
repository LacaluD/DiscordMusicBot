import logging
from unittest.mock import patch

from src.utils import logger as logger_module


def test_intercept_handler_emit_success_uses_named_level(mocker):
    opt = mocker.Mock()
    opt.log = mocker.Mock()
    mocker.patch.object(logger_module.logger, "opt", return_value=opt)
    mocker.patch.object(
        logger_module.logger,
        "level",
        return_value=type("Level", (), {"name": "INFO"})(),
    )

    record = logging.LogRecord(
        "n", logging.INFO, __file__, 1, "hello", (), None)
    logger_module.InterceptHandler().emit(record)

    assert opt.log.call_count == 1


def test_intercept_handler_emit_fallback_levelno_on_unknown_level(mocker):
    opt = mocker.Mock()
    opt.log = mocker.Mock()
    mocker.patch.object(logger_module.logger, "opt", return_value=opt)
    mocker.patch.object(logger_module.logger, "level",
                        side_effect=ValueError())

    record = logging.LogRecord("n", 25, __file__, 1, "hello", (), None)
    logger_module.InterceptHandler().emit(record)

    assert opt.log.call_args.args[0] == 25


def test_mainlogger_get_format_edge_colorized_contains_tags():
    fmt = logger_module.MainLogger().get_format(colorize=True)

    assert "<green>" in fmt


def test_mainlogger_ensure_log_path_exists_creates_paths(mocker):
    mkdir = mocker.patch("pathlib.Path.mkdir")
    touch = mocker.patch("pathlib.Path.touch")

    logger_module.MainLogger().ensure_log_path_exists()

    assert mkdir.call_count == 1 and touch.call_count == 1


def test_mainlogger_init_logger_success_returns_logger(mocker):
    main_logger = logger_module.MainLogger()
    mocker.patch.object(main_logger, "ensure_log_path_exists")
    remove = mocker.patch.object(main_logger.logger, "remove")
    add = mocker.patch.object(main_logger.logger, "add")
    success = mocker.patch.object(main_logger.logger, "success")
    basic = mocker.patch("src.utils.logger.logging.basicConfig")

    result = main_logger.init_logger()

    assert result is main_logger.logger and remove.call_count == 1 and add.call_count == 2 and success.call_count == 1 and basic.call_count == 1


def test_format_exception_short_without_traceback_returns_single_line():
    exc = Exception("x")

    assert logger_module.format_exception_short(exc) == "Exception: x"


def test_format_exception_short_with_traceback_contains_exception_name():
    try:
        raise RuntimeError("boom")
    except RuntimeError as err:
        text = logger_module.format_exception_short(err, limit=1)

    assert "RuntimeError: boom" in text


def test_format_exception_short_edge_empty_extracted_traceback(mocker):
    mocker.patch("src.utils.logger.traceback.extract_tb", return_value=[])
    try:
        raise RuntimeError("boom")
    except RuntimeError as err:
        text = logger_module.format_exception_short(err)

    assert text == "RuntimeError: boom"


def test_format_exception_short_edge_relative_to_failure_uses_absolute_filename(mocker):
    try:
        raise RuntimeError("boom")
    except RuntimeError as err:
        with patch("pathlib.Path.relative_to", side_effect=ValueError("no rel")):
            text = logger_module.format_exception_short(err)

    assert "RuntimeError: boom" in text


def test_log_exception_short_uses_requested_level(mocker):
    log_call = mocker.patch.object(logger_module.logger, "warning")

    logger_module.log_exception_short(Exception("x"), level="warning")

    assert log_call.call_count == 1


def test_log_exception_short_falls_back_to_error_for_unknown_level(mocker):
    mocker.patch.object(logger_module.logger, "unknown", None, create=True)
    err_call = mocker.patch.object(logger_module.logger, "error")

    logger_module.log_exception_short(Exception("x"), level="unknown")

    assert err_call.call_count >= 1
