"""😺NKD Mask Painter — paint a mask straight on the node, over any image the graph made.

Transport is 😺NKD Paint's: the frontend paints a white RGBA layer, uploads it to
`input/nkd_masks/` under the SHA-1 of the PNG, and only that filename travels in the
socketless `image` string. The mask is the layer's alpha. Same content, same name, so
the execution cache keys on the mask for free.

The upstream `mask` is combined here, every run:
  Add / Subtract / Intersect: set operations on (painted, upstream). Nothing is baked,
    the painted layer stays what you painted.
  Use as start / Replace: the upstream is BAKED into the layer. This run outputs it
    straight away; the baked layer goes to the frontend as a temp file (`nkd_bake`),
    which uploads it like a painted one and adopts its name. Use as start bakes when
    nothing is painted, Replace whenever the upstream changes.
The upstream itself is also written to temp (`nkd_upstream`) so the editor can show
the combined result before the next run, and Reseed can bake it by hand.

The node writes nothing to input/ and keeps nothing between runs in the server: "did
the image (or the upstream mask) change since the last run" compares against
fingerprints the frontend stores on the node (`properties.nkd_image_fp`,
`nkd_upstream_fp`), which reach this run inside the workflow (`extra_pnginfo`). So it
behaves the same on a shared or hosted server, where runs land on different machines.

Workflows from before carry a `$<node>-<n>` id in `image`; their mask lives in the old
backup `input/nkd_masks/<node>_mask.png` (L, 255 = masked) and is migrated on first run.
"""
import hashlib
import io as _bio
import os

import folder_paths
import node_helpers
import numpy as np
import torch
from PIL import Image as PILImage
from typing_extensions import override

from comfy_api.latest import ComfyExtension, io

from .helpers import _safe_annotated_path, _safe_join, _safe_name, node_id, push_source

_SUBFOLDER = "nkd_masks"

def _fp(t: torch.Tensor) -> str:
    """Cheap content fingerprint (shape, five samples and the sum of the first frame),
    as a short hex string the frontend can keep on the node."""
    t = t[0].cpu().float()
    h, w = int(t.shape[0]), int(t.shape[1])
    pts = [t[0, 0], t[0, w - 1], t[h - 1, 0], t[h - 1, w - 1], t[h // 2, w // 2]]
    key = repr((tuple(t.shape), *(round(p.sum().item(), 6) for p in pts), round(t.sum().item(), 3)))
    return hashlib.sha1(key.encode()).hexdigest()[:16]


def _node_properties(workflow, uid: str) -> dict:
    """`properties` of node `uid` in the workflow the frontend sent with the prompt.
    A node inside a subgraph has a path id ("12:5"): the subgraph instance at the top,
    then the node inside that subgraph's definition. {} when it can't be found (an API
    run carries no workflow), which reads as "first run"."""
    try:
        subgraphs = {g["id"]: g for g in (workflow.get("definitions") or {}).get("subgraphs") or []}
        nodes = workflow.get("nodes") or []
        found = None
        for part in str(uid).split(":"):
            found = next((n for n in nodes if str(n.get("id")) == part), None)
            if found is None:
                return {}
            nodes = (subgraphs.get(found.get("type")) or {}).get("nodes") or []
        props = (found or {}).get("properties")
        return props if isinstance(props, dict) else {}
    except Exception:
        return {}


def _resize(m: np.ndarray, h: int, w: int) -> np.ndarray:
    if m.shape == (h, w):
        return m
    u8 = PILImage.fromarray((np.clip(m, 0, 1) * 255 + 0.5).astype(np.uint8))
    return np.asarray(u8.resize((w, h), PILImage.BILINEAR), dtype=np.float32) / 255.0


def _load_layer(value: str, uid: str) -> np.ndarray | None:
    """The painted mask, [H,W] float 1 = masked, at the file's own size. None = nothing painted."""
    value = (value or "").strip()
    if value.startswith("$"):
        p = _safe_join(folder_paths.get_input_directory(), _SUBFOLDER,
                       _safe_name(uid.replace(":", "_"), "node") + "_mask.png")
        if not p or not os.path.isfile(p):
            return None
        return np.asarray(node_helpers.pillow(PILImage.open, p).convert("L"), dtype=np.float32) / 255.0
    if not value:
        return None
    p = _safe_annotated_path(value)
    if not p or not os.path.isfile(p):
        raise ValueError(f"😺NKD Mask Painter: mask file not found in ComfyUI's input folder: {value!r}")
    png = node_helpers.pillow(PILImage.open, p).convert("RGBA")
    return np.asarray(png.getchannel("A"), dtype=np.float32) / 255.0


def _bake_layer(m: np.ndarray) -> dict:
    """A baked mask, the way the frontend stores one (white, mask in alpha), as a temp
    file for the frontend to upload and adopt. Named by content."""
    a = (np.clip(m, 0, 1) * 255 + 0.5).astype(np.uint8)
    rgba = np.dstack([np.full_like(a, 255)] * 3 + [a])
    buf = _bio.BytesIO()
    PILImage.fromarray(rgba, "RGBA").save(buf, format="PNG", compress_level=4)
    name = "nkd_mask_bake_" + hashlib.sha1(buf.getvalue()).hexdigest()[:16] + ".png"
    with open(os.path.join(folder_paths.get_temp_directory(), name), "wb") as f:
        f.write(buf.getvalue())
    return {"filename": name, "subfolder": "", "type": "temp"}


def _save_upstream(m: np.ndarray) -> dict:
    # Named by content, not by node id: node ids repeat across users on a shared server.
    u8 = (np.clip(m, 0, 1) * 255 + 0.5).astype(np.uint8)
    name = "nkd_mask_painter_up_" + hashlib.sha1(u8.tobytes()).hexdigest()[:16] + ".png"
    PILImage.fromarray(u8).save(os.path.join(folder_paths.get_temp_directory(), name), compress_level=1)
    return {"filename": name, "subfolder": "", "type": "temp"}


def _ui(bake: dict | None, clear: bool, upstream: dict | None, image_fp: str,
        upstream_fp: str | None) -> dict:
    """What the frontend acts on after a run. `nkd_bake`: a layer to adopt.
    `nkd_clear`: wipe the layer. `nkd_fp`: [image fingerprint, upstream fingerprint or
    ""] to keep on the node for the next run's comparison."""
    d = {"nkd_fp": [image_fp, upstream_fp or ""]}
    if bake is not None:
        d["nkd_bake"] = [bake]
    elif clear:
        d["nkd_clear"] = [1]
    if upstream is not None:
        d["nkd_upstream"] = [upstream]
    return d


class NKDMaskPainter(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="NKDMaskPainter",
            display_name="😺NKD Mask Painter",
            category="😺NKD Nodes/Masking",
            description=(
                "Paint a mask straight on the node, over any image the graph made. "
                "Brush, eraser and lasso fill. Outputs the image, the mask and its inverse. "
                "Instantiate the node multiple times for independent masks."
            ),
            inputs=[
                io.Image.Input("images"),
                io.String.Input("image", default="", socketless=True),
                io.Combo.Input(
                    "on_image_change",
                    options=["clear_mask", "keep_mask"],
                    default="clear_mask",
                    display_name="On Image Change",
                    tooltip="clear_mask: wipe the painted mask when the input image changes.\n"
                            "keep_mask: keep the painted mask even when the input image changes.",
                ),
                io.Combo.Input(
                    "mask_input_mode",
                    options=["Use as start", "Replace", "Add",
                             "Subtract", "Intersect", "Disconnected"],
                    default="Use as start",
                    display_name="Mask Input Mode",
                    tooltip=(
                        "How to combine the optional `mask` input with what you have painted:\n"
                        "Use as start: copy the upstream mask into the canvas when nothing is "
                        "painted yet. After that your edits stick.\n"
                        "Replace: copy the upstream mask into the canvas every time it changes.\n"
                        "Add: painted plus upstream.\n"
                        "Subtract: painted minus upstream.\n"
                        "Intersect: only where both are set.\n"
                        "Add, Subtract and Intersect never touch what you painted: the editor "
                        "shows the result, Reseed copies the upstream mask into the canvas.\n"
                        "Disconnected: the input is connected but ignored."
                    ),
                ),
                io.Mask.Input(
                    "mask",
                    optional=True,
                    tooltip="Optional upstream mask to start from or combine with what you paint.",
                ),
            ],
            outputs=[
                io.Image.Output("IMAGE"),
                io.Mask.Output("MASK"),
                io.Mask.Output("MASK (inverted)"),
            ],
            is_output_node=True,
            hidden=[io.Hidden.unique_id, io.Hidden.extra_pnginfo],
        )

    @classmethod
    def execute(cls, images, image, on_image_change, mask_input_mode="Use as start", mask=None):
        uid = str(node_id(cls))
        H, W = int(images.shape[1]), int(images.shape[2])
        push_source(uid, images, event="nkd-paint-source")

        workflow = (getattr(getattr(cls, "hidden", None), "extra_pnginfo", None) or {}).get("workflow")
        props = _node_properties(workflow, uid) if isinstance(workflow, dict) else {}

        painted = _load_layer(image, uid)
        bake, clear = None, False   # a layer for the frontend to adopt / wipe the layer
        if painted is not None:
            painted = _resize(painted, H, W)
        if image.strip().startswith("$"):
            if painted is not None:
                bake = _bake_layer(painted)
            else:
                clear = True

        fp = _fp(images)
        prev = props.get("nkd_image_fp")
        if prev and prev != fp and on_image_change == "clear_mask" and painted is not None:
            painted, bake, clear = None, None, True

        out = painted if painted is not None else np.zeros((H, W), np.float32)
        upstream_ref = ufp = None
        if mask is not None and mask_input_mode != "Disconnected":
            up = _resize(np.clip(mask[0].cpu().float().numpy(), 0, 1), H, W)
            upstream_ref = _save_upstream(up)
            ufp = _fp(mask)
            if mask_input_mode == "Use as start":
                if painted is None or painted.max() <= 0:
                    out, bake = up, _bake_layer(up)
            elif mask_input_mode == "Replace":
                if props.get("nkd_upstream_fp") != ufp:
                    out, bake = up, _bake_layer(up)
            elif mask_input_mode == "Add":
                out = np.maximum(out, up)
            elif mask_input_mode == "Subtract":
                out = np.clip(out - up, 0, 1)
            elif mask_input_mode == "Intersect":
                out = np.minimum(out, up)

        m = torch.from_numpy(np.ascontiguousarray(out, dtype=np.float32)).unsqueeze(0)
        return io.NodeOutput(images, m, 1.0 - m, ui=_ui(bake, clear, upstream_ref, fp, ufp))


class NKDMaskPainterExtension(ComfyExtension):
    @override
    async def get_node_list(self) -> list[type[io.ComfyNode]]:
        return [NKDMaskPainter]


async def comfy_entrypoint() -> NKDMaskPainterExtension:
    return NKDMaskPainterExtension()


NODE_CLASS_MAPPINGS = {"NKDMaskPainter": NKDMaskPainter}
NODE_DISPLAY_NAME_MAPPINGS = {"NKDMaskPainter": "😺NKD Mask Painter"}
