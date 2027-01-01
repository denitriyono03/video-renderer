"""Model: state global renderer (root code/project + konstanta).

Lapisan model (v0.10, mirip MVC): hanya data/konstanta bersama,
tidak mengimpor controller/service/repository. Skema timeline ada
di repository.timeline_schema, config SFX di repository.sfx_config.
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

# Versi renderer + validasi timeline: repository.timeline_schema.
# Tingkat suara SFX (Arthur 2026-12-24) hanya dari
# assets/sfx/sfx_config.json lewat repository.sfx_config;
# master SFX full-level jangan diedit.
# Transisi scene/context biasa (Arthur, 2026-12-25): crossfade
# normal tanpa asap/fog-wipe. Config transition.duration_seconds
# adalah durasi total; handle tiap sisi = setengahnya.
TRANSITION_TYPE = "crossfade"
TRANSITION_DURATION = 1.2
# Durasi animasi sprite muncul/hilang slow per size (template
# template transisi sprite).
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
