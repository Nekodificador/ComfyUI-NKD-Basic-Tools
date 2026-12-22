# coding: utf-8
"""
😺NKD Face Rig — edit a portrait's expression with a rig instead of sliders.

The node is deliberately thin. The expression lives in one hidden STRING that
the canvas editor writes, exactly like the spline nodes: the graph stores a rig
pose, the node turns it into an image. Everything interesting is in
`nkd_face_rig_axes` (what the handles mean) and `nkd_face_rig_engine` (the
LivePortrait pipeline).

The source cache is what makes the editor feel live. Preparing a photo — crop,
landmarks, the appearance volume — costs about a second; rendering a new
expression from it costs 25 ms. So the prepared source is kept per node and
reused by the preview route while the editor is open, and only rebuilt when the
photo or the crop actually changes.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

import cv2
import numpy as np
import torch
from typing_extensions import override

from comfy_api.latest import ComfyExtension, io

from . import nkd_face_rig_axes as axes
from .helpers import cache_key, current_client, local_routes_enabled, temp_image_ref
from .nkd_face_rig_engine import _MASK, Engine, anchors, relocate

NKDExpression = io.Custom("NKD_EXPRESSION")


@dataclass
class Expression:
    """A pose, in the units the engine composes with.

    Add and scale are all it needs to support: presets blend, chained rigs
    stack, and an intensity dial is a multiply. Same algebra as upstream's
    `ExpressionSet`, which is what made its saved expressions mixable.
    """

    exp: np.ndarray = field(default_factory=lambda: np.zeros((1, 21, 3), np.float32))
    rot: np.ndarray = field(default_factory=lambda: np.zeros(3, np.float32))
    scale: float = 0.0
    trans: np.ndarray = field(default_factory=lambda: np.zeros(2, np.float32))

    def __add__(self, other):
        return Expression(self.exp + other.exp, self.rot + other.rot,
                          self.scale + other.scale, self.trans + other.trans)

    def __mul__(self, k: float):
        return Expression(self.exp * k, self.rot * k, self.scale * k, self.trans * k)


# (session, node_id) -> (fingerprint, PreparedSource). One entry per node: a
# graph with three rigs on three photos keeps three, and re-running with the same
# photo reuses them. Keyed by the browser session too, so the preview route never
# hands one person's face to another who happens to have a node "5". Bounded: a
# PreparedSource holds feature volumes, and a shared server sees many sessions.
# Without the preview routes nothing is kept: no one can ask for it.
_SOURCES: dict = {}
_SOURCES_MAX = 6


def _fingerprint(rgb: np.ndarray, crop_factor: float, face_index: int) -> str:
    return hashlib.blake2b(rgb.tobytes(), digest_size=16,
                           salt=b"nkdfacerig").hexdigest() + ":%.3f:%d" % (crop_factor, face_index)


def prepared_source(node_id, rgb: np.ndarray, crop_factor: float, face_index: int = 0,
                    client=None):
    """The cached `PreparedSource` for this node, rebuilt only when it must be.
    `client` is the browser session; None = the one whose prompt is executing."""
    key = cache_key(node_id, client or current_client())
    fp = _fingerprint(rgb, crop_factor, face_index)
    hit = _SOURCES.get(key)
    if hit is not None and hit[0] == fp:
        return hit[1]
    src = Engine.get().prepare(rgb, crop_factor, face_index)
    if not local_routes_enabled():
        return src
    _SOURCES.pop(key, None)
    _SOURCES[key] = (fp, src)
    while len(_SOURCES) > _SOURCES_MAX:
        _SOURCES.pop(next(iter(_SOURCES)))
    return src


def cached_source(node_id, client=None):
    """Whatever this node last prepared for this session, or None. Used by the
    preview route, which passes the session the request came from."""
    hit = _SOURCES.get(cache_key(node_id, client))
    return hit[1] if hit else None


def to_uint8(image: torch.Tensor) -> np.ndarray:
    """[B,H,W,C] float 0..1 -> the first frame as uint8 RGB (alpha dropped, as in Face Crop).

    Truncation, not rounding, on purpose: the established expression pipeline
    converts with `.byte()`, and the off-by-ones it introduces feed the model.
    Byte-exact compatibility starts here.
    """
    return (image[..., :3] * 255).byte().cpu().numpy()[0]


def to_tensor(rgb: np.ndarray) -> torch.Tensor:
    return torch.from_numpy(rgb.astype(np.float32) / 255.0)[None]


def sided_poses(state: dict, library=None):
    """(pose_L, pose_R) or None when the rig is symmetric.

    The keypoints cannot hold a one-sided brow: driving either brow keypoint
    deforms the whole upper face. So when the two sides disagree, each side
    is composed on its own and the engine renders both, taking each half of
    the face from its own render (`Engine.render_sided`). Sides that agree
    take the single-render path — same picture, half the work.
    """
    lib = library if library is not None else axes.load_axes()
    w = axes.blend(state.get("w") or {}, state.get("p") or {}, lib)
    pairs = [(a.name, axes.mirror_of(a.name)) for a in lib
             if a.side == "L" and axes.mirror_of(a.name)]
    asym = any(abs(w.get(l, 0.0) - w.get(r, 0.0)) > 1e-6 for l, r in pairs)
    if not asym and not axes.is_sided(w):
        return None
    out = []
    for keep in ("L", "R"):
        side = dict(w)
        for l, r in pairs:
            # Each render carries only its own side's asymmetric values; the
            # other side gets whatever both sides agree on (their minimum in
            # magnitude), so the blend zone never disagrees with itself.
            lo = min(w.get(l, 0.0), w.get(r, 0.0), key=abs)
            side[l] = w.get(l, 0.0) if keep == "L" else lo
            side[r] = w.get(r, 0.0) if keep == "R" else lo
        out.append(_pose_from_weights(side, state, lib, keep))
    return out[0], out[1]


def _pose_from_weights(weights: dict, state: dict, lib, keep=None) -> Expression:
    exp, rot = axes.compose(axes.resolve_sides(weights, keep, lib), lib)
    return Expression(exp=exp, rot=rot + np.array(state.get("rot") or [0, 0, 0], np.float32),
                      scale=float(state.get("scale", 0.0)),
                      trans=np.array(state.get("trans") or [0, 0], np.float32))


def pose_from_state(state: dict, library=None, src=None) -> Expression:
    """Rig state -> Expression, applying the axis library the state asks for.

    `src` is accepted for call-site symmetry with `sided_poses` and unused:
    per-face keypoint remixing was tried and abandoned — see `render_sided`.
    """
    lib = library if library is not None else axes.load_axes()
    if state.get("ortho"):
        lib = axes.orthogonalize(lib)
    weights = axes.blend(state.get("w") or {}, state.get("p") or {}, lib)
    return _pose_from_weights(weights, state, lib)


_mask512_cache = None


def _mask512() -> np.ndarray:
    """The paste-back mask template in crop space, float 0..1, loaded once."""
    global _mask512_cache
    if _mask512_cache is None:
        _mask512_cache = cv2.imread(_MASK, cv2.IMREAD_COLOR).astype(np.float32) / 255.0
    return _mask512_cache


def render_crop(src, pose: Expression, sided, src_ratio: float) -> np.ndarray:
    """The posed 512 crop the editor draws its handles on, uint8 RGB.

    The aligned crop is the one frame whose coordinates the handles are expressed
    in, but composited exactly the way the node's final paste-back composites it:
    warped face through the feathered mask, original pixels outside. The raw warp
    smears hair and background near the crop edges, and the mask is what removes
    most of that in the real output; previewing the raw crop had people judging
    artifacts the final image does not have.
    """
    eng = Engine.get()
    common = dict(scale=pose.scale, trans=pose.trans, src_ratio=float(src_ratio),
                  stitching=True, paste=False)
    if sided is not None:
        out = eng.render_sided(src, sided[0].exp, sided[1].exp, pose.rot, **common)
    else:
        out = eng.render(src, pose.exp, pose.rot, **common)
    m = _mask512()
    return np.clip(m * out + (1.0 - m) * src.crop_512, 0, 255).astype(np.uint8)


def axis_info() -> list:
    """What each handle's axis means and how far it goes, for the editor."""
    return [{"name": a.name, "label": a.label, "au": a.au, "group": a.group,
             "side": a.side, "lo": a.lo, "hi": a.hi} for a in axes.load_axes()]


def editor_ui(src, pose: Expression, sided, src_ratio: float) -> dict:
    """What the editor needs to show the face and its handles without the preview
    route: `nkd_fr_face`, the posed crop, and `nkd_fr_rig`, where the features are
    on it. Never raises: the editor must not fail a render."""
    try:
        crop = render_crop(src, pose, sided, src_ratio)
        anch = anchors(src, relocate(src, crop))
        return {"nkd_fr_face": [temp_image_ref(crop, "nkd_fr_face", compress_level=1)],
                "nkd_fr_rig": [{"anchors": anch["_anchors"], "outlines": anch["_outlines"],
                                "settled": bool(src.settled),
                                "crop_valid": [float(v) for v in src.crop_valid],
                                "axes": axis_info()}]}
    except Exception:
        return {}


class NKDFaceRig(io.ComfyNode):
    """Pose a portrait's face from a canvas rig."""

    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="NKDFaceRig",
            display_name="😺NKD Face Rig",
            category="😺NKD Nodes/Face",
            description=(
                "Edit a portrait's expression with draggable controls sitting on the face "
                "itself, previewed live. Open the rig from the node's button; the handles "
                "hang off the detected landmarks, left and right eyes and brows move "
                "independently, and the expression presets are the standard FACS "
                "combinations rather than invented ones."
            ),
            # An output node so the editor can run just this node and whatever
            # feeds it. Without that the only picture it can reach is a Load
            # Image thumbnail, and anything computed upstream — a 😺NKD Face
            # Crop straightening the head, a VAE Decode — has no thumbnail to
            # reach for until the graph has run. The play button is the fix:
            # press it, the inputs get computed, and the rig picks the face up
            # from there.
            is_output_node=True,
            inputs=[
                io.Image.Input("image", tooltip="The portrait to pose. Only the first frame is used."),
                io.String.Input(
                    "rig", multiline=True, default="",
                    tooltip="The rig pose, written by the editor. Editing it by hand is "
                            "allowed but the editor is easier."),
                io.Float.Input(
                    "crop_factor", default=1.5, min=1.5, max=3.0, step=0.05,
                    display_name="Crop Factor",
                    tooltip="How much around the face to take in. Larger keeps more hair "
                            "and shoulders but gives the model less face to work with."),
                io.Float.Input(
                    "src_ratio", default=1.0, min=0.0, max=1.0, step=0.01,
                    display_name="Keep Expression",
                    tooltip="How much of the expression already in the photo to keep. "
                            "Lower it to neutralise a face that is already smiling before "
                            "posing it."),
                io.Boolean.Input(
                    "stitching", default=True,
                    display_name="Blend Back",
                    tooltip="Blend the posed face back into the original shoulders. Turn it "
                            "off only to see the raw crop."),
                io.Int.Input(
                    "face_index", default=0, min=0, max=64,
                    display_name="Face",
                    tooltip="Which face to pose when the picture has more than one. Faces are "
                            "numbered by detector confidence, so Face 1 here can be a "
                            "different person than Face 1 in 😺NKD Face Crop."),
                NKDExpression.Input(
                    "expression", optional=True,
                    tooltip="An expression from another rig, added on top of this one."),
            ],
            outputs=[
                io.Image.Output(display_name="image"),
                io.Mask.Output(
                    display_name="face_mask",
                    tooltip="The feathered paste region, aligned with the output image — "
                            "feed it to a face detailer to refine exactly what the "
                            "512 renderer touched."),
                NKDExpression.Output(display_name="expression"),
            ],
            hidden=[io.Hidden.unique_id],
        )

    @classmethod
    def execute(cls, image, rig, crop_factor, src_ratio, stitching, face_index,
                expression=None):
        rgb = to_uint8(image)
        src = prepared_source(cls.hidden.unique_id, rgb, float(crop_factor), face_index)

        # Emotion presets were tried and cut: the latent axes are too coarse
        # for recipe-driven expressions to read believably across faces, and
        # the dials mostly disappointed. The pose is the handles, full stop.
        state = axes.deserialise(rig)
        state["p"] = {}
        sided = sided_poses(state)
        pose = pose_from_state(state)
        if expression is not None:
            pose = pose + expression
            sided = None                 # a chained expression is whole-face

        eng = Engine.get()
        common = dict(src_ratio=float(src_ratio), stitching=bool(stitching),
                      paste=True, composite="enhanced")
        if sided is not None:
            out = eng.render_sided(src, sided[0].exp, sided[1].exp, pose.rot,
                                   scale=pose.scale, trans=pose.trans, **common)
        else:
            out = eng.render(src, pose.exp, pose.rot, scale=pose.scale,
                             trans=pose.trans, **common)
        # The paste mask, aligned with the composited image: this is exactly
        # the region the 512 renderer touched, which is what a downstream
        # face detailer should be pointed at.
        mask = torch.from_numpy(src.mask_ori.mean(axis=2).astype(np.float32))[None]
        # No thumbnail: the editor in the node already shows the posed face,
        # and the preview was one more square of the same picture. The `ui` is for
        # that editor: its arrival says there is now a source to ask the preview
        # route for, and it carries the picture itself where there is no route.
        return io.NodeOutput(to_tensor(out), mask, pose, ui=editor_ui(src, pose, sided, src_ratio))


class NKDFaceRigExtension(ComfyExtension):
    @override
    async def get_node_list(self) -> list:
        return [NKDFaceRig]


async def comfy_entrypoint() -> NKDFaceRigExtension:
    return NKDFaceRigExtension()
