import importlib


def test_main_module_is_importable_for_coverage():
    module = importlib.import_module("main")

    assert callable(module.main)
