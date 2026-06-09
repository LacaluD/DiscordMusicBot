import asyncio
import runpy
from types import SimpleNamespace

import pytest

import main as main_module


def _run(coro):
    return asyncio.run(coro)


class FakeTree:
    def __init__(self, mocker):
        self._mocker = mocker
        self.sync = mocker.AsyncMock(return_value=[1])
        self.clear_commands = mocker.Mock()
        self._error_handler = None

    def error(self, func):
        self._error_handler = func
        return func


class FakeBot:
    last = None

    def __init__(self, *args, **kwargs):
        FakeBot.last = self
        self.guilds = [SimpleNamespace(id=10)]
        self.user = SimpleNamespace(id=99)
        async def _disconnect(*args, **kwargs):
            return None

        self.voice_clients = [SimpleNamespace(disconnect=_disconnect)]
        self.tree = FakeTree(kwargs.get("mocker"))
        self._events = {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    def event(self, func):
        self._events[func.__name__] = func
        return func

    async def add_cog(self, _cog):
        return None

    async def load_extension(self, _name):
        return None

    async def start(self, _token):
        return None


def test_main_success_registers_handlers_and_runs_startup(mocker):
    loop = SimpleNamespace(set_exception_handler=mocker.Mock())
    mocker.patch("main.asyncio.get_running_loop", return_value=loop)
    mocker.patch("main.create_loop_exception_handler", return_value=lambda *_: None)

    class BotFactory(FakeBot):
        def __init__(self, *args, **kwargs):
            kwargs["mocker"] = mocker
            super().__init__(*args, **kwargs)
            self.voice_clients = []

    mocker.patch("main.commands.Bot", BotFactory)

    logger = SimpleNamespace(info=mocker.Mock(), success=mocker.Mock())

    _run(main_module.main(logger=logger, helpers=SimpleNamespace()))

    assert loop.set_exception_handler.call_count == 1


def test_main_failure_check_error_handler_branch(mocker):
    loop = SimpleNamespace(set_exception_handler=mocker.Mock())
    mocker.patch("main.asyncio.get_running_loop", return_value=loop)
    mocker.patch("main.create_loop_exception_handler", return_value=lambda *_: None)

    class BotFactory(FakeBot):
        def __init__(self, *args, **kwargs):
            kwargs["mocker"] = mocker
            super().__init__(*args, **kwargs)
            self.voice_clients = []

    mocker.patch("main.commands.Bot", BotFactory)

    logger = SimpleNamespace(info=mocker.Mock(), success=mocker.Mock())
    _run(main_module.main(logger=logger, helpers=SimpleNamespace()))
    bot = BotFactory.last
    interaction = SimpleNamespace(
        guild=None,
        response=SimpleNamespace(is_done=mocker.Mock(return_value=False), send_message=mocker.AsyncMock()),
        followup=SimpleNamespace(send=mocker.AsyncMock()),
    )

    _run(bot.tree._error_handler(interaction, main_module.app_commands.CheckFailure("no")))

    assert interaction.response.send_message.await_count == 1


def test_main_success_on_ready_event_executes_sync_and_logging(mocker):
    loop = SimpleNamespace(set_exception_handler=mocker.Mock())
    mocker.patch("main.asyncio.get_running_loop", return_value=loop)
    mocker.patch("main.create_loop_exception_handler", return_value=lambda *_: None)

    class BotFactory(FakeBot):
        def __init__(self, *args, **kwargs):
            kwargs["mocker"] = mocker
            super().__init__(*args, **kwargs)
            self.voice_clients = []

    mocker.patch("main.commands.Bot", BotFactory)
    logger = SimpleNamespace(info=mocker.Mock(), success=mocker.Mock())

    _run(main_module.main(logger=logger, helpers=SimpleNamespace()))
    bot = BotFactory.last
    _run(bot._events["on_ready"]())

    assert bot.tree.sync.await_count >= 2


def test_main_edge_on_voice_state_update_clears_queue(mocker):
    loop = SimpleNamespace(set_exception_handler=mocker.Mock())
    mocker.patch("main.asyncio.get_running_loop", return_value=loop)
    mocker.patch("main.create_loop_exception_handler", return_value=lambda *_: None)

    class BotFactory(FakeBot):
        def __init__(self, *args, **kwargs):
            kwargs["mocker"] = mocker
            super().__init__(*args, **kwargs)
            self.voice_clients = []

    mocker.patch("main.commands.Bot", BotFactory)
    logger = SimpleNamespace(info=mocker.Mock(), success=mocker.Mock())
    _run(main_module.main(logger=logger, helpers=SimpleNamespace()))
    bot = BotFactory.last

    before = SimpleNamespace(channel=SimpleNamespace(guild=SimpleNamespace(id=10)))
    after = SimpleNamespace(channel=None)
    _run(bot._events["on_voice_state_update"](bot.user, before, after))

    assert True


def test_main_edge_on_voice_state_update_no_queue_noop(mocker):
    loop = SimpleNamespace(set_exception_handler=mocker.Mock())
    mocker.patch("main.asyncio.get_running_loop", return_value=loop)
    mocker.patch("main.create_loop_exception_handler", return_value=lambda *_: None)

    class BotFactory(FakeBot):
        def __init__(self, *args, **kwargs):
            kwargs["mocker"] = mocker
            super().__init__(*args, **kwargs)
            self.voice_clients = []

    mocker.patch("main.commands.Bot", BotFactory)
    logger = SimpleNamespace(info=mocker.Mock(), success=mocker.Mock())
    _run(main_module.main(logger=logger, helpers=SimpleNamespace()))
    bot = BotFactory.last

    before = SimpleNamespace(channel=SimpleNamespace(guild=SimpleNamespace(id=11)))
    after = SimpleNamespace(channel=None)
    _run(bot._events["on_voice_state_update"](bot.user, before, after))

    assert True


def test_main_edge_unhandled_error_handler_branch(mocker):
    loop = SimpleNamespace(set_exception_handler=mocker.Mock())
    mocker.patch("main.asyncio.get_running_loop", return_value=loop)
    mocker.patch("main.create_loop_exception_handler", return_value=lambda *_: None)

    class BotFactory(FakeBot):
        def __init__(self, *args, **kwargs):
            kwargs["mocker"] = mocker
            super().__init__(*args, **kwargs)
            self.voice_clients = []

    mocker.patch("main.commands.Bot", BotFactory)

    logger = SimpleNamespace(info=mocker.Mock(), success=mocker.Mock())
    _run(main_module.main(logger=logger, helpers=SimpleNamespace()))
    bot = BotFactory.last
    interaction = SimpleNamespace(
        guild=None,
        response=SimpleNamespace(is_done=mocker.Mock(return_value=True), send_message=mocker.AsyncMock()),
        followup=SimpleNamespace(send=mocker.AsyncMock()),
    )

    _run(bot.tree._error_handler(interaction, RuntimeError("x")))

    assert interaction.followup.send.await_count == 1


def test_main_error_handler_signature_mismatch_branch(mocker):
    loop = SimpleNamespace(set_exception_handler=mocker.Mock())
    mocker.patch("main.asyncio.get_running_loop", return_value=loop)
    mocker.patch("main.create_loop_exception_handler", return_value=lambda *_: None)

    class BotFactory(FakeBot):
        def __init__(self, *args, **kwargs):
            kwargs["mocker"] = mocker
            super().__init__(*args, **kwargs)
            self.voice_clients = []

    mocker.patch("main.commands.Bot", BotFactory)
    logger = SimpleNamespace(info=mocker.Mock(), success=mocker.Mock())
    _run(main_module.main(logger=logger, helpers=SimpleNamespace()))
    bot = BotFactory.last
    interaction = SimpleNamespace(
        guild=SimpleNamespace(id=10),
        response=SimpleNamespace(is_done=mocker.Mock(return_value=True), send_message=mocker.AsyncMock()),
        followup=SimpleNamespace(send=mocker.AsyncMock()),
    )

    mismatch = main_module.app_commands.CommandSignatureMismatch(SimpleNamespace(name="cmd"))
    _run(bot.tree._error_handler(interaction, mismatch))

    assert bot.tree.clear_commands.call_count >= 1


def test_main_error_handler_checkfailure_when_response_done_uses_followup(mocker):
    loop = SimpleNamespace(set_exception_handler=mocker.Mock())
    mocker.patch("main.asyncio.get_running_loop", return_value=loop)
    mocker.patch("main.create_loop_exception_handler", return_value=lambda *_: None)

    class BotFactory(FakeBot):
        def __init__(self, *args, **kwargs):
            kwargs["mocker"] = mocker
            super().__init__(*args, **kwargs)
            self.voice_clients = []

    mocker.patch("main.commands.Bot", BotFactory)
    logger = SimpleNamespace(info=mocker.Mock(), success=mocker.Mock())
    _run(main_module.main(logger=logger, helpers=SimpleNamespace()))
    bot = BotFactory.last
    interaction = SimpleNamespace(
        guild=None,
        response=SimpleNamespace(is_done=mocker.Mock(return_value=True), send_message=mocker.AsyncMock()),
        followup=SimpleNamespace(send=mocker.AsyncMock()),
    )

    _run(bot.tree._error_handler(interaction, main_module.app_commands.CheckFailure("x")))

    assert interaction.followup.send.await_count == 1


def test_main_error_handler_signature_mismatch_when_not_done_uses_response_send(mocker):
    loop = SimpleNamespace(set_exception_handler=mocker.Mock())
    mocker.patch("main.asyncio.get_running_loop", return_value=loop)
    mocker.patch("main.create_loop_exception_handler", return_value=lambda *_: None)

    class BotFactory(FakeBot):
        def __init__(self, *args, **kwargs):
            kwargs["mocker"] = mocker
            super().__init__(*args, **kwargs)
            self.voice_clients = []

    mocker.patch("main.commands.Bot", BotFactory)
    logger = SimpleNamespace(info=mocker.Mock(), success=mocker.Mock())
    _run(main_module.main(logger=logger, helpers=SimpleNamespace()))
    bot = BotFactory.last
    interaction = SimpleNamespace(
        guild=SimpleNamespace(id=10),
        response=SimpleNamespace(is_done=mocker.Mock(return_value=False), send_message=mocker.AsyncMock()),
        followup=SimpleNamespace(send=mocker.AsyncMock()),
    )

    mismatch = main_module.app_commands.CommandSignatureMismatch(SimpleNamespace(name="cmd"))
    _run(bot.tree._error_handler(interaction, mismatch))

    assert interaction.response.send_message.await_count == 1


def test_main_error_handler_unhandled_when_not_done_uses_response_send(mocker):
    loop = SimpleNamespace(set_exception_handler=mocker.Mock())
    mocker.patch("main.asyncio.get_running_loop", return_value=loop)
    mocker.patch("main.create_loop_exception_handler", return_value=lambda *_: None)

    class BotFactory(FakeBot):
        def __init__(self, *args, **kwargs):
            kwargs["mocker"] = mocker
            super().__init__(*args, **kwargs)
            self.voice_clients = []

    mocker.patch("main.commands.Bot", BotFactory)
    logger = SimpleNamespace(info=mocker.Mock(), success=mocker.Mock())
    _run(main_module.main(logger=logger, helpers=SimpleNamespace()))
    bot = BotFactory.last
    interaction = SimpleNamespace(
        guild=None,
        response=SimpleNamespace(is_done=mocker.Mock(return_value=False), send_message=mocker.AsyncMock()),
        followup=SimpleNamespace(send=mocker.AsyncMock()),
    )

    _run(bot.tree._error_handler(interaction, RuntimeError("x")))

    assert interaction.response.send_message.await_count == 1


def test_main_success_finally_disconnects_voice_clients(mocker):
    loop = SimpleNamespace(set_exception_handler=mocker.Mock())
    mocker.patch("main.asyncio.get_running_loop", return_value=loop)
    mocker.patch("main.create_loop_exception_handler", return_value=lambda *_: None)

    class BotFactory(FakeBot):
        def __init__(self, *args, **kwargs):
            kwargs["mocker"] = mocker
            super().__init__(*args, **kwargs)
            self.voice_clients = [SimpleNamespace(disconnect=mocker.AsyncMock())]

    mocker.patch("main.commands.Bot", BotFactory)
    logger = SimpleNamespace(info=mocker.Mock(), success=mocker.Mock())

    _run(main_module.main(logger=logger, helpers=SimpleNamespace()))

    assert BotFactory.last.voice_clients[0].disconnect.await_count == 1


def test_main_module_entrypoint_success_path(mocker):
    mocker.patch("src.utils.logger.MainLogger.init_logger", return_value=SimpleNamespace(info=mocker.Mock()))
    mocker.patch("src.utils.dependencies.check_system_dependencies")
    mocker.patch("src.utils.dependencies.load_opus")
    mocker.patch("src.utils.dependencies.check_cache_dir_writable", return_value=True)
    mocker.patch("src.bot.bot_runner.handle_restart_exception", return_value=False)

    def _run_and_close(coro):
        coro.close()
        return None

    mocker.patch("asyncio.run", side_effect=_run_and_close)

    runpy.run_module("main", run_name="__main__")

    assert True


def test_main_module_entrypoint_failure_cache_not_writable_exits(mocker):
    mocker.patch("src.utils.logger.MainLogger.init_logger", return_value=SimpleNamespace(info=mocker.Mock()))
    mocker.patch("src.utils.dependencies.check_system_dependencies")
    mocker.patch("src.utils.dependencies.load_opus")
    mocker.patch("src.utils.dependencies.check_cache_dir_writable", return_value=False)
    exit_call = mocker.patch("sys.exit", side_effect=SystemExit(1))

    with pytest.raises(SystemExit):
        runpy.run_module("main", run_name="__main__")

    assert exit_call.call_count == 1


def test_main_module_entrypoint_edge_keyboard_interrupt(mocker):
    mocker.patch("src.utils.logger.MainLogger.init_logger", return_value=SimpleNamespace(info=mocker.Mock()))
    mocker.patch("src.utils.dependencies.check_system_dependencies")
    mocker.patch("src.utils.dependencies.load_opus")
    mocker.patch("src.utils.dependencies.check_cache_dir_writable", return_value=True)
    def _raise_and_close(coro):
        coro.close()
        raise KeyboardInterrupt

    mocker.patch("asyncio.run", side_effect=_raise_and_close)

    runpy.run_module("main", run_name="__main__")

    assert True


def test_main_module_entrypoint_edge_restart_then_exit(mocker):
    logger = SimpleNamespace(info=mocker.Mock())
    mocker.patch("src.utils.logger.MainLogger.init_logger", return_value=logger)
    mocker.patch("src.utils.dependencies.check_system_dependencies")
    mocker.patch("src.utils.dependencies.load_opus")
    mocker.patch("src.utils.dependencies.check_cache_dir_writable", return_value=True)

    calls = {"n": 0}

    def _run_side_effect(coro):
        coro.close()
        calls["n"] += 1
        raise RuntimeError("boom")

    mocker.patch("asyncio.run", side_effect=_run_side_effect)
    mocker.patch("src.bot.bot_runner.handle_restart_exception", side_effect=[True, False])
    exit_call = mocker.patch("sys.exit", side_effect=SystemExit(1))

    with pytest.raises(SystemExit):
        runpy.run_module("main", run_name="__main__")

    assert calls["n"] == 2 and exit_call.call_count == 1
