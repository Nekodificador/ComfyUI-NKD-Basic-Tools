"""😺NKD Solid Color: an image of one flat color at a given size."""
from __future__ import annotations
import torch
from comfy_api.latest import io
import comfy.model_management
from nodes import MAX_RESOLUTION


def hex_to_rgb(color: str) -> tuple[float, float, float]:
    h = color.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


class NKDSolidColor(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="NKDSolidColor",
            display_name="😺NKD Solid Color",
            category="😺NKD Nodes/Basic",
            description="An image filled with one color, at the size you set.",
            inputs=[
                io.Int.Input("width", default=1024, min=1, max=MAX_RESOLUTION, step=1, display_name="Width"),
                io.Int.Input("height", default=1024, min=1, max=MAX_RESOLUTION, step=1, display_name="Height"),
                io.Color.Input("color", default="#808080", display_name="Color"),
            ],
            outputs=[io.Image.Output(display_name="image")],
        )

    @classmethod
    def execute(cls, width: int, height: int, color: str) -> io.NodeOutput:
        rgb = torch.tensor(hex_to_rgb(color), device=comfy.model_management.intermediate_device(),
                           dtype=comfy.model_management.intermediate_dtype())
        return io.NodeOutput(rgb.expand(1, height, width, 3).contiguous())

