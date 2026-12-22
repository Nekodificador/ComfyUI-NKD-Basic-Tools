# 😺NKD Basic Tools

A grab-bag of everyday ComfyUI nodes that take the wiring and the busywork out of
the way: detail an inpaint at the right resolution, roto a mask by hand with a
pen tool, scribble a ControlNet guide straight on the node, fake a shallow depth of
field or a motion blur that curves, put skin
texture back after a relight, recolor by brightness, make procedural noise or
film grain, turn one text box into a whole batch of prompts.

Most of them preview inside the node, so you tune while you look, and most of
those update without running the graph at all.

Each node has its own page. Pick the one you need.

New to the pack? `example_workflows/NKD Basic Tools - Node Explanation.json` has
every node with a guided tour that explains what each one does, in English and
Spanish. Needs [NKD Notes](https://github.com/Nekodificador/ComfyUI-NKD-Notes) for
the hints. Start here.

The other short ones in that folder (Masks and Paint, Crop and Stitch, Color, Blur
and Detail, Generate and Merge, Text) are ready to run: press Run, no models and no
other packs needed.

---

## Detailing & inpainting

Cut a piece out, work on it at the right resolution, put it back invisibly. Plus
everything that gets a mask ready for the job.

https://github.com/user-attachments/assets/84e20b72-be4d-4dd6-84d7-69ae7f889dd7

| Node | What it does |
|---|---|
| [😺NKD Inpaint Crop / Stitch](docs/inpaint-crop-stitch.md) | Fixes one part of an image without re-rendering the rest. Crops the masked area at your sampler's resolution and puts it back at full size, no seam. The crop always covers your whole mask, even a very wide one. |
| [😺NKD Crop / Outpaint / Stitch](docs/crop-outpaint.md) | Draw the crop on the image itself, rotate it, snap it to the model's pixel grid, or push it past the edge to outpaint. Stitch puts the patch back. |
| [😺NKD Frequency Separate / Combine](docs/frequency-separate-combine.md) | Splits an image into a soft base and a detail layer. The usual job is putting skin and fabric texture back after a relight. |
| [😺NKD Mask Ops](docs/mask-ops.md) | A whole mask pipeline in one node: levels, specks, holes, expand, feather, blockify, temporal steps. Whole batch, one trip to the GPU. |
| [😺NKD Mask Ops Lean](docs/mask-ops-lean.md) | The three a composite actually needs, fill holes, expand/contract and feather, at the same speed. |
| [😺NKD AV Latent](docs/av-latent.md) | Inpaints a video that carries its own soundtrack (MiniMax H3, LTXV) without the sound being regenerated behind your back. |
| [😺NKD AV Latent Extend](docs/av-latent-extend.md) | Continues a sampled clip into a new one, picture and sound together, so a long take can be built out of short stages. |
| [😺NKD Temporal Crop / Stitch](docs/temporal-crop-stitch.md) | A detailer in time: mark the fast moments a video model smeared on a timeline, and only those are redrawn crisp and put back at real speed. Works with any video model. |
| [😺NKD Audio Mask](docs/audio-mask.md) | Masks the audio branch on its own, fitted to the soundtrack's real timing. |
| [😺NKD MiniMax Guides](docs/minimax-guides.md) | Every guide of a MiniMax H3 shot from one node, instead of a row of them each dragging the same four cables across the canvas. |
| [😺NKD Event Curve](docs/event-curve.md) | Draw when things happen in a MiniMax H3 video, or copy the timing from a song or another clip. |
| [😺NKD Mask Painter](docs/mask-painter.md) | Paints a mask onto an image your graph just made, and stacks masks from anywhere while the result stays paintable. |
| [😺NKD Mask Picker](docs/mask-picker.md) | Hover the image on the node to see every object you can mask, click to pick it. |
| [😺NKD Vector Mask](docs/vector-mask.md) | Roto by hand with a pen tool. What gets saved is control points, so it's still editable next week. |
| [😺NKD Painter Node](docs/paint.md) | Scribble straight on the node, over the image or on a blank canvas. The untouched image, the painted one, the strokes alone and their exact mask come out separately; one switch turns it into a ControlNet Scribble source. |

## Compositing

Cut a subject out of a shot and put it somewhere else, frame by frame, and get a
video out the other end that keeps its transparency.

<!-- hero video goes here -->

| Node | What it does |
|---|---|
| [😺NKD Alpha Matte](docs/alpha-matte.md) | Turns an image and a roto mask (or a background removal model) into a transparent cut-out, frame by frame, and cleans the old background out of the soft edge so it doesn't halo. |
| [😺NKD Refine Matte](docs/alpha-matte.md#refine-matte) | Gives any subject mask a real soft edge with ViTMatte: hair and fur come out as alpha, not a hard cut. |
| [😺NKD Merge](docs/merge.md) | Puts a cut-out over a background, frame by frame, and you place it by dragging it in the node: move, scale, rotate, snap to the frame. |

## Faces

Frame a face the way models want it, or pose its expression by hand.

https://github.com/user-attachments/assets/97beddd1-99ca-475d-97b8-e0d2115fef28

| Node | What it does |
|---|---|
| [😺NKD Face Rig](docs/face-rig.md) | Poses an expression by dragging handles on the face itself: brows, eyelids, gaze, mouth, jaw, head. Re-renders as you drag. |
| [😺NKD Face Crop / Mask / Stitch](docs/face-crop-mask-stitch.md) | Hands a face to a model upright, square and tightly framed, then puts the result back at the angle it came from. |

## Blur

A plain blur for anything, and two that follow something: the shape of a
movement, or the depth of a scene. Those two are drawn on the image and previewed
with the real render.

<!-- hero video goes here -->

| Node | What it does |
|---|---|
| [😺NKD Basic Blur](docs/basic-blur.md) | Gaussian, Tent or Box blur by a radius in pixels, on an image, a mask or a video. Fast on long clips. |
| [😺NKD Path Blur](docs/path-blur.md) | Motion blur that curves, instead of the one straight angle a normal motion blur gives you. |
| [😺NKD Field Blur](docs/field-blur.md) | A shallow depth of field without a depth map. Drop pins, set how much blur each wants, the rest is interpolated. |

## Color & gradients

Push the colors that are already there, or map new ones onto the image by
brightness.

https://github.com/user-attachments/assets/909d881d-3b09-41d2-88ba-aff797db9898

| Node | What it does |
|---|---|
| [😺NKD Curves](docs/curves.md) | Brightness, contrast and color balance with Photoshop-style curves, previewed live as you drag. |
| [😺NKD Color Warp](docs/color-warp.md) | Grades by grabbing the colors themselves, on a wheel your own image is scattered across. Exports the grade as a `.cube` LUT. |
| [😺NKD Gradient Map / Generate](docs/gradient-map-generate.md) | Recolors a photo by brightness, or builds a gradient from scratch as a background, a mask or a light leak. |

## Textures

Put the noise back. Grain that moves like emulsion, and fractal noise to build
clouds, fog and smoke out of nothing.

https://github.com/user-attachments/assets/250a156d-e95d-499d-8a18-61454e95802f

| Node | What it does |
|---|---|
| [😺NKD Film Grain](docs/film-grain.md) | Analog grain that holds up. Fresh grain per frame on a video batch, so it shimmers instead of sitting frozen on top. |
| [😺NKD Noise](docs/noise.md) | Fractal noise (fBm) for clouds, fog and smoke, as an image and a mask, with seamless looping animation. |

## Prompt & text utilities

One text box in, a whole batch of prompts out.

https://github.com/user-attachments/assets/ce3f916a-3a41-4848-be44-9636dc7477bb

| Node | What it does |
|---|---|
| [😺NKD String Split](docs/string-split.md) | Turns one block of text into a batch. A list of prompts becomes N generations with no extra wiring. |
| [😺NKD Prompt Variables](docs/prompt-variables.md) | Drop variable chips into your prompt and feed each one from a socket or a list. |
| [😺NKD Resolution Selector](docs/resolution-selector.md) | Width and height from an aspect ratio and a megapixel budget, with the full Klein ratio list, an image as reference, or a custom size. |

---

## Loading models

| Node | What it does |
|---|---|
| [😺NKD Loader](docs/loader.md) | Saves a set of loader nodes (model, text encoders, VAE, upscaler…) as a preset, so one dropdown switches model families and your cables stay put. |

---

## LoRAs

See which blocks of a LoRA actually do the work, then shape it block by block.

<!-- hero video goes here -->

| Node | What it does |
|---|---|
| [😺NKD LoRA Control](docs/lora-control.md) | Reads a LoRA's blocks straight from the file, scores how much each one carries, and lets you mute, boost or schedule them. Works on any architecture with no preset to pick. |

---

## Comfy Cloud and shared servers

The nodes compute the same result on a ComfyUI you run yourself, on one that
several people share and on a hosted service such as Comfy Cloud. What changes on
a hosted service is how much the editors can show you before a run:

- **Mask Painter and Painter Node** work the same. What you paint goes along with
  each run, and the workflow keeps only the file name.
- **Face Rig** has no live preview. Run the node once to load the face, drag the
  handles, and run it again to see the pose.
- **Path Blur and Field Blur** show the strokes and pins while you draw, and the
  blur after `Save & close`, which runs the node.
- **LoRA Control** lists a LoRA's blocks after the first run, and `Save LoRA`
  becomes a one-off download (see [its page](docs/lora-control.md#on-comfy-cloud)).
- **Loader** hides its model files inside the preset, where a hosted service may
  not find them. Use **Convert NKD Loader to subgraph** before you run it there.
- Any editor that draws over a generated image needs one run to have that image.

Face Rig, Face Crop, Face Mask and Mask Picker use their own models, so the service
has to offer those.

Set `COMFY_CLOUD=1` (or `NKD_LOCAL_ROUTES=0`) to switch the live previews off on a
server of your own. Presets (Color Ramp, LoRA Control) live in ComfyUI's own
per-user storage, so they follow you on both.

---

## Credits

### Shipped with the pack

- [LivePortrait](https://github.com/KwaiVGI/LivePortrait) (MIT, Kuaishou Visual
  Generation and Interaction Center) is vendored under `nkd_liveportrait/` and
  does the rendering in 😺NKD Face Rig.
- [Vue](https://vuejs.org) (MIT) is bundled into the node widgets.
- [YuNet](https://github.com/opencv/opencv_zoo) (MIT), from OpenCV's model zoo,
  is the face detector the crop nodes download on first use.

### Work this builds on

- [MaskVidExperiments](https://github.com/drozbay/MaskVidExperiments) — its
  `Mask To Latent Space` node is where the idea of handing the sampler a mask
  already in latent space comes from, and the conversation around it is what
  turned up both the frame-grouping and the token-grid behaviour that 😺NKD Mask
  Ops now handles.
- [differential-diffusion](https://github.com/exx8/differential-diffusion) — the
  soft-mask denoise schedule 😺NKD Inpaint Crop applies inline, same behavior as
  core's DifferentialDiffusion node.
- **Ablejones** — 😺NKD AV Latent Extend is their masked-extension workflow
  collapsed into one node, and their `MiniMaxH3_BasicMaskedExtension` is the
  fixture its tests are checked against.
- **knoic**: splitting 😺NKD AV Latent into separately cached steps, so editing
  a mask doesn't re-encode the video, is their idea and first version (PR #10).
- [comfyUI-Realtime-Lora](https://github.com/ShootTheSound/comfyUI-Realtime-Lora) —
  per-block LoRA analysis and selective loading as a ComfyUI node started there,
  and the check that spots GGUF and fp8 models is ported from it (MIT).

### Inspiration

- [**VRGamedevgirl's FastFilmGrain**](https://github.com/vrgamegirl19/comfyui-vrgamedevgirl)
  and [**radiance**](https://github.com/fxtdstudios/radiance) — between them, why
  😺NKD Film Grain shimmers on a video batch instead of sitting frozen on top.
- [**KJNodes**](https://github.com/kijai/ComfyUI-KJNodes) — the mask nodes
  everyone reaches for first, and the bar 😺NKD Mask Ops had to clear.

## License

GPL-3.0. See [LICENSE](LICENSE).
