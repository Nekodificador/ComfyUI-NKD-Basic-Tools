"""NKDColorWarp — OKLab polar-mesh color grading baked to a 3D LUT."""
import json
import os
import numpy as np

try:
    from .color_core import mesh as _mesh, lut as _lut, cube as _cube, ryb as _ryb  # ComfyUI (package)
    from .helpers import _safe_join, _safe_name, temp_image_ref
except ImportError:
    from color_core import mesh as _mesh, lut as _lut, cube as _cube, ryb as _ryb   # standalone tests (sys.path)
    from helpers import _safe_join, _safe_name, temp_image_ref

_LUT_SIZE = 33
# Default mesh: columns anchored on the RYB wheel layout (engine OKLCh hues of
# 12 display-uniform spokes), so nodes sit exactly on the cells they edit.
_HUES = np.unwrap(_ryb.display_to_hue(np.arange(12) * 30.0), period=360.0)
_IDENTITY = json.dumps(_mesh.to_dict(_mesh.identity(hues=_HUES)))


def apply_mesh_to_batch(img, mesh_json, size=_LUT_SIZE):
    """Border helper. img: numpy (N,H,W,3) or (H,W,3) in [0,1]. Returns same shape/dtype."""
    arr = np.asarray(img)
    dtype = arr.dtype
    work = arr.astype(np.float64)
    m = _mesh.from_dict(json.loads(mesh_json)) if mesh_json else _mesh.identity()
    lut = _lut.bake(m, size=size)
    out = _lut.apply(lut, work)
    return out.astype(dtype)


def bake_cube(mesh_json, path, size=_LUT_SIZE, title="NKD Color Warp"):
    m = _mesh.from_dict(json.loads(mesh_json)) if mesh_json else _mesh.identity()
    _cube.write(path, _lut.bake(m, size=size), title=title)
    return path


# --- ComfyUI V3 node (only imported inside ComfyUI; guarded so tests skip it) ---
try:
    import torch
    from comfy_api.latest import ComfyExtension, io, ui  # noqa: F401
    import folder_paths

    try:
        from .helpers import preview_frames
    except ImportError:
        from helpers import preview_frames

    class NKDColorWarp(io.ComfyNode):
        @classmethod
        def define_schema(cls):
            return io.Schema(
                node_id="NKDColorWarp",
                display_name="😺NKD Color Warp",
                category="😺NKD Nodes/Basic",
                is_output_node=True,
                inputs=[
                    io.Image.Input("image"),
                    io.String.Input("mesh", multiline=True, default=_IDENTITY,
                                    socketless=True),
                    io.Boolean.Input("save_lut", default=False, display_name="Save LUT"),
                    io.String.Input("lut_name", default="nkd_color_warp", multiline=False, display_name="LUT Name"),
                ],
                hidden=[io.Hidden.unique_id],
                outputs=[io.Image.Output()],
            )

        @classmethod
        def execute(cls, image, mesh, save_lut, lut_name, unique_id=None):
            np_img = image.cpu().numpy().astype(np.float64)  # (N,H,W,3)
            out = apply_mesh_to_batch(np_img, mesh, size=_LUT_SIZE)
            out_t = torch.from_numpy(out).to(image.device).to(image.dtype)
            shown = ui.PreviewImage(preview_frames(out_t), cls=cls).as_dict()
            shown.update(source_ui(np_img))
            if save_lut:
                # In output/, and named in `ui` so the browser can offer it for
                # download: on a hosted server that is the only way to get it.
                out_dir = folder_paths.get_output_directory()
                name = _safe_name(lut_name, "nkd_color_warp") + ".cube"
                bake_cube(mesh, _safe_join(out_dir, name), size=_LUT_SIZE)
                shown["nkd_lut"] = [{"filename": name, "subfolder": "", "type": "output"}]
            return io.NodeOutput(out_t, ui=shown)

except Exception:  # not inside ComfyUI (e.g. running unit tests)
    NKDColorWarp = None


def source_ui(np_img) -> dict:
    """The editor's backdrop, as `ui` items: the first frame (<=1024px, 8-bit) and a
    16-bit companion (<=256px) for the viewer's scatter cloud, so strong warps don't
    magnify quantization into streaks. PNG has no 16-bit RGB in PIL, so the companion
    is stored as its high bytes beside its low bytes in one 8-bit image twice as wide.

    In `ui`, not a websocket push plus a route: ComfyUI sends `ui` again when the node
    is served from cache, so a run after a page reload brings the frame back, and a
    hosted service (Comfy Cloud) serves these files the same way it serves previews.
    Never raises: a missing backdrop must not fail a render."""
    try:
        frame = np.clip(np_img[0, ..., :3], 0.0, 1.0)  # first frame, HWC (float)
        sh, sw = frame.shape[:2]
        s_step = max(int(np.ceil(max(sh, sw) / 256)), 1)
        s16 = frame[::s_step, ::s_step]
        q = (s16 * 65535.0 + 0.5).astype(np.uint16)
        packed = np.concatenate([(q >> 8).astype(np.uint8), (q & 255).astype(np.uint8)], axis=1)
        longest = max(sh, sw)
        if longest > 1024:
            step = int(np.ceil(longest / 1024))
            frame = frame[::step, ::step]
        view = (frame * 255.0 + 0.5).astype(np.uint8)
        return {"nkd_cw_source": [temp_image_ref(view, "nkd_cw_source", compress_level=1)],
                "nkd_cw_s16": [temp_image_ref(packed, "nkd_cw_s16", compress_level=1)]}
    except Exception:
        return {}
