"""ViTMatte, shared by Mask Picker, Refine Matte and Alpha Matte: one model, one ModelPatcher.

A mask goes in, a trimap is built from it, and ViTMatte decides the alpha only inside the unknown band, on a
crop around the object so a small subject in a 4K frame is not matted at the frame's resolution.
"""
from __future__ import annotations

import logging
import os

import torch
import torch.nn.functional as F
from huggingface_hub import hf_hub_download
from transformers import VitMatteForImageMatting

import comfy.model_management
import comfy.model_patcher
import folder_paths

from . import picker_core as core

VITMATTE_REPO = "hustvl/vitmatte-small-composition-1k"
VITMATTE_DIR = os.path.join(folder_paths.models_dir, "vitmatte", "vitmatte-small-composition-1k")
VITMATTE_FILES = ("config.json", "model.safetensors")
# The same files flat in models/vitmatte: where Comfy Cloud provisions them, and where
# other matting packs put them. Read from there when that is what the machine has.
VITMATTE_ALT_DIR = os.path.join(folder_paths.models_dir, "vitmatte")
MATTE_PAD = 0.2      # crop = the object's box grown by this fraction of its long side
MATTE_MAX = 1024     # long side ViTMatte runs at; a 3000 px crop uncapped asked 38 GB
_vitmatte = []       # the one ModelPatcher, created on first use


def _vitmatte_dir():
    for d in (VITMATTE_DIR, VITMATTE_ALT_DIR):
        if all(os.path.exists(os.path.join(d, f)) for f in VITMATTE_FILES):
            return d
    return None


def patcher():
    if not _vitmatte:
        found = _vitmatte_dir()
        if found is None:
            logging.info("[NKD] Downloading ViTMatte (99 MB) into %s", VITMATTE_DIR)
            try:
                for f in VITMATTE_FILES:
                    hf_hub_download(repo_id=VITMATTE_REPO, filename=f, local_dir=VITMATTE_DIR)
            except Exception as exc:
                raise RuntimeError(
                    "Could not download ViTMatte from {}: {}\n"
                    "Place config.json and model.safetensors manually under {} with:\n"
                    '  huggingface-cli download {} config.json model.safetensors --local-dir "{}"'
                    .format(VITMATTE_REPO, exc, VITMATTE_DIR, VITMATTE_REPO, VITMATTE_DIR)) from exc
            found = VITMATTE_DIR
        model = VitMatteForImageMatting.from_pretrained(found, use_safetensors=True).eval()
        # ponytail: in a ModuleList because ModelPatcher assigns .device, a read-only property on HF models
        _vitmatte.append(comfy.model_patcher.ModelPatcher(torch.nn.ModuleList([model]),
                                                          load_device=comfy.model_management.get_torch_device(),
                                                          offload_device=comfy.model_management.unet_offload_device()))
    return _vitmatte[0]


def matte(vitmatte, rgb, mask, box, margin, device):
    """rgb [H, W, 3], mask [H, W] 0/1 with box = core.box_of(mask) -> alpha [H, W] on mask's device,
    1 / 0 where the trimap is sure, so 0 outside the trimap's band."""
    height, width = mask.shape
    pad = round((MATTE_PAD + margin) * max(box[2] - box[0], box[3] - box[1]))
    x1, y1, x2, y2 = max(0, box[0] - pad), max(0, box[1] - pad), min(width, box[2] + pad), min(height, box[3] + pad)
    h, w = y2 - y1, x2 - x1
    crop = rgb[y1:y2, x1:x2, :3].to(device, torch.float32).movedim(-1, 0)[None]
    m = mask[y1:y2, x1:x2] > 0.5
    s = min(1.0, MATTE_MAX / max(h, w))
    th, tw = max(1, round(h * s)), max(1, round(w * s))
    if s < 1:
        crop = F.interpolate(crop, size=(th, tw), mode="bilinear", align_corners=False, antialias=True)
        m = F.interpolate(m[None, None].float(), size=(th, tw), mode="nearest")[0, 0] > 0.5
    tri = torch.from_numpy(core.trimap(m.cpu().numpy(), margin)).to(device)
    # what VitMatteImageProcessor does: rgb normalized with mean = std = 0.5, trimap as is, zero pad to a multiple of 32
    x = F.pad(torch.cat([(crop - 0.5) / 0.5, tri[None, None]], 1), (0, -tw % 32, 0, -th % 32))
    alpha = vitmatte(pixel_values=x).alphas[:, :, :th, :tw]
    alpha = torch.where(tri == 0.5, alpha, tri)
    if s < 1:
        alpha = F.interpolate(alpha, size=(h, w), mode="bilinear", align_corners=False)
    out = torch.zeros_like(mask)
    out[y1:y2, x1:x2] = alpha[0, 0].to(out)
    return out


def refine(image: torch.Tensor, mask: torch.Tensor, margin: float) -> torch.Tensor:
    """Image [B, H, W, C] and mask [B, H, W] (same B, same size) -> alpha [B, H, W], frame by frame.
    A frame whose mask is empty stays empty."""
    p = patcher()
    comfy.model_management.load_models_gpu([p], force_full_load=True)
    out = torch.zeros_like(mask)
    for i in range(mask.shape[0]):
        box = core.box_of(mask[i])
        if box:
            out[i] = matte(p.model[0], image[i], mask[i], box, margin, p.load_device)
    return out
