"""State global renderer: root code/project, versi, config SFX bersama.

Bagian restruktur v0.07: kode dipindah apa adanya dari render_v5.py
agar tiap lapisan mudah dibaca; perilaku dan output tidak diubah.
"""
import argparse, hashlib, json, math, os, re, shutil, subprocess, sys, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


import argparse, hashlib, json, math, os, re, shutil, subprocess, sys, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[2]
# ROOT = root PROJECT (asset + timeline.json). Default sama dengan
# folder code untuk project lama yang code+asset-nya menyatu;
# --project menunjuk folder group terpisah (asset+timeline saja).
ROOT = CODE_ROOT
PROJECT_ROOT = ROOT


def set_project_root(path=None):
    """Tetapkan root project; return Path absolutnya."""
    global ROOT, PROJECT_ROOT
    PROJECT_ROOT = (Path(os.path.expanduser(str(path))).resolve()
                    if path else CODE_ROOT)
    ROOT = PROJECT_ROOT
    return PROJECT_ROOT

try:
    from timeline_schema import (RENDERER_VERSION, validate_timeline,
                                 resolve_ref as _resolve_ref)
except Exception:  # modul schema hilang: error jelas saat timeline dibaca
    RENDERER_VERSION = "28.0.0-story2"
    validate_timeline = None
    _resolve_ref = None
VERSION = RENDERER_VERSION
# SFX config bersama (Arthur 2026-12-24): tingkat suara hanya dari
# assets/sfx/sfx_config.json, master SFX full-level jangan diedit.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    from sfx_config import (load_sfx_config, loop_volume_expr,
                            music_loop_multiplier_expr,
                            singleshot_volume_expr)
except Exception:  # sfx_config.py tidak ada: config dibaca langsung
    def load_sfx_config(path=None, project_root=None):
        base = Path(project_root) if project_root else ROOT
        p = Path(path) if path else base / "assets/sfx/sfx_config.json"
        if not p.is_absolute():
            p = base / p
        return json.loads(p.read_text())
    loop_volume_expr = music_loop_multiplier_expr = None
    singleshot_volume_expr = None
# Transisi scene/context biasa (Arthur, 2026-12-25): crossfade
# normal tanpa asap/fog-wipe. Config transition.duration_seconds
# adalah durasi total; handle tiap sisi = setengahnya.
TRANSITION_TYPE = "crossfade"
TRANSITION_DURATION = 1.2
# Durasi animasi sprite muncul/hilang slow per size (template
# scripts/sprite_transition_template.py).
SPRITE_ANIM_DUR = {"small": 3.8, "medium": 3.2, "large": 4.8}
# Config render (Arthur, 2026-12-24): SEMUA setting render (resolusi,
# fps, supersample, jobs, CRF/preset, audio akhir, subtitle, opacity
# transisi crossfade, durasi animasi sprite, folder output/work) diatur dari
# config.json di root project, BUKAN dari timeline.json (timeline
# hanya isi scene) dan tanpa edit code. Urutan menang: argumen
# command-line > config.json > default code di bawah. resolution/
# supersample/encode dari config hanya berlaku mode production
# (./render.sh); draft/preview/proof tetap default/argumen sendiri.
# Tingkat suara narasi/musik/SFX tetap assets/sfx/sfx_config.json.
CONFIG_REL = "config.json"
