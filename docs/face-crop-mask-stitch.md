# 😺NKD Face Crop / 😺NKD Face Mask / 😺NKD Face Stitch

Hands a face to any model the way models like it, upright and square and tightly
framed, then puts the result back at the angle it came from. A head tilted in the
photo comes out level in the crop, so the detailer or the swapper or the upscaler
sees the pose it was trained on instead of a diagonal.

```mermaid
flowchart LR
    LI(["Load Image"]):::input --> FC
    FC["**NKD Face Crop**"]:::nkd -- "face / mask" --> PIPE(["your sampling pipeline"]):::external
    FC -- face_data --> FS["**NKD Face Stitch**"]:::nkd
    PIPE -- image --> FS
    FS --> OUT(["original photo,<br/>face replaced"]):::output

    classDef nkd fill:#3b3b6b,stroke:#8ab4ff,stroke-width:2px,color:#fff
    classDef input fill:#2d2d2d,stroke:#888,color:#eee
    classDef external fill:#2d2d2d,stroke:#888,color:#eee
    classDef output fill:#1f4a1f,stroke:#7fd97f,color:#fff
```

## Face Crop

<img src="img/NKDFaceCrop.png" alt="😺NKD Face Crop" align="left" width="30%">

- `Size` gives you the exact square your model wants.
- `Padding` sets how much around the face comes with it, and `Offset` slides the
  frame up or down.
- `Upright` on straightens the head, off keeps the original angle.
- `Mask Region` picks what the mask covers: the whole face, the face with the
  eyes and mouth left out, skin only, or just the features.
- `Forehead` decides how far up the mask reaches, and `Refine Edges` lets the
  picture itself settle the outline so it follows hair and jaw.
- `Face` picks which face when there's more than one.
- The `roll` output tells you how far the head was tilted, which is handy for
  skipping the frames you'd rather not touch.
- The `region` output is the same mask put back on the full image, for anything
  downstream that needs to know where the face is.
- The node previews the mask and the crop region on itself, tilt included, and
  its blue play button runs just that branch, so you can frame the crop without
  running the whole graph.

The face mask comes with it, no segmentation model and no extra download. And it
finds the face wherever it is: a head that's a small part of a wide shot works
the same as a headshot.

<br clear="left">

## Face Stitch

<img src="img/NKDFaceStitch.png" alt="😺NKD Face Stitch" align="left" width="30%">

Puts the processed crop back along the same path it left by, so it lands at the
original angle and size with the rest of the picture untouched. Same finishing
controls as [Inpaint Stitch](inpaint-crop-stitch.md): feather, edge hardness,
colour match and an optional seamless pass.

<br clear="left">

## Face Mask

<img src="img/NKDFaceMask.png" alt="😺NKD Face Mask" align="left" width="30%">

The same mask on its own, in the picture's own coordinates, for when you want to
inpaint a face in place without cropping anything.

There's nothing to install: it shares the landmark model
[😺NKD Face Rig](face-rig.md) already downloads (~110 MB on its own if you never
use the rig), plus OpenCV's own face detector at 232 KB. Both fetch themselves on
first use.

<br clear="left">

---

[← All 😺NKD Basic Tools nodes](../README.md)
