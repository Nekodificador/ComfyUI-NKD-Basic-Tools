import logging
from typing_extensions import override
from comfy_api.latest import ComfyExtension, io

from .nkd_crop import NKDCrop, NKDCropStitch
from .nkd_crop_stitch import NKDInpaintCrop, NKDInpaintStitch
from .nkd_string_split import NKDStringSplit
from .nkd_prompt_variables import NKDPromptVariables
from .nkd_gradient_map import NKDGradientMap
from .nkd_gradient_generate import NKDGradientGenerate
from .nkd_curves import NKDCurves
from .nkd_film_grain import NKDFilmGrain
from .nkd_noise import NKDNoise
from .nkd_solid_color import NKDSolidColor
from .nkd_frequency import NKDFrequencySeparate, NKDFrequencyCombine
from .nkd_color_warp import NKDColorWarp
from .nkd_mask_ops import NKDMaskOps, NKDMaskOpsLean
from .nkd_alpha_matte import NKDAlphaMatte, NKDRefineMatte
from .nkd_merge import NKDMerge
from .nkd_av_latent import NKDAudioMask, NKDAVLatent, NKDAVVideoEncode, NKDAVLatentMask, NKDAVLatentExtend
from .nkd_temporal_crop import NKDTemporalCrop, NKDTemporalStitch
from .nkd_mask_painter import NKDMaskPainter
from .nkd_vector_mask import NKDVectorMask
from .nkd_field_blur import NKDFieldBlur
from .nkd_path_blur import NKDPathBlur
from .nkd_basic_blur import NKDBasicBlur
from .nkd_minimax_guides import NKDMiniMaxGuides
from .nkd_event_curve import NKDEventCurveAudio
from .nkd_paint import NKDPaint
from .nkd_lora_control import NKDLoraControl
from .nkd_resolution import NKDResolutionSelector
from .nkd_loader import NKDLoader
from . import nkd_spline_preview  # noqa: F401 — registers /nkd/spline/preview

try:
    from .nkd_mask_picker import NKDMaskPicker
except Exception as exc:  # needs ComfyUI's native SAM3 (late 2026)
    NKDMaskPicker = None
    logging.warning("[NKD Basic Tools] 😺NKD Mask Picker unavailable: %s", exc)

try:
    from .nkd_face_crop import NKDFaceCrop, NKDFaceMask, NKDFaceStitch
except Exception as exc:  # onnxruntime and friends are optional
    NKDFaceCrop = NKDFaceMask = NKDFaceStitch = None
    logging.warning("[NKD Basic Tools] 😺NKD Face Crop unavailable: %s", exc)

try:
    from .nkd_face_rig import NKDFaceRig
    from . import nkd_face_rig_routes  # noqa: F401 — registers /nkd/facerig/*
except Exception as exc:  # onnxruntime and friends are optional
    NKDFaceRig = None
    logging.warning("[NKD Basic Tools] 😺NKD Face Rig unavailable: %s", exc)

logging.info("[NKD Basic Tools] loaded — Crop outputs: model, image, mask, latent, crop_data")

WEB_DIRECTORY = "./js"


class NKDBasicToolsExtension(ComfyExtension):
    @override
    async def get_node_list(self) -> list[type[io.ComfyNode]]:
        nodes = [
            NKDCrop,
            NKDCropStitch,
            NKDInpaintCrop,
            NKDInpaintStitch,
            NKDStringSplit,
            NKDPromptVariables,
            NKDGradientMap,
            NKDGradientGenerate,
            NKDCurves,
            NKDFilmGrain,
            NKDNoise,
            NKDSolidColor,
            NKDFrequencySeparate,
            NKDFrequencyCombine,
            NKDColorWarp,
            NKDMaskOps,
            NKDMaskOpsLean,
            NKDAlphaMatte,
            NKDRefineMatte,
            NKDMerge,
            NKDAudioMask,
            NKDAVLatent,
            NKDAVVideoEncode,
            NKDAVLatentMask,
            NKDAVLatentExtend,
            NKDTemporalCrop,
            NKDTemporalStitch,
            NKDMaskPainter,
            NKDVectorMask,
            NKDFieldBlur,
            NKDPathBlur,
            NKDBasicBlur,
            NKDMiniMaxGuides,
            NKDEventCurveAudio,
            NKDPaint,
            NKDLoraControl,
            NKDResolutionSelector,
            NKDLoader,
        ]
        if NKDMaskPicker is not None:
            nodes.append(NKDMaskPicker)
        if NKDFaceCrop is not None:
            nodes += [NKDFaceCrop, NKDFaceMask, NKDFaceStitch]
        if NKDFaceRig is not None:
            nodes.append(NKDFaceRig)
        return nodes


async def comfy_entrypoint() -> NKDBasicToolsExtension:
    return NKDBasicToolsExtension()


# Legacy mappings required for custom_nodes/ discovery
NODE_CLASS_MAPPINGS = {
    "NKDCrop": NKDCrop,
    "NKDCropStitch": NKDCropStitch,
    "NKDInpaintCrop": NKDInpaintCrop,
    "NKDInpaintStitch": NKDInpaintStitch,
    "NKDStringSplit": NKDStringSplit,
    "NKDPromptVariables": NKDPromptVariables,
    "NKDGradientMap": NKDGradientMap,
    "NKDGradientGenerate": NKDGradientGenerate,
    "NKDCurves": NKDCurves,
    "NKDFilmGrain": NKDFilmGrain,
    "NKDNoise": NKDNoise,
    "NKDSolidColor": NKDSolidColor,
    "NKDFrequencySeparate": NKDFrequencySeparate,
    "NKDFrequencyCombine": NKDFrequencyCombine,
    "NKDColorWarp": NKDColorWarp,
    "NKDMaskOps": NKDMaskOps,
    "NKDMaskOpsLean": NKDMaskOpsLean,
    "NKDAlphaMatte": NKDAlphaMatte,
    "NKDRefineMatte": NKDRefineMatte,
    "NKDMerge": NKDMerge,
    "NKDAudioMask": NKDAudioMask,
    "NKDAVLatent": NKDAVLatent,
    "NKDAVVideoEncode": NKDAVVideoEncode,
    "NKDAVLatentMask": NKDAVLatentMask,
    "NKDAVLatentExtend": NKDAVLatentExtend,
    "NKDTemporalCrop": NKDTemporalCrop,
    "NKDTemporalStitch": NKDTemporalStitch,
    "NKDMaskPainter": NKDMaskPainter,
    "NKDVectorMask": NKDVectorMask,
    "NKDFieldBlur": NKDFieldBlur,
    "NKDPathBlur": NKDPathBlur,
    "NKDBasicBlur": NKDBasicBlur,
    "NKDMiniMaxGuides": NKDMiniMaxGuides,
    "NKDEventCurveAudio": NKDEventCurveAudio,
    "NKDPaint": NKDPaint,
    "NKDLoraControl": NKDLoraControl,
    "NKDResolutionSelector": NKDResolutionSelector,
    "NKDLoader": NKDLoader,
}

NODE_DISPLAY_NAME_MAPPINGS = {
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
}

if NKDMaskPicker is not None:
    NODE_CLASS_MAPPINGS["NKDMaskPicker"] = NKDMaskPicker
    NODE_DISPLAY_NAME_MAPPINGS["NKDMaskPicker"] = "😺NKD Mask Picker"

if NKDFaceCrop is not None:
    NODE_CLASS_MAPPINGS["NKDFaceCrop"] = NKDFaceCrop
    NODE_CLASS_MAPPINGS["NKDFaceMask"] = NKDFaceMask
    NODE_CLASS_MAPPINGS["NKDFaceStitch"] = NKDFaceStitch
    NODE_DISPLAY_NAME_MAPPINGS["NKDFaceCrop"] = "😺NKD Face Crop"
    NODE_DISPLAY_NAME_MAPPINGS["NKDFaceMask"] = "😺NKD Face Mask"
    NODE_DISPLAY_NAME_MAPPINGS["NKDFaceStitch"] = "😺NKD Face Stitch"

if NKDFaceRig is not None:
    NODE_CLASS_MAPPINGS["NKDFaceRig"] = NKDFaceRig
    NODE_DISPLAY_NAME_MAPPINGS["NKDFaceRig"] = "😺NKD Face Rig"

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]
