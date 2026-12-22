# 😺NKD Alpha Matte

<img src="img/NKDAlphaMatte.png" alt="😺NKD Alpha Matte" align="left" width="30%">

Turns an image and a roto mask into a transparent cut-out. One frame or a whole
video, in one node.

```mermaid
flowchart LR
    I(["Image / frames"]):::input --> AM["**NKD Alpha Matte**"]:::nkd
    M(["Roto mask"]):::input --> AM
    AM --> O1(["image (RGBA)"]):::output
    AM --> O2(["alpha"]):::output

    classDef nkd fill:#3b3b6b,stroke:#8ab4ff,stroke-width:2px,color:#fff
    classDef input fill:#2d2d2d,stroke:#888,color:#eee
    classDef output fill:#1f4a1f,stroke:#7fd97f,color:#fff
```

The core's Join Image with Alpha reads the mask the other way round: white
becomes transparent. Give it the mask SAM made of your subject and you cut out
the subject. Here **Mask Is Subject** is on by default, so white is what you keep.
Turn it off for masks that already mean "transparent", like Load Image's.

**Decontaminate Edges** is the reason to use this over a plain join. Where the
edge is soft (hair, motion blur, defocus) the pixels are a mix of the subject and
the old background, and that background colour halos as soon as you put the
cut-out over something else. The node estimates the subject's own colour in that
band and puts it back. Fully opaque pixels are left exactly as they were. It's an
estimate (blur-fusion, Forte & Pitié 2021), so very wide soft edges keep a trace,
but most of the spill goes.

- Mask Is Subject keeps white in the mask. Off, white becomes transparent.
- Black Point and White Point tighten the finished matte: alpha at or below the black point becomes fully transparent, at or above the white point fully opaque, and the rest is stretched in between. Raise the black point to clear the haze a roto model leaves around the subject, lower the white point to make a slightly see-through subject solid. They act after the feather, so they tighten that too; set both to the same value for a hard matte.
- Expand / Choke grows the matte, or chokes it with a negative value to drop a rim of old background.
- Feather softens the edge by that many pixels.
- Smooth In Time is for video: each frame's matte is averaged with its neighbours so the edge doesn't boil.
- Decontaminate Edges cleans the old background out of the soft edge.
- Refine Edges re-mattes the edge with ViTMatte before everything else, so hair and fur come out soft. Edge Margin is how far past the mask's edge it may look. One pass per frame, so it is the slow option.
- **bg_removal_model** replaces the mask: connect a BiRefNet from Load Background Removal Model and leave `mask` empty. The node removes the background itself and treats the result as the subject. If a mask is connected, it wins.

The `image` output is RGBA with straight alpha. Save Image keeps the transparency;
for video, save with 😺NKD Video Viewer from [NKD Preview Tools](https://github.com/Nekodificador/ComfyUI-NKD-Preview-Tools) as ProRes 4444 or webm/vp9. The `alpha` output is
the matte that was applied, 1 = opaque.

81 frames at 1080p take about 5 s on an RTX 5090 with everything on.

<br clear="left">

## Refine Matte

<img src="img/NKDRefineMatte.png" alt="😺NKD Refine Matte" align="left" width="30%">

**😺NKD Refine Matte** is the ViTMatte step on its own: image and subject mask in, refined alpha out. Use it on the mask of any model or node (SAM, BiRefNet, a painted mask) before whatever comes next. ViTMatte (99 MB) downloads into `models/vitmatte` the first time, the same copy the Mask Picker uses.

<br clear="left">

---

[← All 😺NKD Basic Tools nodes](../README.md)
