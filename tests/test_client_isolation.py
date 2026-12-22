# coding: utf-8
"""
One browser session never sees another's frames. Plain asserts, no framework.

    python custom_nodes/ComfyUI-NKD-Basic-Tools/tests/test_client_isolation.py

Node ids are the same small numbers in everyone's graph. The backdrop cache was
keyed by node id alone, so on a server more than one person uses, the preview
routes could serve the picture another person ran through their node "5". And
where those routes are off, nothing a run saw may stay in memory at all.
"""
import os
import sys
import tempfile
import types

import torch

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
COMFY = os.path.dirname(os.path.dirname(REPO))
sys.path.insert(0, COMFY)
_pkg = types.ModuleType("nkdbt")
_pkg.__path__ = [REPO]
sys.modules["nkdbt"] = _pkg


_fake = types.SimpleNamespace(client_id=None)   # PromptServer.instance
sys.modules["server"] = types.SimpleNamespace(PromptServer=types.SimpleNamespace(instance=_fake))

import folder_paths  # noqa: E402

_TMP = tempfile.mkdtemp()
folder_paths.get_temp_directory = lambda: _TMP

from nkdbt import helpers  # noqa: E402


def _frame(v):
    return torch.full((1, 4, 6, 3), v)


def test_cache_is_keyed_per_session():
    _fake.client_id = "alice"
    helpers.source_ui("5", _frame(0.2), mask=torch.ones(1, 4, 6))
    _fake.client_id = "bob"
    helpers.source_ui("5", _frame(0.8))

    a = helpers.cached_source("5", "alice")
    b = helpers.cached_source("5", "bob")
    assert a is not None and b is not None
    assert a[2][0] == round(0.2 * 255) and b[2][0] == round(0.8 * 255)
    assert helpers.cached_mask("5", "alice") is not None
    assert helpers.cached_mask("5", "bob") is None      # bob ran without a mask
    # a request that names no session, or the wrong one, gets nothing
    assert helpers.cached_source("5", "mallory") is None
    assert helpers.cached_source("5", "-") is None


def test_no_session_keys_by_node():
    # A run queued through the plain API has no client id.
    _fake.client_id = None
    helpers.source_ui("7", _frame(0.5))
    assert helpers.cached_source("7") is not None


def test_nothing_is_kept_without_routes():
    _fake.client_id = "erin"
    os.environ["COMFY_CLOUD"] = "true"
    try:
        shown = helpers.source_ui("9", _frame(0.3), mask=torch.ones(1, 4, 6))
    finally:
        os.environ.pop("COMFY_CLOUD")
    assert shown["nkd_src"], "the editor still gets its backdrop"
    assert helpers.cached_source("9", "erin") is None
    assert helpers.cached_mask("9", "erin") is None


def test_cache_is_bounded():
    for i in range(helpers._SOURCE_CACHE_MAX + 5):
        _fake.client_id = f"s{i}"
        helpers.source_ui("1", _frame(0.1))
    assert len(helpers._SOURCE_CACHE) <= helpers._SOURCE_CACHE_MAX


def test_local_routes_switch():
    env = dict(os.environ)
    try:
        os.environ.pop("COMFY_CLOUD", None)
        os.environ.pop("NKD_LOCAL_ROUTES", None)
        assert helpers.local_routes_enabled()
        os.environ["COMFY_CLOUD"] = "1"
        assert not helpers.local_routes_enabled()
        os.environ["COMFY_CLOUD"] = "false"
        assert helpers.local_routes_enabled()
        os.environ["NKD_LOCAL_ROUTES"] = "0"
        assert not helpers.local_routes_enabled()
    finally:
        os.environ.clear()
        os.environ.update(env)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
