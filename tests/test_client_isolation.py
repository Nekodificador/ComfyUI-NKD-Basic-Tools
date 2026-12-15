# coding: utf-8
"""
One browser session never sees another's frames. Plain asserts, no framework.

    python custom_nodes/ComfyUI-NKD-Basic-Tools/tests/test_client_isolation.py

Node ids are the same small numbers in everyone's graph. The backdrop cache was
keyed by node id alone and the websocket push had no `sid`, so on a server more
than one person uses, the editor of one person's node "5" could show — and the
preview routes could serve — the picture another person ran through their "5".
"""
import os
import sys
import types

import torch

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
COMFY = os.path.dirname(os.path.dirname(REPO))
sys.path.insert(0, COMFY)
_pkg = types.ModuleType("nkdbt")
_pkg.__path__ = [REPO]
sys.modules["nkdbt"] = _pkg


class _FakeServer:
    """Stands in for PromptServer.instance: records every send_sync."""

    def __init__(self):
        self.client_id = None
        self.sent = []

    def send_sync(self, event, data, sid=None):
        self.sent.append((event, data, sid))


_fake = _FakeServer()
sys.modules["server"] = types.SimpleNamespace(PromptServer=types.SimpleNamespace(instance=_fake))

from nkdbt import helpers  # noqa: E402


def _frame(v):
    return torch.full((1, 4, 6, 3), v)


def test_push_is_keyed_and_sent_per_session():
    _fake.sent.clear()
    _fake.client_id = "alice"
    helpers.push_source("5", _frame(0.2), mask=torch.ones(1, 4, 6))
    _fake.client_id = "bob"
    helpers.push_source("5", _frame(0.8))

    a = helpers.cached_source("5", "alice")
    b = helpers.cached_source("5", "bob")
    assert a is not None and b is not None
    assert a[2][0] == round(0.2 * 255) and b[2][0] == round(0.8 * 255)
    assert helpers.cached_mask("5", "alice") is not None
    assert helpers.cached_mask("5", "bob") is None      # bob ran without a mask
    # a request that names no session, or the wrong one, gets nothing
    assert helpers.cached_source("5", "mallory") is None
    assert helpers.cached_source("5", "-") is None

    sids = [sid for _, _, sid in _fake.sent]
    assert sids == ["alice", "bob"], sids


def test_send_to_client_uses_the_executing_session():
    _fake.sent.clear()
    _fake.client_id = "carol"
    helpers.send_to_client("nkd-x", {"node": "1"})
    helpers.send_to_client("nkd-x", {"node": "1"}, client="dave")
    assert [sid for _, _, sid in _fake.sent] == ["carol", "dave"]


def test_no_session_keeps_comfyui_default():
    # A run queued through the plain API has no client id: ComfyUI's own default
    # (sid None) is kept, and the cache key is the node id as before.
    _fake.sent.clear()
    _fake.client_id = None
    helpers.push_source("7", _frame(0.5))
    assert helpers.cached_source("7") is not None
    assert _fake.sent[-1][2] is None


def test_cache_is_bounded():
    for i in range(helpers._SOURCE_CACHE_MAX + 5):
        _fake.client_id = f"s{i}"
        helpers.push_source("1", _frame(0.1))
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
