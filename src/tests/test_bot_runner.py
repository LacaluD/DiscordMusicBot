import asyncio
from types import SimpleNamespace

from src.bot import bot_runner


class FakeConnClosed(Exception):
    def __init__(self, code):
        super().__init__(f"closed {code}")
        self.code = code


class ConnectionClosed(Exception):
    def __init__(self, code):
        super().__init__(f"conn {code}")
        self.code = code


def test_create_loop_exception_handler_schedules_reconnect_for_4017(mocker):
    mocker.patch(
        "src.bot.bot_runner.discord.errors.ConnectionClosed", FakeConnClosed)

    vc = SimpleNamespace(
        disconnect=mocker.AsyncMock(),
        channel=SimpleNamespace(connect=mocker.AsyncMock()),
    )
    bot = SimpleNamespace(voice_clients=[vc])
    loop = SimpleNamespace(default_exception_handler=mocker.Mock())

    created = {}

    def fake_create_task(coro):
        created["coro"] = coro
        return SimpleNamespace()

    mocker.patch("src.bot.bot_runner.asyncio.create_task",
                 side_effect=fake_create_task)

    handler = bot_runner.create_loop_exception_handler(bot)
    handler(loop, {"exception": FakeConnClosed(4017)})

    asyncio.run(created["coro"])

    assert vc.disconnect.await_count == 1


def test_create_loop_exception_handler_falls_back_for_non_voice_errors(mocker):
    mocker.patch(
        "src.bot.bot_runner.discord.errors.ConnectionClosed", FakeConnClosed)
    bot = SimpleNamespace(voice_clients=[])
    loop = SimpleNamespace(default_exception_handler=mocker.Mock())

    handler = bot_runner.create_loop_exception_handler(bot)
    context = {"exception": RuntimeError("boom")}
    handler(loop, context)

    assert loop.default_exception_handler.call_count == 1


def test_create_loop_exception_handler_edge_reconnect_failures_are_swallowed(mocker):
    mocker.patch(
        "src.bot.bot_runner.discord.errors.ConnectionClosed", FakeConnClosed)
    vc = SimpleNamespace(
        disconnect=mocker.AsyncMock(
            side_effect=RuntimeError("disconnect failed")),
        channel=SimpleNamespace(connect=mocker.AsyncMock()),
    )
    bot = SimpleNamespace(voice_clients=[vc])
    loop = SimpleNamespace(default_exception_handler=mocker.Mock())
    created = {}

    mocker.patch(
        "src.bot.bot_runner.asyncio.create_task",
        side_effect=lambda coro: created.setdefault("coro", coro),
    )

    handler = bot_runner.create_loop_exception_handler(bot)
    handler(loop, {"exception": FakeConnClosed(4017)})

    asyncio.run(created["coro"])

    assert vc.disconnect.await_count == 1


def test_handle_restart_exception_success_for_connection_closed_4017(mocker):
    mocker.patch("src.bot.bot_runner.time.sleep")

    err = FakeConnClosed(4017)

    assert bot_runner.handle_restart_exception(err, restart_count=2) is True


def test_handle_restart_exception_success_for_message_containing_4017(mocker):
    mocker.patch("src.bot.bot_runner.time.sleep")

    err = RuntimeError("gateway closed with 4017")

    assert bot_runner.handle_restart_exception(err, restart_count=1) is True


def test_handle_restart_exception_failure_for_other_errors(mocker):
    log_error = mocker.patch("src.bot.bot_runner.logger.error")

    result = bot_runner.handle_restart_exception(
        RuntimeError("other"), restart_count=3)

    assert result is False and log_error.call_count == 1


def test_handle_restart_exception_edge_connectionclosed_without_4017_code(mocker):
    mocker.patch("src.bot.bot_runner.time.sleep")

    err = ConnectionClosed(4000)

    assert bot_runner.handle_restart_exception(err, restart_count=1) is False
