"""Baca dan validasi config.json render.

Bagian restruktur v0.07: kode dipindah apa adanya dari render_v5.py
agar tiap lapisan mudah dibaca; perilaku dan output tidak diubah.
"""
import argparse, hashlib, json, math, os, re, shutil, subprocess, sys, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from . import state
from .state import CODE_ROOT, CONFIG_REL
from .timeline import SLIDE_MODES, TERRAIN_ANIMATIONS, is_valid_language


def load_render_config(path=None, project_root=None):
    """config.json -> dict ({} bila tidak ada).

    Urutan cari: --config eksplisit (relatif thd project), lalu
    <project>/config.json, lalu config.json bawaan folder code.
    Jadi group cukup asset+timeline; config generik ikut code dan
    hanya perlu disalin ke group bila mau override khusus."""
    base = Path(project_root) if project_root else state.ROOT
    if path:
        p = Path(os.path.expanduser(str(path)))
        if not p.is_absolute():
            p = base / p
    elif (base / CONFIG_REL).exists():
        p = base / CONFIG_REL
    else:
        p = CODE_ROOT / CONFIG_REL
    if not p.exists():
        return {}
    try:
        cfg = json.loads(p.read_text())
    except Exception as e:
        raise SystemExit(f"config render rusak ({p}): {e}")
    if not isinstance(cfg, dict):
        raise SystemExit(f"config render harus object JSON: {p}")
    validate_render_config(cfg, p)
    # Asset mapping project (assets.json / config.asset_map):
    # bgm.tracks digabung, donation kunci pendek diekspansi.
    # Tanpa mapping config persis seperti v0.07.
    try:
        import sys as _sys
        _scripts = str(Path(__file__).resolve().parent.parent)
        if _scripts not in _sys.path:
            _sys.path.insert(0, _scripts)
        from asset_map import apply_mapping_to_config, load_asset_map
        _mapping = load_asset_map(base, cfg=cfg)
        if _mapping:
            cfg = apply_mapping_to_config(cfg, _mapping)
    except SystemExit:
        raise
    except Exception:
        pass
    return cfg


# config.json HANYA variabel rendering/video editing generik.
# Data cerita (Part/Context/Scene, label, aset, musik, istilah)
# wajib di timeline.json. Field cerita di config = berhenti dengan
# pesan jelas, tidak diam-diam dipakai/diabaikan.
CONFIG_ALLOWED_KEYS = {
    "_keterangan", "resolution", "fps", "supersample", "jobs",
    "encode", "audio", "subtitle", "transition",
    "sprite_animation_seconds", "sprite_stagger_seconds", "slide",
    "lighting", "output_dir", "work_dir", "language", "render_mode",
    "donation", "bgm", "asset_map", "asset_map_file", "assets",
}
# Bahasa DINAMIS (Arthur 2026-12-31): daftar bahasa datang dari
# timeline audio.languages, bukan daftar tetap di code. Minimal 1,
# boleh 1 saja, boleh >2 (id, en, en-gb, fr, ja, zh-tw, ...).
# LANGUAGES hanya contoh/alias lama untuk kompatibilitas test lama.

RENDER_MODES = ("narrator", "subtitle", "audio", "video", "merge", "all",
                "merge-all")


# Speaker hanya tampil di subtitle (Arthur 2026-12-27), tidak pernah
# dibacakan TTS. Warna ASS format &HAABBGGRR, stabil per nama.
SPEAKER_COLORS = {
    "klein": "66D1FF", "klein moretti": "66D1FF",
    "gehrman": "47B3FF", "gehrman sparrow": "47B3FF",
    "dwayne": "9AE2FF", "dwayne dantes": "9AE2FF",
    "mr. fool": "72C8E8", "the fool": "72C8E8",
    "the world": "61A2F4", "audrey": "C7A6FF",
    "audrey hall": "C7A6FF", "leonard": "8FE388",
    "leonard mitchell": "8FE388", "fors": "FF9AD5",
    "fors wall": "FF9AD5", "xio": "D8E66A", "xio derecha": "D8E66A",
    "alger": "FFC46B", "alger wilson": "FFC46B",
    "derrick": "66E8FF", "derrick berg": "66E8FF",
    "emlyn": "E8D8B8", "emlyn white": "E8D8B8",
    "cattleya": "FF8FE3", "arrodes": "FFFF66",
    "amon": "6666FF", "pallez": "8888FF", "medici": "5555E8",
}
SPEAKER_PALETTE = ("66D1FF", "8FE388", "FF9AD5", "D8E66A",
                   "FFC46B", "C7A6FF", "66E8FF", "FF8FE3",
                   "9AE2FF", "B8E986", "F4A261", "A8DADC")


def speaker_label(speaker):
    """(label subtitle, warna BGR, batin) atau (None,None,False)."""
    raw = str(speaker or "").strip()
    if not raw or raw.lower() in ("narator", "narrator", "none"):
        return None, None, False
    # Batin ID "(batin)" / EN "(inner thought)" sama-sama miring;
    # "(gumam)" label dipertahankan tapi tidak miring (diucapkan).
    # Warna dari nama tanpa sufiks, jadi dialog/batin tokoh sama.
    inner = bool(re.search(r"\((?:batin|inner thought)\)\s*$", raw,
                           flags=re.I))
    # Kunci warna: nama tanpa sufiks kurung apa pun, mis.
    # "Medici (melalui Ludwell)"/"Medici (through Ludwell)" sewarna Medici.
    name = re.sub(r"\s*\([^)]*\)\s*$", "", raw).strip()
    label = raw
    key = name.lower()
    color = SPEAKER_COLORS.get(key)
    if color is None:
        color = SPEAKER_PALETTE[
            int(hashlib.sha1(key.encode("utf-8")).hexdigest(), 16)
            % len(SPEAKER_PALETTE)]
    return label, color, inner

def _cfg_number(section, key, value, lo, hi, path, integer=False):
    """Angka config harus dalam rentang; pesan error menyebut
    config.json + jalur key + nilai yang salah (validasi cepat,
    gagal sebelum render berjalan)."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SystemExit(
            f"config.json ({path}): {section}.{key} wajib angka, "
            f"dapat {value!r}")
    if integer and int(value) != value:
        raise SystemExit(
            f"config.json ({path}): {section}.{key} wajib bilangan bulat, "
            f"dapat {value!r}")
    if not (lo <= float(value) <= hi):
        raise SystemExit(
            f"config.json ({path}): {section}.{key} harus {lo}..{hi}, "
            f"dapat {value!r}")
    return value


def _cfg_text(section, key, value, path, allowed=None):
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise SystemExit(
            f"config.json ({path}): {section}.{key} wajib teks non-kosong, "
            f"dapat {value!r}")
    if allowed and value.strip().lower() not in allowed:
        raise SystemExit(
            f"config.json ({path}): {section}.{key} harus salah satu dari "
            f"{sorted(allowed)}, dapat {value!r}")
    return value


def validate_render_values(cfg, path="config.json"):
    """Rentang nilai config rendering. Error menyebut file+key+nilai
    sehingga cepat ketahuan sebelum render panjang dimulai."""
    res = cfg.get("resolution") or {}
    if res:
        w = _cfg_number("resolution", "width", res.get("width"), 16, 7680, path)
        _cfg_number("resolution", "height", res.get("height"), 16, 4320, path)
        if w is not None and int(w) % 2:
            raise SystemExit(
                f"config.json ({path}): resolution.width harus genap "
                f"(encoder yuv420p), dapat {w}")
    _cfg_number("", "fps", cfg.get("fps"), 1, 60, path)
    # Rentang longgar: config lama Group 1-21 tetap jalan
    # (supersample 1.25/1.5, jobs 2). Yang ditolak hanya nilai
    # yang jelas salah (supersample 0, jobs negatif).
    _cfg_number("", "supersample", cfg.get("supersample"), 0.5, 4.0, path)
    # jobs=0 bukan error: renderer memprosesnya jadi 1 (perilaku
    # lama). Job negatif / bukan bilangan bulat = salah ketik.
    if cfg.get("jobs") is not None:
        _jobs = _cfg_number("", "jobs", cfg.get("jobs"), 0, 64, path,
                            integer=True)
        if _jobs == 0:
            print("PERINGATAN: config jobs=0 -> diproses sebagai 1 "
                  "worker", flush=True)
    enc = cfg.get("encode") or {}
    if enc:
        _cfg_number("encode", "segment_crf", enc.get("segment_crf"),
                    0, 51, path)
        _cfg_number("encode", "final_crf", enc.get("final_crf"), 0, 51, path)
        _cfg_text("encode", "segment_preset", enc.get("segment_preset"), path)
        _cfg_text("encode", "final_preset", enc.get("final_preset"), path)
    aud = cfg.get("audio") or {}
    if aud:
        _cfg_number("audio", "sample_rate", aud.get("sample_rate"),
                    8000, 192000, path, integer=True)
        _cfg_number("audio", "loudness_lufs", aud.get("loudness_lufs"),
                    -70, 0, path)
        _cfg_number("audio", "true_peak_db", aud.get("true_peak_db"),
                    -9, 0, path)
        _cfg_text("audio", "output_format", aud.get("output_format"),
                  path, allowed={"wav", "m4a"})
        _cfg_number("audio", "oneshot_pause_tail_seconds",
                    aud.get("oneshot_pause_tail_seconds"), 0, 30, path)
        _cfg_text("audio", "oneshot_pause_mode",
                  aud.get("oneshot_pause_mode"), path,
                  allowed=("pause-narration",))
        _cfg_text("audio", "bitrate", aud.get("bitrate"), path)
    sub = cfg.get("subtitle") or {}
    if sub:
        _cfg_number("subtitle", "font_size_pt", sub.get("font_size_pt"),
                    8, 200, path)
    tr = cfg.get("transition") or {}
    if tr:
        _cfg_text("transition", "type", tr.get("type"), path,
                  allowed=("crossfade",))
        _cfg_number("transition", "duration_seconds",
                    tr.get("duration_seconds"), 0.1, 4.0, path)
    spr = cfg.get("sprite_animation_seconds") or {}
    if isinstance(spr, dict):
        for _k, _v in spr.items():
            if _k == "stagger_seconds":
                continue
            _cfg_number("sprite_animation_seconds", _k, _v, 0.1, 60, path)
    _cfg_number("", "sprite_stagger_seconds", cfg.get("sprite_stagger_seconds"),
                0, 60, path)
    sl = cfg.get("slide") or {}
    if sl:
        _cfg_number("slide", "speed_px_s", sl.get("speed_px_s"), 0.1, 10000, path)
        _cfg_number("slide", "ease_seconds", sl.get("ease_seconds"), 0, 60, path)
        _cfg_number("slide", "reuse_speed_factor",
                    sl.get("reuse_speed_factor"), 0.01, 4.0, path)
        _cfg_text("slide", "continuation", sl.get("continuation"), path,
                  allowed=set(SLIDE_MODES))
        _cfg_text("slide", "terrain_animation", sl.get("terrain_animation"),
                  path, allowed=set(TERRAIN_ANIMATIONS))
    lit = cfg.get("lighting") or {}
    if lit:
        for _k in ("min_brightness", "sprite_min_brightness",
                   "indoor_brightness", "max_brightness"):
            _cfg_number("lighting", _k, lit.get(_k), -1.0, 1.0, path)
        for _k in ("gamma_floor", "indoor_gamma", "max_gamma"):
            _cfg_number("lighting", _k, lit.get(_k), 0.1, 3.0, path)
        for _k in ("saturation_floor", "max_saturation"):
            _cfg_number("lighting", _k, lit.get(_k), 0.0, 3.0, path)
        _cfg_text("lighting", "vignette", lit.get("vignette"), path)
    don = cfg.get("donation") or {}
    if don:
        if not isinstance(don, dict):
            raise SystemExit(
                f"config.json ({path}): donation wajib object, "
                f"dapat {don!r}")
        for _k in ("enabled", "append"):
            if don.get(_k) is not None and not isinstance(don[_k], bool):
                raise SystemExit(
                    f"config.json ({path}): donation.{_k} wajib "
                    f"true/false, dapat {don[_k]!r}")
        _cfg_number("donation", "duration_seconds",
                    don.get("duration_seconds"), 2, 120, path)
        _cfg_number("donation", "fade_seconds",
                    don.get("fade_seconds"), 0, 5, path)
        _cfg_number("donation", "music_volume",
                    don.get("music_volume"), 0, 2, path)
        _cfg_number("donation", "music_start_seconds",
                    don.get("music_start_seconds"), 0, 3600, path)
        for _k in ("dir", "title", "subtitle", "music_file",
                   "narration_file", "narration_text"):
            if don.get(_k) is not None:
                _cfg_text("donation", _k, don.get(_k), path)
        _img = don.get("image")
        if _img is not None and not (
                isinstance(_img, str)
                or (isinstance(_img, list)
                    and all(isinstance(x, str) for x in _img))):
            raise SystemExit(
                f"config.json ({path}): donation.image wajib teks "
                f"atau daftar teks, dapat {_img!r}")
    bgm = cfg.get("bgm") or {}
    if bgm:
        if not isinstance(bgm, dict):
            raise SystemExit(
                f"config.json ({path}): bgm wajib object, dapat {bgm!r}")
        if bgm.get("enabled") is not None and not isinstance(
                bgm["enabled"], bool):
            raise SystemExit(
                f"config.json ({path}): bgm.enabled wajib true/false, "
                f"dapat {bgm['enabled']!r}")
        _cfg_number("bgm", "crossfade_seconds",
                    bgm.get("crossfade_seconds"), 0, 15, path)
        _cfg_number("bgm", "volume", bgm.get("volume"), 0, 2, path)
        for _k in ("default_mood", "default_track"):
            if bgm.get(_k) is not None:
                _cfg_text("bgm", _k, bgm.get(_k), path)
        tracks = bgm.get("tracks") or {}
        if not isinstance(tracks, dict):
            raise SystemExit(
                f"config.json ({path}): bgm.tracks wajib object "
                f"mood->track, dapat {tracks!r}")
        for _mood, _track in tracks.items():
            if isinstance(_track, str):
                if not _track.strip():
                    raise SystemExit(
                        f"config.json ({path}): bgm.tracks.{_mood} "
                        "wajib path track non-kosong")
            elif isinstance(_track, dict):
                if _track.get("file") is not None:
                    _cfg_text(f"bgm.tracks.{_mood}", "file",
                              _track.get("file"), path)
                _cfg_number(f"bgm.tracks.{_mood}", "volume",
                            _track.get("volume"), 0, 2, path)
                if _track.get("credit") is not None:
                    _cfg_text(f"bgm.tracks.{_mood}", "credit",
                              _track.get("credit"), path)
            else:
                raise SystemExit(
                    f"config.json ({path}): bgm.tracks.{_mood} wajib "
                    f"teks path atau object, dapat {_track!r}")
    for _k in ("asset_map", "assets"):
        if cfg.get(_k) is not None:
            try:
                import sys as _sys
                _scripts = str(Path(__file__).resolve().parent.parent)
                if _scripts not in _sys.path:
                    _sys.path.insert(0, _scripts)
                from asset_map import normalize_mapping
                normalize_mapping(cfg[_k], f"config.{_k}")
            except SystemExit as e:
                raise SystemExit(f"config.json ({path}): {e}")
            except Exception:
                pass
            break
    if cfg.get("asset_map_file") is not None:
        _cfg_text("", "asset_map_file", cfg.get("asset_map_file"), path)
    for _k in ("output_dir", "work_dir"):
        _cfg_text("", _k, cfg.get(_k), path)
    return cfg


def validate_render_config(cfg, path="config.json"):
    if cfg.get("language") is not None and \
            not is_valid_language(cfg["language"]):
        raise SystemExit(
            "config language harus kode bahasa valid (mis. id, en, "
            f"en-gb, fr), dapat {cfg['language']!r}")
    if cfg.get("render_mode") is not None and \
            str(cfg["render_mode"]).lower() not in RENDER_MODES:
        raise SystemExit(
            "config render_mode harus narrator/subtitle/audio/video/merge/"
            f"all/merge-all, dapat {cfg['render_mode']!r}")
    extra = sorted(set(cfg) - CONFIG_ALLOWED_KEYS)
    if extra:
        raise SystemExit(
            f"config.json ({path}) berisi field non-rendering {extra}. "
            "config.json hanya variabel rendering generik (resolution, "
            "fps, supersample, jobs, encode, audio, subtitle, "
            "transition, sprite_animation_seconds, "
            "sprite_stagger_seconds, slide, lighting, output_dir, "
            "work_dir). Data cerita termasuk grouping Context wajib "
            "di timeline.json (parts.<part>.contexts). Pasang patch "
            "config bersih atau pindahkan field itu ke timeline.json.")
    validate_render_values(cfg, path)
    return cfg


def _cfg_get(cfg, *keys, default=None):
    cur = cfg
    for k in keys:
        if not isinstance(cur, dict) or cur.get(k) is None:
            return default
        cur = cur[k]
    return cur
