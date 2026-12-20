# coding: utf-8
"""
A painted layer reaches the node as a file name or as the PNG itself in a `data:` URL,
and both give the same picture. The URL comes from outside, so it is bounded. Plain asserts.

    python tests/test_painted_layer.py
"""
import base64
import io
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
folder_paths.get_input_directory = lambda: _TMP
folder_paths.get_temp_directory = lambda: _TMP

from nkdbt import helpers, nkd_paint  # noqa: E402

PREFIX = "data:image/png;base64,"


def _bytes(img, fmt="PNG"):
    buf = io.BytesIO()
    img.save(buf, fmt)
    return buf.getvalue()


def _url(raw):
    return PREFIX + base64.b64encode(raw).decode("ascii")


def _layer():
    px = np.zeros((64, 96, 4), np.uint8)
    px[:20, :30] = (255, 40, 0, 255)
    px[30:, 60:] = (0, 90, 200, 128)
    return Image.fromarray(px)


def _run(layer):
    nkd_paint.NKDPaint.hidden = types.SimpleNamespace(unique_id="1")
    return nkd_paint.NKDPaint.execute(layer, 96, 64, "#101010").result


def test_file_and_data_url_agree():
    raw = _bytes(_layer())
    with open(os.path.join(_TMP, "l.png"), "wb") as f:
        f.write(raw)
    for a, b in zip(_run("l.png"), _run(_url(raw))):
        assert torch.equal(a, b)
    mask = _run(_url(raw))[3][0]
    assert mask[5, 5] == 1 and mask[5, 80] == 0 and abs(mask[50, 80] - 128 / 255) < 1e-6


def test_nothing_painted():
    image, painted, _, mask, inverted = _run("")
    assert torch.equal(image, painted) and mask.max() == 0 and inverted.min() == 1


def _refused(value, word):
    try:
        helpers.open_layer(value, "X")
    except ValueError as e:
        assert word in str(e) and len(str(e)) < 300, e
        return
    raise AssertionError(f"accepted {value[:60]!r}")


def test_bad_layers_are_refused():
    raw = _bytes(_layer())
    _refused("data:image/jpeg;base64," + base64.b64encode(_bytes(Image.new("RGB", (4, 4)), "JPEG")).decode(), "PNG")
    _refused(_url(_bytes(Image.new("RGB", (4, 4)), "JPEG")), "read")        # a JPEG that says PNG
    _refused(PREFIX + "not base64 !!", "read")
    _refused(_url(raw[:60]), "read")                                        # cut short
    _refused(PREFIX + "A" * helpers._LAYER_MAX_CHARS, "too big")
    _refused(_url(_bytes(Image.new("L", (5000, 4000)))), "larger")          # small file, huge picture
    _refused("../outside.png", "not found")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
