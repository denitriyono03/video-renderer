#!/usr/bin/env python3
"""Pintu masuk kompatibel renderer (restruktur v0.07).

Implementasi berlapis ada di package scripts/renderer/:
state, util, config, timeline, layout, process, core, video,
audio, subtitle, pipeline, cli. File ini hanya re-export nama
publik lama dan menjalankan CLI, perilaku/output persis v0.06.
"""
import argparse, hashlib, json, math, os, re, shutil, subprocess, sys, threading, time, uuid  # noqa: F401
from concurrent.futures import ThreadPoolExecutor  # noqa: F401
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from renderer.state import (CODE_ROOT, CONFIG_REL, RENDERER_VERSION, SPRITE_ANIM_DUR, TRANSITION_DURATION, TRANSITION_TYPE, VERSION, _resolve_ref, load_sfx_config, loop_volume_expr, music_loop_multiplier_expr, set_project_root, singleshot_volume_expr, validate_timeline)  # noqa: F401
from renderer.util import (FPS, _CACHE_CREATE_LOCK, _FC_OPT, _PNG_OK_CACHE, _atomic_save_image, _atomic_write_text, _open_png_rgba, _png_ok, fc_opt)  # noqa: F401
from renderer.config import (CONFIG_ALLOWED_KEYS, RENDER_MODES, SPEAKER_COLORS, SPEAKER_PALETTE, _cfg_get, _cfg_number, _cfg_text, load_render_config, speaker_label, validate_render_config, validate_render_values)  # noqa: F401
from renderer.timeline import (BACKGROUND_NAME_RE, BG_H_H, BG_H_SPEED_AVG, BG_H_TRAVEL, BG_H_W, BG_TRAVEL_FRAC, BG_V_H, BG_V_TRAVEL, BG_V_W, LANGUAGES, LANGUAGE_LABELS, LANGUAGE_RE, LANGUAGE_STREAM_CODES, MAIN_COMP, MAIN_MAKEUP, MONSTER_H, MONSTER_MAX_H, NARR_CHAIN, SAFETY_LIMITER, SLIDE_MODES, SLIDE_REF_SECONDS, SPRITE_MAX_H, SPRITE_SIZES, SPRITE_SIZE_H, TERRAIN_ANIMATIONS, TERRAIN_H_H, TERRAIN_H_MIN_GAP, TERRAIN_H_PARALLAX, TERRAIN_H_SPEED_AVG, TERRAIN_H_TRAVEL, TERRAIN_H_W, TERRAIN_NAME_RE, TERRAIN_V_H, TERRAIN_V_MIN_GAP, TERRAIN_V_PARALLAX, TERRAIN_V_TRAVEL, TERRAIN_V_W, _context_scene_list, _effect_name, _sprite_file_key, _sync_sprite_entry, background_name_parts, context_durations, default_manifest_rel, gold_for, is_valid_language, language_label, language_stream_code, legacy_manifest_rels, manifest_duration_mismatches, manifest_rel_for, normalize_contexts, normalize_language, parse_scene_selection, preflight_env, preflight_manifest, resolve_sfx_cues, sprite_entry, sprite_exit_vfx, sprite_identity, sprite_size, sprite_vfx_default, terrain_animation_mode, terrain_name_parts, timeline_languages, timeline_uses_webm, validate_sfx_cues, validate_timeline_sfx)  # noqa: F401
from renderer.layout import (PORTRAIT_ENTER_DUR, PORTRAIT_FMT_H, PORTRAIT_FMT_W, PORTRAIT_MARGIN, SPRITE_CAPACITY, SPRITE_CAPACITY_MAX, SPRITE_LAYOUT_MARGIN, _PORTRAIT_CLUSTER_H, _PORTRAIT_CLUSTER_OFFSETS, _PORTRAIT_H, _PORTRAIT_UNIT_SLOTS, _SPRITE_ASPECT_CACHE, _portrait_groups, _ramp_integral_expr, _slide_leg_distance_expr, _slide_leg_distance_value, _slide_legs, _sprite_close, clamp_sprite_cx, ease_expr, even, layout_sprites, layout_sprites_portrait, portrait_enter_dur, portrait_glide_exprs, slide_progress_expr, slide_progress_value, smoother_expr, sprite_aspect, sprite_capacity_error, sprite_centers, subpixel_shift_chain)  # noqa: F401
from renderer.process import (Phase, RenderProgress, TRANS_SIDE, _PHASES, _PHASE_LOCK, _PROBE_CACHE, _PROBE_LOCK, checkpoint_fresh, content_fingerprint, filter_threads, img_size, lotm_env, print_profile, probe_dur, profile_report, run, uniform_flac_batch)  # noqa: F401
from renderer.core import (CoreMixin)  # noqa: F401
from renderer.video import (VideoMixin)  # noqa: F401
from renderer.audio import (AudioMixin)  # noqa: F401
from renderer.subtitle import (SubtitleMixin)  # noqa: F401
from renderer.pipeline import (PipelineMixin)  # noqa: F401
from renderer.cli import (_merge_context_outputs, _slug, main)  # noqa: F401
from renderer import state as _state  # noqa: F401
from renderer.facade import Renderer  # noqa: F401

# ROOT/PROJECT_ROOT hidup di renderer.state; properti modul ini
# meneruskan baca/tulis ke sana agar import lama tetap sinkron.
def __getattr__(name):
    if name in ("ROOT", "PROJECT_ROOT"):
        return getattr(_state, name)
    raise AttributeError(name)


if __name__ == "__main__":
    main()
