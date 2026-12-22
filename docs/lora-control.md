# 😺NKD LoRA Control

<img src="img/NKDLoraControl.png" alt="😺NKD LoRA Control" align="left" width="30%">

Loads a LoRA and shows you, block by block, how much of it each block actually
carries. From there you can mute the blocks that aren't pulling their weight,
push up the ones that are, and drive the whole thing over sampling time with a
curve.

The block list is read from the LoRA file itself, so it works on any
architecture without picking a model first: FLUX, Klein, Wan, Qwen, Krea,
MiniMax H3, SDXL, SD 1.5, and whatever ships next. Pick a LoRA and the blocks
appear right away, with no need to run the graph.

## Wiring

```mermaid
flowchart LR
    LM(["Load Checkpoint / UNETLoader"]):::external -- model --> LC
    SC(["NKD Sigmas Curve"]):::external -. floats .-> LC
    CP(["CLIP Text Encode"]):::input -. optional .-> LC
    LC["**NKD LoRA Control**"]:::nkd -- model --> KS(["KSampler"]):::output

    classDef nkd fill:#3b3b6b,stroke:#8ab4ff,stroke-width:2px,color:#fff
    classDef input fill:#2d2d2d,stroke:#888,color:#eee
    classDef external fill:#2d2d2d,stroke:#888,color:#eee
    classDef output fill:#1f4a1f,stroke:#7fd97f,color:#fff
```

It's model in, model out, with or without a curve. Workflows saved with the
old `positive`/`negative` sockets are rewired on load: the conditioning goes
straight from its source to the sampler.

## The block panel

Each row is one block: a checkbox, its name, a strength slider and its value.
The colour and the bar behind the name are the block's impact, cold for blocks
that barely move the image and hot for the ones carrying the LoRA. The score is
relative to the strongest block in that file, so the top block always reads 100.

- Drag down the checkbox column to switch a run of blocks on or off in one pass.
- Click a name to select a row, `Shift`-click for a range, `Ctrl`-click to add
  or remove one.
- Move a slider with rows selected and they all take the same value.
- `Ctrl` while dragging snaps to 0.25, `Shift` slows the drag to a tenth.
- Double-click a row to put it back to 1.00.
- `All on`, `All off`, `Invert` and `Reset` act on the selection, or on
  everything when nothing is selected.

Block strength runs from -1 to 2. Negative values push against what the LoRA
learned for that block.

## Impact filter

The slider under the buttons keeps every block at or above a given impact and
mutes the rest, so you can sweep it and watch the block count fall until only
the blocks that matter are left. It applies to the whole LoRA, never to a
selection. Edit a block by hand afterwards and the readout goes to `off`,
because that pattern is no longer a threshold.

## Presets

The dropdown holds two kinds of shortcut:

- **Only this group** is built from the blocks the current file has, so a FLUX
  LoRA offers its double and single blocks, and a Krea one offers what it has
  instead. Nothing is hardcoded per model.
- **Saved** is your own. `Save` names the current setup, `Delete` removes the
  selected one.

Presets travel between LoRAs. A preset names blocks, and a block the current
LoRA doesn't have is skipped, so one saved on a 38-single FLUX LoRA applies
cleanly to a 24-single Klein one. They live in ComfyUI's own per-user storage
(`nkd_lora_control_presets.json` in your user folder), survive updating the pack,
and work the same on Comfy Cloud. Presets saved by older versions are moved
across the first time the panel opens.

Fixed "high impact" presets are deliberately absent. Which blocks carry a LoRA
depends on what was trained, not on the architecture: on twelve different Klein
LoRAs, the block range another pack ships as its high-impact preset was the
strongest one in two of them. The impact filter answers that question per file
instead of guessing.

## Strength over time

`curve` takes a list of floats, one per sampling step, such as the `floats`
output of 😺NKD Sigmas Curve. The LoRA then fades in, fades out or does whatever
shape you draw, and `strength` multiplies the whole curve.

Per-block shaping and the curve are independent and multiply together, so you
can keep a block at half strength and still ramp the LoRA across the sampling
run.

The curve works on quantized models (int8, fp8) as well as full-precision ones.
It adds the LoRA on every model call, so sampling with a curve is slower than a
flat strength: about 50% on SDXL and 70% on an int8 Z-Image in testing.

## Saving a shaped LoRA

`Save LoRA` writes the current block setup out as a normal `.safetensors` under
`models/loras/NKD/`. Any loader can then use it at strength 1.0 and this node
stops being part of the workflow. Muted blocks aren't written at all, so the
file comes out smaller than the original.

You pick a name, not a path. The file records which LoRA it came from and the
rules that shaped it, so one you find months later still says what it is.

`strength` isn't included by default, so the saved file matches what you were
seeing at a strength of 1.0. When the dial is set to anything else, saving asks
whether to fold it in as well: say yes and the file is ready to use at 1.0, say
no and you set the strength on the loader like any other LoRA. Either way the
proportions between blocks stay exactly as you left them.

The curve can't be baked in. It varies across the sampling run and a weights
file has nowhere to put that, so a saved file carries the block shape only.

### On Comfy Cloud

On a hosted server the panel can't talk to the machine that runs the node, so two
things work through a normal run instead:

- **The block list** appears after the workflow has run once with the LoRA
  picked (and again after you pick another one).
- **`Save LoRA`** becomes a download. Queue the workflow once and the browser
  downloads the shaped `.safetensors`; put it in your LoRAs folder to load it.
  Only that one run makes the file: later runs write nothing, and the request is
  never stored in the workflow. Nothing is added to your outputs.

## Inputs

- `model`: the model to patch.
- `lora_name`: the LoRA file.
- `strength`: overall strength, -10 to 10. Multiplies the curve when one is
  connected.
- `curve` (optional): a list of floats, strength per sampling step.

## Outputs

- `model`

<br clear="left">

---

[← All 😺NKD Basic Tools nodes](../README.md)
