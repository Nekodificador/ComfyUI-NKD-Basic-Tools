"""Color Warp and Merge hand their editor backdrop over in `ui` (temp files), not over
a pack route: the files exist, decode to what the editor expects, and the 16-bit
companion survives its hi/lo packing. Runs inside ComfyUI (needs comfy_api)."""
import os, sys, tempfile, types
import numpy as np
import torch
from PIL import Image

_PACK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(_PACK)))
import folder_paths

_pkg = types.ModuleType("nkdbt")
_pkg.__path__ = [_PACK]
sys.modules["nkdbt"] = _pkg

TMP = tempfile.mkdtemp()
folder_paths.get_temp_directory = lambda: TMP
folder_paths.get_output_directory = lambda: TMP

from nkdbt import nkd_color_warp as pack  # noqa: E402
from nkdbt import nkd_merge as merge  # noqa: E402


def _png(item):
    assert item["type"] == "temp" and item["subfolder"] == ""
    return np.asarray(Image.open(os.path.join(TMP, item["filename"])))


def test_color_warp_ui():
    rng = np.random.default_rng(0)
    img = torch.from_numpy(rng.random((2, 300, 500, 3)).astype(np.float32))
    out = pack.NKDColorWarp.execute(img, pack._IDENTITY, True, "my lut", unique_id="7")
    ui = out.ui
    assert ui["images"], "result preview kept"
    view = _png(ui["nkd_cw_source"][0])
    assert view.shape == (300, 500, 3)
    exp = (np.clip(img[0].numpy().astype(np.float64), 0, 1) * 255 + 0.5).astype(np.uint8)
    assert np.abs(view.astype(int) - exp).max() <= 1
    packed = _png(ui["nkd_cw_s16"][0]).astype(np.uint16)
    w = packed.shape[1] // 2
    s16 = (packed[:, :w] << 8) | packed[:, w:]
    step = int(np.ceil(500 / 256))
    ref = (img[0].numpy()[::step, ::step].astype(np.float64) * 65535 + 0.5).astype(np.uint16)
    assert np.array_equal(s16, ref)
    lut = ui["nkd_lut"][0]
    assert lut["type"] == "output" and lut["filename"].endswith(".cube")
    assert os.path.exists(os.path.join(TMP, lut["filename"]))


def test_merge_ui():
    bg = torch.rand(5, 200, 320, 3)
    fg = torch.rand(1, 100, 80, 4)
    out = merge.NKDMerge.execute(bg, fg, "fit", 1.0, "normal", '{"x":0.5,"y":0.5,"scale":1,"angle":0}')
    ui = out.ui
    bw, bh, fw, fh, n = ui["nkd_mg_size"]
    assert (bw, bh, fw, fh) == (320, 200, 80, 100) and n == 5
    strip_bg = _png(ui["nkd_mg_bg"][0])
    strip_fg = _png(ui["nkd_mg_fg"][0])
    assert strip_bg.shape[0] == 200 and strip_bg.shape[1] == 320 * n
    assert strip_fg.shape[1] == 80 * n and strip_fg.shape[-1] == 4


if __name__ == "__main__":
    test_color_warp_ui()
    test_merge_ui()
    print("ok")
