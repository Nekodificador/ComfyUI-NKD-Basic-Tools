"""Checks for NKD Mask Painter. Plain asserts, no framework.

    python tests/test_mask_painter.py
"""

import os
import sys
import tempfile
import types

_PACK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(_PACK)))

import numpy as np  # noqa: E402
import torch  # noqa: E402
from PIL import Image  # noqa: E402

import folder_paths  # noqa: E402

_pkg = types.ModuleType("nkdbt")
_pkg.__path__ = [_PACK]
sys.modules["nkdbt"] = _pkg

from nkdbt import nkd_mask_painter as mp  # noqa: E402

_TMP = tempfile.mkdtemp()
folder_paths.get_input_directory = lambda: os.path.join(_TMP, "input")
folder_paths.get_temp_directory = lambda: os.path.join(_TMP, "temp")
os.makedirs(os.path.join(_TMP, "input"), exist_ok=True)
os.makedirs(os.path.join(_TMP, "temp"), exist_ok=True)

H, W = 8, 10


def _save_layer(m):
    """A layer the way the frontend uploads one: white, mask in alpha, in input/nkd_masks."""
    a = (np.clip(m, 0, 1) * 255 + 0.5).astype(np.uint8)
    d = os.path.join(_TMP, "input", "nkd_masks")
    os.makedirs(d, exist_ok=True)
    name = f"nkd_mask_{abs(hash(a.tobytes()))}.png"
    Image.fromarray(np.dstack([np.full_like(a, 255)] * 3 + [a]), "RGBA").save(os.path.join(d, name))
    return f"nkd_masks/{name}"


def _run(layer="", mode="Use as start", mask=None, img=None, change="clear_mask", uid="1", props=None):
    """One run. `props`: the node's properties as the frontend sends them in the workflow."""
    wf = {"nodes": [{"id": uid, "type": "NKDMaskPainter", "properties": props or {}}]}
    mp.NKDMaskPainter.hidden = types.SimpleNamespace(unique_id=uid, extra_pnginfo={"workflow": wf})
    img = torch.zeros(1, H, W, 3) if img is None else img
    r = mp.NKDMaskPainter.execute(img, layer, change, mode, mask)
    return r.result[1][0].numpy(), r.ui


def _next_props(ui):
    """What the frontend keeps on the node after a run."""
    return {"nkd_image_fp": ui["nkd_fp"][0], "nkd_upstream_fp": ui["nkd_fp"][1]}


def _baked(ui):
    ref = ui["nkd_bake"][0]
    assert ref["type"] == "temp"
    png = Image.open(os.path.join(_TMP, "temp", ref["filename"])).convert("RGBA")
    return np.asarray(png.getchannel("A"), dtype=np.float32) / 255.0


def _left():
    m = np.zeros((H, W), np.float32); m[:, :5] = 1
    return m


def _top():
    m = np.zeros((H, W), np.float32); m[:4] = 1
    return m


def _input_files():
    return sorted(os.listdir(os.path.join(_TMP, "input", "nkd_masks"))) \
        if os.path.isdir(os.path.join(_TMP, "input", "nkd_masks")) else []


def test_layer_alpha_is_the_mask():
    name = _save_layer(_left())
    out, ui = _run(name, uid="a")
    assert np.allclose(out, _left()) and "nkd_bake" not in ui and "nkd_clear" not in ui


def test_set_ops_leave_the_layer_alone():
    name = _save_layer(_left())
    up = torch.from_numpy(_top()).unsqueeze(0)
    for mode, ref in (("Add", np.maximum(_left(), _top())),
                      ("Subtract", np.clip(_left() - _top(), 0, 1)),
                      ("Intersect", np.minimum(_left(), _top()))):
        out, ui = _run(name, mode, up, uid="b")
        assert np.allclose(out, ref, atol=1e-2), mode
        assert "nkd_bake" not in ui and "nkd_upstream" in ui, mode


def test_use_as_start_bakes_only_when_empty():
    up = torch.from_numpy(_top()).unsqueeze(0)
    out, ui = _run("", "Use as start", up, uid="c")
    assert np.allclose(out, _top()) and np.allclose(_baked(ui), _top(), atol=1e-2)
    out, ui = _run(_save_layer(_left()), "Use as start", up, uid="c")
    assert np.allclose(out, _left()) and "nkd_bake" not in ui


def test_replace_bakes_on_change_only():
    up = torch.from_numpy(_top()).unsqueeze(0)
    out, ui = _run("", "Replace", up, uid="d")
    assert np.allclose(out, _top()) and "nkd_bake" in ui
    out, ui = _run(_save_layer(_left()), "Replace", up, uid="d", props=_next_props(ui))
    assert np.allclose(out, _left()) and "nkd_bake" not in ui
    other = torch.from_numpy(_left()).unsqueeze(0)
    out, ui = _run(_save_layer(_left()), "Replace", other, uid="d", props=_next_props(ui))
    assert "nkd_bake" in ui


def test_image_change_clears():
    name = _save_layer(_left())
    _, ui = _run(name, img=torch.zeros(1, H, W, 3), uid="e")
    out, ui2 = _run(name, img=torch.ones(1, H, W, 3), uid="e", props=_next_props(ui))
    assert out.max() == 0 and ui2["nkd_clear"] == [1]
    out, ui3 = _run(name, img=torch.zeros(1, H, W, 3), change="keep_mask", uid="e",
                    props=_next_props(ui2))
    assert np.allclose(out, _left()) and "nkd_clear" not in ui3
    # No fingerprint on the node (first run, or an API run): nothing to compare, keep it.
    out, ui4 = _run(name, img=torch.ones(1, H, W, 3), uid="e")
    assert np.allclose(out, _left()) and "nkd_clear" not in ui4


def test_state_is_per_node_not_per_server():
    # Two users, same node id, different images: each run compares only to its own workflow.
    name = _save_layer(_left())
    _, ui_a = _run(name, img=torch.zeros(1, H, W, 3), uid="7")
    _, ui_b = _run(name, img=torch.ones(1, H, W, 3), uid="7")
    out, ui = _run(name, img=torch.zeros(1, H, W, 3), uid="7", props=_next_props(ui_a))
    assert np.allclose(out, _left()) and "nkd_clear" not in ui


def test_subgraph_node_properties():
    wf = {"nodes": [{"id": 12, "type": "sg-uuid", "properties": {}}],
          "definitions": {"subgraphs": [{"id": "sg-uuid", "nodes": [
              {"id": 5, "type": "NKDMaskPainter", "properties": {"nkd_image_fp": "abc"}}]}]}}
    assert mp._node_properties(wf, "12:5") == {"nkd_image_fp": "abc"}
    assert mp._node_properties(wf, "12:6") == {}
    assert mp._node_properties({}, "3") == {}


def test_legacy_backup_is_migrated():
    d = os.path.join(_TMP, "input", "nkd_masks")
    os.makedirs(d, exist_ok=True)
    Image.fromarray((_left() * 255).astype(np.uint8)).save(os.path.join(d, "9_mask.png"))
    out, ui = _run("$9-3", uid="9")
    assert np.allclose(out, _left()) and np.allclose(_baked(ui), _left(), atol=1e-2)
    out, ui = _run("$5-1", uid="5")
    assert out.max() == 0 and ui["nkd_clear"] == [1]


def _data_url(m):
    """The layer as the frontend sends it to a server that is not the user's own."""
    import base64
    with open(os.path.join(_TMP, "input", _save_layer(m)), "rb") as f:
        return "data:image/png;base64," + base64.b64encode(f.read()).decode("ascii")


def test_layer_can_travel_in_the_prompt():
    out, ui = _run(_data_url(_left()), uid="p")
    assert np.allclose(out, _left()) and "nkd_bake" not in ui


def test_second_run_with_only_a_mask_wired():
    # Run 1 bakes the upstream mask; the frontend adopts it and, on a server where its
    # upload never reaches the run, sends it back inside the prompt.
    up = torch.from_numpy(_top()).unsqueeze(0)
    _, ui = _run("", "Use as start", up, uid="q")
    out, ui = _run(_data_url(_baked(ui)), "Use as start", up, uid="q", props=_next_props(ui))
    assert np.allclose(out, _top(), atol=1e-2) and "nkd_bake" not in ui and "nkd_clear" not in ui


def test_nothing_written_to_input():
    before = _input_files()
    up = torch.from_numpy(_top()).unsqueeze(0)
    for mode in ("Use as start", "Replace", "Add"):
        _run("", mode, up, uid="w")
    _run("$9-3", uid="9")
    assert _input_files() == before


def test_layer_is_resized_to_the_image():
    name = _save_layer(np.ones((4, 5), np.float32))
    out, _ = _run(name, uid="f")
    assert out.shape == (H, W) and out.min() > 0.99


if __name__ == "__main__":
    fns = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"ok  {fn.__name__}")
    print(f"\n{len(fns)} tests passed")
