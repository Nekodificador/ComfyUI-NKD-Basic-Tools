"""LoRA Control download made by a run (hosted servers, where the save route is missing):
a `# nkd-save:` comment in the rules writes temp/NKD/<name>.safetensors, names it in `ui`,
and is ignored by the rule parser. Nothing goes to output or the loras folder.
Runs inside ComfyUI (needs comfy)."""
import os, sys, tempfile, types

import torch
from safetensors.torch import load_file, save_file

_PACK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(_PACK)))
import folder_paths  # noqa: E402

_pkg = types.ModuleType("nkdbt")
_pkg.__path__ = [_PACK]
sys.modules["nkdbt"] = _pkg

_TMP = tempfile.mkdtemp()
LORAS, OUT, TEMP = (os.path.join(_TMP, d) for d in ("loras", "output", "temp"))
os.makedirs(LORAS); os.makedirs(OUT); os.makedirs(TEMP)
folder_paths.folder_names_and_paths["loras"] = ([LORAS], {".safetensors"})
folder_paths.get_output_directory = lambda: OUT
folder_paths.get_temp_directory = lambda: TEMP

from nkdbt import nkd_lora_control as lc  # noqa: E402


def _lora():
    sd = {}
    for i in range(3):
        base = f"lora_unet_double_blocks_{i}_img_attn_proj"
        sd[f"{base}.lora_down.weight"] = torch.randn(4, 16)
        sd[f"{base}.lora_up.weight"] = torch.randn(16, 4)
        sd[f"{base}.alpha"] = torch.tensor(4.0)
    save_file(sd, os.path.join(LORAS, "tiny.safetensors"))
    return sd


def test_directive_saves_to_temp():
    _lora()
    rules = "double_blocks_1: off\n# nkd-save: my shaped | 0.5"
    got = lc._save_requested("tiny.safetensors", rules, 1.0)
    f = got["file"]
    assert f["subfolder"] == "NKD" and f["type"] == "temp"
    assert f["filename"].endswith(".safetensors") and "/" not in f["filename"]
    path = os.path.join(TEMP, "NKD", f["filename"])
    assert os.path.isfile(path), path
    saved = load_file(path)
    assert not any("double_blocks_1_" in k for k in saved), "muted block written"
    assert any("double_blocks_0_" in k for k in saved)
    # Nothing went into the real loras folder, nor into the outputs.
    assert sorted(os.listdir(LORAS)) == ["tiny.safetensors"]
    assert os.listdir(OUT) == []


def test_no_directive_no_save():
    assert lc._save_requested("tiny.safetensors", "double_blocks.1: off", 1.0) == {}


def test_directive_is_a_comment_to_the_rules():
    from nkdbt.lora_control_core import parse_blocks
    names = ["double_blocks_0", "double_blocks_1"]
    w = parse_blocks("double_blocks_1: 0.5\n# nkd-save: x | 1", names)
    assert w == {"double_blocks_0": 1.0, "double_blocks_1": 0.5}


def test_bad_name_reports_an_error():
    # A name can't climb out of temp/NKD.
    got = lc._save_requested("tiny.safetensors", "# nkd-save: ../../evil", 1.0)
    assert "file" not in got or "/" not in got["file"]["filename"]
    assert not os.path.exists(os.path.join(_TMP, "evil.safetensors"))
    assert not os.path.exists(os.path.join(TEMP, "evil.safetensors"))


if __name__ == "__main__":
    test_directive_saves_to_temp()
    test_no_directive_no_save()
    test_directive_is_a_comment_to_the_rules()
    test_bad_name_reports_an_error()
    print("ok")
