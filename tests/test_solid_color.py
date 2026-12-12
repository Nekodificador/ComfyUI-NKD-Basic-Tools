"""Checks for NKD Solid Color. Plain asserts, no framework.

    python tests/test_solid_color.py
"""
import os
import sys

_PACK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _PACK)
sys.path.insert(0, os.path.dirname(os.path.dirname(_PACK)))

from nkd_solid_color import NKDSolidColor, hex_to_rgb  # noqa: E402


def demo():
    assert hex_to_rgb("#ff8000") == (1.0, 128 / 255.0, 0.0)
    assert hex_to_rgb("fff") == (1.0, 1.0, 1.0)
    assert hex_to_rgb("#00000080") == (0.0, 0.0, 0.0)   # alpha ignored
    img = NKDSolidColor.execute(width=7, height=3, color="#ff0000").result[0]
    assert tuple(img.shape) == (1, 3, 7, 3)
    assert img[0, 2, 6].tolist() == [1.0, 0.0, 0.0]
    print("solid color ok")


if __name__ == "__main__":
    demo()
