# coding: utf-8
"""
The Face Rig hands its editor the posed face and the handles' places in `ui`, so the
editor works where the preview route does not exist. The engine is a stand-in: no weights.

    python tests/test_face_rig_ui.py
"""
import os
import sys
import tempfile
import types

import numpy as np
import torch
from PIL import Image

_PACK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(_PACK)))
import folder_paths  # noqa: E402

_pkg = types.ModuleType("nkdbt")
_pkg.__path__ = [_PACK]
sys.modules["nkdbt"] = _pkg

_TMP = tempfile.mkdtemp()
folder_paths.get_temp_directory = lambda: _TMP

from nkdbt import nkd_face_rig as rig  # noqa: E402

H, W = 600, 700


class _Engine:
    def __init__(self):
        self.prepared = 0
        self.landmark = types.SimpleNamespace(run=lambda img, lmk: lmk + 10)

    def prepare(self, rgb, crop_factor, face_index):
        self.prepared += 1
        lmk = np.random.default_rng(0).uniform(100, 400, (203, 2)).astype(np.float32)
        return types.SimpleNamespace(lmk_crop=lmk, crop_512=np.zeros((512, 512, 3), np.uint8),
                                     mask_ori=np.ones((H, W, 3), np.float32), settled=True,
                                     crop_valid=(0.1, 0.0, 1.0, 1.0))

    def render(self, src, exp, rot, paste=True, **kw):
        return np.full((H, W, 3) if paste else (512, 512, 3), 200, np.uint8)

    render_sided = lambda self, src, l, r, rot, **kw: self.render(src, l, rot, **kw)


_fake = _Engine()
rig.Engine = types.SimpleNamespace(get=lambda: _fake)
sys.modules["nkdbt.nkd_face_rig_engine"].Engine = rig.Engine


def _run():
    rig.NKDFaceRig.hidden = types.SimpleNamespace(unique_id="4")
    return rig.NKDFaceRig.execute(torch.rand(1, H, W, 3), '{"w":{"au12_L":0.5}}', 1.5, 1.0, True, 0)


def test_editor_gets_face_and_handles():
    shown = _run().ui
    f = shown["nkd_fr_face"][0]                        # top-level list: the shape a host uploads
    assert f["type"] == "temp"
    px = np.asarray(Image.open(os.path.join(_TMP, f["filename"])))
    assert px.shape == (512, 512, 3) and px[256, 256, 0] > 150
    info = shown["nkd_fr_rig"][0]
    assert set(info["anchors"]) == {"brow_L", "brow_R", "lid_L", "lid_R", "gaze",
                                    "corner_L", "corner_R", "lips", "jaw"}
    assert set(info["outlines"]) == {"brow_L", "brow_R", "eye_L", "eye_R", "lips"}
    assert info["crop_valid"] == [0.1, 0.0, 1.0, 1.0] and info["settled"] is True
    assert all(a["lo"] < a["hi"] for a in info["axes"]) and len(info["axes"]) > 10
    import json
    json.dumps(shown)


def test_source_kept_only_for_the_preview_route():
    rig._SOURCES.clear()
    _run()
    assert len(rig._SOURCES) == 1
    rig._SOURCES.clear()
    os.environ["COMFY_CLOUD"] = "true"
    try:
        _run()
    finally:
        os.environ.pop("COMFY_CLOUD")
    assert not rig._SOURCES


def test_detector_is_used_by_one_thread_at_a_time():
    # The live preview (server thread) and a run (worker thread) share the detector.
    import threading
    import time
    from nkdbt.nkd_face_core import FaceDetector

    class _Net:
        busy = clashes = 0

        def setInputSize(self, _):
            self.clashes += self.busy
            self.busy = 1
            time.sleep(0.02)

        setScoreThreshold = lambda self, _: None

        def detect(self, _):
            self.busy = 0
            return 0, None

    det = FaceDetector.__new__(FaceDetector)
    det.net = _Net()
    threads = [threading.Thread(target=det.detect, args=(np.zeros((8, 8, 3), np.uint8),)) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert det.net.clashes == 0


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
