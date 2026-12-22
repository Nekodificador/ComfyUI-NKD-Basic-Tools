"""The editors' backdrops travel in `ui` as temp files. Color Warp and Merge hand their editor backdrop over in `ui` (temp files), not over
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


def test_every_editor_gets_its_frame():
    """Each node with an editor returns the frame it ran on as a top-level file list
    (the only shape a hosted server uploads), with the full size beside it."""
    import importlib
    load = lambda m: importlib.import_module("nkdbt." + m)
    img, mask = torch.rand(1, 60, 1400, 3), torch.rand(1, 60, 1400)
    img[:, :, 700:] = 0                                  # asymmetric: a flip would show
    cases = {
        "nkd_paint": ("NKDPaint", ("", 64, 64, "#000000", False, img), 2048),
        "nkd_mask_painter": ("NKDMaskPainter", (img, "", "clear_mask"), 1024),
        "nkd_crop": ("NKDCrop", (img,), 1024),
        "nkd_vector_mask": ("NKDVectorMask", (img, "[]", 0, 0.0, False), 1024),
        "nkd_path_blur": ("NKDPathBlur", (img, "[]", 1.0, 0.0), 1024),
        "nkd_field_blur": ("NKDFieldBlur", (img, "[]", 4.0, 1.0), 1024),
        "nkd_curves": ("NKDCurves", (img, "{}", mask), 512),
        "nkd_gradient_map": ("NKDGradientMap", None, 512),
        "nkd_gradient_generate": ("NKDGradientGenerate", (64, 64, "Linear", "{}", "{}", img), 512),
        "nkd_frequency": ("NKDFrequencySeparate", (img, "Gaussian", 4, 0.1, "Divide", "Color", False), 512),
    }
    for module, (name, args, cap) in cases.items():
        cls = getattr(load(module), name)
        cls.hidden = types.SimpleNamespace(unique_id="3", extra_pnginfo=None, prompt=None)
        if args is None:
            shown = cls.execute(image=img, ramp="{}", invert=False, strength=1.0, mask=mask).ui
        else:
            shown = cls.execute(*args).ui
        px = _png(shown["nkd_src"][0])
        assert max(px.shape[:2]) <= cap and px.shape[2] == 3, (name, px.shape)
        assert px[:, :px.shape[1] // 3].mean() > 60 and px[:, -px.shape[1] // 3:].max() == 0, name
        assert shown["nkd_src_size"] == [1400, 60], (name, shown["nkd_src_size"])
        if args is None or mask is args[-1]:
            assert _png(shown["nkd_src_mask"][0]).shape == px.shape[:2], name


if __name__ == "__main__":
    test_every_editor_gets_its_frame()
    test_color_warp_ui()
    test_merge_ui()
    print("ok")
