from __future__ import annotations
import json
import math
import os
import re
from typing import Optional, Tuple
import numpy as np
import torch
import torch.nn.functional as F

try:  # package import in ComfyUI; the bare one is for `python tests/…`
    from .mask_core import process as _mask_process
except ImportError:
    from mask_core import process as _mask_process


# ---------------------------------------------------------------------------
# Text splitting
# ---------------------------------------------------------------------------

# Leading list markers: "1.", "2)", "3:", "-", "*", "•" (digits require the
# punctuation so "2 cats" survives intact).
_LIST_MARKER_RE = re.compile(r"^\s*(?:\d+\s*[.):]|[-*•])\s*")


# `{variable_N}` is a wired socket, `{@name}` a saved variable from the library.
_VAR_TOKEN_RE = re.compile(r"\{(variable_\d+|@[\w-]{1,40})(:[rc])?\}")


def _saved_variables(saved: str) -> dict:
    """The saved-variable values a Prompt Variables node carries, as `{"@name": [lines]}`.

    `saved` is the node's own JSON copy `{"name": "text"}`: one item per non-empty line,
    so a palette or a set of test prompts behaves like a wired list."""
    try:
        data = json.loads(saved or "{}")
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    return {f"@{k}": [l.strip() for l in v.splitlines() if l.strip()]
            for k, v in data.items() if isinstance(k, str) and isinstance(v, str)}


def _tidy_prompt(text: str) -> str:
    """Collapse whitespace runs left behind by empty substitutions and clean
    the space-before-punctuation that chip insertion leaves."""
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r" +([,.;:!?])", r"\1", text)
    return text.strip()


def _resolve_prompts(text: str, variables: dict, randomize_all: bool = False,
                     seed: int = 0) -> list:
    """Resolve {variable_N} tokens into one or more prompts.

    Each variable's value is a LIST (the node runs in whole-list mode). The
    output count follows the longest list among ALL referenced variables — the
    per-token mode changes only HOW each value is picked, never how many
    prompts come out. Modes:
      plain  {name}    map by index, HOLD the last item once the list runs out
      cycle  {name:c}  map by index, WRAP back to the first (i % len)
      random {name:r}  pick a random item per prompt, seeded
    `randomize_all` collapses everything to a single all-random prompt. A
    variable repeated within one prompt keeps its pick."""
    import random as _random

    lists = {}
    for name, value in variables.items():
        if value is None:
            lists[name] = []
        elif isinstance(value, list):
            lists[name] = ["" if v is None else str(v) for v in value]
        else:
            lists[name] = [str(value)]

    tokens = _VAR_TOKEN_RE.findall(text)
    if randomize_all:
        n_out = 1
    else:
        lengths = [len(lists.get(n, [])) for n, _ in tokens]
        n_out = max((l for l in lengths if l > 0), default=1)

    rng = _random.Random(seed)
    prompts = []
    for i in range(n_out):
        picks = {}
        for name, flag in tokens:
            if name in picks:
                continue
            vals = lists.get(name, [])
            if not vals:
                picks[name] = ""
            elif flag == ":r" or randomize_all:
                picks[name] = rng.choice(vals)
            elif flag == ":c":
                picks[name] = vals[i % len(vals)]          # cycle / wrap
            else:
                picks[name] = vals[min(i, len(vals) - 1)]  # hold last
        resolved = _VAR_TOKEN_RE.sub(lambda m: picks[m.group(1)], text)
        prompts.append(_tidy_prompt(resolved))
    return prompts


# ---------------------------------------------------------------------------
# Fractal (value-noise fBm) generator — After Effects Fractal Noise / Blender
# Noise Texture in spirit. N-D so it animates (3D) and loops (4D) over time.
# The 32-bit integer hash is bit-identical in torch and JS, so the client-side
# preview matches the rendered output exactly (no float-precision drift).
# ---------------------------------------------------------------------------

_LUMA_WEIGHTS = (0.2126, 0.7152, 0.0722)  # Rec.709


def _luminance(image: torch.Tensor) -> torch.Tensor:
    """Rec.709 luminance of an image [..., C] → [...], usable as a MASK."""
    rgb = image[..., :3]
    w = torch.tensor(_LUMA_WEIGHTS, device=rgb.device, dtype=rgb.dtype)
    return (rgb * w).sum(-1)


# sRGB <-> linear light. Frequency separation (and any physically-correct
# blend) must happen in linear: a per-pixel scalar multiply only preserves
# chromaticity when the channels are linear. Reusable by future nodes.
def _srgb_to_linear(x: torch.Tensor) -> torch.Tensor:
    return torch.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def _linear_to_srgb(x: torch.Tensor) -> torch.Tensor:
    x = x.clamp(min=0.0)
    return torch.where(x <= 0.0031308, x * 12.92, 1.055 * x ** (1.0 / 2.4) - 0.055)


# ---------------------------------------------------------------------------
# Layer blend modes — b = base (bottom), t = top layer, both [..., 3] in 0..1.
# Photoshop's formulas, applied on sRGB values like every other Comfy blend
# node (a "correct" linear-light blend would not match what users expect from
# Photoshop, which also blends in gamma space).
# ---------------------------------------------------------------------------

_BLEND_MODES = {
    "normal":     lambda b, t: t,
    "multiply":   lambda b, t: b * t,
    "screen":     lambda b, t: 1.0 - (1.0 - b) * (1.0 - t),
    "overlay":    lambda b, t: torch.where(b <= 0.5, 2 * b * t,
                                           1.0 - 2 * (1.0 - b) * (1.0 - t)),
    "soft light": lambda b, t: torch.where(
        t <= 0.5, b - (1.0 - 2 * t) * b * (1.0 - b),
        b + (2 * t - 1.0) * (torch.where(b <= 0.25,
                                         ((16 * b - 12) * b + 4) * b,
                                         b.clamp_min(0.0).sqrt()) - b)),
    "hard light": lambda b, t: torch.where(t <= 0.5, 2 * b * t,
                                           1.0 - 2 * (1.0 - b) * (1.0 - t)),
    "add":        lambda b, t: b + t,
    "difference": lambda b, t: (b - t).abs(),
    "darken":     lambda b, t: torch.minimum(b, t),
    "lighten":    lambda b, t: torch.maximum(b, t),
}


def _blend(base: torch.Tensor, top: torch.Tensor, mode: str,
           opacity: float = 1.0) -> torch.Tensor:
    """Composite `top` over `base` ([..., 3], 0..1) in `mode` at `opacity`.
    Unknown mode falls back to normal."""
    fn = _BLEND_MODES.get(mode.lower(), _BLEND_MODES["normal"])
    out = fn(base, top).clamp(0.0, 1.0)
    return base + (out - base) * float(opacity)


_HASH_M32 = 0xFFFFFFFF


def _h32(x: torch.Tensor) -> torch.Tensor:
    """32-bit integer hash (int64 tensor in, low-32 semantics). Mirrors the JS
    hash32() in NoisePreviewWidget.vue — keep the two in lock-step."""
    x = x & _HASH_M32
    x = x ^ (x >> 16)
    x = (x * 0x7feb352d) & _HASH_M32
    x = x ^ (x >> 15)
    x = (x * 0x846ca68b) & _HASH_M32
    x = x ^ (x >> 16)
    return x & _HASH_M32


def _value_noise(coords, seed: int) -> torch.Tensor:
    """N-D value noise in [0,1). `coords` is a list of D float tensors already
    broadcast to a common shape. Quintic-smoothstep interpolation of hashed
    lattice corners."""
    d = len(coords)
    fl = [torch.floor(c) for c in coords]
    u = [(f := c - flo) * f * f * (f * (f * 6.0 - 15.0) + 10.0) for c, flo in zip(coords, fl)]
    ii = [f.to(torch.int64) for f in fl]
    total = None
    for corner in range(1 << d):
        w = None
        h = torch.full_like(ii[0], int(seed) & _HASH_M32)
        for k in range(d):
            bit = (corner >> k) & 1
            h = _h32(h + ii[k] + bit)
            wd = u[k] if bit else (1.0 - u[k])
            w = wd if w is None else w * wd
        val = h.to(torch.float64) / 4294967296.0
        contrib = w.to(torch.float64) * val
        total = contrib if total is None else total + contrib
    return total


# ponytail: calibration knobs for the animation feel.
_NOISE_EVO_SPEED = 0.12   # cells advanced per frame at evolution=100 (linear)
_NOISE_LOOP_RADIUS = 1.5  # radius in noise-space of the seamless loop at evolution=100


def _fractal_noise(width, height, frames, scale, detail, roughness, lacunarity,
                   distortion, contrast, brightness, evolution, loop,
                   offset_x, offset_y, seed, device=None) -> torch.Tensor:
    """Generate a [frames, H, W] fractal (fBm value-noise) field in [0,1].

    scale = feature cells across the short side. detail = octaves. roughness =
    persistence. lacunarity = per-octave frequency step. distortion = domain
    warp. evolution animates the field over frames; loop makes it seamless
    (time travels a circle in 2 extra noise dimensions)."""
    dev = device or torch.device("cpu")
    frames = max(1, int(frames))
    detail = max(1, int(detail))

    py = (torch.arange(height, device=dev, dtype=torch.float64) / height) * scale
    px = (torch.arange(width, device=dev, dtype=torch.float64) / height) * scale  # /height → square cells
    gy = (py + offset_y).view(height, 1).expand(height, width)
    gx = (px + offset_x).view(1, width).expand(height, width)

    out = torch.empty(frames, height, width, device=dev, dtype=torch.float32)
    evo = max(0.0, evolution) / 100.0

    for t in range(frames):
        # Time coordinates: none (2D) / linear (3D) / circular (4D loop).
        # As 0-dim tensors so they broadcast into the [H,W] noise evaluation.
        def _c(v):
            return torch.tensor(float(v), device=dev, dtype=torch.float64)
        if loop and evo > 0.0:
            theta = 2.0 * math.pi * t / frames
            r = evo * _NOISE_LOOP_RADIUS
            time_coords = [_c(math.cos(theta) * r), _c(math.sin(theta) * r)]
        elif evo > 0.0:
            time_coords = [_c(evo * _NOISE_EVO_SPEED * t)]
        else:
            time_coords = []

        val = torch.zeros(height, width, device=dev, dtype=torch.float64)
        amp, freq, norm = 1.0, 1.0, 0.0
        for o in range(detail):
            cx, cy = gx * freq, gy * freq
            if distortion > 0.0:
                # domain warp: nudge the sample point by another noise field
                wx = _value_noise([cx + 17.3, cy + 5.1] + _tc(time_coords, freq),
                                  seed ^ 0x9E3779B1)
                wy = _value_noise([cx + 3.7, cy + 19.2] + _tc(time_coords, freq),
                                  seed ^ 0x85EBCA77)
                cx = cx + (wx - 0.5) * 2.0 * distortion
                cy = cy + (wy - 0.5) * 2.0 * distortion
            coords = [cx, cy] + _tc(time_coords, freq)
            val = val + amp * _value_noise(coords, int(seed) + o * 1013)
            norm += amp
            amp *= roughness
            freq *= lacunarity
        val = val / max(norm, 1e-6)

        # contrast around 0.5, then brightness, clamp.
        val = (val - 0.5) * contrast + 0.5 + brightness
        out[t] = val.clamp(0.0, 1.0).to(torch.float32)

    return out


def _tc(time_coords, freq):
    """Scale time coords by the octave frequency and return as a list (so the
    fractal detail lives in the time dimension too)."""
    return [tc * freq for tc in time_coords]


# ---------------------------------------------------------------------------
# Film grain — Lightroom / Camera Raw-style (Amount, Size, Roughness) + optional
# color, additive in gamma, with per-frame animated grain for video.
# ---------------------------------------------------------------------------

# ponytail: calibration knobs — a monitor and a taste need tuning a formula
# can't see. Bump if amount=100 reads too weak/strong etc.
_GRAIN_MAX_AMOUNT = 0.22    # grain std at amount=100 (unit-normalised field)
_GRAIN_SIZE_SCALE_MAX = 7.0  # size=100 downsamples the noise field by ~1+this
_GRAIN_COARSE_MULT = 2.6    # the coarse roughness field is this much lower-frequency
_GRAIN_ROUGH_MAX = 0.6      # roughness=100 blends in this much of the coarse field
_GRAIN_CHANNEL_W = (2.0, 1.0, 3.0)  # per-channel emphasis for color grain (R, G, B)
_GRAIN_FRAME_CHUNK = 8      # frames upscaled/composited at once (VRAM bound)


def _film_grain(image: torch.Tensor, amount: float, size: float, roughness: float,
                color: float, seed: int, animate: bool = True,
                mask: Optional[torch.Tensor] = None,
                device=None) -> torch.Tensor:
    """Apply film grain to an image batch [B, H, W, C] (C == 3 or 4), values in
    [0, 1]. Returns the same shape/device; any alpha channel is passed through.

    Gaussian noise at reduced resolution (size = field divisor) upscaled to
    full res; roughness blends a fine and a coarse field (Lightroom's method);
    composited additively in gamma. color>0 mixes in per-channel dye-cloud
    grain. animate=True gives each frame an independent field (film shimmer).
    An optional `mask` [B,H,W] (or [H,W]) confines the grain to its bright
    areas, feathered by the mask value (soft edges blend the grain in)."""
    b, h, w, c = image.shape
    src_device = image.device
    dev = device or src_device

    strength = (max(0.0, amount) / 100.0) * _GRAIN_MAX_AMOUNT
    if strength <= 0.0:
        return image
    color01 = min(max(color, 0.0), 100.0) / 100.0
    rough01 = min(max(roughness, 0.0), 100.0) / 100.0

    mask_full = None
    if mask is not None:
        mm = mask if mask.dim() == 3 else mask.unsqueeze(0)
        mask_full = _resize_mask(mm.to(dev), w, h).clamp(0.0, 1.0)  # [Bm, H, W]

    # Size → noise-field resolution. Larger size = coarser grain = smaller field.
    scale = 1.0 + (min(max(size, 0.0), 100.0) / 100.0) * _GRAIN_SIZE_SCALE_MAX
    fine_h, fine_w = max(1, round(h / scale)), max(1, round(w / scale))
    coarse_h = max(1, round(h / (scale * _GRAIN_COARSE_MULT)))
    coarse_w = max(1, round(w / (scale * _GRAIN_COARSE_MULT)))

    frames = b if animate else 1
    gen = torch.Generator(device=dev).manual_seed(int(seed) & 0xffffffffffffffff)
    # Reduced-res noise for every frame, generated once (small + deterministic).
    fine = torch.randn(frames, 3, fine_h, fine_w, generator=gen, device=dev)
    coarse = torch.randn(frames, 3, coarse_h, coarse_w, generator=gen, device=dev)

    weights = torch.tensor(_GRAIN_CHANNEL_W, device=dev).view(1, 1, 1, 3)
    out = image.to(dev).clone()

    for s in range(0, b, _GRAIN_FRAME_CHUNK):
        e = min(b, s + _GRAIN_FRAME_CHUNK)
        idx = slice(s, e) if animate else slice(0, 1)
        n = e - s
        ff = F.interpolate(fine[idx], size=(h, w), mode="bilinear", align_corners=False)
        fc = F.interpolate(coarse[idx], size=(h, w), mode="bilinear", align_corners=False)
        field = ff * (1.0 - rough01 * _GRAIN_ROUGH_MAX) + fc * (rough01 * _GRAIN_ROUGH_MAX)
        field = field.permute(0, 2, 3, 1)  # [n, H, W, 3]
        if not animate and n > 1:
            field = field.expand(n, -1, -1, -1)
        # Unit-normalise per frame so `amount` stays predictable across sizes.
        std = field.reshape(field.shape[0], -1).std(dim=1).clamp_min(1e-5).view(-1, 1, 1, 1)
        field = field / std
        mono = field[..., 1:2].expand(-1, -1, -1, 3)  # green as luminance grain
        grain = mono * (1.0 - color01) + field * weights * color01
        grain = grain * strength
        if mask_full is not None:
            fidx = torch.arange(s, e, device=dev).clamp(max=mask_full.shape[0] - 1)
            grain = grain * mask_full[fidx].unsqueeze(-1)  # confine + feather
        out[s:e, :, :, :3] = (out[s:e, :, :, :3] + grain).clamp(0.0, 1.0)

    return out.to(src_device)


def _split_text(text: str, delimiter: str, trim: bool = True,
                skip_empty: bool = True, remove_numbering: bool = False) -> list:
    parts = text.split(delimiter) if delimiter else [text]
    out = []
    for p in parts:
        if remove_numbering:
            p = _LIST_MARKER_RE.sub("", p, count=1)
        if trim:
            p = p.strip()
        if skip_empty and not p:
            continue
        out.append(p)
    return out


def _probe(module_name: str) -> bool:
    import importlib.util
    return importlib.util.find_spec(module_name) is not None


_HAS_CV2 = _probe("cv2")


# ---------------------------------------------------------------------------
# Image / mask resize
# ---------------------------------------------------------------------------

def _resize(image: torch.Tensor, width: int, height: int, mode: str = "bilinear") -> torch.Tensor:
    if image.shape[1] == height and image.shape[2] == width:
        return image
    x = image.permute(0, 3, 1, 2)
    # `area` does not accept align_corners; bicubic/bilinear do.
    if mode == "area":
        x = F.interpolate(x, size=(height, width), mode="area")
    else:
        x = F.interpolate(x, size=(height, width), mode=mode, align_corners=False)
    if mode == "bicubic":
        x = x.clamp(0.0, 1.0)
    return x.permute(0, 2, 3, 1)


def _resize_auto(image: torch.Tensor, width: int, height: int) -> torch.Tensor:
    """Pick the right filter based on direction: area for downscale, bicubic for upscale."""
    if image.shape[1] == height and image.shape[2] == width:
        return image
    src_pixels = image.shape[1] * image.shape[2]
    dst_pixels = height * width
    if dst_pixels < src_pixels:
        return _resize(image, width, height, mode="area")
    return _resize(image, width, height, mode="bicubic")


def _resize_mask(mask: torch.Tensor, width: int, height: int) -> torch.Tensor:
    if mask.dim() == 2:
        mask = mask.unsqueeze(0)
    if mask.shape[1] == height and mask.shape[2] == width:
        return mask
    x = mask.unsqueeze(1).float()
    x = F.interpolate(x, size=(height, width), mode="bilinear", align_corners=False)
    return x.squeeze(1)


# ---------------------------------------------------------------------------
# MaskGrow — morphological dilation + blur on mask edges
# ---------------------------------------------------------------------------

def _mask_grow(mask: torch.Tensor, expand: int, blur: int) -> torch.Tensor:
    if mask.dim() == 2:
        mask = mask.unsqueeze(0)
    # Negative expand shrinks (mask_core.expand erodes it), so only an expand
    # of exactly zero is the no-op.
    if expand == 0 and blur <= 0:
        return mask.float()
    # One implementation of mask morphology for the whole pack: see mask_core.
    return _mask_process(mask.float(), expand_px=expand, feather_px=blur)


def _separate_regions(mask: torch.Tensor, min_area_frac: float, max_regions: int,
                      order: str) -> list:
    """Split a mask into individual region masks for chained detailing.

    mask [B, H, W]: B > 1 is treated as pre-separated regions (e.g. the
    per-object batch from NKD Segment Map); B == 1 is split by 8-connected
    components. Soft values are preserved within each component. Regions
    smaller than min_area_frac (fraction of image area) are dropped; the rest
    are sorted by `order` and capped at max_regions."""
    if mask.shape[0] > 1:
        comps = [mask[i] for i in range(mask.shape[0])]
    else:
        from scipy.ndimage import label  # ships with ComfyUI core
        binary = (mask[0] > 0.5).cpu().numpy()
        labeled, n = label(binary, structure=np.ones((3, 3)))
        comps = []
        for i in range(1, n + 1):
            comp = torch.from_numpy(labeled == i).to(mask.device)
            comps.append(mask[0] * comp)

    h, w = mask.shape[1], mask.shape[2]
    min_px = max(1.0, min_area_frac * h * w)
    stats = []
    for c in comps:
        binary = c > 0.5
        area = int(binary.sum().item())
        if area < min_px:
            continue
        ys, xs = torch.nonzero(binary, as_tuple=True)
        stats.append((c, area, float(xs.float().mean()), float(ys.float().mean())))
    if not stats:
        return []
    if order == "Left to Right":
        stats.sort(key=lambda s: s[2])
    elif order == "Top to Bottom":
        stats.sort(key=lambda s: s[3])
    else:  # Largest First
        stats.sort(key=lambda s: -s[1])
    return [s[0] for s in stats[:max_regions]]


def _mask_fill_holes(mask: torch.Tensor) -> torch.Tensor:
    """Fill fully-enclosed holes in the mask (regions of 0 not connected to the
    border). Soft edge values are preserved — only the holes are set to 1."""
    return _mask_process(mask, fill=True)


# ---------------------------------------------------------------------------
# Resolution helpers
# ---------------------------------------------------------------------------

def _megapixels_to_pixels(value) -> int:
    return int(float(value) * 1_048_576)


# Modern VAEs compress by /8 or /16 per spatial axis. Any dimension that isn't
# aligned gets truncated by the encoder — the decoded patch is then smaller
# than expected, forcing _uncrop to resize by ~1.01× and introducing visible
# scale drift on composite. Round everything to /16 (also a multiple of 8) to
# keep the pixel grid aligned through the VAE roundtrip.
# ponytail: fixed 16 covers SD/SDXL/Flux/Wan; expose a widget if a /32 model shows up.
_VAE_MULTIPLE = 16


# ---------------------------------------------------------------------------
# Crop / uncrop
# ---------------------------------------------------------------------------

def _bbox_from_mask(mask: torch.Tensor) -> Tuple[int, int, int, int]:
    if mask.dim() == 3:
        mask = mask[0]
    nonzero = torch.nonzero(mask > 0.5, as_tuple=False)
    if nonzero.numel() == 0:
        h, w = mask.shape
        return 0, 0, w, h
    y1 = int(nonzero[:, 0].min().item())
    y2 = int(nonzero[:, 0].max().item()) + 1
    x1 = int(nonzero[:, 1].min().item())
    x2 = int(nonzero[:, 1].max().item()) + 1
    return x1, y1, x2, y2


def _expand_bbox_to_multiple(
    x1: int, y1: int, x2: int, y2: int,
    img_w: int, img_h: int,
    multiple: int = _VAE_MULTIPLE,
) -> Tuple[int, int, int, int]:
    """Grow bbox so width/height are multiples of `multiple`, centered when possible.
    Falls back to shifting against the image edge if the grown bbox would clip out."""
    def _grow(a: int, b: int, limit: int) -> Tuple[int, int]:
        size = b - a
        rem = size % multiple
        if rem == 0:
            return a, b
        extra = multiple - rem
        add_before = extra // 2
        add_after = extra - add_before
        new_a = a - add_before
        new_b = b + add_after
        if new_a < 0:
            new_b += -new_a
            new_a = 0
        if new_b > limit:
            new_a -= (new_b - limit)
            new_b = limit
        new_a = max(0, new_a)
        return new_a, new_b

    nx1, nx2 = _grow(x1, x2, img_w)
    ny1, ny2 = _grow(y1, y2, img_h)
    return nx1, ny1, nx2, ny2


def _pick_render_dims(
    bbox_w: int, bbox_h: int, target_pixels: int, multiple: int = _VAE_MULTIPLE,
) -> Tuple[int, int]:
    """Pick (render_w, render_h), both /multiple, close to target_pixels and
    matching the bbox aspect ratio as closely as `multiple` quantisation allows.

    The render is computed independently (not as a scalar multiple of the bbox),
    so its aspect ratio may drift up to one `multiple` per axis vs the bbox.
    The caller (_crop_by_mask) compensates by GROWING the bbox to match the
    render's aspect exactly — this is what keeps the _uncrop resize symmetric."""
    if bbox_w <= 0 or bbox_h <= 0:
        return multiple, multiple
    aspect = bbox_w / bbox_h
    render_h_ideal = (target_pixels / aspect) ** 0.5
    render_w_ideal = render_h_ideal * aspect
    render_w = max(multiple, int(round(render_w_ideal / multiple)) * multiple)
    render_h = max(multiple, int(round(render_h_ideal / multiple)) * multiple)
    return render_w, render_h


def _pick_render_dims_longest(
    bbox_w: int, bbox_h: int, longest: int, multiple: int = _VAE_MULTIPLE,
) -> Tuple[int, int]:
    """Pick (render_w, render_h), both /multiple, where the longest side equals
    `longest` (snapped to /multiple) and the aspect follows the bbox. Same
    contract as _pick_render_dims: the caller grows the bbox to the render's
    exact aspect afterwards."""
    if bbox_w <= 0 or bbox_h <= 0:
        return multiple, multiple
    L = max(multiple, int(round(longest / multiple)) * multiple)
    if bbox_w >= bbox_h:
        render_w = L
        render_h = max(multiple, int(round(L * bbox_h / bbox_w / multiple)) * multiple)
    else:
        render_h = L
        render_w = max(multiple, int(round(L * bbox_w / bbox_h / multiple)) * multiple)
    return render_w, render_h


def _pick_render_dims_auto(
    bbox_w: int, bbox_h: int, min_side: int, max_side: int,
    multiple: int = _VAE_MULTIPLE, cap_aspect: bool = True,
) -> Tuple[int, int]:
    """Only rescale when needed: native 1:1 while the bbox fits inside
    [min_side, max_side]; upscale the short side to min_side or downscale the
    long side to max_side otherwise. Extreme aspect ratios are capped to
    max×min (the caller grows the bbox to match, adding context).

    `cap_aspect=False` is for a bbox that could NOT grow to the capped aspect (the
    image is too small on that axis): the render then follows the bbox's real
    aspect, the long side limited to max_side, so the box never has to shrink."""
    if bbox_w <= 0 or bbox_h <= 0:
        return multiple, multiple
    lo = max(multiple, int(round(min_side / multiple)) * multiple)
    hi = max(lo, int(round(max_side / multiple)) * multiple)

    aspect = bbox_w / bbox_h
    limit = hi / lo
    if cap_aspect:
        if aspect > limit:
            return hi, lo
        if aspect < 1.0 / limit:
            return lo, hi

    short, long = min(bbox_w, bbox_h), max(bbox_w, bbox_h)
    if short >= lo and long <= hi:
        return bbox_w, bbox_h  # native — no resample
    scale = (lo / short) if short < lo else (hi / long)
    scale = min(scale, hi / long)         # never past the long-side limit
    render_w = max(multiple, int(round(bbox_w * scale / multiple)) * multiple)
    render_h = max(multiple, int(round(bbox_h * scale / multiple)) * multiple)
    return render_w, render_h


def _grow_bbox_to_aspect(
    x1: int, y1: int, x2: int, y2: int,
    target_aspect: float,
    img_w: int, img_h: int,
    multiple: int = _VAE_MULTIPLE,
) -> Tuple[int, int, int, int]:
    """Grow the bbox toward `target_aspect` while staying /multiple-aligned, centred
    on the original bbox, clamped to image bounds.

    The result ALWAYS contains the input bbox: it only grows, never shrinks. If the
    image is too small on the growing axis to reach `target_aspect`, the box grows
    as far as it can and the aspect is simply not met; the caller then takes the
    render dims from the final box (see _crop_by_mask). Shrinking the other axis to
    force the aspect used to push part of the mask outside the box, so that part
    was silently never regenerated."""
    cur_w = x2 - x1
    cur_h = y2 - y1
    cur_aspect = cur_w / cur_h

    # Never below the box we were given (it may span a non-/multiple image edge to edge).
    max_w = max(cur_w, (img_w // multiple) * multiple)
    max_h = max(cur_h, (img_h // multiple) * multiple)

    if cur_aspect < target_aspect:
        # bbox too tall → widen
        new_w_ideal = cur_h * target_aspect
        new_w = max(cur_w, min(max_w, int((new_w_ideal + multiple - 1) // multiple) * multiple))
        new_h = cur_h
    else:
        # bbox too wide → grow taller
        new_h_ideal = cur_w / target_aspect
        new_h = max(cur_h, min(max_h, int((new_h_ideal + multiple - 1) // multiple) * multiple))
        new_w = cur_w

    # Placement: only the SIZE needs grid alignment (the VAE cares about the
    # crop dimensions, not its offset). Free offsets let the box hug the image
    # edges exactly on non-aligned image sizes, and containment comes first:
    # cover the original bbox, centre the leftover, clamp to bounds.
    def _place(a1: int, a2: int, size: int, limit: int) -> int:
        p = (a1 + a2) // 2 - size // 2
        p = min(p, a1)          # cover the bbox start
        p = max(p, a2 - size)   # cover the bbox end (wins when size < bbox)
        return max(0, min(p, limit - size))

    nx1 = _place(x1, x2, new_w, img_w)
    ny1 = _place(y1, y2, new_h, img_h)
    return nx1, ny1, nx1 + new_w, ny1 + new_h


def _crop_by_mask(
    image: torch.Tensor,
    mask: Optional[torch.Tensor],
    padding: int,
    target_pixels: int,
    longest_side: int = 0,
    min_side: int = 0,
    max_side: int = 0,
) -> Tuple[torch.Tensor, torch.Tensor, Tuple[int, int, int, int], Tuple[int, int]]:
    """Crop image+mask around the mask bbox and resample to the MP budget.

    Strategy:
      1. Derive raw bbox from the mask + user padding.
      2. Snap bbox to /_VAE_MULTIPLE.
      3. Pick render dims close to target_pixels with bbox-aware aspect ratio.
      4. GROW the bbox so its aspect matches the render exactly (still /multiple,
         centred on original, clamped to image). This single-axis growth is the
         key invariant: render_w/bbox_w == render_h/bbox_h, so _uncrop applies
         a single symmetric scale factor on both axes — no aspect drift, no
         asymmetric sub-pixel offset.
      5. Crop the (grown) bbox directly from the source.
      6. Resize the crop to render dims (bicubic for upscale, area for downscale).

    The fast path (no resize) triggers when render dims match bbox dims."""
    b, oh, ow, _ = image.shape

    if mask is None:
        full_mask = torch.ones(b, oh, ow, device=image.device)
        x1, y1, x2, y2 = 0, 0, ow, oh
    else:
        m = mask if mask.dim() == 3 else mask.unsqueeze(0)
        x1, y1, x2, y2 = _bbox_from_mask(m[0])
        full_mask = m

    x1 = max(0, x1 - padding)
    y1 = max(0, y1 - padding)
    x2 = min(ow, x2 + padding)
    y2 = min(oh, y2 + padding)

    x1, y1, x2, y2 = _expand_bbox_to_multiple(x1, y1, x2, y2, ow, oh, multiple=_VAE_MULTIPLE)

    # Native mode: no resample at all — the bbox is taken 1:1 (already /multiple),
    # guaranteeing the composite fast path (pixel-perfect restore).
    if target_pixels <= 0 and longest_side <= 0 and max_side <= 0:
        return image[:, y1:y2, x1:x2, :], full_mask[:, y1:y2, x1:x2], (x1, y1, x2, y2), (oh, ow)

    def _render_dims(bw: int, bh: int, cap_aspect: bool = True) -> Tuple[int, int]:
        if max_side > 0:
            return _pick_render_dims_auto(bw, bh, min_side, max_side, cap_aspect=cap_aspect)
        if longest_side > 0:
            return _pick_render_dims_longest(bw, bh, longest_side)
        return _pick_render_dims(bw, bh, target_pixels)

    crop_w, crop_h = x2 - x1, y2 - y1
    render_w, render_h = _render_dims(crop_w, crop_h)
    target_aspect = render_w / render_h
    x1, y1, x2, y2 = _grow_bbox_to_aspect(x1, y1, x2, y2, target_aspect, ow, oh)
    crop_w, crop_h = x2 - x1, y2 - y1
    # If the bbox couldn't grow to the target aspect (image too small on one
    # axis), recompute the render to match the FINAL bbox aspect — the
    # invariant we need is render_aspect == bbox_aspect.
    final_aspect = crop_w / crop_h
    if abs(final_aspect - target_aspect) > 1e-6:
        render_w, render_h = _render_dims(crop_w, crop_h, cap_aspect=False)

    cropped_raw = image[:, y1:y2, x1:x2, :]
    mask_raw = full_mask[:, y1:y2, x1:x2]

    # Fast path: bbox already at render size → no resize, patch composites 1:1.
    if render_w == crop_w and render_h == crop_h:
        return cropped_raw, mask_raw, (x1, y1, x2, y2), (oh, ow)

    cropped = _resize_auto(cropped_raw, render_w, render_h)
    cm = _resize_mask(mask_raw, render_w, render_h)
    return cropped, cm, (x1, y1, x2, y2), (oh, ow)


def _label_boxes(frame: torch.Tensor, boxes, accent: torch.Tensor) -> torch.Tensor:
    """Stamp 1..N inside the top-left corner of each box. frame: [H,W,3] in [0,1].

    Pillow ships with ComfyUI, so no font file and no glyph drawing of our own.
    Never raises — a missing label must not fail a render.
    """
    try:
        from PIL import Image as _PILImage, ImageDraw, ImageFont
    except Exception:
        return frame
    try:
        h, w = frame.shape[:2]
        size = max(14, min(h, w) // 18)
        try:
            font = ImageFont.load_default(size=size)   # Pillow >= 10.1
        except TypeError:
            font = ImageFont.load_default()            # tiny, but legible enough
        pil = _PILImage.fromarray(
            (frame.detach().cpu().clamp(0, 1).numpy() * 255.0 + 0.5).astype(np.uint8))
        draw = ImageDraw.Draw(pil)
        fill = tuple(int(c * 255) for c in accent.detach().cpu().tolist())
        pad = max(3, size // 4)
        for i, (x1, y1, _x2, _y2) in enumerate(boxes, start=1):
            # Dark stroke: the crop area is left bright, so plain accent on a
            # light region would vanish.
            draw.text((x1 + pad, y1 + pad), str(i), font=font, fill=fill,
                      stroke_width=max(2, size // 10), stroke_fill=(0, 0, 0))
        out = torch.from_numpy(np.asarray(pil).astype(np.float32) / 255.0)
        return out.to(frame.device, frame.dtype)
    except Exception:
        return frame


def _region_preview(image: torch.Tensor, tint: Optional[torch.Tensor],
                    keep: torch.Tensor, edge: torch.Tensor, max_side: int = 768,
                    label_boxes=None) -> torch.Tensor:
    """Render an in-node preview: original with the mask tinted in the NKD
    accent color, everything outside the crop dimmed, and the crop outlined.
    First batch item only, downscaled to keep the payload small.

    `tint`, `keep` and `edge` are [H, W] in 0..1 — an axis-aligned box fills
    them from slices, a rotated crop from its own affine — so both kinds of
    crop get the same picture.
    """
    img = image[:1, :, :, :3].clone()
    _, h, w, _ = img.shape
    accent = torch.tensor([0.29, 0.706, 1.0], device=img.device, dtype=img.dtype)

    if tint is not None:
        a = (tint.to(img.device, img.dtype).clamp(0, 1) * 0.85).unsqueeze(-1)
        img[0] = img[0] * (1.0 - a) + accent * a

    k = keep.to(img.device, img.dtype).clamp(0, 1).unsqueeze(-1)
    img[0] = img[0] * (0.45 + 0.55 * k)

    e = edge.to(img.device, img.dtype).clamp(0, 1).unsqueeze(-1)
    img[0] = img[0] * (1.0 - e) + accent * e

    if label_boxes:
        img[0] = _label_boxes(img[0], label_boxes, accent)

    if max(h, w) > max_side:
        scale = max_side / max(h, w)
        img = _resize_auto(img, max(1, int(w * scale)), max(1, int(h * scale)))
    return img


def _box_preview(image: torch.Tensor, mask: Optional[torch.Tensor],
                 boxes, max_side: int = 768) -> torch.Tensor:
    """`_region_preview` for axis-aligned crop boxes (x1, y1, x2, y2)."""
    if isinstance(boxes, tuple):
        boxes = [boxes]
    _, h, w, _ = image.shape
    keep = torch.zeros((h, w))
    edge = torch.zeros((h, w))
    t = max(2, min(h, w) // 300)
    for x1, y1, x2, y2 in boxes:
        keep[y1:y2, x1:x2] = 1.0
        edge[y1:min(y1 + t, h), x1:x2] = 1.0
        edge[max(y2 - t, 0):y2, x1:x2] = 1.0
        edge[y1:y2, x1:min(x1 + t, w)] = 1.0
        edge[y1:y2, max(x2 - t, 0):x2] = 1.0

    tint = None
    if mask is not None:
        tint = mask[0] if mask.dim() == 3 else mask
    # With several regions the order matters — they are cropped, sampled and
    # stitched back in this order — so label each box with its place in it.
    return _region_preview(image, tint, keep, edge, max_side,
                           label_boxes=boxes if len(boxes) > 1 else None)


def _quad_preview(image: torch.Tensor, mask: Optional[torch.Tensor],
                  transform, size: int, max_side: int = 768) -> torch.Tensor:
    """`_region_preview` for a crop that carries a rotation, where `transform`
    is the 3x3 crop -> original affine and the crop is `size` square.

    Everything is drawn in the crop's own square and warped back along that
    same affine, so the outline lands exactly where the crop was taken from
    however far the region was tilted. `mask` is in crop coordinates too.
    """
    import cv2
    _, h, w, _ = image.shape
    m = np.asarray(transform, np.float32)[:2]

    def back(a: np.ndarray) -> torch.Tensor:
        return torch.from_numpy(cv2.warpAffine(a, m, (w, h), flags=cv2.INTER_LINEAR,
                                               borderMode=cv2.BORDER_CONSTANT))

    # Outline thickness is measured on the original, so it has to be converted
    # to crop pixels before being drawn there.
    scale = float(np.sqrt(abs(np.linalg.det(m[:, :2])))) or 1.0
    t = max(1, min(size // 2, round(max(2, min(h, w) // 300) / scale)))

    square = np.ones((size, size), np.float32)
    ring = square.copy()
    ring[t:size - t, t:size - t] = 0.0
    tint = None
    if mask is not None:
        tint = back(mask.detach().cpu().numpy().astype(np.float32))
    return _region_preview(image, tint, back(square), back(ring), max_side)


def _alpha_hardness(alpha: torch.Tensor, hardness: float) -> torch.Tensor:
    """Histogram remap on the alpha (LayerStyle-style black/white point):
    raises the black point and lowers the white point symmetrically, collapsing
    the low-alpha fringe where the original background bleeds through as a halo.
    0 = identity, 1 = hard cut at 0.5."""
    if hardness <= 0.0:
        return alpha
    bp = min(hardness * 0.5, 0.499)
    wp = 1.0 - bp
    return ((alpha - bp) / (wp - bp)).clamp(0.0, 1.0)


def _uncrop(
    patch: torch.Tensor,
    background: torch.Tensor,
    crop_box: Tuple[int, int, int, int],
    original_size: Tuple[int, int],
    mask: Optional[torch.Tensor],
    feather: int,
    hardness: float = 0.0,
) -> Tuple[torch.Tensor, torch.Tensor]:
    x1, y1, x2, y2 = crop_box
    crop_h, crop_w = y2 - y1, x2 - x1

    # Fast path: when the patch already matches the crop_box dimensions (crop
    # took the bbox 1:1 with no resample), skip the resize entirely. This is what
    # eliminates the sub-pixel "bevel" on the composite — the patch's pixel grid
    # is 1:1 with the source region.
    if patch.shape[1] == crop_h and patch.shape[2] == crop_w:
        patch_resized = patch
    else:
        patch_resized = _resize_auto(patch, crop_w, crop_h)
    bg = background.clone()

    if mask is not None:
        m = mask if mask.dim() == 3 else mask.unsqueeze(0)
        # The mask can arrive already region-sized (chained detail bundles) or
        # in background coords — slice only in the latter case, and resize only
        # if the shapes still disagree (defensive).
        if m.shape[1] == crop_h and m.shape[2] == crop_w:
            region_mask = m
        else:
            region_mask = m[:, y1:y2, x1:x2]
            if region_mask.shape[1] != crop_h or region_mask.shape[2] != crop_w:
                region_mask = _resize_mask(region_mask, crop_w, crop_h)
        if feather > 0:
            region_mask = _mask_grow(region_mask, 0, feather)
        region_mask = _alpha_hardness(region_mask, hardness)
        alpha = region_mask.unsqueeze(-1)
    else:
        region_mask = torch.ones(patch_resized.shape[0], crop_h, crop_w,
                                 device=patch_resized.device)
        alpha = region_mask.unsqueeze(-1)

    # A patch may carry an alpha the background lacks (or the reverse): blend the shared colour channels only.
    c = min(bg.shape[-1], patch_resized.shape[-1])
    bg[:, y1:y2, x1:x2, :c] = patch_resized[..., :c] * alpha + bg[:, y1:y2, x1:x2, :c] * (1.0 - alpha)
    return bg, region_mask


# ---------------------------------------------------------------------------
# Post blend — color match (Reinhard, LAB) + optional Poisson seamless clone.
# Ported from NKD Klein Postsampling. LAB conversion stays in float32 numpy
# (cv2's COLOR_RGB2LAB rounds through uint8 and loses precision).
# ---------------------------------------------------------------------------

def _rgb_to_lab(rgb):
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    M = np.array([
        [0.4124564, 0.3575761, 0.1804375],
        [0.2126729, 0.7151522, 0.0721750],
        [0.0193339, 0.1191920, 0.9503041],
    ], dtype=np.float32)
    xyz = lin @ M.T / np.array([0.95047, 1.0, 1.08883], dtype=np.float32)
    delta = (6.0 / 29.0)
    delta3 = delta ** 3

    def f(t):
        return np.where(t > delta3, np.cbrt(t), t / (3.0 * delta * delta) + 4.0 / 29.0)

    fx, fy, fz = f(xyz[..., 0]), f(xyz[..., 1]), f(xyz[..., 2])
    L = 116.0 * fy - 16.0
    a = 500.0 * (fx - fy)
    b = 200.0 * (fy - fz)
    return np.stack([L, a, b], axis=-1).astype(np.float32)


def _lab_to_rgb(lab):
    L, a, b = lab[..., 0], lab[..., 1], lab[..., 2]
    fy = (L + 16.0) / 116.0
    fx = a / 500.0 + fy
    fz = fy - b / 200.0
    delta = 6.0 / 29.0

    def f_inv(t):
        return np.where(t > delta, t ** 3, 3.0 * delta * delta * (t - 4.0 / 29.0))

    xyz = np.stack([
        f_inv(fx) * 0.95047,
        f_inv(fy) * 1.0,
        f_inv(fz) * 1.08883,
    ], axis=-1)
    M_inv = np.array([
        [3.2404542, -1.5371385, -0.4985314],
        [-0.9692660, 1.8760108, 0.0415560],
        [0.0556434, -0.2040259, 1.0572252],
    ], dtype=np.float32)
    lin = np.clip(xyz @ M_inv.T, 0.0, None)
    rgb = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * (lin ** (1.0 / 2.4)) - 0.055)
    return np.clip(rgb, 0.0, 1.0).astype(np.float32)


def _reinhard_match(orig_rgb, gen_rgb, mask, strength, valid=None):
    """Pull the edited region's colour statistics toward the original's, over the
    EDITED (masked) region — that's where the model's drift lives. Measuring the
    background instead is a no-op whenever the composite keeps the original outside
    the mask (the inpaint/stitch case), so match the foreground. Returns gen
    unchanged when the edit region is too small to estimate statistics reliably.

    `valid` narrows the pixels the statistics are read from without narrowing
    what gets blended — an RGBA original carries no meaningful colour under its
    transparent pixels, and averaging them in drags the match off."""
    if strength <= 0.0:
        return gen_rgb
    fg = mask > 0.5
    if valid is not None:
        fg = fg & (valid > 0.5)
    if fg.sum() < 100:
        return gen_rgb
    orig_lab = _rgb_to_lab(orig_rgb)
    gen_lab = _rgb_to_lab(gen_rgb)
    o_mean = orig_lab[fg].mean(axis=0)
    o_std = orig_lab[fg].std(axis=0) + 1e-5
    g_mean = gen_lab[fg].mean(axis=0)
    g_std = gen_lab[fg].std(axis=0) + 1e-5
    matched = (gen_lab - g_mean) / g_std * o_std + o_mean
    matched_rgb = _lab_to_rgb(matched)
    blended = matched_rgb * strength + gen_rgb * (1.0 - strength)
    return np.clip(blended, 0.0, 1.0)


def _seamless_clone(orig_rgb, gen_rgb, mask):
    """Poisson blend gen onto orig inside `mask`. The clamped-edge guard on the
    binary mask prevents the OpenCV crash you get when the mask touches the
    image boundary, and the bounding-rect centre matches what seamlessClone
    computes internally — using numpy min/max instead shifts the result by 1px."""
    import cv2
    o_u8 = (np.clip(orig_rgb, 0, 1) * 255).astype(np.uint8)
    g_u8 = (np.clip(gen_rgb, 0, 1) * 255).astype(np.uint8)
    binary = (mask > 0.1).astype(np.uint8) * 255
    binary[0, :] = 0; binary[-1, :] = 0
    binary[:, 0] = 0; binary[:, -1] = 0
    m3 = mask[..., np.newaxis]
    x, y, w, h = cv2.boundingRect(binary)
    if w == 0 or h == 0:
        return np.clip(orig_rgb * (1.0 - m3) + gen_rgb * m3, 0, 1)
    center = (x + w // 2, y + h // 2)
    try:
        cloned = cv2.seamlessClone(g_u8, o_u8, binary, center, cv2.NORMAL_CLONE)
        cloned = cloned.astype(np.float32) / 255.0
        return np.clip(orig_rgb * (1.0 - m3) + cloned * m3, 0, 1)
    except Exception:
        return np.clip(orig_rgb * (1.0 - m3) + gen_rgb * m3, 0, 1)


def _post_blend(orig: torch.Tensor, composite: torch.Tensor, mask: torch.Tensor,
                match_strength: float, seamless: bool) -> torch.Tensor:
    """Re-blend composite over orig with Reinhard color match + optional Poisson.
    `mask` is the full-res alpha [B, H, W]. Per-item loop: cv2/numpy domain.
    An empty mask returns the composite unchanged so seamlessClone never hits a
    zero rect. An RGBA original carries no meaningful color under its transparent
    pixels, so those are left out of the color statistics — but not out of the
    blend, which still covers the whole mask."""
    out = composite.clone()
    for i in range(composite.shape[0]):
        m = mask[min(i, mask.shape[0] - 1)].detach().clamp(0, 1).cpu().numpy().astype(np.float32)
        if m.sum() < 1:
            continue
        o = orig[min(i, orig.shape[0] - 1), :, :, :3].detach().clamp(0, 1).cpu().numpy().astype(np.float32)
        c = composite[i, :, :, :3].detach().clamp(0, 1).cpu().numpy().astype(np.float32)
        v = None
        if orig.shape[-1] == 4:
            v = (orig[min(i, orig.shape[0] - 1), :, :, 3].detach().clamp(0, 1)
                 .cpu().numpy().astype(np.float32))
        matched = _reinhard_match(o, c, m, match_strength, v)
        if seamless:
            res = _seamless_clone(o, matched, m)
        else:
            m3 = m[..., np.newaxis]
            res = np.clip(o * (1.0 - m3) + matched * m3, 0, 1)
        out[i, :, :, :3] = torch.from_numpy(np.ascontiguousarray(res)).to(
            device=composite.device, dtype=composite.dtype)
    return out


# ---------------------------------------------------------------------------
# Sending a backdrop frame to an in-browser editor
# ---------------------------------------------------------------------------

# Last frame per node, kept so the editors' preview route has something to work on
# without the graph running again. Filled only where those routes are registered. uint8 RGB, so a 1024² frame is 3 MB;
# the cap is generous but bounded because a big graph can hold many editors.
_SOURCE_CACHE: "dict[str, tuple[int, int, bytes]]" = {}
_SOURCE_CACHE_MAX = 8


# The mask that went with it, if one was wired. The editors' preview has to see
# it or it shows blur over the very area the node is about to protect.
_MASK_CACHE: "dict[str, torch.Tensor]" = {}


# ---------------------------------------------------------------------------
# Who the frame belongs to
# ---------------------------------------------------------------------------
#
# Node ids ("5", "12") are the same number in everyone's graph. On a server more
# than one person uses, a cache keyed by node id alone hands one person's last
# frame to anyone who asks for "5", and a websocket push without a `sid` goes to
# every open tab. So the frame is keyed by the browser session that queued the
# run — ComfyUI sets `PromptServer.instance.client_id` to it for the duration of
# the execution. The editor sends its `api.clientId` back with a preview request,
# which is the same value.


def current_client():
    """The browser session (client id) whose prompt is executing, or None."""
    try:
        from server import PromptServer  # noqa: PLC0415
        return getattr(PromptServer.instance, "client_id", None) or None
    except Exception:
        return None


def cache_key(unique_id, client=None) -> str:
    """The cache key for one node of one session. `client` None = the session
    executing now (from inside a node) or no session at all (API runs)."""
    return f"{client}:{unique_id}" if client else str(unique_id)


def temp_image_ref(arr, prefix: str, fmt: str = "PNG", **save_kw) -> dict:
    """Write an HxWxC uint8 array to ComfyUI's temp folder and return the
    `{filename, subfolder, type}` item a node puts in its `ui` output.

    This is how an editor backdrop reaches the browser everywhere: ComfyUI keeps
    `ui` with the cached result and sends it again when the node is served from
    cache, it lands in the history, and a hosted service such as Comfy Cloud
    uploads and serves every file item in `ui`, under any key. The browser reads
    it from `/view` like any preview image."""
    import uuid  # noqa: PLC0415
    import folder_paths  # noqa: PLC0415
    from PIL import Image  # noqa: PLC0415
    ext = "webp" if fmt.upper() == "WEBP" else "png"
    name = f"{prefix}_{uuid.uuid4().hex[:12]}.{ext}"
    if arr.ndim == 3 and arr.shape[-1] == 1:
        arr = arr[..., 0]
    img = Image.fromarray(arr)
    img.save(os.path.join(folder_paths.get_temp_directory(), name), fmt, **save_kw)
    return {"filename": name, "subfolder": "", "type": "temp"}


# ---------------------------------------------------------------------------
# Routes that only make sense on a machine of your own
# ---------------------------------------------------------------------------
#
# A few editors have an instant live preview that runs on the server the browser
# talks to: the blur under a spline, the face rig, the LoRA block list. On a
# hosted service such as Comfy Cloud the browser never reaches the machine that
# runs the node, so those routes cannot work there, and a pack that registers
# them gets its nodes switched off. Each of those editors falls back on its own
# to running the node as a normal job when the route does not answer, so the
# routes are a speed-up, not a requirement. Set COMFY_CLOUD=1 (or NKD_LOCAL_ROUTES=0)
# and none of them is registered.


def local_routes_enabled() -> bool:
    import os  # noqa: PLC0415
    truthy = ("1", "true", "yes", "on")
    if os.environ.get("COMFY_CLOUD", "").strip().lower() in truthy:
        return False
    return os.environ.get("NKD_LOCAL_ROUTES", "1").strip().lower() in truthy


def cached_source(unique_id, client=None):
    """(height, width, RGB uint8 bytes, full width) of the last frame this node ran with.

    The frame is downscaled; `full width` is the width the node actually
    rendered at, which is what pixel-denominated settings are expressed in.
    `client` is the session asking: the frame of another session is not served.
    """
    return _SOURCE_CACHE.get(cache_key(unique_id, client))


def cached_mask(unique_id, client=None):
    """The last mask this node ran with, [1,H,W] on CPU, or None."""
    return _MASK_CACHE.get(cache_key(unique_id, client))


def node_id(cls, supplied=None):
    """The id of the executing node.

    The V3 API delivers hidden inputs on `cls.hidden`, NOT as kwargs to
    execute — declaring `hidden=[io.Hidden.unique_id]` and then reading an
    `unique_id=None` parameter silently yields None, and every websocket push
    keyed by node id goes nowhere. `supplied` keeps the older kwarg working.
    """
    return supplied or getattr(getattr(cls, "hidden", None), "unique_id", None)


def source_ui(unique_id, image, max_side: int = 1024, mask=None, alpha: bool = False) -> dict:
    """The first frame of `image` as `ui` items, for the editor that draws over it.

    The editors need a backdrop, and walking the graph for an upstream thumbnail
    only works when the source is a Load Image: a VAE Decode has no thumbnail until
    it runs. So the node that *has* the pixels hands them over: `nkd_src` is the
    frame (<= `max_side`), `nkd_src_size` its full [width, height].
    Never raises: a missing backdrop must not fail a render. `alpha=True` keeps the
    frame's alpha channel when it has one.

    Where the live preview routes exist, the frame (and the `mask` the node ran
    with) is also kept in memory for them.
    """
    if unique_id is None:
        return {}
    try:
        frame = image[0] if hasattr(image, "shape") and len(image.shape) == 4 else image
        if hasattr(frame, "detach"):
            frame = frame.detach().cpu().numpy()
        frame = np.clip(np.asarray(frame, dtype=np.float32), 0.0, 1.0)
        full_h, full_w = frame.shape[:2]

        longest = max(frame.shape[:2])
        if longest > max_side:
            step = int(np.ceil(longest / max_side))
            frame = frame[::step, ::step]
        px = (frame * 255.0 + 0.5).astype(np.uint8)
        if local_routes_enabled():
            _keep_source(cache_key(unique_id, current_client()), px, full_w, mask)
        shown = px[:, :, :4 if alpha and px.shape[2] >= 4 else 3]
        return {"nkd_src": [temp_image_ref(shown, "nkd_src", compress_level=1)],
                "nkd_src_size": [int(full_w), int(full_h)]}
    except Exception:
        return {}


def _keep_source(key: str, px, full_w: int, mask) -> None:
    if len(_SOURCE_CACHE) >= _SOURCE_CACHE_MAX:
        drop = next(iter(_SOURCE_CACHE))
        _SOURCE_CACHE.pop(drop)
        _MASK_CACHE.pop(drop, None)
    # full_w travels with it: blur strengths are in pixels of the image the
    # NODE will render, so the preview needs the ratio to scale them down.
    _SOURCE_CACHE.pop(key, None)              # re-insert: the newest goes last
    _SOURCE_CACHE[key] = (px.shape[0], px.shape[1], px[:, :, :3].tobytes(), full_w)

    # One frame of it is enough: the preview renders a single frame anyway,
    # and holding a whole clip's masks here would dwarf the source cache.
    if mask is None:
        _MASK_CACHE.pop(key, None)
    else:
        m = mask.detach()
        _MASK_CACHE[key] = (m if m.dim() == 3 else m.unsqueeze(0))[:1].cpu()


# ---------------------------------------------------------------------------
# In-node previews
# ---------------------------------------------------------------------------

_PREVIEW_FRAMES = 8


def preview_frames(x: torch.Tensor, count: int = _PREVIEW_FRAMES) -> torch.Tensor:
    """Evenly spaced frames of a batch, at full resolution.

    A long clip only previews a handful of frames, because writing 81 PNGs to
    temp on every run is the cost actually worth avoiding. Resolution is *not*:
    downscaling throws away the mask edge and the blur falloff, which is the
    only thing anyone is looking at the preview to judge.
    """
    if x.shape[0] <= count:
        return x
    idx = torch.linspace(0, x.shape[0] - 1, count).round().long()
    return x[idx]


# ---------------------------------------------------------------------------
# File paths that come from a request or a widget
# ---------------------------------------------------------------------------
def _safe_join(base: str, *parts: str):
    """Join `parts` under `base` and return the real path, or None when the
    result would land outside `base` (`..`, absolute parts, symlinks out)."""
    import os
    root = os.path.realpath(base)
    p = os.path.realpath(os.path.join(root, *[str(x) for x in parts if x]))
    return p if p == root or p.startswith(root + os.sep) else None


def _safe_name(name: str, default: str) -> str:
    """A bare file name from user text: no directories, only plain characters."""
    import os
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", os.path.basename(str(name or ""))).strip("._")
    return cleaned or default


def _safe_annotated_path(name: str):
    """Resolve a ComfyUI file reference ("sub/file.png", optionally suffixed " [input]",
    " [output]" or " [temp]") the way folder_paths.get_annotated_filepath does, but only
    inside that folder: returns None for "..", absolute paths or symlinks that leave it."""
    import re
    import folder_paths
    name = str(name or "").strip()
    m = re.match(r"^(.*?)\s*\[(input|output|temp)\]$", name)
    rel, kind = (m.group(1), m.group(2)) if m else (name, "input")
    base = {"input": folder_paths.get_input_directory,
            "output": folder_paths.get_output_directory,
            "temp": folder_paths.get_temp_directory}[kind]()
    return _safe_join(base, rel) if rel else None


# A painted layer is at most 2048 px a side (MAX_SIDE in src/paint.ts): 16 MB raw, which
# bounds its PNG, plus a third for base64.
_LAYER_PREFIX = "data:image/png;base64,"
_LAYER_MAX_CHARS = 24 * 1024 * 1024
_LAYER_MAX_PIXELS = 4096 * 4096


def open_layer(value: str, who: str):
    """A painted layer as an RGBA PIL image. `value` is the name of a PNG in ComfyUI's
    folders, or the PNG itself as a `data:` URL: the editor sends that when the server is
    not the user's own, where the run may not see the uploaded file."""
    import base64
    import binascii
    import io
    import os
    import node_helpers
    from PIL import Image
    if value.startswith("data:"):
        if not value.startswith(_LAYER_PREFIX):
            raise ValueError(f"{who}: the painted layer must be a PNG.")
        if len(value) > _LAYER_MAX_CHARS:
            raise ValueError(f"{who}: the painted layer is too big to send with the workflow.")
        try:
            src = io.BytesIO(base64.b64decode(value[len(_LAYER_PREFIX):], validate=True))
            png = Image.open(src, formats=["PNG"])          # reads the header only
            too_big = png.width * png.height > _LAYER_MAX_PIXELS
            if not too_big:
                return png.convert("RGBA")
        except (binascii.Error, OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
            raise ValueError(f"{who}: the painted layer could not be read.") from exc
        raise ValueError(f"{who}: the painted layer is larger than 4096 x 4096.")
    path = _safe_annotated_path(value)   # only inside ComfyUI's input / output / temp
    if not path or not os.path.isfile(path):
        raise ValueError(f"{who}: painted layer not found in ComfyUI's input/output/temp folders: {value!r}")
    return node_helpers.pillow(Image.open, path).convert("RGBA")


def same_origin_only(handler):
    """Route decorator for anything that writes or changes state: refuse what the
    browser marks as coming from another site (`Sec-Fetch-Site: cross-site`), which
    other sites cannot forge. Same policy as ComfyUI's own origin check, so a
    deployment behind a proxy or on a sibling subdomain works here as it does for
    the rest of the API — and it still holds when `--enable-cors-header` swaps that
    check out."""
    import functools
    from aiohttp import web

    @functools.wraps(handler)
    async def wrapper(request):
        if request.headers.get("Sec-Fetch-Site", "") == "cross-site":
            return web.json_response({"error": "cross-site requests are refused"}, status=403)
        return await handler(request)
    return wrapper


# ---------------------------------------------------------------------------
# Presets saved by older versions
# ---------------------------------------------------------------------------
#
# Color Ramp and LoRA Control presets now live in ComfyUI's own per-user file
# store (`/userdata`, through the frontend), which every server has, hosted ones
# included. Older versions kept them in a JSON file of their own in the user
# directory. This route hands that file to the frontend, read-only, so it can
# move the presets across once; only registered where local routes are.


def read_legacy_presets(filename: str) -> list:
    try:
        import folder_paths  # noqa: PLC0415
        path = os.path.join(folder_paths.get_user_directory(), filename)
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return [p for p in data if isinstance(p, dict) and "name" in p] if isinstance(data, list) else []
    except Exception:
        return []


def register_legacy_presets(route: str, filename: str) -> None:
    if not local_routes_enabled():
        return
    try:
        from aiohttp import web  # noqa: PLC0415
        from server import PromptServer  # noqa: PLC0415

        @PromptServer.instance.routes.get(route)
        async def _legacy_presets(request):
            return web.json_response({"user": read_legacy_presets(filename)})
    except Exception:  # no server (unit tests, scripts)
        pass

