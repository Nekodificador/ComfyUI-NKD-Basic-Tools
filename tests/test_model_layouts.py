# coding: utf-8
"""
The face and matting weights load from either layout. Plain asserts, no framework.

    python custom_nodes/ComfyUI-NKD-Basic-Tools/tests/test_model_layouts.py

Two layouts exist in the wild for the same LivePortrait weights: the originals
(KlingTeam/LivePortrait, nested under `liveportrait/base_models/...`, .pth) and
Kijai's safetensors conversion, flat in `models/liveportrait`. Comfy Cloud and
ComfyUI-LivePortraitKJ have the second; this pack used to look only for the
first, and with no network that meant the face nodes failed on first use.
ViTMatte has the same story one folder shallower.
"""
import importlib
import os
import sys
import tempfile
import types

import torch
import yaml
from safetensors.torch import save_file

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
COMFY = os.path.dirname(os.path.dirname(REPO))
sys.path.insert(0, COMFY)
_pkg = types.ModuleType("nkdbt")
_pkg.__path__ = [REPO]
sys.modules["nkdbt"] = _pkg

import folder_paths  # noqa: E402

core = importlib.import_module("nkdbt.nkd_face_core")
StitchNet = importlib.import_module(
    "nkdbt.nkd_liveportrait.modules.stitching_retargeting_network").StitchingRetargetingNetwork

_TMP = tempfile.mkdtemp()
folder_paths.models_dir = _TMP


def _touch(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "wb").close()


def test_weight_path_prefers_original_then_flat():
    lp = os.path.join(_TMP, "liveportrait")
    # nothing there: the original path, which is where a download goes
    assert os.path.normpath(core.weight_path("landmark")) == os.path.join(lp, "liveportrait", "landmark.onnx")
    assert set(core.missing_weights()) == set(core.WEIGHTS)

    for key, rel in core.ALT_WEIGHTS.items():
        _touch(os.path.join(lp, rel))
    assert core.missing_weights() == [], core.missing_weights()
    assert os.path.normpath(core.weight_path("motion_extractor")) == os.path.join(lp, "motion_extractor.safetensors")

    _touch(os.path.join(lp, core.WEIGHTS["landmark"]))
    assert os.path.normpath(core.weight_path("landmark")) == os.path.join(lp, "liveportrait", "landmark.onnx")


def _stitch_nets():
    cfg_path = os.path.join(REPO, "nkd_liveportrait", "config", "models.yaml")
    with open(cfg_path, "r", encoding="utf-8") as fh:
        st = yaml.safe_load(fh)["model_params"]["stitching_retargeting_module_params"]
    torch.manual_seed(0)
    return {name: StitchNet(**st[name]) for name in ("stitching", "lip", "eye")}, st


def test_stitching_both_layouts_load_the_same_weights():
    nets, st_cfg = _stitch_nets()
    ckpt_names = {"stitching": "retarget_shoulder", "lip": "retarget_mouth", "eye": "retarget_eye"}

    # the original .pth: nested dicts, keys carry DDP's "module." prefix
    original = {ckpt_names[n]: {"module." + k: v.clone() for k, v in net.state_dict().items()}
                for n, net in nets.items()}
    # Kijai's .safetensors: one flat dict, "<name>_module.<param>"
    flat = {f"{ckpt_names[n]}_module.{k}": v.clone().contiguous()
            for n, net in nets.items() for k, v in net.state_dict().items()}
    path = os.path.join(_TMP, "stitch.safetensors")
    save_file(flat, path)
    flat_loaded = core.load_state(path)

    for name, ckpt_key in ckpt_names.items():
        a = core.stitching_state(original, ckpt_key)
        b = core.stitching_state(flat_loaded, ckpt_key)
        assert a.keys() == b.keys() == nets[name].state_dict().keys(), name
        for k in a:
            assert torch.equal(a[k], b[k]), (name, k)
        fresh = StitchNet(**st_cfg[name])
        fresh.load_state_dict(b)            # strict: every key present, none extra


def test_stitching_missing_net_is_an_error():
    try:
        core.stitching_state({"retarget_eye_module.x": torch.zeros(1)}, "retarget_mouth")
    except KeyError:
        return
    raise AssertionError("an empty sub-dict must not load silently")


def test_load_state_pth_is_weights_only():
    path = os.path.join(_TMP, "w.pth")
    torch.save({"a": torch.ones(2)}, path)
    assert torch.equal(core.load_state(path)["a"], torch.ones(2))


def test_vitmatte_dir_both_layouts():
    try:
        mp = importlib.import_module("nkdbt.vitmatte_core")
    except Exception as exc:  # needs ComfyUI's native SAM3
        print(f"skip vitmatte layout check: {exc}")
        return
    deep = os.path.join(_TMP, "vm_deep")
    flat = os.path.join(_TMP, "vm_flat")
    mp.VITMATTE_DIR, mp.VITMATTE_ALT_DIR = deep, flat
    assert mp._vitmatte_dir() is None
    for f in mp.VITMATTE_FILES:
        _touch(os.path.join(flat, f))
    assert mp._vitmatte_dir() == flat
    for f in mp.VITMATTE_FILES:
        _touch(os.path.join(deep, f))
    assert mp._vitmatte_dir() == deep


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
