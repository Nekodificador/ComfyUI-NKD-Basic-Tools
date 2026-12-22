import importlib
import logging

from typing_extensions import override
from comfy_api.latest import ComfyExtension, io

# Each module loads on its own. Several lean on parts of ComfyUI that are not a
# public API (`comfy_api.latest._io`, `comfy_extras.compositor_blend`, the native
# SAM3 and LTXV nodes...), and onnxruntime is optional: when one of those moves or
# is missing, that module's nodes are skipped with a warning and every other node
# still loads, instead of the whole pack failing to import.
_MODULES = [
    ("nkd_crop", ("NKDCrop", "NKDCropStitch")),
    ("nkd_crop_stitch", ("NKDInpaintCrop", "NKDInpaintStitch")),
    ("nkd_string_split", ("NKDStringSplit",)),
    ("nkd_prompt_variables", ("NKDPromptVariables",)),
    ("nkd_gradient_map", ("NKDGradientMap",)),
    ("nkd_gradient_generate", ("NKDGradientGenerate",)),
    ("nkd_curves", ("NKDCurves",)),
    ("nkd_film_grain", ("NKDFilmGrain",)),
    ("nkd_noise", ("NKDNoise",)),
    ("nkd_solid_color", ("NKDSolidColor",)),
    ("nkd_frequency", ("NKDFrequencySeparate", "NKDFrequencyCombine")),
    ("nkd_color_warp", ("NKDColorWarp",)),
    ("nkd_mask_ops", ("NKDMaskOps", "NKDMaskOpsLean")),
    ("nkd_alpha_matte", ("NKDAlphaMatte", "NKDRefineMatte")),
    ("nkd_merge", ("NKDMerge",)),
    ("nkd_av_latent", ("NKDAudioMask", "NKDAVLatent", "NKDAVVideoEncode", "NKDAVLatentMask", "NKDAVLatentExtend")),
    ("nkd_temporal_crop", ("NKDTemporalCrop", "NKDTemporalStitch")),
    ("nkd_mask_painter", ("NKDMaskPainter",)),
    ("nkd_vector_mask", ("NKDVectorMask",)),
    ("nkd_field_blur", ("NKDFieldBlur",)),
    ("nkd_path_blur", ("NKDPathBlur",)),
    ("nkd_basic_blur", ("NKDBasicBlur",)),
    ("nkd_minimax_guides", ("NKDMiniMaxGuides",)),
    ("nkd_event_curve", ("NKDEventCurveAudio",)),
    ("nkd_paint", ("NKDPaint",)),
    ("nkd_lora_control", ("NKDLoraControl",)),
    ("nkd_resolution", ("NKDResolutionSelector",)),
    ("nkd_loader", ("NKDLoader",)),
    ("nkd_mask_picker", ("NKDMaskPicker",)),
    ("nkd_face_crop", ("NKDFaceCrop", "NKDFaceMask", "NKDFaceStitch")),
    ("nkd_face_rig", ("NKDFaceRig",)),
]

# Modules that only register routes (and only where local routes are on).
_ROUTE_MODULES = ["nkd_spline_preview", "nkd_face_rig_routes"]

_DISPLAY = {
    "NKDCrop": "😺NKD Crop / Outpaint",
    "NKDCropStitch": "😺NKD Crop / Outpaint Stitch",
    "NKDInpaintCrop": "😺NKD Inpaint Crop",
    "NKDInpaintStitch": "😺NKD Inpaint Stitch",
    "NKDStringSplit": "😺NKD String Split",
    "NKDPromptVariables": "😺NKD Prompt Variables",
    "NKDGradientMap": "😺NKD Gradient Map",
    "NKDGradientGenerate": "😺NKD Gradient Generate",
    "NKDCurves": "😺NKD Curves",
    "NKDFilmGrain": "😺NKD Film Grain",
    "NKDNoise": "😺NKD Noise",
    "NKDSolidColor": "😺NKD Solid Color",
    "NKDFrequencySeparate": "😺NKD Frequency Separate",
    "NKDFrequencyCombine": "😺NKD Frequency Combine",
    "NKDColorWarp": "😺NKD Color Warp",
    "NKDMaskOps": "😺NKD Mask Ops",
    "NKDMaskOpsLean": "😺NKD Mask Ops Lean",
    "NKDAlphaMatte": "😺NKD Alpha Matte",
    "NKDRefineMatte": "😺NKD Refine Matte",
    "NKDMerge": "😺NKD Merge",
    "NKDAudioMask": "😺NKD Audio Mask",
    "NKDAVLatent": "😺NKD AV Latent",
    "NKDAVVideoEncode": "😺NKD AV Latent (video encode)",
    "NKDAVLatentMask": "😺NKD AV Latent (mask)",
    "NKDAVLatentExtend": "😺NKD AV Latent Extend",
    "NKDTemporalCrop": "😺NKD Temporal Crop",
    "NKDTemporalStitch": "😺NKD Temporal Stitch",
    "NKDMaskPainter": "😺NKD Mask Painter",
    "NKDVectorMask": "😺NKD Vector Mask",
    "NKDFieldBlur": "😺NKD Field Blur",
    "NKDPathBlur": "😺NKD Path Blur",
    "NKDBasicBlur": "😺NKD Basic Blur",
    "NKDMiniMaxGuides": "😺NKD MiniMax Guides",
    "NKDEventCurveAudio": "😺NKD Event Curve",
    "NKDPaint": "😺NKD Painter Node",
    "NKDLoraControl": "😺NKD LoRA Control",
    "NKDResolutionSelector": "😺NKD Resolution Selector",
    "NKDLoader": "😺NKD Loader",
    "NKDMaskPicker": "😺NKD Mask Picker",
    "NKDFaceCrop": "😺NKD Face Crop",
    "NKDFaceMask": "😺NKD Face Mask",
    "NKDFaceStitch": "😺NKD Face Stitch",
    "NKDFaceRig": "😺NKD Face Rig",
}

NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}
_NODES = []

for _mod, _names in _MODULES:
    try:
        _m = importlib.import_module(f".{_mod}", __name__)
        _classes = [getattr(_m, _n) for _n in _names]
    except Exception as exc:
        logging.warning("[NKD Basic Tools] %s unavailable (%s: %s)",
                        ", ".join(_DISPLAY.get(n, n) for n in _names), type(exc).__name__, exc)
        continue
    for _n, _cls in zip(_names, _classes):
        if _cls is None:
            continue
        NODE_CLASS_MAPPINGS[_n] = _cls
        NODE_DISPLAY_NAME_MAPPINGS[_n] = _DISPLAY.get(_n, _n)
        _NODES.append(_cls)

for _mod in _ROUTE_MODULES:
    try:
        importlib.import_module(f".{_mod}", __name__)
    except Exception as exc:
        logging.warning("[NKD Basic Tools] %s not loaded (%s: %s)", _mod, type(exc).__name__, exc)

logging.info("[NKD Basic Tools] loaded %d nodes", len(_NODES))

WEB_DIRECTORY = "./js"


class NKDBasicToolsExtension(ComfyExtension):
    @override
    async def get_node_list(self) -> list[type[io.ComfyNode]]:
        return list(_NODES)


async def comfy_entrypoint() -> NKDBasicToolsExtension:
    return NKDBasicToolsExtension()


__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]
