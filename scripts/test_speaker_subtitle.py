#!/usr/bin/env python3
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "render_v5", Path(__file__).with_name("render_v5.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

assert mod.speaker_label(None) == (None, None, False)
assert mod.speaker_label("Narator") == (None, None, False)
label, color, inner = mod.speaker_label("Gehrman Sparrow (batin)")
assert label == "Gehrman Sparrow (batin)" and inner and len(color) == 6
assert mod.speaker_label("Audrey Hall")[1] == mod.speaker_label("Audrey")[1]
assert mod.speaker_label("Tokoh Baru")[1] == mod.speaker_label("Tokoh Baru")[1]
label, color, inner = mod.speaker_label("Audrey (inner thought)")
assert label == "Audrey (inner thought)" and inner
assert color == mod.speaker_label("Audrey")[1] == \
    mod.speaker_label("Audrey (batin)")[1]
label, color, inner = mod.speaker_label("Klein (gumam)")
assert label == "Klein (gumam)" and not inner
assert color == mod.speaker_label("Klein")[1]
assert mod.speaker_label("Medici (melalui Ludwell)")[1] == \
    mod.speaker_label("Medici")[1] == \
    mod.speaker_label("Medici (through Ludwell)")[1]
assert not mod.speaker_label("Medici (melalui Ludwell)")[2]
print("speaker subtitle tests OK")
