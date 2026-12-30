#!/usr/bin/env python3
"""Renderer video cerita: assets + narasi + timeline.json, config rendering generik.

Pola visual:
 1. Latar PANJANG (5760x1080 horizontal = 3 frame / 1920x2160 vertikal) digeser pan/tilt
    smooth 30fps: crop-window bergerak kontinu di atas latar yang di-supersample
    (canvas = output x SS, default SS=1.5) lalu downscale lanczos, sehingga
    langkah geser = 1/SS px output (subpixel), bukan zoom doang. Zoom sangat
    halus opsional (pan.zoom, zoompan) sebagai tambahan kecil.
 2. TERRAIN double transparan parallax (kombinasi pertama group1):
    belakang/terrain2 midground parallax 0,9 (darken 0,82, blur halus,
    tanpa shadow) di belakang sprite; depan/terrain1 foreground
    parallax 1,8 + drop shadow di depan sprite. Terrain di-pan
    melintasi kanvas mengikuti arah latar, diskala lebih lebar dari frame
    (otomatis diperlebar agar tepi tidak habis), DROP SHADOW lembut dari
    siluet alpha terrain (blur + gelap + offset + opacity ~0.45) di-bake di
    bawah terrain asli di atas latar => efek 3D. Tepi terrain di-feather.
    CLAMP TEPI (aturan Arthur 2026-12-21): terrain diklasifikasikan dari
    alpha-nya — menyentuh tepi atas = menggantung (gorden), menyentuh tepi
    bawah = ground. Geser terrain dibatasi (clamp) agar tepi potongnya
    selalu di luar frame: terrain gantung tidak boleh turun sampai
    potongan atasnya terlihat di dalam frame, terrain ground tidak
    boleh naik sampai potongan bawahnya terlihat; yang keduanya hanya
    boleh geser di interval aman tempat kedua tepi potong tetap di
    luar frame. Audit: scripts/audit_terrain.py.
    Nama aset lama terrain1_/terrain2_ tetap dikenali via alias, TAPI
    koreksi Arthur 2026-12-22: SEMUA terrain existing = terrain2
    (lapis tengah di belakang sprite, tidak ada yang cocok terrain1).
    Terrain1 = turunan render saja: terrain2 di-zoom, diambil strip
    kecil tepi atas/bawah frame saja (derived_from+edge+zoom+
    strip_frac di timeline), slide paling lambat, tidak full pojok,
    tidak menutupi sprite/objek belakang. Aset asli tidak diedit.
 3. Overlay ambient alpha webm (decoder eksplisit -c:v libvpx-vp9) loop,
    opacity rendah, di atas sprite di bawah subtitle (subtitle dibakar di
    final assembly, jadi overlay tidak pernah menutupi subtitle).
 4. Ilustrasi full-frame geser halus (pan kecil + zoom halus opsional).
 5. Sprite di atas terrain: feather + fade bawah, center 2 sumbu dinamis
    (cx glide 1,35 dtk), tinggi maks 70% layar (756px @1080p), maks 4.
Urutan lapis: alas gradasi -> light_effects animasi -> celestial_bodies
sprite DIAM (parallax dari timeline) -> sky layers belakang -> depan
-> latar panjang -> terrain belakang -> sprite maks4 -> terrain depan
-> overlays. Semua preset sky/celestial/light/grade eksplisit di
timeline story-2 (sky_presets + environment per Scene); renderer
tidak menebak cerita dari nama weather/sprite. Awan geraknya SLIDE
horizontal saja tanpa morph. Latar diberi sky-fade atas agar langit
terlihat. Indoor tanpa sky/celestial/light kecuali timeline force.
Arah slide tiap lapis dari dimensinya (lebar=horizontal, tinggi=vertikal).
Transisi antar-scene/context (Arthur, 2026-12-25): animasi biasa
crossfade halus, TANPA efek asap/fog-wipe yang menyapu frame tiap
ganti scene. Durasi total dari config transition.duration_seconds
(default 1,2 dtk, terpusat di batas scene). Handle render di kedua
sisi agar gerak pan/parallax dan fase slide terrain/latar kontinu
melewati transisi. Scene boleh hard-cut: "transition": "cut".
Overlay atmosfer lokasi/cuaca bukan transisi dan tetap mengikuti
timeline; smoke-dissolve fokus sprite juga tetap dipertahankan bila
timeline menyebut enter_effect/exit_effect smoke-dissolve.
Sprite baru masuk scene: animasi muncul slow fade smootherstep + scale
0,88->1 + glide (small 3,8 / medium-character 3,2 / large-monster 4,8 dtk).
Efek sprite dari timeline per entri: enter_effect/exit_effect
fade|smoke-dissolve|none. Smoke-dissolve = sprite pecah/mencair jadi
asap FOKUS area sprite saat muncul/hilang slow. Tanpa field = fade.
Sprite yang berlanjut dari scene sebelumnya (identitas karakter sama,
alter boleh ganti) tidak dianimasikan ulang.
Audio: narasi per-turn + musik dari timeline audio.music_file /
music_cues + cue SFX timeline, tingkat suara dasar dari file
audio.sfx_config di timeline via scripts/sfx_config.py. One-shot
pause narasi saja (musik+loop tetap jalan, tanpa ducking); loop kontinu tidak
restart; musik tetap lanjut saat loop kecuali config SFX mematikan.
Master SFX full-level tidak diedit. Anti audio pecah: mastering
kompresor+makeup hanya di main (narasi+musik), singleshot/thunder
bypass, loop gain setara makeup, final safety limiter lookahead +
gain konstan ke target -16 LUFS (bukan loudnorm dynamic yang break).
AAC 256k. Subtitle FILE TERPISAH ASS 46pt @1080p (istilah kunci emas)
+ SRT timing sama; video bersih tanpa subtitle burned (Arthur 2026-12-21).
Segmen checkpoint resumable (hash scene+aset+parameter), bisa paralel --jobs.

Mode:
  ./render.sh part1                            # production FHD, lalu part2 terpisah
  ./render.sh scene part1 3                    # render per konteks: satu scene
  ./render.sh context part2 2                  # Context dari timeline.json
  ./render.sh list-scenes part1                # daftar nomor scene
Slide kecepatan stabil config slide.speed_px_s (64px/dtk @1080p),
leg habis -> pingpong/reuse/alter/illustration (slide.continuation,
override per scene slide_mode). Sprite muncul bertahap berurutan
(sprite_stagger_seconds; jadwal enter_turn/enter_at/order/exit_* per
entri). Lighting floor config lighting (malam tidak terlalu gelap).
  python3 scripts/render_v5.py production part1  # FHD 1920x1080, segmen CRF18
                                               # -> final CRF33 satu encode, jobs 2
  python3 scripts/render_v5.py draft part1     # draft part penuh 960x540
  python3 scripts/render_v5.py preview         # preview 50 dtk
  python3 scripts/render_v5.py proof           # proof timeline.example.json
Skema timeline.json: lihat scripts/RENDERER.md + README-RENDER.md
"""
import argparse, hashlib, json, math, os, re, shutil, subprocess, sys, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

_FC_OPT = None
def fc_opt():
    """Opsi file filtergraph yang benar-benar didukung ffmpeg lokal.

    Deteksi capability, BUKAN parse string versi: build git/Homebrew
    bisa punya string versi yang tidak cocok pola "ffmpeg version N."
    sehingga tebakan lama jatuh ke -filter_complex_script, padahal
    ffmpeg baru sudah menghapus opsi itu ("Unrecognized option
    'filter_complex_script'", Mac Arthur 2026-12-28, Group 1 P1-S004).
    Probe: jalankan opsi lama menunjuk file yang tidak ada. Kalau
    stderr bilang opsi tidak dikenal -> pakai -/filter_complex.
    Kalau errornya soal file/output -> opsi lama dikenal, pakai itu
    (ffmpeg lama tetap jalan). Probe gagal total (ffmpeg tidak ada/
    timeout) -> -/filter_complex. Override manual: env LOTM_FC_OPT
    = "-/filter_complex" atau "-filter_complex_script".
    Hasil di-cache; probe hanya sekali per proses."""
    global _FC_OPT
    if _FC_OPT is None:
        override = os.environ.get("LOTM_FC_OPT", "").strip()
        if override in ("-/filter_complex", "-filter_complex_script"):
            _FC_OPT = override
            return _FC_OPT
        _FC_OPT = "-/filter_complex"
        try:
            p = subprocess.run(
                ["ffmpeg", "-hide_banner", "-nostdin",
                 "-filter_complex_script",
                 "lotm-fc-probe-nonexistent.txt"],
                capture_output=True, text=True, timeout=15)
            err = (p.stderr or "").lower()
            if ("unrecognized option" not in err
                    and "option not found" not in err):
                _FC_OPT = "-filter_complex_script"
        except Exception:
            pass
    return _FC_OPT
FPS = 30
# Cache aset turunan dibuat dari worker segmen paralel (--jobs 2).
# Bug Mac Arthur 2026-12-25: dua worker membuat/membaca cache
# terrain+shadow yang sama, pembaca membuka PNG setengah tertulis
# (chunk nol) lalu crash. Pembuatan cache diserialkan dengan lock
# global dan file ditulis ke temp unik lalu atomic rename; pembaca
# hanya melihat file final yang lengkap.
_CACHE_CREATE_LOCK = threading.RLock()
_PNG_OK_CACHE = set()

def _atomic_save_image(im, out):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.name}.{os.getpid()}."
                        f"{threading.get_ident()}.{uuid.uuid4().hex}.tmp.png")
    try:
        im.save(tmp)
        os.replace(tmp, out)
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass
    _PNG_OK_CACHE.add((str(out), out.stat().st_size,
                       int(out.stat().st_mtime)))
    return out

def _png_ok(path):
    path = Path(path)
    try:
        st = path.stat()
    except OSError:
        return False
    key = (str(path), st.st_size, int(st.st_mtime))
    if key in _PNG_OK_CACHE:
        return True
    try:
        from PIL import Image
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:
            im.load()
            ok = im.width > 0 and im.height > 0
    except Exception:
        return False
    if ok:
        _PNG_OK_CACHE.add(key)
    return ok

def _open_png_rgba(path):
    """Buka PNG dengan error yang menyebut path file."""
    from PIL import Image
    try:
        with Image.open(path) as im:
            return im.convert("RGBA")
    except Exception as e:
        raise SystemExit(f"PNG korup/tidak terbaca: {path} ({e})")

def _atomic_write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}."
                         f"{threading.get_ident()}.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(text)
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass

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
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from sfx_config import (load_sfx_config, loop_volume_expr,
                            music_loop_multiplier_expr,
                            singleshot_volume_expr)
except Exception:  # sfx_config.py tidak ada: config dibaca langsung
    def load_sfx_config(path=None):
        p = Path(path) if path else ROOT / "assets/sfx/sfx_config.json"
        if not p.is_absolute():
            p = ROOT / p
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


def load_render_config(path=None):
    """config.json root project -> dict ({} bila tidak ada).
    File ada tapi JSON rusak = berhenti dengan pesan jelas, jangan
    diam-diam render pakai default yang tidak diminta Arthur."""
    p = Path(path) if path else ROOT / CONFIG_REL
    if not p.is_absolute():
        p = ROOT / p
    if not p.exists():
        return {}
    try:
        cfg = json.loads(p.read_text())
    except Exception as e:
        raise SystemExit(f"config render rusak ({p}): {e}")
    if not isinstance(cfg, dict):
        raise SystemExit(f"config render harus object JSON: {p}")
    validate_render_config(cfg, p)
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
}
LANGUAGES = ("id", "en")
RENDER_MODES = ("narrator", "subtitle", "video", "merge", "all",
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
    for _k in ("output_dir", "work_dir"):
        _cfg_text("", _k, cfg.get(_k), path)
    return cfg


def validate_render_config(cfg, path="config.json"):
    if cfg.get("language") is not None and \
            str(cfg["language"]).lower() not in LANGUAGES:
        raise SystemExit(
            f"config language harus id atau en, dapat {cfg['language']!r}")
    if cfg.get("render_mode") is not None and \
            str(cfg["render_mode"]).lower() not in RENDER_MODES:
        raise SystemExit(
            "config render_mode harus narrator/subtitle/video/merge/"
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


# ---------- preflight: gagal cepat sebelum kerja mahal ----------
def preflight_env():
    """Cek tool eksternal yang wajib ada. Error menyebut tool yang
    hilang supaya tidak gigih di tengah render 2 jam."""
    problems = []
    if not shutil.which("ffmpeg"):
        problems.append("ffmpeg tidak ada di PATH (pasang ffmpeg)")
    if not shutil.which("ffprobe"):
        problems.append("ffprobe tidak ada di PATH (pasang ffmpeg)")
    if not problems:
        try:
            r = subprocess.run(["ffmpeg", "-hide_banner", "-decoders"],
                               capture_output=True, text=True, timeout=30)
            if "libvpx-vp9" not in (r.stdout or ""):
                problems.append(
                    "ffmpeg tanpa decoder libvpx-vp9 — overlay WebM "
                    "alpha tidak bisa dibaca (pasang build ffmpeg "
                    "dengan libvpx)")
        except Exception as e:
            problems.append(f"ffmpeg tidak bisa dijalankan: {e}")
    if problems:
        raise SystemExit("Pre-flight GAGAL:\n  " + "\n  ".join(problems))
    return True


def preflight_manifest(tl_path, tl, languages, dummy=False):
    """Cek manifest narasi bahasa yang akan dirender sebelum mulai.
    Semua bahasa yang dipakai dilaporkan sekaligus."""
    audio = tl.get("audio") or {}
    langs = audio.get("languages") or {}
    want = [l for l in (languages or []) if l]
    if not want:
        want = sorted(langs) or ([audio.get("default_language")]
                                 if audio.get("narration_manifest") else [])
    missing = []
    for lang in want:
        if langs and lang not in langs:
            missing.append(
                f"bahasa {lang} tidak ada di timeline audio.languages; "
                f"tersedia {sorted(langs)}")
            continue
        spec = langs.get(lang) or {}
        # Manifest yang TIDAK dideklarasikan di timeline = tidak ada
        # yang bisa dicek (project tanpa narasi). Itu bukan error:
        # renderer sudah menangani narasi kosong dengan peringatan.
        rel = spec.get("narration_manifest") or audio.get("narration_manifest")
        if not rel:
            continue
        p = Path(rel)
        if not p.is_absolute():
            p = Path(tl_path).parent / p
        if dummy:
            continue
        if not p.is_file():
            missing.append(
                f"manifest narasi bahasa {lang} tidak ada: {p} "
                "(rekam/finalisasi voice dulu; uji scene pendek: "
                "--dummy-manifest)")
            continue
        try:
            rows = json.loads(p.read_text())
        except Exception as e:
            missing.append(f"manifest narasi {lang} rusak: {p} ({e})")
            continue
        if not rows:
            missing.append(f"manifest narasi {lang} kosong: {p}")
    if missing:
        raise SystemExit("Pre-flight GAGAL:\n  " + "\n  ".join(missing))
    return True

# Narasi anti sibilance Rushing Jetty (mix preview
# work/preview-narasi-hujan/mix_audio_transisi.py, Arthur 2026-12-24).
# JANGAN adeclick di sini: input narasi adalah concat demuxer banyak
# file FLAC per turn, dan adeclick memakan sampel overlap di tiap
# batas file sehingga narasi bergeser makin awal ~0,3 dtk/turn
# (scene 1 preview 2026-12-27: turn 8 maju 2,5 dtk, oneshot menimpa
# narasi berikutnya, subtitle tidak sinkron). Terverifikasi: chain
# lama memangkas concat 52,85 -> 50,54 dtk; tanpa adeclick tepat.
NARR_CHAIN = ("deesser=i=0.6:m=0.6:f=0.5,"
              "highshelf=f=6500:g=-3.5,lowpass=f=10000")
# Mastering main saja; singleshot/thunder bypass (anti pecah guntur).
MAIN_COMP = ("acompressor=threshold=0.08:ratio=1.6:attack=30:"
             "release=400:makeup=2.55:knee=2.8")
MAIN_MAKEUP = 2.55
SAFETY_LIMITER = ("alimiter=limit=0.89:attack=40:release=400:"
                  "level=false:latency=true")
# Standar horizontal dinamis (Arthur 2026-12-23 malam): frame FHD
# 1920x1080. Latar horizontal 5760x1080 = 3 frame, terrain
# horizontal 3840x1152 = 2 frame, jarak antar-objek kanan-kiri
# minimum 1 frame = 1920px transparan di tengah, objek terpotong
# di kedua tepi file, tanpa pixel transparan berlebih di sisi,
# setiap objek sama jarak dekatnya ke kamera (skala/tinggi sama).
# Target slide Arthur: ketika slide kanan-kiri, SEMUA bagian latar
# dan terrain harus sempat on-frame. Karena itu travel = seluruh
# kelebihan lebar aset: latar 5760-1920=3840px, terrain
# 3840-1920=1920px, mulai dan selesai bersamaan. Parallax terrain
# 1920/3840=0,5, jadi terrain bergerak setengah kecepatan latar
# (lebih lambat, sesuai lebarnya yang lebih kecil).
# Kecepatan acuan dari preview 1 scene 60 detik yang dicek visual:
# latar rata-rata 64px/detik @FHD (puncak smootherstep 120px/detik),
# terrain rata-rata 32px/detik (puncak 60px/detik). Scene yang
# lebih panjang melambat proporsional; scene lebih pendek dari
# 60 detik akan lebih cepat dari acuan ini bila target semua
# on-frame dipertahankan. Tinggi terrain 1152 = frame 1080 +
# margin 36px atas + 36px bawah.
BG_TRAVEL_FRAC = 0.34  # aset lama/non-standar saja
BG_H_W, BG_H_H = 5760, 1080
BG_H_TRAVEL = BG_H_W - 1920
TERRAIN_H_TRAVEL = 1920
TERRAIN_H_PARALLAX = TERRAIN_H_TRAVEL / BG_H_TRAVEL
TERRAIN_H_W, TERRAIN_H_H = 3840, 1152
TERRAIN_H_MIN_GAP = 1920
# Standar VERTIKAL (Arthur 2026-12-23 malam, pasangan horizontal
# yang 5 scene-nya lolos QC): latar 1920x3240 = 3 frame tinggi,
# travel penuh 2160px; terrain_new 1984x2160 = lebar frame +
# margin 32+32, tinggi 2 frame, travel penuh 1080px, parallax
# 0,5, jarak antar-objek atas-bawah minimum 1080px = 1 frame,
# objek terpotong tepi atas/bawah, sama dekat ke kamera.
BG_V_W, BG_V_H = 1920, 3240
BG_V_TRAVEL = BG_V_H - 1080
TERRAIN_V_TRAVEL = 1080
TERRAIN_V_PARALLAX = TERRAIN_V_TRAVEL / BG_V_TRAVEL
TERRAIN_V_W, TERRAIN_V_H = 1984, 2160
TERRAIN_V_MIN_GAP = 1080
SLIDE_REF_SECONDS = 60.0
BG_H_SPEED_AVG = BG_H_TRAVEL / SLIDE_REF_SECONDS
TERRAIN_H_SPEED_AVG = TERRAIN_H_TRAVEL / SLIDE_REF_SECONDS
# Istilah kunci subtitle berwarna emas adalah data cerita: daftarnya
# di timeline.json ("subtitle.key_terms"), bukan di code/config.
def gold_for(text, terms=None):
    terms = sorted(terms or [], key=len, reverse=True)
    return [g for g in terms if g.lower() in text.lower()]
SPRITE_MAX_H = 756          # medium/manusia: maks 70% dari 1080
MONSTER_H = 994             # large/monster default: ~92% dari 1080
MONSTER_MAX_H = 1058        # cap eksplisit height_frac/scale: 98% frame (large pair lebih monster, Arthur 2026-12-24)
# Size dari filename (Arthur, 2026-12-24): name_condition_size_sequence,
# size small|medium|large. Manusia medium saja. Tinggi tampil @1080p:
# small 486 (45%, cap 540), medium ikut jumlah sprite (cap 756),
# large default 994 (92%, cap eksplisit 1058/98%).
SPRITE_SIZES = ("small", "medium", "large")
SPRITE_SIZE_H = {"small": (486, 540), "medium": (None, SPRITE_MAX_H),
                 "large": (MONSTER_H, MONSTER_MAX_H)}


def sprite_size(fn, entry=None):
    """Size sprite dari token filename ..._<size>_<NN>.png.
    Fallback nama lama: sprite_monster/ -> large, selain itu medium. sprite_object DIHAPUS (Arthur 2026-12-24).
    Entri timeline boleh override {"size": "small|medium|large"}."""
    entry = entry or {}
    if entry.get("size") in SPRITE_SIZES:
        return entry["size"]
    parts = str(fn).rsplit("/", 1)[-1].removesuffix(".png").split("_")
    if len(parts) >= 4 and parts[-2] in SPRITE_SIZES and parts[-1].isdigit():
        return parts[-2]
    if entry.get("monster") or str(fn).startswith("sprite_monster/"):
        return "large"
    return "medium"


def sprite_entry(entry, height_default, character_dir="assets/characters"):
    """Entri sprites timeline -> dict karakter internal.
    Filename standar: "<name>_<condition>_<size>_<NN>.png", size
    small|medium|large menentukan tinggi tampil (manusia medium).
    "nama.png" = assets/characters/nama.png;
    "sprite_monster/nama.png" = assets/sprite_monster/nama.png (monster bergerak; pengecualian bisa bicara tetap small dari filename).
    Skala opsional per entri (jarang): {"file": ..., "scale": 1.1}
    relatif thd tinggi size-nya, {"height_frac": 0.85}, atau
    {"height": 900} px @1080p; hasil di-clamp ke cap size-nya."""
    if isinstance(entry, str):
        entry = {"file": entry}
    fn = entry["file"]
    # Jadwal kemunculan opsional (Arthur, 2026-12-25): sprite muncul
    # bertahap sesuai urutan/waktu, tidak tiba-tiba semua. Field di
    # entri sprites timeline: "order" (urutan muncul, default urutan
    # array), "enter_turn" (muncul mulai awal turn itu), "enter_at"
    # (detik dari awal scene), "exit_turn" (hilang mulai SESUDAH turn
    # itu selesai), "exit_at" (detik dari awal scene). Tanpa jadwal:
    # stagger otomatis berurutan (config sprite_stagger_seconds).
    _sched = {k: entry.get(k) for k in
              ("order", "enter_turn", "enter_at", "exit_turn", "exit_at")}
    _extra = {k: entry.get(k) for k in
              ("identity", "position", "layer", "facing", "active",
               "highlight", "enter_effect", "exit_effect")}
    size = sprite_size(fn, entry)
    if "/" in fn:
        path = fn if fn.startswith("assets/") else f"assets/{fn}"
    else:
        path = f"{character_dir.rstrip('/')}/{fn}"
    base_h, cap = SPRITE_SIZE_H[size]
    base = height_default if base_h is None else base_h
    if entry.get("height_frac") is not None:
        h = float(entry["height_frac"]) * 1080
    elif entry.get("height") is not None:
        h = float(entry["height"])
    else:
        h = base * float(entry.get("scale", 1.0))
    return {"file": path, "size": size, "height": int(min(h, cap)),
            "max_height": cap, "monster": size == "large",
            "vfx": entry.get("vfx"), "close": bool(entry.get("close")),
            **_sched, **_extra}


def sprite_identity(fn, entry=None):
    """Identitas staging sprite: field identity timeline menang,
    selain itu token name filename standar name_condition_size_NN.
    Alter/ekspresi/kondisi ganti = karakter sama (berlanjut, tidak
    animasi masuk ulang)."""
    if isinstance(fn, dict):
        entry = fn
        fn = fn.get("file", "")
    if entry and entry.get("identity"):
        return str(entry["identity"])
    return Path(str(fn)).name.split("_")[0]


def _effect_name(value):
    return {"smoke-dissolve": "smoke", "smoke": "smoke",
            "fade": "fade", "none": "none"}.get(str(value or "fade"),
                                                "fade")


def sprite_vfx_default(char, scene_vfx=None):
    """Effect masuk sprite dari timeline: enter_effect entri menang,
    lalu vfx lama/scene, default fade. Renderer tidak menebak efek
    dari nama file sprite."""
    return _effect_name(char.get("enter_effect") or char.get("vfx")
                        or scene_vfx)


def sprite_exit_vfx(char, scene_vfx=None):
    return _effect_name(char.get("exit_effect") or char.get("vfx")
                        or scene_vfx)


def _sprite_file_key(fn):
    """Kunci perbandingan file sprite timeline, tanpa prefix assets/."""
    s = str(fn or "").strip().replace("\\", "/")
    return s[7:] if s.startswith("assets/") else s


def _sync_sprite_entry(scene, cue, label="scene"):
    """Cari sprite target sync_with_sprite di Scene yang sama."""
    target = _sprite_file_key(cue.get("sync_with_sprite"))
    matches = []
    for entry in scene.get("sprites") or []:
        if isinstance(entry, str):
            entry = {"file": entry}
        if _sprite_file_key(entry.get("file")) == target:
            matches.append(entry)
    if len(matches) != 1:
        raise SystemExit(
            f"{label}: sync_with_sprite={cue.get('sync_with_sprite')!r} "
            f"harus menunjuk tepat satu sprite di Scene yang sama "
            f"(ditemukan {len(matches)})")
    return matches[0]


def validate_sfx_cues(scene, label="scene"):
    """Validasi cue SFX timeline, termasuk sync kemunculan sprite.

    Cue one-shot sinkron sprite, contoh generik:
      {"file": "oneshot/scream.wav",
       "sync_with_sprite": "sprite_monster/example_large_01.png",
       "pause_narration": true}
    Sprite target wajib ada di Scene yang sama dan punya tepat satu
    jadwal enter_turn atau enter_at. Cue sync tidak boleh dicampur
    at/cue_turn/after_turn karena titik bunyinya jadi ambigu.
    pause_narration default true; pause:false hanya boleh bila
    pause_narration juga false secara eksplisit."""
    for cue in scene.get("sfx") or []:
        if isinstance(cue, str):
            cue = {"file": cue}
        if not isinstance(cue, dict) or not str(cue.get("file") or ""):
            raise SystemExit(f"{label}: cue sfx tanpa file: {cue!r}")
        fn = str(cue["file"])
        if cue.get("pause_seconds") is not None:
            try:
                if float(cue["pause_seconds"]) <= 0:
                    raise ValueError
            except (TypeError, ValueError):
                raise SystemExit(
                    f"{label}: sfx {fn} pause_seconds harus > 0")
        if cue.get("at") is not None:
            try:
                if float(cue["at"]) < 0:
                    raise ValueError
            except (TypeError, ValueError):
                raise SystemExit(f"{label}: sfx {fn} at harus >= 0")
        if (cue.get("cue_turn") is not None
                and cue.get("after_turn") is not None
                and int(cue["cue_turn"]) != int(cue["after_turn"])):
            raise SystemExit(
                f"{label}: sfx {fn} cue_turn dan after_turn berbeda "
                f"({cue['cue_turn']} vs {cue['after_turn']}), ambigu")
        if not cue.get("sync_with_sprite"):
            continue
        conflicts = [k for k in ("at", "cue_turn", "after_turn")
                     if cue.get(k) is not None]
        if conflicts:
            raise SystemExit(
                f"{label}: sfx {fn} sync_with_sprite tidak boleh "
                f"dicampur {conflicts}; titik sinkron cukup dari "
                f"enter_turn/enter_at sprite target")
        if fn.startswith("looping/"):
            raise SystemExit(
                f"{label}: sfx {fn} sync_with_sprite hanya untuk "
                f"one-shot, bukan looping")
        pause_narration = cue.get("pause_narration", True)
        if not isinstance(pause_narration, bool):
            raise SystemExit(
                f"{label}: sfx {fn} pause_narration harus true/false")
        if cue.get("pause") is False and pause_narration:
            raise SystemExit(
                f"{label}: sfx {fn} pause:false konflik dengan "
                f"pause_narration:true")
        if cue.get("pause") is True and not pause_narration:
            raise SystemExit(
                f"{label}: sfx {fn} pause:true konflik dengan "
                f"pause_narration:false")
        entry = _sync_sprite_entry(scene, cue, label)
        has_turn = entry.get("enter_turn") is not None
        has_at = entry.get("enter_at") is not None
        if has_turn == has_at:
            raise SystemExit(
                f"{label}: sprite sync {entry.get('file')} harus punya "
                f"tepat satu enter_turn atau enter_at")
        if has_at:
            try:
                if float(entry["enter_at"]) < 0:
                    raise ValueError
            except (TypeError, ValueError):
                raise SystemExit(
                    f"{label}: sprite sync {entry.get('file')} "
                    f"enter_at harus >= 0")
    return True


def validate_timeline_sfx(timeline):
    """Validasi semua cue SFX di timeline sederhana; return jumlah cue sync."""
    sync_count = 0
    for part_key, part in ((timeline or {}).get("parts") or {}).items():
        for i, scene in enumerate(part.get("scenes") or [], 1):
            validate_sfx_cues(scene, f"{part_key} scene {i}")
            sync_count += sum(
                1 for cue in scene.get("sfx") or []
                if isinstance(cue, dict) and cue.get("sync_with_sprite"))
    return sync_count


def resolve_sfx_cues(scene_sfx, scene_start, scene_end, turns_by_n,
                     scene_turn_range=None):
    """Cue SFX timeline -> [{file,start,end,kind}] detik absolut part.

    Semantik cue (Arthur 2026-12-24): singleshot bunyi sesudah aba-aba
    turn yang ditandai cue_turn/after_turn. Bila turn aba-aba di dalam
    scene ini, bunyi tepat sesudah turn itu selesai; bila turn-nya di
    scene sebelumnya (door cue_turn 267 di scene 268-282),
    bunyi di scene_start + at.
    Cue sync_with_sprite (Arthur, 2026-12-25): titik bunyi sudah
    diresolusi saat timing turn dibangun (_resolved_start), tepat saat
    sprite target mulai muncul; pause_narration menyisipkan jeda
    sebelum turn terkait supaya narator tidak ditimpa.
    Loop: mulai scene_start + at, rentang sampai akhir scene; cue loop
    scene berurutan digabung kontinu saat mix (tidak restart)."""
    out = []
    for cue in scene_sfx or []:
        if isinstance(cue, str):
            cue = {"file": cue}
        fn = str(cue.get("file", ""))
        if not fn:
            continue
        at = float(cue.get("at", 0) or 0)
        start = scene_start + at
        turn_n = cue.get("after_turn", cue.get("cue_turn"))
        if turn_n is not None and not fn.startswith("looping/"):
            turn = turns_by_n.get(int(turn_n))
            lo, hi = scene_turn_range or (None, None)
            if turn is not None and lo is not None and lo <= int(turn_n) <= hi:
                start = float(turn["end"])   # sesudah aba-aba selesai
        if cue.get("_resolved_start") is not None:
            start = float(cue["_resolved_start"])
        out.append({"file": fn, "start": round(start, 3),
                    "end": round(scene_end, 3),
                    "kind": "loop" if fn.startswith("looping/") else "oneshot",
                    "cue_turn": turn_n,
                    "sync_with_sprite": cue.get("sync_with_sprite"),
                    "pause_narration": cue.get("pause_narration", True)
                    if cue.get("sync_with_sprite") else None,
                    "pause_seconds": cue.get("_pause_seconds"),
                    "sfx_duration": cue.get("_sfx_duration"),
                    "volume": cue.get("volume"), "pan": cue.get("pan"),
                    "fade_in_seconds": cue.get("fade_in_seconds"),
                    "fade_out_seconds": cue.get("fade_out_seconds")})
    return out


def sprite_centers(sprites, fmt_w=1920):
    """Center dinamis; 3 sprite dengan monster large: manusia kiri, monster pepet kanan."""
    n = len(sprites)
    if not n:
        return []
    names = [s.get("file", "") if isinstance(s, dict) else str(s) for s in sprites]
    if n == 3 and any("_large_" in name for name in names):
        return [fmt_w * c / 1920 for c in (340, 700, 1320)]
    return [fmt_w * (2 * k + 1) / (2 * n) for k in range(n)]
# --- Layout sprite dinamis anti keluar frame (Arthur, 2026-12-25) ---
# Center TIDAK lagi dibagi rata: lebar tampil tiap sprite dihitung dari
# bbox alpha asetnya (sprite lebar tertentu
# dulu keluar frame di scene 3-4 karakter). Kapasitas frame dinamis:
# small=0,5 medium=1,0 large=1,6 unit, maks 4,2 unit dan maks 4 sprite
# (4 medium boleh; 1 large + 2 medium boleh; 1 large + 3 medium ditolak,
# scene dipecah). Berdempetan/overlap bahu boleh, lebih rapat lagi bila
# temenan (pasangan dikenal / "close": true di entri atau scene
# "sprite_close": true), mis. pasangan tokoh dikejar monster.
SPRITE_LAYOUT_MARGIN = 48.0       # px @1920 dari tepi frame
SPRITE_CAPACITY = {"small": 0.5, "medium": 1.0, "large": 1.6}
SPRITE_CAPACITY_MAX = 4.2
_SPRITE_ASPECT_CACHE = {}


def sprite_capacity_error(chars):
    """Pesan bila kombinasi size melebihi kapasitas frame, else None."""
    if len(chars) > 4:
        return f"{len(chars)} sprite > maks 4"
    # unit diskala tinggi tampil aktual: large setengah badan
    # (height_frac 0,58, large setengah badan) ~1 unit, bukan 1,6.
    _ref_h = {"small": 486.0, "medium": 700.0, "large": 994.0}
    units = sum(SPRITE_CAPACITY.get(c.get("size", "medium"), 1.0)
                * float(c.get("height") or _ref_h.get(c.get("size", "medium"), 700.0))
                / _ref_h.get(c.get("size", "medium"), 700.0)
                for c in chars)
    if units > SPRITE_CAPACITY_MAX + 1e-9:
        sizes = "+".join(c.get("size", "medium") for c in chars)
        return (f"kapasitas sprite {sizes} = {units:.1f} unit > maks "
                f"{SPRITE_CAPACITY_MAX} (pecah scene / kurangi medium "
                f"bila ada large)")
    return None


def sprite_aspect(char):
    """Rasio lebar/tinggi tampil sprite sesudah crop bbox alpha yang
    sama dengan feathered_sprite (margin samping 24, atas 60, bawah 8)."""
    path = ROOT / char["file"]
    key = str(path)
    if key not in _SPRITE_ASPECT_CACHE:
        try:
            from PIL import Image
            with Image.open(path) as im:
                im = im.convert("RGBA")
                bb = im.getchannel("A").getbbox() or (0, 0, im.width, im.height)
                w = min(im.width, bb[2] + 24) - max(0, bb[0] - 24)
                h = min(im.height, bb[3] + 8) - max(0, bb[1] - 60)
            _SPRITE_ASPECT_CACHE[key] = max(0.05, w / max(1, h))
        except Exception:
            _SPRITE_ASPECT_CACHE[key] = 0.55
    return _SPRITE_ASPECT_CACHE[key]


def _sprite_close(a, b, scene_close=False, close_pairs=None):
    if scene_close or a.get("close") or b.get("close"):
        return True
    pair = frozenset((sprite_identity(a), sprite_identity(b)))
    return pair in {frozenset(x) for x in (close_pairs or [])}


def layout_sprites(chars, fmt_w=1920, scene_close=False, scene_vfx=None,
                   close_pairs=None):
    """Tata sprite dalam frame: cx + height (+width) tiap entri diisi.

    Urutan timeline = urutan kiri->kanan. Lebar total + gap dimuatkan ke
    lebar aman (frame - 2*margin): gap positif dikecilkan dulu sampai
    overlap bahu yang diizinkan (temenan lebih rapat), sesudah itu semua
    tinggi diskala turun proporsional (rasio large:medium tetap, large
    tetap mendominasi). Bila longgar, gap dilebarkan secukupnya dan
    kelompok di-center. Smoke-dissolve dihitung lebar klipnya (pad asap)
    supaya asapnya pun tidak keluar frame."""
    n = len(chars)
    if not n:
        return chars
    margin = SPRITE_LAYOUT_MARGIN * fmt_w / 1920.0
    safe = fmt_w - 2 * margin
    for c in chars:
        c["vfx"] = sprite_vfx_default(c, scene_vfx)
        extra = 0.18 if c["vfx"] == "smoke" else 0.0  # pad klip asap / tinggi
        c["_layout_aspect"] = sprite_aspect(c) + extra
        c["width"] = c["_layout_aspect"] * c["height"]

    def gaps(mode):
        out = []
        for a, b in zip(chars, chars[1:]):
            close = _sprite_close(a, b, scene_close, close_pairs)
            large = "large" in (a.get("size"), b.get("size"))
            if mode == "desired":
                frac = -0.18 if close else (-0.06 if large else None)
                out.append(frac * min(a["width"], b["width"])
                           if frac is not None else 24.0 * fmt_w / 1920.0)
            else:  # minimum: overlap bahu maks yang masih enak dilihat
                frac = -0.30 if close else (-0.20 if large else -0.12)
                out.append(frac * min(a["width"], b["width"]))
        return out

    gap = gaps("desired")
    total = sum(c["width"] for c in chars) + sum(gap)
    if total > safe:
        gap = gaps("minimum")
        total = sum(c["width"] for c in chars) + sum(gap)
    scale = 1.0
    if total > safe:
        scale = safe / total
        for c in chars:
            c["height"] = max(80, int(round(c["height"] * scale)))
            c["width"] = c["_layout_aspect"] * c["height"]
        gap = [g * scale for g in gap]
        total = sum(c["width"] for c in chars) + sum(gap)
    elif n > 1:
        # longgar: lebarkan gap sampai batas wajar, sisanya margin center
        cap = {2: 380.0, 3: 240.0, 4: 150.0}.get(n, 150.0) * fmt_w / 1920.0
        extra = min(safe - total, sum(max(0.0, cap - g) for g in gap))
        if extra > 0:
            per = extra / len(gap)
            gap = [min(cap, g + per) for g in gap]
            total = sum(c["width"] for c in chars) + sum(gap)
    x = (fmt_w - total) / 2.0
    for i, c in enumerate(chars):
        c["cx"] = x + c["width"] / 2.0
        # position.x timeline (0..1) menang atas layout otomatis,
        # tetap di-clamp on-frame dengan margin aman.
        pos = c.get("position") or {}
        if pos.get("x") is not None:
            c["cx"] = clamp_sprite_cx(float(pos["x"]) * fmt_w,
                                      c["width"], fmt_w)
        c["layout_scale"] = round(scale, 4)
        x += c["width"] + (gap[i] if i < len(gap) else 0.0)
    return chars


def clamp_sprite_cx(cx, width, fmt_w=1920):
    """Center dibatasi supaya sprite selebar width utuh di dalam frame."""
    margin = SPRITE_LAYOUT_MARGIN * fmt_w / 1920.0
    lo = margin + width / 2.0
    hi = fmt_w - margin - width / 2.0
    if hi < lo:
        return fmt_w / 2.0
    return min(max(cx, lo), hi)


# Penamaan standar latar/terrain (Arthur, 2026-12-24):
#   latar   <code>_<condition>_<horizontal|vertical>.png
#           mis. room01_default_horizontal.png,
#                room01_burning_horizontal.png
#   terrain <code>_<horizontal|vertical>_<sequence>.png
#           mis. room01_horizontal_01.png (sequence = alternatif)
# code = nama lokasi Inggris singkat + nomor, huruf kecil, tanpa spasi;
# latar dan terrain satu lokasi memakai code yang sama persis.
BACKGROUND_NAME_RE = re.compile(
    r"^([a-z][a-z0-9]*\d+)_(interior|exterior)_(\d{2})\.png$")
TERRAIN_NAME_RE = re.compile(
    r"^([a-z][a-z0-9]*\d+)_(horizontal|vertical)_(\d{2})\.png$")


def background_name_parts(filename):
    """(code, condition, orientation) nama latar standar, atau None."""
    m = BACKGROUND_NAME_RE.fullmatch(Path(str(filename)).name)
    return m.groups() if m else None


def terrain_name_parts(filename):
    """(code, orientation, sequence) nama terrain standar, atau None."""
    m = TERRAIN_NAME_RE.fullmatch(Path(str(filename)).name)
    return m.groups() if m else None


TRANS_SIDE = TRANSITION_DURATION / 2  # handle crossfade per sisi


_PROBE_CACHE = {}
_PROBE_LOCK = threading.Lock()


def probe_dur(p):
    """Durasi media via ffprobe, di-cache per (path, size, mtime_ns).

    Cache pakai sidik jari file supaya file yang ditulis ulang
    (segmen, mix) TIDAK memakai durasi lama; aset statis (musik, SFX)
    tidak di-probe ulang berkali-kali dalam satu render."""
    path = Path(p)
    try:
        st = path.stat()
        key = (str(path), st.st_size, st.st_mtime_ns)
    except OSError:
        key = (str(path), -1, -1)
    with _PROBE_LOCK:
        hit = _PROBE_CACHE.get(key)
    if hit is not None:
        return hit
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    try:
        dur = float(r.stdout.strip())
    except Exception:
        dur = 0.0
    with _PROBE_LOCK:
        _PROBE_CACHE[key] = dur
    return dur


def uniform_flac_batch(jobs, sample_rate=48000, chunk_size=32):
    """Normalisasi banyak turn narasi ke FLAC uniform mono
    frame_size 4096 dalam SATU proses ffmpeg (banyak output),
    bukan satu proses per turn. Part 1283 turn: ~1283 proses
    ffmpeg -> ~20 proses.

    PENTING: opsi encoder ditulis PER-OUTPUT (tepat sebelum nama
    file). Opsi global hanya berlaku ke output PERTAMA; output
    kedua kembali ke blocksize asal (16384) lalu concat demuxer
    membuang frame -> narator hilang di scene akhir (bug
    max_blocksize). Bentuk per-output ini menghasilkan berkas
    BYTE-IDENTIK dengan jalur konversi satu-file.

    jobs: [(src, outp)]. Output ditulis ke file sementara lalu
    atomic rename, jadi file setengah tertulis tidak pernah dipakai
    sebagai cache. Kalau satu batch gagal, fallback per-file supaya
    file bermasalah ketahuan persis.
    """
    todo = [(src, outp) for src, outp in jobs if not Path(outp).exists()]
    if not todo:
        return
    chunks = [todo[i:i + chunk_size] for i in range(0, len(todo), chunk_size)]
    for chunk in chunks:
        cmd = ["ffmpeg", "-y", "-v", "error"]
        for src, _o in chunk:
            cmd += ["-i", str(src)]
        tmps = []
        for i, (_src, outp) in enumerate(chunk):
            outp = Path(outp)
            outp.parent.mkdir(parents=True, exist_ok=True)
            tmp = outp.with_name(
                f".{outp.stem}.{os.getpid()}.{i}.tmp.flac")
            tmps.append((tmp, outp))
            cmd += ["-map", f"{i}:a",
                    "-ar", str(sample_rate), "-ac", "1",
                    "-c:a", "flac", "-frame_size", "4096",
                    str(tmp)]
        try:
            run(cmd, f"audio: normalisasi FLAC narasi ({len(chunk)} turn)")
            for tmp, outp in tmps:
                os.replace(tmp, outp)
        except SystemExit:
            # fallback: satu file satu proses supaya file rusaknya
            # terisolasi (pesan error menyebut file)
            for tmp, outp in tmps:
                try:
                    tmp.unlink()
                except FileNotFoundError:
                    pass
            for src, outp in chunk:
                outp = Path(outp)
                if outp.exists():
                    outp.unlink()
                outp.parent.mkdir(parents=True, exist_ok=True)
                run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
                     "-ar", str(sample_rate), "-ac", "1",
                     "-c:a", "flac", "-frame_size", "4096",
                     str(outp)], f"audio: normalisasi FLAC {src}")


def checkpoint_fresh(meta, fingerprints):
    """True bila checkpoint boleh dipakai.

    Hash sudah memuat size+mtime aset, tapi keduanya hanya presisi
    detik: aset di-ekspor ulang dengan ukuran SAMA dalam sedetik yang
    sama tidak mengubah hash. Sidik jari isi (8KB awal/akhir)
    menutup celah itu. Checkpoint lama (tanpa sidik jari isi) tetap
    dipakai — backward compatible, tidak render ulang yang valid.
    """
    if not isinstance(meta, dict):
        return False
    prev = meta.get("content") or {}
    if not prev:
        return True
    if not all(k in prev for k in fingerprints):
        return True
    return all(prev[k] == v for k, v in fingerprints.items())


def content_fingerprint(path, span=8192):
    """Sidik jari isi file murah: ukuran + 8KB awal + 8KB akhir.

    Dipakai sebagai verifikasi tambahan checkpoint: file dengan
    ukuran dan mtime SAMA tapi isi berbeda (aset di-ekspor ulang
    dalam sedetik yang sama) tidak boleh memakai checkpoint basi.
    Kosong ("") bila file tidak bisa dibaca."""
    try:
        p = Path(path)
        size = p.stat().st_size
        h = hashlib.sha256()
        h.update(str(size).encode())
        with p.open("rb") as fh:
            head = fh.read(span)
            h.update(head)
            if size > span:
                fh.seek(-min(span, size), os.SEEK_END)
                h.update(fh.read(span))
        return h.hexdigest()[:32]
    except Exception:
        return ""


def img_size(p):
    from PIL import Image
    with Image.open(p) as im:
        return im.size


# ---------- profiling fase render ----------
# K Enhancement-1: "profiling dulu". Tanpa angka durasi per fase,
# optimasi.speed hanya tebakan. Profiler ini mengukur waktu tiap
# fase (segmen, FLAC narasi, concat, mix, loudnorm, encode final)
# tanpa mengubah hasil render sama sekali.
_PHASES = {}
_PHASE_LOCK = threading.Lock()


class Phase:
    """Konteks pengukur waktu fase.

    Pakai:  with Phase("audio: mix"): ... """
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        self.t0 = time.time()
        return self

    def __exit__(self, *exc):
        dt = time.time() - self.t0
        with _PHASE_LOCK:
            e = _PHASES.setdefault(self.name, {"total": 0.0, "n": 0})
            e["total"] += dt
            e["n"] += 1
        return False


def profile_report():
    """Ringkasan durasi per fase (detik), terbesar dulu."""
    with _PHASE_LOCK:
        items = [(k, v["total"], v["n"]) for k, v in _PHASES.items()]
    items.sort(key=lambda x: -x[1])
    return items


def print_profile():
    """Cetak ringkasan profiling ke stderr.

    Aktif: env LOTM_PROFILE=1 (default: senyap supaya output
    render tidak berubah untuk skrip lain)."""
    if os.environ.get("LOTM_PROFILE", "").strip().lower() not in (
            "1", "true", "yes"):
        return
    items = profile_report()
    if not items:
        return
    total = sum(t for _n, t, _c in items)
    print("\n== profiling (detik) ==", file=sys.stderr)
    for name, t, n in items:
        pct = (t / total * 100) if total else 0.0
        print(f"  {name:<34} {t:8.1f} dtk  {pct:5.1f}%  x{n}", file=sys.stderr)
    print(f"  {'TOTAL':<34} {total:8.1f} dtk", file=sys.stderr)


def filter_threads():
    """Jumlah thread filter graph.

    Hardcode "4" sebelumnya memboroskan CPU di mesin 8-10 core
    (MacBook Air M-series). Jumlah thread TIDAK mengubah hasil
    visual/audio (pembagian kerja per frame, bukan per filter),
    jadi aman dituning. Override: env LOTM_FILTER_THREADS.
    0 = pakai default ffmpeg (jumlah core)."""
    env = os.environ.get("LOTM_FILTER_THREADS", "").strip()
    if env:
        try:
            n = int(env)
            if n > 0:
                return ["-filter_complex_threads", str(n)]
        except ValueError:
            pass
    return []


def run(cmd, label="", total_s=0.0, base_pct=0.0, span_pct=0.0,
        progress_cb=None):
    if total_s and cmd[0] == "ffmpeg":
        cmd = [cmd[0], "-progress", "pipe:1", "-nostats"] + cmd[1:]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace")
    # stderr WAJIB didrain bersamaan di thread terpisah. Membaca
    # stdout sampai EOF dulu baru stderr = DEADLOCK bila ffmpeg
    # menulis peringatan > buffer pipe (~64KB): ffmpeg berhenti
    # menulis stderr, python berhenti menunggu stdout, proses
    # terlihat stuck selamanya di persen yang sama. Kejadian nyata
    # 2026-12-27: concat narasi 190 turn FLAC menulis 94KB
    # peringatan "blocksize > 4096/decode_frame() failed" dan
    # render Arthur stuck ~1 jam di 81% tahap audio.
    err_chunks = []
    def _drain_stderr():
        for chunk in iter(lambda: proc.stderr.read(8192), ""):
            err_chunks.append(chunk)
    err_thread = threading.Thread(target=_drain_stderr, daemon=True)
    err_thread.start()
    last = -1.0
    out_lines = []
    if total_s:
        for line in proc.stdout:
            out_lines.append(line)
            m = re.match(r"out_time_ms=(\d+)", line.strip())
            if m:
                frac = min(1.0, int(m.group(1)) / 1e6 / total_s)
                if progress_cb is not None:
                    progress_cb(frac)
                pct = base_pct + span_pct * frac
                if span_pct and pct - last >= 0.1:
                    last = pct
                    print(f"{pct:.1f}% {label}", flush=True)
    else:
        out_lines = proc.stdout.readlines()
    proc.wait()
    err_thread.join()
    err = "".join(err_chunks)
    # Tutup pipe Popen: kalau tidak, setiap run() meninggalkan file
    # descriptor terbuka (ResourceWarning) — render panjang membuka
    # ratusan proses ffmpeg.
    try:
        proc.stdout.close()
    except Exception:
        pass
    try:
        proc.stderr.close()
    except Exception:
        pass
    if proc.returncode != 0:
        print("".join(out_lines)[-2000:], file=sys.stderr)
        print(err[-4000:], file=sys.stderr)
        raise SystemExit(f"GAGAL ({proc.returncode}): {label or cmd[:3]}")
    return "".join(out_lines), err


class RenderProgress:
    """Progress granular render: bobot tiap segmen = durasi video
    segmen; persen total naik bertahap mengikuti frame ffmpeg tiap
    segmen (jobs paralel digabung per segmen, tanpa dobel).
    Segmen checkpoint-skip langsung dihitung selesai. Span segmen
    0..80%, tahap audio/subtitle 80..85%, final encode 85..100%."""

    def __init__(self, weights, span_pct=80.0):
        self.weights = [max(0.0, float(w)) for w in weights]
        self.total = sum(self.weights) or 1.0
        self.span = float(span_pct)
        self.fracs = [0.0] * len(self.weights)
        self.lock = threading.Lock()
        self.last_printed = -1.0
        self.started = time.time()

    def pct(self):
        done = sum(w * f for w, f in zip(self.weights, self.fracs))
        return self.span * done / self.total

    def update(self, gi, frac, label=""):
        with self.lock:
            if 0 <= gi < len(self.fracs):
                self.fracs[gi] = max(self.fracs[gi],
                                     min(1.0, max(0.0, float(frac))))
            pct = self.pct()
            if pct - self.last_printed >= 0.1 or frac >= 1.0:
                self.last_printed = pct
                elapsed = time.time() - self.started
                eta = ""
                if pct > 1.0 and elapsed > 2:
                    remain = elapsed * (100.0 - pct) / pct
                    eta = (f" ETA~{int(remain // 60)}:"
                           f"{int(remain % 60):02d}")
                print(f"{pct:.1f}% {label}{eta}".rstrip(), flush=True)
            return pct


def smoother_expr(u):
    return f"({u}*{u}*{u}*({u}*({u}*6-15)+10))"


def ease_expr(kind, dur):
    """Ekspresi easing e(t) 0..1 selama dur detik (t lokal scene+handle)."""
    u = f"clip(t/{dur:.4f},0,1)"
    if kind == "linear":
        return f"({u})"
    return smoother_expr(u)          # default: smootherstep


def even(x):
    return max(2, int(round(x / 2.0)) * 2)


# ---------- slide kecepatan stabil + kelanjutan (Arthur, 2026-12-25) ----------
# "kecepatan slide harus sama atau stabil, jika slide habis duluan dari
# narasi, bisa pakai ilustrasi atau reuse latar yang sama dengan sliding
# animasi yang berubah, atau buat alter latar"
# Profil: kecepatan KONSTAN config slide.speed_px_s (default 64 px/dtk
# @1080p latar, terrain setengah lewat parallax 0,5) terlepas durasi
# scene — scene panjang tidak lagi melambat proporsional dan scene
# pendek tidak ngebut. Ramp smootherstep hanya di awal, di ujung balik,
# dan di akhir scene (config slide.ease_seconds, default 1,2 dtk)
# supaya balik arah halus tidak patah; di luar ramp kecepatan persis
# konstan. Satu leg = travel penuh satu arah (latar standar 3840px
# @1080p -> leg 61,2 dtk @64px/dtk). Bila leg habis sebelum narasi
# selesai, mode kelanjutan (config slide.continuation, bisa dioverride
# per scene field "slide_mode" / "slide": {"mode": ...}):
#   "pingpong"     balik arah halus, kecepatan sama (default aman)
#   "reuse"        latar sama, animasi berubah: tiap leg berikutnya
#                  berbalik arah + kecepatan x slide.reuse_speed_factor
#                  (default 0,75) per leg
#   "alter"        crossfade ke latar alter scene "background_alt"
#                  (file di assets/backgrounds/) sesudah leg pertama,
#                  lalu slide lanjut dari ujung awal arah sama
#   "illustration" sama, tapi file scene "illustration_alt"
#                  (assets/illustrations/) sebagai backdrop
#   "legacy"       perilaku lama smootherstep satu leg sepanjang scene
#   "single-slow"  satu leg saja direntangkan sepanjang scene (tanpa
#                  balik arah; kecepatan konstan di tengah leg =
#                  travel/(durasi-ease), lebih lambat di scene panjang
#                  — pilihan per scene di timeline, mis. Grey Fog
#                  vertikal)
# alter/illustration tanpa file alt -> fallback pingpong (tidak diam,
# tidak lompat). Semua lapis (latar/terrain/awan) memakai progress
# yang sama sehingga parallax tetap sinkron saat balik arah.
SLIDE_MODES = ("pingpong", "reuse", "alter", "illustration", "legacy",
               "single-slow")

# Animasi terrain (Arthur, 2026-12-25 11:42): opsi JSON
# config slide.terrain_animation, override per scene timeline
# "terrain_animation" (atau "slide": {"terrain_animation": ...}).
#   "reference" (default, contoh Arthur balamforest30): crop rect
#       terrain aset apa adanya mengikuti fase/arah/easing/reversal
#       slide latar, speed parallax 0,5 (64 -> 32 px/dtk @1080p).
#       Cluster terrain di tepi aset masuk/keluar frame natural,
#       gap transparan tengah tetap ada; TANPA anchor mirror yang
#       membuat cluster selalu tampil dominan.
# Rumus leg Arthur (2026-12-25 13:03): latar 3 frame travel 2 frame
# (3840px @1080p), terrain 2 frame travel 1 frame (1920px), durasi
# leg SAMA, jadi speed terrain setengah latar. Contoh leg 10 dtk:
# latar 384px/dtk, terrain 192px/dtk @1080p. Produksi stabil:
# latar 64px/dtk, terrain 32px/dtk, leg penuh 60 dtk (+ease).
# Istilah direction timeline = arah crop/kamera pan: "right" crop
# bergerak ke kanan sehingga ISI latar+terrain terlihat geser ke
# kiri; "left" crop ke kiri sehingga isi terlihat geser ke kanan.
# Yang wajib sama adalah arah visual isi latar dan terrain.
#   "slide-appear": alias geometri crop rect yang sama (sample lama).
#   "follow-background": DEPRECATED (Arthur 2026-12-28, terrain
#       berantakan). Pola mirror [terrain][mirror] + anchor coverage
#       memaksa cluster tepi melintasi tengah frame dan menduplikasi
#       objek secara mirror (mis. patung Delaire castle kiri+kanan
#       di tengah scene). Nilai lama dinormalisasi ke "reference".
TERRAIN_ANIMATIONS = ("reference", "slide-appear", "follow-background")


def terrain_animation_mode(scene, default="reference"):
    """Mode animasi terrain efektif: override scene > config > default."""
    scene = scene or {}
    raw = (scene.get("terrain_animation")
           or (scene.get("slide") or {}).get("terrain_animation")
           or default or "reference")
    mode = str(raw).strip().lower()
    # follow-background mirror berantakan (2026-12-28): jangan pernah
    # render pola mirror lagi, termasuk config/timeline lama.
    return "reference" if mode == "follow-background" else mode


def parse_scene_selection(spec):
    """'3' / '3-5' / '3,5,7' / [3,5] -> [3,4,5] (1-based, urut unik)."""
    out = []
    if spec is None:
        return out
    items = spec if isinstance(spec, (list, tuple)) else str(spec).split(",")
    for it in items:
        it = str(it).strip()
        if not it:
            continue
        if "-" in it:
            lo, _, hi = it.partition("-")
            lo, hi = int(lo), int(hi)
            if hi < lo:
                lo, hi = hi, lo
            out += list(range(lo, hi + 1))
        else:
            out.append(int(it))
    seen, res = set(), []
    for n in out:
        if n not in seen:
            seen.add(n); res.append(n)
    return res


def _context_scene_list(spec):
    """scenes context: [awal,akhir] range, daftar scene, atau '3-5'."""
    scenes = spec.get("scenes", spec.get("scene")) if isinstance(spec, dict) else spec
    if isinstance(scenes, str):
        return parse_scene_selection(scenes)
    if isinstance(scenes, (list, tuple)):
        vals = [int(n) for n in scenes]
        if len(vals) == 2 and vals[1] >= vals[0]:
            return list(range(vals[0], vals[1] + 1))
        return vals
    if scenes is None:
        return []
    return [int(scenes)]


def normalize_contexts(timeline):
    """Normalisasi + validasi hierarki Part > Context > Scene.

    Grouping Context adalah data cerita, disimpan di timeline.json:
      {"parts": {"part1": {"contexts": [
          {"label": ..., "scenes": [awal, akhir],
           "aliases": [...]}, ...],
        "scenes": [...]}, ...}}
    Setiap Context berada di tepat satu Part dan tidak menyeberang
    Part. Semua Scene tiap Part wajib tercakup tepat sekali,
    berurutan, tanpa celah/dobel. Nomor Context mulai lagi tiap
    Part (Part 1 Context 1..N, Part 2 Context 1..M)."""
    parts = (timeline or {}).get("parts") or {}
    if not parts:
        raise SystemExit("timeline.json tidak punya parts")
    out, global_id = [], 0
    for part in sorted(parts):
        total = len(parts[part].get("scenes") or [])
        specs = parts[part].get("contexts")
        if not isinstance(specs, list) or not specs:
            raise SystemExit(
                f"timeline.json parts.{part}.contexts harus daftar "
                "Context cerita: "
                '[{"label": ..., "scenes": [1, 3]}] — grouping '
                "Context tidak lagi di config.json")
        covered = []
        for local_id, spec in enumerate(specs, 1):
            if not isinstance(spec, dict) or not str(spec.get("label") or "").strip():
                raise SystemExit(f"context {part} #{local_id} tanpa label")
            scenes = _context_scene_list(spec)
            if not scenes or scenes != list(range(scenes[0], scenes[-1] + 1)):
                raise SystemExit(
                    f"context {part} #{local_id} '{spec['label']}' scenes "
                    f"{scenes} harus range berurutan")
            if scenes[0] < 1 or scenes[-1] > total:
                raise SystemExit(
                    f"context {part} #{local_id} '{spec['label']}' scene "
                    f"{scenes[0]}-{scenes[-1]} di luar {part} ({total} scene)")
            global_id += 1
            covered += scenes
            out.append({
                "id": local_id,
                "global_id": global_id, "local_id": local_id,
                "part": part, "label": str(spec["label"]),
                "scenes": scenes,
                "aliases": [str(x) for x in (spec.get("aliases") or [])],
            })
        if covered != list(range(1, total + 1)):
            raise SystemExit(
                f"grouping context {part} tidak mencakup semua scene tepat "
                f"sekali berurutan: tercakup {covered}, harus 1-{total}")
    return out


def context_durations(contexts, timeline, manifest_rows):
    """Durasi perkiraan tiap Context dari timing manifest narasi."""
    parts = (timeline or {}).get("parts") or {}
    scene_dur = {}
    for part, data in parts.items():
        part_no = int(str(part).replace("part", "") or 0)
        rows = sorted((r for r in (manifest_rows or [])
                       if int(r.get("part", 0)) == part_no),
                      key=lambda r: r["n"])
        turns, cursor = {}, 1.0
        for r in rows:
            d = float(r["duration"])
            turns[r["n"]] = (cursor, cursor + d)
            cursor += d + float(r.get("pause_after", 0.3))
        scenes = data.get("scenes") or []
        total = (turns[max(turns)][1] + 1.0) if turns else 0.0
        for i, sc in enumerate(scenes):
            start = 0.0 if i == 0 else turns[sc["turns"][0]][0]
            end = (turns[scenes[i + 1]["turns"][0]][0]
                   if i + 1 < len(scenes) else total)
            scene_dur[(part, i + 1)] = max(0.0, end - start)
    for c in contexts:
        c["duration"] = sum(scene_dur.get((c["part"], n), 0.0)
                            for n in c["scenes"])
    return contexts


def _slide_legs(dur, one_way, speed, ease, mode, reuse_factor=0.75,
                start_frac=0.0, start_direction=1, ramp_in=True,
                ramp_out_end=True, leg_index0=0, single_leg=False,
                single_leg_seconds=None):
    """Leg-leg slide kontinu: [(t_start, t_end, base_frac, dir, v,
    dist_frac, tp, ramp_in, ramp_out)].

    start_frac/start_direction adalah fase kamera di awal scene.
    Fase ini diteruskan antar-scene (Arthur, 2026-12-25) supaya
    terrain tidak reset ke ujung berlawanan dan tiba-tiba muncul
    setiap ganti scene. Ramp hanya di awal rangkaian, di ujung
    balik leg, atau bila mode/kecepatan berubah; batas scene biasa
    dilewati dengan kecepatan konstan."""
    legs, t = [], 0.0
    base = min(1.0, max(0.0, float(start_frac)))
    direction = 1 if start_direction >= 0 else -1
    k = int(leg_index0)
    one_way = max(1.0, float(one_way)); speed = max(0.1, float(speed))
    ease = max(0.05, float(ease)); dur = max(0.0, float(dur))
    leg_ramp_in = bool(ramp_in)
    while t < dur - 1e-6 and len(legs) < 40:
        v = speed * (reuse_factor ** k if mode == "reuse" else 1.0)
        dist_edge = (1.0 - base) if direction > 0 else base
        if single_leg:
            tp = min(dur - t, float(single_leg_seconds or (dur - t)))
            ramp_out = bool(ramp_out_end)
            # Kecepatan disesuaikan agar tepat sampai ujung di akhir
            # scene, tanpa balik arah dan tanpa berhenti di tengah.
            denom = max(0.1, tp - (int(leg_ramp_in) + int(ramp_out)) * ease / 2.0)
            v = dist_edge * one_way / denom if dist_edge > 1e-9 else 0.0
            dist = dist_edge
        else:
            # Leg penuh berakhir di ujung dengan ramp keluar; leg
            # parsial di akhir scene hanya ramp keluar bila diminta.
            tp_full = (dist_edge * one_way / v
                       + (int(leg_ramp_in) + 1) * ease / 2.0)
            if t + tp_full <= dur + 1e-6:
                tp, dist, ramp_out = tp_full, dist_edge, True
            else:
                tp, ramp_out = dur - t, bool(ramp_out_end)
                if tp < ease and leg_ramp_in and not ramp_out:
                    x = tp / ease
                    dist = (v / one_way * ease
                            * (x ** 6 - 3 * x ** 5 + 2.5 * x ** 4))
                elif tp < ease and ramp_out and not leg_ramp_in:
                    x = tp / ease
                    dist = (v / one_way * ease
                            * (0.5 - (x ** 6 - 3 * x ** 5 + 2.5 * x ** 4)))
                elif tp < 2 * ease and leg_ramp_in and ramp_out:
                    dist = v * tp / (2.0 * one_way)
                else:
                    dist = (v * (tp - (int(leg_ramp_in) + int(ramp_out))
                                 * ease / 2.0) / one_way)
                dist = min(dist_edge, max(0.0, dist))
        legs.append((t, t + tp, base, direction, v, dist, tp,
                     leg_ramp_in, ramp_out))
        base = min(1.0, max(0.0, base + direction * dist))
        t += tp
        if single_leg:
            if t < dur - 1e-6:      # handle sesudah scene: diam di ujung
                legs.append((t, dur, base, 0, 0.0, 0.0, dur - t,
                             False, False))
            break
        if dist >= dist_edge - 1e-9 and t < dur - 1e-6:
            direction = -direction
            k += 1
            leg_ramp_in = True
    return legs


def _ramp_integral_expr(u, ease):
    """Integral smootherstep ramp 0..u (u<=ease): ease*(x^6-3x^5+2,5x^4)."""
    x = f"({u}/{ease:.4f})"
    return f"({ease:.4f}*({x}^6-3*{x}^5+2.5*{x}^4))"


def _slide_leg_distance_expr(u, leg, one_way, ease):
    _ts, _te, _base, _direction, v, dist_frac, tp, ramp_in, ramp_out = leg
    if v <= 0 or dist_frac <= 0:
        return "0"
    if tp < 2 * ease and ramp_in and ramp_out:
        return (f"({dist_frac:.6f}*"
                f"{smoother_expr(f'clip({u}/{tp:.4f},0,1)')})")
    if ramp_in and ramp_out:
        return (f"if(lt({u},{ease:.3f}),"
                f"{v / one_way:.8f}*{_ramp_integral_expr(u, ease)},"
                f"if(gt({u},{tp - ease:.3f}),"
                f"{dist_frac:.6f}-{v / one_way:.8f}*"
                f"{_ramp_integral_expr(f'({tp:.3f}-{u})', ease)},"
                f"{v / one_way:.8f}*({u}-{ease / 2:.3f})))")
    if ramp_in:
        return (f"if(lt({u},{ease:.3f}),"
                f"{v / one_way:.8f}*{_ramp_integral_expr(u, ease)},"
                f"{v / one_way:.8f}*({u}-{ease / 2:.3f}))")
    if ramp_out:
        return (f"if(gt({u},{tp - ease:.3f}),"
                f"{dist_frac:.6f}-{v / one_way:.8f}*"
                f"{_ramp_integral_expr(f'({tp:.3f}-{u})', ease)},"
                f"{v / one_way:.8f}*{u})")
    return f"({v / one_way:.8f}*{u})"


def slide_progress_expr(dur, one_way, speed, ease=1.2, mode="pingpong",
                        reuse_factor=0.75, t0=0.0, start_frac=0.0,
                        start_direction=1, ramp_in=True,
                        ramp_out_end=True, leg_index0=0,
                        single_leg=False, single_leg_seconds=None):
    """Ekspresi ffmpeg fase slide 0..1 pada waktu lokal t.

    t0 = awal visual scene (sesudah handle transisi). Nilai sebelum
    t0 adalah ekstrapolasi handle dari fase yang sama, jadi posisi
    di titik cut sama dengan akhir scene sebelumnya."""
    if mode == "legacy" or dur <= 0:
        u = f"clip((t-{t0:.3f})/{max(dur, 0.01):.4f},0,1)"
        return smoother_expr(u)
    legs = _slide_legs(dur, one_way, speed, ease, mode, reuse_factor,
                       start_frac, start_direction, ramp_in,
                       ramp_out_end, leg_index0, single_leg,
                       single_leg_seconds)
    if not legs:
        return f"{start_frac:.6f}"
    last = legs[-1]
    expr = f"{last[2] + last[3] * last[5]:.6f}"
    for leg in reversed(legs):
        ts, te, base, direction = leg[0], leg[1], leg[2], leg[3]
        u = f"(t-{t0 + ts:.3f})"
        d = _slide_leg_distance_expr(u, leg, one_way, ease)
        leg_expr = f"({base:.6f}+{direction}*{d})"
        expr = f"if(lt(t,{t0 + te:.3f}),{leg_expr},{expr})"
    return f"clip({expr},0,1)"


def _slide_leg_distance_value(u, leg, one_way, ease):
    _ts, _te, _base, _direction, v, dist_frac, tp, ramp_in, ramp_out = leg
    if v <= 0 or dist_frac <= 0:
        return 0.0
    u = min(max(u, 0.0), tp)
    def ramp_int(x):
        x = min(max(x / ease, 0.0), 1.0)
        return ease * (x ** 6 - 3 * x ** 5 + 2.5 * x ** 4)
    if tp < 2 * ease and ramp_in and ramp_out:
        x = u / tp if tp else 1.0
        return dist_frac * x * x * x * (x * (x * 6 - 15) + 10)
    if ramp_in and ramp_out:
        if u < ease:
            return v / one_way * ramp_int(u)
        if u > tp - ease:
            return dist_frac - v / one_way * ramp_int(tp - u)
        return v / one_way * (u - ease / 2)
    if ramp_in:
        if u < ease:
            return v / one_way * ramp_int(u)
        return v / one_way * (u - ease / 2)
    if ramp_out:
        if u > tp - ease:
            return dist_frac - v / one_way * ramp_int(tp - u)
        return v / one_way * u
    return v / one_way * u


def slide_progress_value(t, dur, one_way, speed, ease=1.2,
                         mode="pingpong", reuse_factor=0.75,
                         start_frac=0.0, start_direction=1,
                         ramp_in=True, ramp_out_end=True,
                         leg_index0=0, single_leg=False,
                         single_leg_seconds=None):
    """Mirror numerik slide_progress_expr untuk test/audit kecepatan."""
    if mode == "legacy":
        u = min(1.0, max(0.0, t / max(dur, 0.01)))
        return u * u * u * (u * (u * 6 - 15) + 10)
    legs = _slide_legs(dur, one_way, speed, ease, mode, reuse_factor,
                       start_frac, start_direction, ramp_in,
                       ramp_out_end, leg_index0, single_leg,
                       single_leg_seconds)
    for leg in legs:
        ts, te, base, direction = leg[0], leg[1], leg[2], leg[3]
        if t <= te or te == legs[-1][1]:
            d = _slide_leg_distance_value(t - ts, leg, one_way, ease)
            return min(1.0, max(0.0, base + direction * d))
    return legs[-1][2] if legs else start_frac


class Renderer:
    def __init__(self, mode, part="part1", timeline="timeline.json", seconds=0.0,
                 start=0.0, width=0, ss=0.0, jobs=None, out="",
                 dummy_manifest=False, dummy_turn_seconds=1.2,
                 seg_preset="", final_preset="", height=0,
                 seg_crf="", final_crf="", config=None,
                 scene_sel=None, context_name="", exact_slice=False,
                 language=None, render_mode=None):
        self.mode = mode          # production | draft | preview | proof
        self.part = part
        # config.json (Arthur 2026-12-24); argumen eksplisit menang.
        self.cfg = config if isinstance(config, dict) else load_render_config(config)
        cfg = self.cfg
        self.render_mode = str(
            render_mode or cfg.get("render_mode") or "merge").lower()
        if self.render_mode not in RENDER_MODES:
            raise SystemExit(
                "render_mode harus narrator/subtitle/video/merge/all/"
                f"merge-all, dapat {self.render_mode!r}")
        self.language = str(
            language or cfg.get("language") or "").lower() or None
        if self.language is not None and self.language not in LANGUAGES:
            raise SystemExit(
                f"language harus id atau en, dapat {self.language!r}")
        global FPS
        FPS = int(_cfg_get(cfg, "fps", default=FPS))
        if not 1 <= FPS <= 60:
            raise SystemExit(f"config fps tidak masuk akal: {FPS}")
        self.fps = FPS
        self.jobs = max(1, int(jobs if jobs is not None
                               else _cfg_get(cfg, "jobs", default=2)))
        self.audio_bitrate = str(_cfg_get(cfg, "audio", "bitrate", default="256k"))
        self.sample_rate = int(_cfg_get(cfg, "audio", "sample_rate", default=48000))
        self.loudness_lufs = float(_cfg_get(cfg, "audio", "loudness_lufs", default=-16))
        self.true_peak_db = float(_cfg_get(cfg, "audio", "true_peak_db", default=-1))
        self.oneshot_pause_mode = str(_cfg_get(
            cfg, "audio", "oneshot_pause_mode",
            default="pause-narration")).lower()
        self.oneshot_pause_tail = float(_cfg_get(
            cfg, "audio", "oneshot_pause_tail_seconds", default=0.35))
        self.subtitle_pt = int(_cfg_get(cfg, "subtitle", "font_size_pt", default=46))
        self.transition_type = str(_cfg_get(
            cfg, "transition", "type", default=TRANSITION_TYPE)).lower()
        if self.transition_type != "crossfade":
            raise SystemExit(
                "config transition.type harus 'crossfade' "
                "(efek asap/fog-wipe transisi scene dihapus Arthur "
                "2026-12-25)")
        self.transition_duration = float(_cfg_get(
            cfg, "transition", "duration_seconds",
            default=TRANSITION_DURATION))
        if not 0.1 <= self.transition_duration <= 4.0:
            raise SystemExit(
                "config transition.duration_seconds harus 0,1-4,0 detik: "
                f"{self.transition_duration}")
        # Kecepatan slide STABIL (Arthur, 2026-12-25): konstan
        # config slide.speed_px_s px/dtk @1080p latar (terrain
        # setengahnya lewat parallax 0,5), terlepas durasi scene.
        # Nama lama slide.max_speed_px_s tetap dibaca sebagai alias.
        # Slide habis sebelum narasi selesai -> mode kelanjutan
        # config slide.continuation (pingpong/reuse/alter/
        # illustration/legacy), override per scene "slide_mode".
        self.slide_speed = float(
            _cfg_get(cfg, "slide", "speed_px_s", default=None)
            or _cfg_get(cfg, "slide", "max_speed_px_s", default=64))
        self.slide_max_speed = self.slide_speed   # alias lama
        self.slide_continuation = str(_cfg_get(
            cfg, "slide", "continuation", default="pingpong")).lower()
        if self.slide_continuation not in SLIDE_MODES:
            raise SystemExit(
                f"config slide.continuation tidak dikenal: "
                f"{self.slide_continuation} (pilih {SLIDE_MODES})")
        self.terrain_animation = str(_cfg_get(
            cfg, "slide", "terrain_animation",
            default="reference")).strip().lower()
        if self.terrain_animation not in TERRAIN_ANIMATIONS:
            raise SystemExit(
                f"config slide.terrain_animation tidak dikenal: "
                f"{self.terrain_animation} (pilih {TERRAIN_ANIMATIONS})")
        self._terrain_follow_cache = {}
        self.slide_ease = float(_cfg_get(
            cfg, "slide", "ease_seconds", default=1.2))
        self.slide_reuse_factor = float(_cfg_get(
            cfg, "slide", "reuse_speed_factor", default=0.75))
        # Sprite muncul bertahap: jeda antar sprite baru berurutan
        # (urutan array / field "order"), jadwal eksplisit per entri
        # enter_turn/enter_at menang atas stagger ini.
        self.sprite_stagger = float(
            _cfg_get(cfg, "sprite_stagger_seconds", default=None)
            or _cfg_get(cfg, "sprite_animation_seconds",
                        "stagger_seconds", default=1.6))
        # Lighting floor (Arthur, 2026-12-25: tidak terlalu gelap):
        # grade weather di-clamp — brightness latar/terrain tidak
        # boleh di bawah min_brightness, sprite tidak di bawah
        # sprite_min_brightness, gamma scene gelap minimal
        # gamma_floor, saturasi minimal saturation_floor.
        _light = _cfg_get(cfg, "lighting", default={}) or {}
        self.lighting = {
            "min_brightness": float(_light.get("min_brightness", -0.06)),
            "sprite_min_brightness": float(
                _light.get("sprite_min_brightness", -0.03)),
            "gamma_floor": float(_light.get("gamma_floor", 1.08)),
            "saturation_floor": float(_light.get("saturation_floor", 0.72)),
            "vignette": str(_light.get("vignette", "PI/5.5")),
            "indoor_brightness": float(_light.get("indoor_brightness", 0.03)),
            "indoor_gamma": float(_light.get("indoor_gamma", 1.06)),
        }
        # Hierarki Part > Context > Scene: grouping Context data
        # cerita di timeline.json parts.<part>.contexts.
        self.scene_sel = parse_scene_selection(scene_sel)
        self.context_name = context_name or ""
        self.exact_slice = bool(exact_slice)
        self.sprite_anim_dur = dict(SPRITE_ANIM_DUR)
        for _k, _v in (_cfg_get(cfg, "sprite_animation_seconds", default={}) or {}).items():
            if _k in self.sprite_anim_dur and _v is not None:
                self.sprite_anim_dur[_k] = float(_v)
        self.output_dir = ROOT / str(_cfg_get(cfg, "output_dir", default="output"))
        self.work_root = ROOT / str(_cfg_get(cfg, "work_dir", default="work"))
        # Uji scene pendek tanpa manifest narasi (child narasi belum
        # selesai): timing dummy + narasi silence, HANYA bila eksplisit
        # --dummy-manifest; production normal tetap wajib manifest asli.
        self.dummy_manifest = dummy_manifest
        self.dummy_turn_seconds = float(dummy_turn_seconds)
        self.sfx_cfg = None  # diisi sesudah timeline dibaca (path dari timeline)
        self.tl_path = (ROOT / timeline) if not os.path.isabs(timeline) else Path(timeline)
        if not self.tl_path.exists() and timeline == "timeline.json":
            alt = ROOT / f"timeline-{part}.json"
            if alt.exists():
                self.tl_path = alt
        if not self.tl_path.exists():
            raise SystemExit(f"timeline tidak ada: {self.tl_path} "
                             f"(skema: scripts/RENDERER.md; contoh: timeline.example.json)")
        self.tl = json.loads(self.tl_path.read_text())
        if self.tl.get("schema") == "story-2":
            if validate_timeline is None:
                raise SystemExit("scripts/timeline_schema.py tidak ada; "
                                 "pasang patch renderer lengkap")
            validate_timeline(self.tl)
        _audio_cfg = self.tl.get("audio") or {}
        if self.language is None:
            self.language = str(
                _audio_cfg.get("default_language") or "en").lower()
        if self.language not in LANGUAGES:
            raise SystemExit(
                f"language harus id atau en, dapat {self.language!r}")
        _langs = _audio_cfg.get("languages") or {}
        if self.render_mode == "all":
            _missing = [x for x in LANGUAGES if x not in _langs]
            if _missing:
                raise SystemExit(
                    f"render-mode all butuh manifest id+en di timeline "
                    f"audio.languages; kurang {_missing} (tanpa ini "
                    "output bahasa lain bisa jadi duplikat bahasa terpilih)")
        if _langs and self.language not in _langs:
            raise SystemExit(
                f"bahasa {self.language} tidak ada di timeline "
                f"audio.languages; tersedia {sorted(_langs)}")
        self.context_list = normalize_contexts(self.tl)
        self.subtitle_key_terms = (
            (self.tl.get("subtitle") or {}).get("key_terms")
            or self.tl.get("subtitle.key_terms") or [])
        self.sprite_close_pairs = self.tl.get("sprite_close_pairs") or []
        self.asset_dirs = self.tl.get("assets") or {}
        _sfx_rel = (self.tl.get("audio") or {}).get(
            "sfx_config", "assets/sfx/sfx_config.json")
        self.sfx_cfg_path = _sfx_rel
        self.sfx_cfg = load_sfx_config(_sfx_rel)
        fmt = self.tl.get("format", {})
        self.fmt_w = fmt.get("width", 1920)
        self.fmt_h = fmt.get("height", 1080)
        cfg_w = cfg_h = 0
        if mode == "production":
            # FHD ringan untuk MacBook Air Arthur render sendiri
            # (2026-12-24): 1920x1080, supersample 1,25 (gerak subpixel
            # tetap halus, canvas 2400x1350 bukan 2880x1620), segmen
            # checkpoint CRF18 preset veryfast -> final SATU encode
            # CRF33 preset fast, jobs default 2, part terpisah.
            # Resolusi rendah dulu baru FHD: ubah "resolution" di
            # config.json (854x480 -> 1920x1080), code tidak disentuh.
            cfg_w = int(_cfg_get(cfg, "resolution", "width", default=0) or 0)
            cfg_h = int(_cfg_get(cfg, "resolution", "height", default=0) or 0)
            self.W = width or cfg_w or 1920
            self.ss = ss or float(_cfg_get(cfg, "supersample", default=1.25))
            self.seg_crf = str(_cfg_get(cfg, "encode", "segment_crf", default=18))
            self.seg_preset = str(_cfg_get(cfg, "encode", "segment_preset",
                                           default="veryfast"))
            self.fin_crf = str(_cfg_get(cfg, "encode", "final_crf", default=33))
            self.fin_preset = str(_cfg_get(cfg, "encode", "final_preset",
                                           default="fast"))
        elif mode == "draft":
            self.W = width or 960
            self.ss = ss or 1.25
            self.seg_crf, self.seg_preset = "22", "ultrafast"
            self.fin_crf, self.fin_preset = "30", "ultrafast"
        elif mode == "preview":              # preview low-res 320p (Arthur 2026-12-21)
            self.W = width or 568
            self.ss = ss or 1.5
            self.seg_crf, self.seg_preset = "18", "superfast"
            self.fin_crf, self.fin_preset = "20", "superfast"
        else:                                # proof: 1920x1080
            self.W = width or 1920
            self.ss = ss or 1.5
            self.seg_crf, self.seg_preset = "18", "superfast"
            self.fin_crf, self.fin_preset = "20", "superfast"
        if seg_preset:
            self.seg_preset = seg_preset
        if final_preset:
            self.fin_preset = final_preset
        if seg_crf:
            self.seg_crf = str(seg_crf)
        if final_crf:
            self.fin_crf = str(final_crf)
        # Tinggi: --height > config height (skala ikut bila --width
        # mengubah lebar) > rasio timeline dari lebar.
        if height:
            self.H = even(height)
        elif cfg_h and cfg_w:
            self.H = even(cfg_h * self.W / cfg_w)
        else:
            self.H = even(self.W * self.fmt_h / self.fmt_w)
        self.CW, self.CH = even(self.W * self.ss), even(self.H * self.ss)
        self.scale = self.H / 1080.0         # skala output thd 1080p (sprite/subtitle)
        tag = (f"{mode}-{part}" if mode in ("draft", "production")
               else mode) + f"-{self.language}"
        if self.scene_sel:
            # Render per konteks/scene: work dir TERPISAH supaya
            # checkpoint segmen konteks tidak menimpa checkpoint
            # render part penuh (dan sebaliknya).
            _sel = "-".join(f"s{n:03d}" for n in self.scene_sel)
            _ctx = re.sub(r"[^a-z0-9-]+", "-",
                          self.context_name.lower()).strip("-")
            tag = (f"context-{part}-{self.language}-"
                   f"{_ctx + '-' if _ctx else ''}{_sel}")
        self.work = self.work_root / tag
        (self.work / "segments").mkdir(parents=True, exist_ok=True)
        (self.work / "cache").mkdir(parents=True, exist_ok=True)
        self.out_override = out
        self._normalize_story_format()
        self._load_scenes(seconds, start)
        self.seg_groups = self._group_scenes()
        self._validate()
        self._prepare_slide_phases()

    # ---------- timeline ----------

    # Schema story-2: timeline.json memuat semua data cerita
    # (Part/Context/Scene, environment/sky preset eksplisit,
    # celestial/light, overlay+opacity, sprite staging+effect,
    # kamera, musik/SFX/VFX cue, path aset). Renderer hanya
    # menyediakan mekanik generik: layout sprite, slide/terrain leg,
    # crossfade, mix audio, encode. config.json hanya rendering.

    def _asset_dir(self, key, default):
        return str((getattr(self, "asset_dirs", {}) or {}).get(key, default))

    def _terrain_default(self, filename):
        """Terrain satu lapis depan utuh dari timeline.assets.terrain_dir.
        Tone/shadow generik berdasarkan format nama standar saja,
        bukan nama lokasi/cerita."""
        standard_terrain = bool(terrain_name_parts(filename))
        if standard_terrain:
            darken = 0.92
            shadow = {"opacity": 0.65, "blur": 20, "offset": [0, 0],
                      "spread": 16}
        else:
            darken = 0.68
            shadow = {"opacity": 0.55, "blur": 22, "offset": [36, 40]}
        folder = self._asset_dir("terrain_dir", "assets/terrain")
        path = filename if filename.startswith("assets/") else \
            f"{folder.rstrip('/')}/{filename}"
        return {"belakang": {"file": path,
                          "parallax": TERRAIN_H_PARALLAX,
                          "standard_horizontal": standard_terrain,
                          "standard_terrain": standard_terrain,
                          "offset_y_px": 0, "darken": darken,
                          "blur_image": 0.7, "shadow": shadow}}

    def _manifest_rel(self, language=None):
        audio = self.tl.get("audio") or {}
        lang = str(language or self.language).lower()
        spec = (audio.get("languages") or {}).get(lang) or {}
        return (spec.get("narration_manifest")
                or audio.get("narration_manifest")
                or "assets/narration/manifest.json")

    def _language_rows(self, language):
        rel = self._manifest_rel(language)
        path = self.tl_path.parent / rel
        if not path.exists():
            raise SystemExit(
                f"manifest narasi bahasa {language} belum ada: {path}")
        rows = json.loads(path.read_text())
        part_no = int(self.part.replace("part", ""))
        return {int(r["n"]): r for r in rows
                if int(r.get("part") or 0) == part_no}

    def _normalize_story_format(self):
        tl = self.tl
        if tl.get("schema") != "story-2":
            return
        manifest_rel = self._manifest_rel()
        manifest = self.tl_path.parent / manifest_rel
        if self.dummy_manifest:
            rows_all = None  # diisi dummy di bawah, manifest asli diabaikan
        elif manifest.exists():
            rows_all = json.loads(manifest.read_text())
        else:
            rows_all = "missing"
        if rows_all is None:
            # Uji scene pendek saja: timing dummy per turn, narasi
            # silence. Bukan untuk production final.
            rows_all = []
            for part_key, part in tl["parts"].items():
                part_no = int(part_key.replace("part", ""))
                max_n = max(sc["turns"][1] for sc in part["scenes"])
                rows_all += [{"part": part_no, "n": n,
                              "duration": self.dummy_turn_seconds,
                              "pause_after": 0.3, "text": f"Turn {n} (dummy)",
                              "file": None}
                             for n in range(1, max_n + 1)]
            print("PERINGATAN: manifest narasi belum ada, pakai timing "
                  "DUMMY + narasi silence (--dummy-manifest, uji saja)",
                  flush=True)
        elif rows_all == "missing":
            raise SystemExit(
                f"manifest narasi belum ada: {manifest} — render "
                "production menunggu narasi; untuk uji scene pendek "
                "tambah --dummy-manifest")
        parts = {}
        for part_key, part in tl["parts"].items():
            part_no = int(part_key.replace("part", ""))
            rows = sorted((r for r in rows_all if r["part"] == part_no),
                          key=lambda r: r["n"])
            # One-shot SFX: narasi DI-PAUSE, bukan ditimpa/ducking
            # saja. Cue after_turn menyisipkan jeda sesudah aba-aba.
            # Cue sync_with_sprite menyisipkan jeda tepat sebelum
            # turn terkait: sprite target mulai muncul dan SFX bunyi
            # pada detik yang sama, turn berikutnya baru mulai
            # sesudah SFX + ekor aman selesai. Timing Scene/audio/
            # subtitle/sprite/slide sesudahnya bergeser konsisten.
            # Config hanya parameter teknis generik
            # audio.oneshot_pause_mode/tail; cue cerita di timeline.
            _raw_turns, _cursor = {}, 1.0       # lead-in 1,0 dtk
            for r in rows:
                _d = float(r["duration"])
                _raw_turns[int(r["n"])] = {
                    "row": r, "start": _cursor, "end": _cursor + _d,
                    "pause_after": float(r.get("pause_after", 0.3))}
                _cursor += _d + float(r.get("pause_after", 0.3))
            _scene_raw_starts = [
                0.0 if _i == 0 else _raw_turns[int(_sc["turns"][0])]["start"]
                for _i, _sc in enumerate(part["scenes"])]
            _scene_raw_ends = [
                (_scene_raw_starts[_i + 1]
                 if _i + 1 < len(part["scenes"]) else _cursor)
                for _i in range(len(part["scenes"]))]
            _pause_events = []

            def _cue_pause(_cue):
                _dur = probe_dur(
                    self.tl_path.parent / self._asset_dir("sfx_dir", "assets/sfx") / str(_cue["file"]))
                _cue["_sfx_duration"] = round(_dur, 3)
                _cue["_pause_seconds"] = round(float(
                    _cue.get("pause_seconds")
                    or (_dur + self.oneshot_pause_tail)), 3)
                return _cue["_pause_seconds"]

            for _si, _sc in enumerate(part["scenes"]):
                validate_sfx_cues(
                    _sc, f"{part_key} scene {_si + 1}")
                for _cue in _sc.get("sfx") or []:
                    if not isinstance(_cue, dict):
                        continue
                    _fn = str(_cue.get("file", ""))
                    if not _fn or _fn.startswith("looping/"):
                        continue
                    if _cue.get("sync_with_sprite"):
                        _entry = _sync_sprite_entry(
                            _sc, _cue, f"{part_key} scene {_si + 1}")
                        if _entry.get("enter_turn") is not None:
                            _boundary = int(_entry["enter_turn"])
                            if _boundary not in _raw_turns:
                                raise SystemExit(
                                    f"{part_key} scene {_si + 1}: sprite "
                                    f"sync enter_turn {_boundary} tidak "
                                    f"ada di manifest narasi")
                            _raw_pos = _raw_turns[_boundary]["start"]
                        else:
                            _raw_pos = (_scene_raw_starts[_si]
                                        + float(_entry["enter_at"]))
                            if _raw_pos > _scene_raw_ends[_si] + 0.01:
                                raise SystemExit(
                                    f"{part_key} scene {_si + 1}: sprite "
                                    f"sync enter_at di luar Scene")
                            _boundary = next(
                                (_n for _n in sorted(_raw_turns)
                                 if _raw_turns[_n]["start"]
                                 >= _raw_pos - 0.01), None)
                            if _boundary is None:
                                raise SystemExit(
                                    f"{part_key} scene {_si + 1}: sprite "
                                    f"sync enter_at tidak punya turn "
                                    f"berikutnya untuk di-pause")
                            _inside = [
                                _n for _n, _t in _raw_turns.items()
                                if _t["start"] + 0.01 < _raw_pos
                                < _t["end"] - 0.01]
                            if (_inside and _cue.get(
                                    "pause_narration", True)):
                                raise SystemExit(
                                    f"{part_key} scene {_si + 1}: sprite "
                                    f"sync enter_at jatuh di tengah turn "
                                    f"{_inside[0]}; pause_narration tidak "
                                    f"bisa memotong turn, pakai "
                                    f"enter_turn atau geser enter_at ke "
                                    f"batas turn")
                        _cue["_sync_scene_index"] = _si
                        _cue["_sync_boundary_turn"] = _boundary
                        _cue["_sync_raw_pos"] = round(_raw_pos, 3)
                        if (_cue.get("pause_narration", True)
                                and self.oneshot_pause_mode
                                == "pause-narration"):
                            _pause_events.append({
                                "kind": "sync", "raw_pos": _raw_pos,
                                "pause": _cue_pause(_cue),
                                "cues": [_cue], "scene_index": _si,
                                "boundary_turn": _boundary})
                        else:
                            _cue["_sfx_duration"] = round(probe_dur(
                                self.tl_path.parent / self._asset_dir("sfx_dir", "assets/sfx") / _fn), 3)
                            _cue["_pause_seconds"] = 0.0
                        continue
                    _tn = _cue.get("after_turn", _cue.get("cue_turn"))
                    if (_tn is None or _cue.get("pause") is False
                            or self.oneshot_pause_mode
                            != "pause-narration"):
                        continue
                    if int(_tn) not in _raw_turns:
                        raise SystemExit(
                            f"{part_key} scene {_si + 1}: sfx {_fn} "
                            f"after_turn {_tn} tidak ada di manifest")
                    _t = _raw_turns[int(_tn)]
                    _pause_events.append({
                        "kind": "after_turn",
                        "raw_pos": _t["end"] + _t["pause_after"],
                        "pause": _cue_pause(_cue), "cues": [_cue],
                        "scene_index": _si,
                        "boundary_turn": int(_tn) + 1,
                        "after_turn": int(_tn)})
            # Gabung cue sync yang titiknya sama: bunyi bersamaan,
            # pause memakai yang terpanjang, bukan dijumlah. Cue
            # after_turn di titik yang sama dengan sync ditolak
            # karena urutan bunyinya ambigu.
            _events_by_pos = {}
            for _ev in _pause_events:
                _key = round(_ev["raw_pos"], 3)
                _old = _events_by_pos.get(_key)
                if _old is None:
                    _events_by_pos[_key] = _ev
                elif _old["kind"] == _ev["kind"] == "sync":
                    _old["cues"] += _ev["cues"]
                    _old["pause"] = max(_old["pause"], _ev["pause"])
                    for _cue in _old["cues"]:
                        _cue["_pause_seconds"] = round(_old["pause"], 3)
                else:
                    raise SystemExit(
                        f"{part_key}: cue SFX pause ambigu di titik "
                        f"yang sama ({_old['kind']} dan {_ev['kind']}); "
                        f"pisahkan titik cue di timeline")
            _pause_events = sorted(_events_by_pos.values(),
                                   key=lambda _e: _e["raw_pos"])
            _delay_before = 0.0
            for _ev in _pause_events:
                _ev["actual_start"] = round(
                    _ev["raw_pos"] + _delay_before, 3)
                _next_start = next(
                    (_raw_turns[_n]["start"] for _n in sorted(_raw_turns)
                     if _raw_turns[_n]["start"]
                     >= _ev["raw_pos"] - 0.01), None)
                _ev["effective_delay"] = (
                    max(0.0, _ev["raw_pos"] + _ev["pause"] - _next_start)
                    if _next_start is not None else 0.0)
                for _cue in _ev["cues"]:
                    _cue["_resolved_start"] = _ev["actual_start"]
                    _cue["_pause_seconds"] = round(_ev["pause"], 3)
                _delay_before += _ev["effective_delay"]
                if _ev["kind"] == "sync":
                    for _cue in _ev["cues"]:
                        print(
                            f"sfx sync sprite: {_cue['file']} + "
                            f"{_cue['sync_with_sprite']} mulai "
                            f"t={_ev['actual_start']:.2f}dtk, narasi "
                            f"pause {_ev['pause']:.2f}dtk sebelum turn "
                            f"{_ev['boundary_turn']} "
                            f"(sfx {_cue['_sfx_duration']:.2f}dtk + ekor)",
                            flush=True)
                else:
                    _cue = _ev["cues"][0]
                    print(f"sfx pause narasi: {_cue['file']} bunyi "
                          f"t={_ev['actual_start']:.2f}dtk sesudah turn "
                          f"{_ev['after_turn']}, narasi jeda "
                          f"{_ev['pause']:.2f}dtk "
                          f"(sfx {_cue['_sfx_duration']:.2f}dtk + ekor)",
                          flush=True)

            def _turn_delay(_raw_start):
                return sum(_ev["effective_delay"]
                           for _ev in _pause_events
                           if _ev["raw_pos"] <= _raw_start + 0.01)

            turns = []
            for r in rows:
                _raw = _raw_turns[int(r["n"])]
                _delay = _turn_delay(_raw["start"])
                turns.append({"n": r["n"], "seg": r.get("seg"),
                              "speaker": r.get("speaker"),
                              "start": round(_raw["start"] + _delay, 3),
                              "end": round(_raw["end"] + _delay, 3),
                              "subtitle": r.get("text", ""), "gold": [],
                              "file": r.get("file")})
            duration = turns[-1]["end"] + 1.0
            by_n = {t["n"]: t for t in turns}
            # Scene yang dibuka cue sync mulai tepat di titik
            # sprite muncul + SFX bunyi, sebelum turn pertamanya
            # lanjut sesudah pause. Scene sebelumnya berakhir di
            # titik yang sama, jadi tidak ada jeda visual kosong.
            _scene_starts = []
            for _i, _sc in enumerate(part["scenes"]):
                _start = (0.0 if _i == 0
                          else by_n[_sc["turns"][0]]["start"])
                _first_raw = _raw_turns[int(_sc["turns"][0])]["start"]
                for _ev in _pause_events:
                    if (_ev["kind"] == "sync"
                            and _ev["scene_index"] == _i
                            and _ev["raw_pos"] <= _first_raw + 0.01):
                        _start = min(_start, _ev["actual_start"])
                _scene_starts.append(round(_start, 3))
            scenes, prev_cx, prev_ids = [], {}, set()
            for i, sc in enumerate(part["scenes"]):
                ill = bool(sc.get("illustration"))
                env = sc.get("environment") or {}
                if isinstance(env, str):
                    env = {"name": env, "sky_preset": env}
                preset_name = env.get("sky_preset") or env.get("name")
                preset = (tl.get("sky_presets") or {}).get(
                    preset_name, {}) if preset_name else {}
                # time_of_day/grade_preset eksplisit (Arthur,
                # 2026-12-25): pagi/siang/sore/malam dipilih di
                # timeline; grade preset itu yang dipakai untuk
                # latar/terrain/awan/benda langit/sprite.
                grade_preset = (tl.get("sky_presets") or {}).get(
                    env.get("grade_preset"), {}) \
                    if env.get("grade_preset") else {}
                if grade_preset:
                    preset = {**preset, **{
                        k: grade_preset[k] for k in (
                            "grade", "sprite_grade", "sky_grade",
                            "celestial_grade", "time_of_day")
                        if k in grade_preset}}
                indoor = env.get("indoor", preset.get("indoor", True))
                weather = preset_name
                start = _scene_starts[i]
                nxt = part["scenes"][i + 1] if i + 1 < len(part["scenes"]) else None
                end = _scene_starts[i + 1] if nxt else duration
                sprites = [] if ill else (sc.get("sprites") or [])
                n = len(sprites)
                height = {1: 740, 2: 700, 3: 680, 4: 640}.get(n, 640)
                nxt_sprites = ([] if not nxt or nxt.get("illustration")
                               else (nxt.get("sprites") or []))
                nxt_ids = {sprite_identity(fn) for fn in nxt_sprites}
                chars = [sprite_entry(
                    fn, height,
                    character_dir=self._asset_dir(
                        "character_dir", "assets/characters"))
                    for fn in sprites]
                layout_sprites(chars, self.fmt_w, close_pairs=getattr(self, 'sprite_close_pairs', []),
                               scene_close=bool(sc.get("sprite_close")))
                # Offset kemunculan sprite target sync dan sprite
                # lain yang enter_turn-nya sama dengan turn batas
                # sync: semuanya tampil di titik SFX bunyi, sebelum
                # narasi turn itu lanjut sesudah pause.
                _sync_offsets, _sync_turn_offsets = {}, {}
                for _cue in sc.get("sfx") or []:
                    if not (isinstance(_cue, dict)
                            and _cue.get("sync_with_sprite")):
                        continue
                    _entry = _sync_sprite_entry(
                        sc, _cue, f"{part_key} scene {i + 1}")
                    if _cue.get("_resolved_start") is not None:
                        _offset = max(
                            0.0, float(_cue["_resolved_start"]) - start)
                    elif _entry.get("enter_at") is not None:
                        _offset = float(_entry["enter_at"])
                        _cue["_resolved_start"] = round(start + _offset, 3)
                    else:
                        _offset = max(
                            0.0,
                            by_n[int(_entry["enter_turn"])]["start"]
                            - start)
                        _cue["_resolved_start"] = round(start + _offset, 3)
                    _sync_offsets[
                        _sprite_file_key(_cue["sync_with_sprite"])] = _offset
                    if _cue.get("_sync_boundary_turn") is not None:
                        _sync_turn_offsets[
                            int(_cue["_sync_boundary_turn"])] = _offset
                for entry in chars:
                    ident = sprite_identity(entry)
                    cx = entry["cx"]
                    # jadwal sprite bertahap -> offset detik dari awal
                    # scene (enter_turn: awal turn; exit_turn: sesudah
                    # turn selesai). Tanpa jadwal: None = stagger
                    # otomatis berurutan di scene_filter.
                    entry["enter_offset"] = (
                        _sync_offsets[_sprite_file_key(entry["file"])]
                        if _sprite_file_key(entry["file"]) in _sync_offsets
                        else _sync_turn_offsets[int(entry["enter_turn"])]
                        if entry.get("enter_turn") is not None
                        and int(entry["enter_turn"]) in _sync_turn_offsets
                        else float(entry["enter_at"])
                        if entry.get("enter_at") is not None else
                        max(0.0, by_n[int(entry["enter_turn"])]["start"]
                            - start)
                        if entry.get("enter_turn") is not None
                        and int(entry["enter_turn"]) in by_n else None)
                    entry["exit_offset"] = (
                        float(entry["exit_at"])
                        if entry.get("exit_at") is not None else
                        max(0.0, by_n[int(entry["exit_turn"])]["end"]
                            - start)
                        if entry.get("exit_turn") is not None
                        and int(entry["exit_turn"]) in by_n else None)
                    entry.update({
                        "cx_prev": clamp_sprite_cx(
                            prev_cx.get(ident, cx), entry["width"],
                            self.fmt_w),
                        # baru masuk scene (identitas belum ada di scene
                        # sebelumnya) -> animasi muncul slow; alter ganti
                        # dari karakter sama = berlanjut, tanpa animasi.
                        "is_new": ident not in prev_ids,
                        "continues_next": ident in nxt_ids,
                    })
                    entry["vfx"] = sprite_vfx_default(entry)
                    entry["exit_vfx"] = sprite_exit_vfx(entry)
                # Ganti wujud identitas sama dalam satu Scene (mis.
                # asli -> halusinasi): posisi sama, tidak meninggalkan
                # slot kosong / dua tokoh sama berdampingan.
                _first_cx = {}
                for _c in chars:
                    _idn = sprite_identity(_c)
                    if _idn in _first_cx:
                        _c["cx"] = _first_cx[_idn]
                    else:
                        _first_cx[_idn] = _c["cx"]
                prev_cx = {sprite_identity(c): c["cx"] for c in chars}
                prev_ids = {sprite_identity(c) for c in chars}
                bg = sc["background"]
                sky_cfg = dict(preset.get("sky") or {})
                sky_cfg.update(sc.get("sky") or {})
                langit = None
                if sky_cfg.get("layers") and not ill:
                    layers = {}
                    for layer in sky_cfg["layers"]:
                        if isinstance(layer, str):
                            layer = {"file": layer}
                        role = layer.get("role", "back")
                        key = "belakang" if role == "back" else "depan"
                        layers[key] = {
                            "file": _resolve_ref(tl, "sky", layer["file"]),
                            "parallax": layer.get("parallax", 0.35),
                            "opacity": layer.get("opacity", 1.0)}
                    langit = {**layers,
                              "force": bool(sky_cfg.get("force")),
                              "sky_fade_px": sky_cfg.get("sky_fade_px")}
                    if langit["sky_fade_px"] is None:
                        del langit["sky_fade_px"]
                    if sky_cfg.get("base_top") and sky_cfg.get("base_bottom"):
                        langit["base_top"] = sky_cfg["base_top"]
                        langit["base_bottom"] = sky_cfg["base_bottom"]
                    else:
                        # base color dari warna latar sendiri
                        langit.update(self._bg_base_colors(
                            self.tl_path.parent / self._asset_dir(
                                "background_dir", "assets/backgrounds") / bg))
                overlays = []
                for ov in sc.get("overlays") or []:
                    if isinstance(ov, str):
                        ov = {"file": ov}
                    item = {"file": _resolve_ref(tl, "overlay", ov["file"]),
                            "opacity": float(ov.get("opacity", 0.5)),
                            "alpha_gain": float(ov.get("alpha_gain", 1.0)),
                            "blend": ov.get("blend", "normal")}
                    # start/end turn -> detik lokal Scene
                    for src_key, dst_key in (("start_turn", "start_at"),
                                             ("end_turn", "end_at")):
                        if ov.get(src_key) is not None:
                            turn = by_n[int(ov[src_key])]
                            item[dst_key] = max(
                                0.0, (turn["start"] if src_key == "start_turn"
                                      else turn["end"]) - start)
                    for key in ("start_at", "end_at", "offset"):
                        if ov.get(key) is not None:
                            item[key] = float(ov[key])
                    overlays.append(item)
                celestial = sc.get("celestial_bodies")
                if celestial is None:
                    celestial = preset.get("celestial_bodies") or []
                lights = sc.get("light_effects")
                if lights is None:
                    lights = preset.get("light_effects") or []
                grade = env.get("grade") or sky_cfg.get("grade") \
                    or preset.get("grade")
                sprite_grade = env.get("sprite_grade") \
                    or sky_cfg.get("sprite_grade") \
                    or preset.get("sprite_grade")
                sky_grade = sky_cfg.get("sky_grade") \
                    or preset.get("sky_grade")
                celestial_grade = sky_cfg.get("celestial_grade") \
                    or preset.get("celestial_grade")
                camera = sc.get("camera") or {}
                zoom_from = camera.get("zoom_from")
                zoom_to = camera.get("zoom_to")
                keyframes = camera.get("keyframes") or []
                if keyframes:
                    zooms = [k["zoom"] for k in keyframes
                             if k.get("zoom") is not None]
                    if zooms:
                        zoom_from = zooms[0] if zoom_from is None else zoom_from
                        zoom_to = zooms[-1] if zoom_to is None else zoom_to
                pan = {"direction": sc.get("direction", "right")}
                if ill:
                    pan.update({"travel": 0.34, "zoom": [1.0, 1.03]})
                if zoom_from is not None or zoom_to is not None:
                    pan["zoom"] = [float(zoom_from or 1.0),
                                   float(zoom_to or zoom_from or 1.0)]
                if camera.get("focus_x") is not None:
                    pan["focus_x"] = float(camera["focus_x"])
                if camera.get("focus_y") is not None:
                    pan["focus_y"] = float(camera["focus_y"])
                music_cues = []
                for cue in (sc.get("music_cues") or []):
                    item = dict(cue)
                    item["file"] = cue["file"] if cue["file"].startswith(
                        "assets/") else cue["file"]
                    for src_key, dst_key in (("start_turn", "start_at"),
                                             ("end_turn", "end_at")):
                        if cue.get(src_key) is not None:
                            turn = by_n[int(cue[src_key])]
                            item[dst_key] = (
                                turn["start"] if src_key == "start_turn"
                                else turn["end"])
                    if cue.get("start_at") is not None:
                        item["start_at"] = start + float(cue["start_at"])
                    else:
                        item.setdefault("start_at", start)
                    if cue.get("end_at") is not None:
                        item["end_at"] = start + float(cue["end_at"])
                    else:
                        item.setdefault("end_at", end)
                    music_cues.append(item)
                scenes.append({
                    "id": f"P{part_no}-S{i + 1:03d}",
                    "label": sc["label"],
                    "title": f"Scene {i + 1} — {sc['label']}",
                    "type": "illustration_full" if ill else "scene",
                    "start": round(start, 3), "end": round(end, 3),
                    "transition": {
                        "type": ("cut" if sc.get("transition") == "cut"
                                 else "crossfade"),
                        "seconds_per_side": self.transition_duration / 2},
                    "background": _resolve_ref(
                        tl, "illustration" if ill else "background", bg),
                    "pan": pan,
                    "indoor": indoor, "environment": env,
                    "celestial_bodies": celestial,
                    "light_effects": lights,
                    "grade": grade, "sprite_grade": sprite_grade,
                    "sky_grade": sky_grade,
                    "celestial_grade": celestial_grade,
                    "time_of_day": env.get("time_of_day")
                    or preset.get("time_of_day"),
                    "langit": langit,
                    "terrain": (self._terrain_default(sc["terrain"])
                                if sc.get("terrain") and not ill else None),
                    "overlays": overlays, "characters": chars,
                    "global_index": i,
                    "music_cues": music_cues,
                    "vfx_cues": sc.get("vfx_cues") or [],
                    # slide stabil + kelanjutan per scene (opsional):
                    # "slide_mode": pingpong|reuse|alter|illustration,
                    # atau "slide": {"mode":..., "speed_px_s":...};
                    # "background_alt" file assets/backgrounds/,
                    # "illustration_alt" file assets/illustrations/.
                    # "context": nama konteks scene ini (render per
                    # konteks via --context <nama>).
                    "slide_mode": (sc.get("slide_mode")
                                   or (sc.get("slide") or {}).get("mode")),
                    "slide_speed_px_s": (sc.get("slide_speed_px_s")
                                         or (sc.get("slide") or {}).get(
                                             "speed_px_s")),
                    "terrain_animation": (
                        sc.get("terrain_animation")
                        or (sc.get("slide") or {}).get(
                            "terrain_animation")),
                    "background_alt": (
                        _resolve_ref(tl, "background", sc["background_alt"])
                        if sc.get("background_alt") else None),
                    "illustration_alt": (
                        _resolve_ref(tl, "illustration",
                                     sc["illustration_alt"])
                        if sc.get("illustration_alt") else None),
                    # cue SFX timeline -> detik absolut part (mix di
                    # build_audio dari sfx_config.json)
                    "sfx_cues": resolve_sfx_cues(
                        sc.get("sfx"), start, end, by_n,
                        tuple(sc["turns"])),
                })
            part_music = []
            for cue in ((tl.get("audio") or {}).get("music_cues") or []) \
                    + (part.get("music_cues") or []):
                item = dict(cue)
                for src_key, dst_key in (("start_turn", "start_at"),
                                         ("end_turn", "end_at")):
                    if cue.get(src_key) is not None:
                        turn = by_n[int(cue[src_key])]
                        item[dst_key] = (turn["start"]
                                         if src_key == "start_turn"
                                         else turn["end"])
                item.setdefault("start_at", 0.0)
                item.setdefault("end_at", duration)
                part_music.append(item)
            for ctx in part.get("contexts") or []:
                a, b = ctx["scenes"]
                for cue in ctx.get("music_cues") or []:
                    item = dict(cue)
                    item.setdefault("start_at", scenes[a - 1]["start"])
                    item.setdefault("end_at", scenes[b - 1]["end"])
                    part_music.append(item)
            parts[part_key] = {"part": part_no,
                               "chapters": part.get("chapters"),
                               "duration": round(duration, 3),
                               "turns": turns, "scenes": scenes,
                               "music_cues": part_music}
        self.tl = {"project": tl.get("project"),
                   "format": {"width": 1920, "height": 1080, "fps": 30,
                              "sprite_max_height_px": 756,
                              "subtitle_pt": 46},
                   "music": {"file": (tl.get("audio") or {}).get(
                                 "music_file"),
                             "gain": float((tl.get("audio") or {}).get(
                                 "music_gain",
                                 self.sfx_cfg["music_volume"]))},
                   "preview": {"label": (tl.get("preview") or {}).get(
                       "label", "PREVIEW")},
                   "parts": parts}
        print(f"timeline story-2: {sum(len(p['scenes']) for p in parts.values())} "
              f"scene, preset/staging eksplisit dari timeline", flush=True)

    def _bg_base_colors(self, path):
        """Base color langit dari warna latar sendiri: rata-rata strip
        atas/bawah latar (aturan sample terakhir)."""
        try:
            from PIL import Image
            with Image.open(path) as im:
                im = im.convert("RGB").resize((64, 64))
                px = list(im.getdata())
            top = px[:64 * 6]; bottom = px[-64 * 6:]
            mean = lambda rows: [round(sum(c[i] for c in rows) / len(rows))
                                 for i in range(3)]
            return {"base_top": mean(top), "base_bottom": mean(bottom)}
        except Exception:
            return {}

    def resolve(self, p):
        """Path aset: absolut, ~/..., atau relatif thd folder timeline.
        Alias terrain: terrain1_<lok>.png (depan) / terrain2_<lok>.png
        (belakang) <-> nama lama terrain-<lok>_depan/_belakang.png,
        dipakai bila file nama yang disebut tidak ada tapi aliasnya ada."""
        if not p:
            return None
        q = Path(os.path.expanduser(p))
        q = q if q.is_absolute() else (self.tl_path.parent / q)
        if not q.exists() and q.parent.name == "terrain":
            m = re.fullmatch(r"terrain-(.+)_(depan|belakang)\.png", q.name)
            if m:
                alt = q.parent / f"terrain{'1' if m.group(2) == 'depan' else '2'}_{m.group(1)}.png"
                if alt.exists():
                    return alt
            m = re.fullmatch(r"terrain([12])_(.+)\.png", q.name)
            if m:
                alt = q.parent / f"terrain-{m.group(2)}_{'depan' if m.group(1) == '1' else 'belakang'}.png"
                if alt.exists():
                    return alt
        return q

    def _double_terrain(self, name):
        """Nama terrain timeline detail -> double lapis terrain1/terrain2
        bila file terrain1_<lokasi>.png + terrain2_<lokasi>.png ada di
        assets/terrain (terrain1=depan/paling atas, terrain2=belakang
        sprite). Nama masukan boleh "terrain-<lokasi>.png",
        "terrain1_<lokasi>.png", "terrain2_<lokasi>.png", atau
        "<lokasi>.png"; nama lama _depan/_belakang dikenali via resolve.
        Selain itu satu lapis file aslinya."""
        stem = name[:-4] if name.endswith(".png") else name
        lok = re.sub(r"^terrain[-_]", "", stem)
        lok = re.sub(r"^(?:[12]_|)", "", lok) if stem.startswith(("terrain1_", "terrain2_")) else lok
        lok = re.sub(r"_(depan|belakang)$", "", lok)
        base = self.tl_path.parent / "assets" / "terrain"
        f1 = f"assets/terrain/terrain1_{lok}.png"
        f2 = f"assets/terrain/terrain2_{lok}.png"
        if self.resolve(f1).exists() and self.resolve(f2).exists():
            # Arthur 2026-12-22: kedua file existing = terrain2 di
            # belakang sprite; terrain1 turunan zoom-crop strip bawah
            # dari terrain2 (f1), render saja, aset tidak diedit.
            return {"belakang": [
                        {"file": f2, "parallax": 0.45, "darken": 0.82,
                         "blur_image": 1.5, "shadow": {"opacity": 0.0},
                         "role": "terrain2"},
                        {"file": f1, "parallax": 0.55, "role": "terrain2",
                         "shadow": {"opacity": 0.30, "blur": 16,
                                    "offset": [24, 28]}}],
                    "depan": {"derived_from": f1, "role": "terrain1_turunan",
                              "edge": "bottom", "zoom": 1.6,
                              "strip_frac": 0.14, "parallax": 0.18}}
        return {"file": f"assets/terrain/{name}"}

    @classmethod
    def sky_name_parts(cls, filename):
        """Parse nama sky standar -> (name, condition, sequence) / None."""
        m = re.fullmatch(r"([a-z]+(?:-[a-z]+)*)_([a-z]+(?:-[a-z]+)*)_(\d{2})\.png",
                         Path(filename).name)
        return m.groups() if m else None

    @staticmethod
    def langit_layers(sc):
        """Sky layers eksplisit timeline story-2 (sudah dinormalisasi
        ke belakang/depan). Indoor tanpa sky kecuali force."""
        lay = sc.get("langit")
        if sc.get("indoor") and not (isinstance(lay, dict)
                                     and lay.get("force")):
            return []
        if not lay:
            return []
        meta = {k: lay[k] for k in ("base_top", "base_bottom",
                                    "sky_fade_px") if k in lay}
        out = []
        for name in ("belakang", "depan"):
            layer = lay.get(name)
            if layer:
                out.append((name, {**meta, **layer}))
        return out

    @classmethod
    def langit_layer(cls, sc):
        layers = cls.langit_layers(sc)
        return layers[0][1] if layers else None

    @classmethod
    def _norm_benda(cls, item):
        """Celestial body timeline -> format internal. Semua posisi,
        ukuran, opacity, parallax, dan effect dari timeline."""
        if isinstance(item, str):
            item = {"file": item}
        item = dict(item)
        f = str(item.get("file") or "")
        if "/" not in f:
            f = f"assets/sky/{f}" + ("" if f.endswith(".png") else ".png")
        item["file"] = f
        item["cx"] = float(item.get("cx", 0.72))
        item["cy"] = float(item.get("cy", 0.27))
        item["ukuran"] = float(item.get("size", item.get("ukuran", 320)))
        item["parallax"] = float(item.get("parallax", 0.0))
        item["opacity"] = float(item.get("opacity", 0.70))
        return item

    @classmethod
    def benda_langit_list(cls, sc):
        lay = sc.get("langit") if isinstance(sc.get("langit"), dict) else {}
        if sc.get("indoor") and not lay.get("force"):
            return []
        raw = sc.get("celestial_bodies") or []
        if isinstance(raw, (str, dict)):
            raw = [raw]
        return [cls._norm_benda(x) for x in raw if x]

    @classmethod
    def efek_cahaya_list(cls, sc, benda=None):
        """Light effects animasi dari timeline: light_effects Scene/
        preset + effect nested tiap celestial body. Tanpa tebakan
        weather/nama file."""
        lay = sc.get("langit") if isinstance(sc.get("langit"), dict) else {}
        if sc.get("indoor") and not lay.get("force"):
            return []
        benda = cls.benda_langit_list(sc) if benda is None else benda
        raw = []
        for body in benda:
            effect = body.get("effect")
            if effect:
                item = dict(effect)
                item.setdefault("cx", body["cx"])
                item.setdefault("cy", body["cy"])
                item.setdefault("size", body["ukuran"] * 2.6)
                raw.append(item)
        lights = sc.get("light_effects") or []
        if isinstance(lights, (str, dict)):
            lights = [lights]
        raw.extend(lights)
        out = []
        for item in raw:
            if isinstance(item, str):
                item = {"type": item}
            item = dict(item)
            b0 = benda[0] if benda else {}
            tipe = item.get("type", item.get("tipe", "glow"))
            item["tipe"] = {"rays": "sinar", "holy": "suci"}.get(
                tipe, tipe)
            item["warna"] = item.get("color", item.get(
                "warna", [255, 220, 150]))
            item["cx"] = float(item.get("cx", b0.get("cx", 0.72)))
            item["cy"] = float(item.get("cy", b0.get("cy", 0.27)))
            item["ukuran"] = float(item.get(
                "size", item.get("ukuran", b0.get("ukuran", 320) * 2.6)))
            item["opacity"] = float(item.get("opacity", 0.6))
            item["periode"] = float(item.get(
                "period", item.get("periode", 4.0)))
            out.append(item)
        return out


    @staticmethod
    def terrain_layers(sc):
        """Terrain (Arthur 2026-12-22): SEMUA terrain existing adalah
        terrain2 = lapis tengah di BELAKANG sprite ("belakang", boleh
        list dua lapis terrain2). Terrain1 tidak ada asetnya: "depan"
        hanya turunan render dari terrain2, di-zoom dan diambil strip
        kecil tepi atas/bawah frame saja:
        {"derived_from": file terrain2, "edge": "top"|"bottom",
         "zoom": 1.6, "strip_frac": 0.14, "parallax": 0.18}
        slide terrain1 paling lambat (< terrain2 < latar), tidak full
        pojok, tidak menutupi sprite. Bentuk lama string/{"file":...}
        = satu lapis terrain2 belakang sprite (bukan depan lagi)."""
        ter = sc.get("terrain")
        if not ter:
            return []
        if isinstance(ter, str):
            ter = {"file": ter}
        if "belakang" in ter or "depan" in ter or "terrain2" in ter \
                or "terrain1_derived" in ter:
            out = []
            belakang = ter.get("belakang", ter.get("terrain2"))
            if belakang:
                if isinstance(belakang, (str, dict)):
                    belakang = [belakang]
                for i, lay in enumerate(belakang):
                    if isinstance(lay, str):
                        lay = {"file": lay}
                    defaults = {"parallax": 0.45 + 0.10 * i,
                                "role": "terrain2"}
                    if i == 0:
                        defaults.update({"darken": 0.82, "blur_image": 1.5,
                                         "shadow": {"opacity": 0.0}})
                    out.append(("belakang" if i == 0 else f"belakang{i+1}",
                                {**defaults, **lay}))
            depan = ter.get("depan", ter.get("terrain1_derived"))
            if depan:
                # depan boleh list: file terrain di-split kiri/kanan
                # (Arthur 2026-12-22) supaya posisi tiap sisi bisa diatur
                # masuk frame saat diperbesar, tidak out frame.
                depan_list = depan if isinstance(depan, list) else [depan]
                for i, d in enumerate(depan_list):
                    if isinstance(d, str):
                        d = {"derived_from": d}
                    lay = {"parallax": 0.18, "edge": "bottom", "zoom": 1.6,
                           "strip_frac": 0.14, "role": "terrain1_turunan",
                           **d}
                    lay.setdefault("file", lay.get("derived_from"))
                    out.append(("depan" if i == 0 else f"depan{i+1}", lay))
            return out
        return [("belakang", {"parallax": 0.45, "role": "terrain2", **ter})]

    def _load_scenes(self, seconds, start):
        tl = self.tl
        if self.mode in ("preview", "proof") and tl.get("preview", {}).get("scenes"):
            pv = tl["preview"]
            self.label = pv.get("label", "PREVIEW")
            scenes = [dict(s) for s in pv["scenes"]]
            turns = [dict(t) for t in pv.get("turns", pv.get("narration", []))]
            dur = pv.get("duration") or max(s["end"] for s in scenes)
        else:
            data = tl["parts"][self.part]
            self.label = tl.get("preview", {}).get("label", "PREVIEW")
            scenes = [dict(s) for s in data["scenes"]]
            turns = [dict(t) for t in data.get("turns", [])]
            dur = data["duration"]
            if self.mode in ("preview", "proof"):
                seconds = seconds or 50.0
        if self.scene_sel:
            # Render per konteks/scene (Arthur, 2026-12-25): hanya
            # scene terpilih (1-based di part ini), di-rebase berurutan
            # mulai 0 — turn narasi + cue SFX ikut digeser per scene
            # supaya audio/subtitle konteks tetap sinkron. Scene tidak
            # harus berurutan (mis. konteks [3, 7]). Output terpisah,
            # part penuh tetap bisa dirender seperti biasa.
            total = len(scenes)
            bad = [n for n in self.scene_sel if not 1 <= n <= total]
            if bad:
                raise SystemExit(
                    f"scene {bad} di luar {self.part} (ada {total} scene; "
                    f"daftar: --list-scenes {self.part})")
            sel_scenes, sel_turns, cursor = [], [], 0.0
            _abs_windows = []
            for pos, n in enumerate(self.scene_sel):
                sc = dict(scenes[n - 1])
                shift = cursor - sc["start"]
                _abs_windows.append((sc["start"], sc["end"], shift))
                sc["start"] += shift; sc["end"] += shift
                sc["characters"] = [dict(c) for c in sc.get("characters", [])]
                if pos == 0 and not self.exact_slice:
                    # Konteks berdiri sendiri: sprite scene pertama
                    # muncul bertahap (tidak tiba-tiba semua sudah ada).
                    # --exact-slice = potongan persis video final.
                    for c in sc["characters"]:
                        c["is_new"] = True
                sc["sfx_cues"] = [
                    {**cue, "start": cue["start"] + shift,
                     "end": cue["end"] + shift}
                    for cue in sc.get("sfx_cues", [])]
                # Music cue scene ikut digeser: kalau tidak, musik
                # bunyi di detik lama (waktu part) padahal video sudah
                # di-rebase ke 0 -> audio meleset di scene-jump.
                sc["music_cues"] = [
                    {**cue,
                     **({"start_at": float(cue["start_at"]) + shift}
                        if cue.get("start_at") is not None else {}),
                     **({"end_at": float(cue["end_at"]) + shift}
                        if cue.get("end_at") is not None else {})}
                    for cue in sc.get("music_cues", [])]
                for t in turns:
                    if scenes[n - 1]["start"] <= t["start"] < scenes[n - 1]["end"]:
                        sel_turns.append({**t, "start": t["start"] + shift,
                                          "end": t["end"] + shift})
                cursor = sc["end"]
                sel_scenes.append(sc)
            scenes, turns, dur = sel_scenes, sel_turns, cursor
            # Music cue level part (span seluruh part) -> rebase ke
            # window scene yang dirender; cue yang jatuh di luar
            # window dibuang (tidak ada gunanya, dan tidak boleh
            # berbunyi di detik part lama).
            _part_block = ((self.tl.get("parts") or {}).get(self.part) or {})
            _part_cues = _part_block.get("music_cues") or []
            if _part_cues:
                _rebased = []
                for cue in _part_cues:
                    _a = float(cue.get("start_at") or 0.0)
                    _b = cue.get("end_at")
                    _b = float(_b) if _b is not None else dur
                    for _abs_s, _abs_e, _sh in _abs_windows:
                        if _abs_s - 0.01 <= _a < _abs_e:
                            _rebased.append({**cue, "start_at": _a + _sh,
                                             "end_at": _b + _sh})
                            break
                _part_block["music_cues"] = _rebased
            print(f"render per konteks: {self.part} scene "
                  f"{self.scene_sel}"
                  f"{' (' + self.context_name + ')' if self.context_name else ''} "
                  f"durasi {dur:.1f}dtk, {len(turns)} turn", flush=True)
        if start:
            scenes = [s for s in scenes if s["end"] > start]
            turns = [t for t in turns if t["end"] > start]
            for s in scenes:
                s["start"] -= start; s["end"] -= start
                for c in s.get("characters", []):
                    if "enter" in c: c["enter"] -= start
                    if "exit" in c: c["exit"] -= start
                for cue in s.get("sfx_cues", []):
                    cue["start"] -= start; cue["end"] -= start
                for cue in s.get("music_cues", []):
                    # Potongan --start: musik ikut geser, tidak bunyi
                    # di detik lama.
                    if cue.get("start_at") is not None:
                        cue["start_at"] -= start
                    if cue.get("end_at") is not None:
                        cue["end_at"] -= start
            for cue in (((self.tl.get("parts") or {}).get(self.part) or {})
                        .get("music_cues") or []):
                if cue.get("start_at") is not None:
                    cue["start_at"] -= start
                if cue.get("end_at") is not None:
                    cue["end_at"] -= start
            for t in turns:
                t["start"] -= start; t["end"] -= start
            dur -= start
        if seconds:
            dur = min(dur, seconds)
        self.duration = dur
        self.scenes = []
        for s in scenes:
            if s["start"] >= dur:
                break
            s = dict(s)
            s["start"] = max(0.0, s["start"])
            s["end"] = min(s["end"], dur)
            if s["end"] > s["start"]:
                # cue di luar jendela render dibuang; loop yang mulai
                # sebelum jendela di-clamp (entry fade mulai ulang di
                # potongan uji, di render penuh tidak terjadi)
                s["sfx_cues"] = [
                    {**cue, "start": max(0.0, cue["start"]),
                     "end": min(dur, cue["end"])}
                    for cue in s.get("sfx_cues", [])
                    if cue["end"] > 0 and cue["start"] < dur]
                self.scenes.append(s)
        self.turns = [t for t in turns if t["start"] < dur and t["end"] > 0]
        for t in self.turns:
            t["start"] = max(0.0, t["start"]); t["end"] = min(t["end"], dur)

    def _prepare_slide_phases(self):
        """Fase slide kontinu antar-scene per sumbu (Arthur, 2026-12-25).

        Dulu tiap scene reset progress ke 0 dan arah timeline berganti
        tiap scene, sehingga cluster terrain di ujung kiri/kanan
        berganti mendadak di batas scene (terrain tiba-tiba muncul).
        Sekarang posisi crop akhir scene diteruskan persis ke scene
        berikutnya pada sumbu yang sama; arah hanya berbalik halus
        di ujung leg (pingpong/reuse/alter/illustration), di akhir
        single-slow, atau sesudah legacy mencapai ujung. Direction
        timeline hanya menentukan arah awal rangkaian/sumbu baru.
        Terrain memakai fase yang sama dengan travel parallax 0,5,
        jadi kecepatannya selalu setengah latar pada mode standar."""
        states = {}
        # Anchor fase di awal Context (Arthur, 2026-12-25 13:03):
        # Context = satu adegan utuh, leg slide mulai dari ujung leg
        # di Scene pertama Context supaya cluster terrain tepi aset
        # terlihat dan bergerak masuk/keluar natural selama leg.
        # Di dalam Context fase tetap kontinu antar-Scene; reset
        # hanya di batas Context yang memang ganti adegan/crossfade,
        # bukan reset mendadak di tengah Context.
        _context_starts = {
            c["scenes"][0] for c in getattr(self, "context_list", [])
            if c.get("part") == self.part and c.get("scenes")}
        for idx, sc in enumerate(self.scenes):
            _m = re.search(r"-S(\d+)$", str(sc.get("id", "")))
            _scene_no = int(_m.group(1)) if _m else None
            if _scene_no in _context_starts:
                states = {}
            scene_dur = max(0.01, sc["end"] - sc["start"])
            hb = self.trans_side(sc) if idx > 0 else 0.0
            ha = (self.trans_side(self.scenes[idx + 1])
                  if idx + 1 < len(self.scenes) else 0.0)
            bg = self.bg_travel(sc, scene_dur + hb + ha, idx)
            axis, mode = bg["axis"], bg["slide_mode"]
            if (sc.get("pan") or {}).get("ease") == "legacy":
                mode = "legacy"
            one_way = max(1.0, float(bg["travel"]))
            speed = max(0.1, float(bg["slide_speed_canvas"]))
            state = states.get(axis)
            if state is None:
                direction = bg["sign"]
                p_start = 0.0 if direction > 0 else 1.0
                leg_index, ramp_in = 0, True
            else:
                p_start, direction, leg_index, prev_mode, prev_speed = state
                ramp_in = (mode != prev_mode
                           or abs(speed - prev_speed) > 0.01 * max(speed, prev_speed))
            dist_edge = (1.0 - p_start) if direction > 0 else p_start
            single = mode == "single-slow"
            if single and dist_edge < 0.85:
                # Sisa leg pendek jangan direntangkan sepanjang Scene
                # (kecepatan bisa jatuh ke <10px/dtk dan gerak terrain
                # tidak kelihatan, mis. scene hutan).
                # Selesaikan sisa leg dengan speed stabil lalu
                # pingpong; single-slow penuh hanya bila Scene mulai
                # dekat ujung leg (awal Context/leg).
                single = False
                speed = self.slide_speed * self.ss * self.scale
            if single:
                # Satu leg direntangkan tepat sepanjang Scene:
                # latar dan terrain mulai leg bersamaan dan sampai
                # ujung leg bersamaan di akhir Scene (travel terrain
                # setengah latar, speed terrain setengah latar).
                # Di awal Context fase di ujung leg, jadi ini leg
                # penuh; di tengah Context leg sisa fase kontinu
                # diselesaikan tepat di akhir Scene, tanpa reset.
                dist_edge0 = (1.0 - p_start) if direction > 0 else p_start
                speed = (dist_edge0 * one_way
                         / max(scene_dur - self.slide_ease, 1.0))
            ramp_out_end = idx + 1 == len(self.scenes)
            if mode == "legacy":
                dist = min(1.0, dist_edge)
                p_end = min(1.0, max(0.0, p_start + direction * dist))
                direction_end = (-direction if dist >= dist_edge - 1e-9
                                 else direction)
                leg_index_end = leg_index + (1 if direction_end != direction else 0)
                first_leg_end = scene_dur if dist >= dist_edge - 1e-9 else None
                eff_speed = speed
            else:
                fwd_dur = scene_dur + ha
                legs = _slide_legs(
                    fwd_dur, one_way, speed, self.slide_ease,
                    "reuse" if mode == "reuse" else "pingpong",
                    self.slide_reuse_factor, p_start, direction,
                    ramp_in, ramp_out_end, leg_index, single,
                    scene_dur if single else None)
                p_end = slide_progress_value(
                    scene_dur, fwd_dur, one_way, speed, self.slide_ease,
                    "reuse" if mode == "reuse" else "pingpong",
                    self.slide_reuse_factor, p_start, direction,
                    ramp_in, ramp_out_end, leg_index, single,
                    scene_dur if single else None)
                direction_end, leg_index_end = direction, leg_index
                first_leg_end = None
                for leg in legs:
                    if leg[3] != 0:
                        direction_end = leg[3]
                    if leg[1] <= scene_dur + 1e-6 and leg[3] != 0:
                        # leg selesai di ujung sebelum/di akhir scene:
                        # arah berikutnya berbalik, indeks leg naik.
                        if abs(leg[2] + leg[3] * leg[5]
                               - (1.0 if leg[3] > 0 else 0.0)) < 1e-6:
                            direction_end = -leg[3]
                            leg_index_end += 1
                            if first_leg_end is None:
                                first_leg_end = leg[1]
                    if leg[0] < scene_dur < leg[1] and leg[3] != 0:
                        direction_end = leg[3]
                        break
                eff_speed = legs[0][4] if legs else speed
            sc["_slide_phase"] = {
                "axis": axis, "mode": mode, "p_start": p_start,
                "p_end": p_end, "direction": direction,
                "direction_end": direction_end,
                "leg_index": leg_index, "leg_index_end": leg_index_end,
                "one_way": one_way, "speed_canvas": eff_speed,
                "speed_ref": eff_speed / max(self.ss * self.scale, 1e-6),
                "ramp_in": ramp_in, "ramp_out_end": ramp_out_end,
                "single_leg": bool(single),
                "first_leg_end": first_leg_end,
                "hb": hb, "ha": ha, "scene_dur": scene_dur,
            }
            states[axis] = (p_end, direction_end, leg_index_end, mode, eff_speed)

    def _group_scenes(self):
        # production: segmen ~60 dtk (checkpoint resume granular di
        # spek rendah, overhead crossfade per batas tetap kecil)
        target = {"production": 60.0, "draft": 75.0}.get(self.mode, 26.0)
        groups, cur, dur = [], [], 0.0
        for sc in self.scenes:
            cur.append(sc); dur += sc["end"] - sc["start"]
            if dur >= target:
                groups.append(cur); cur, dur = [], 0.0
        if cur:
            if groups and dur < 25:
                groups[-1].extend(cur)
            else:
                groups.append(cur)
        return groups

    def trans_side(self, scene):
        """Handle crossfade per sisi untuk transisi MASUK ke scene ini.

        Default animasi biasa crossfade dari config, tanpa asap.
        Nilai lama fog/smoke di timeline dinormalisasi menjadi
        crossfade; hanya "cut" yang menjadi hard-cut hampir seketika.
        """
        tr = scene.get("transition", {})
        if tr == "cut" or (isinstance(tr, dict) and tr.get("type") == "cut"):
            return 0.05
        return self.transition_duration / 2

    def _validate(self):
        missing, warns = [], []
        def need(p, what):
            if p and not self.resolve(p).exists():
                missing.append(f"{what}: {p}")
        for i, sc in enumerate(self.scenes):
            need(sc.get("background"), f"scene {sc.get('id', i)} background")
            need(sc.get("background_alt"),
                 f"scene {sc.get('id', i)} background_alt")
            need(sc.get("illustration_alt"),
                 f"scene {sc.get('id', i)} illustration_alt")
            _sm = sc.get("slide_mode")
            if _sm and str(_sm).lower() not in SLIDE_MODES:
                missing.append(f"scene {sc.get('id', i)} slide_mode={_sm} "
                               f"tidak dikenal (pilih {SLIDE_MODES})")
            _ta = sc.get("terrain_animation")
            if _ta and str(_ta).strip().lower() not in TERRAIN_ANIMATIONS:
                missing.append(
                    f"scene {sc.get('id', i)} terrain_animation={_ta} "
                    f"tidak dikenal (pilih {TERRAIN_ANIMATIONS})")
            for c in sc.get("characters", []):
                for _k in ("enter_offset", "exit_offset"):
                    _v = c.get(_k)
                    if _v is not None and not (
                            -0.01 <= _v <= sc["end"] - sc["start"] + 0.01):
                        warns.append(
                            f"scene {sc.get('id', i)} sprite "
                            f"{Path(c['file']).name} {_k}={_v:.1f}dtk di luar "
                            f"scene {sc['end'] - sc['start']:.1f}dtk")
            for _lname, _lay in self.langit_layers(sc):
                need(_lay.get("file"),
                     f"scene {sc.get('id', i)} langit {_lname}")
                if _lay.get("gerak") not in (None, "slide"):
                    missing.append(f"scene {sc.get('id', i)} langit {_lname} "
                                   f"gerak={_lay.get('gerak')} (awan hanya slide, "
                                   f"tanpa morph; asap/kabut via overlay animasi)")
            for _b in self.benda_langit_list(sc):
                need(_b.get("file"), f"scene {sc.get('id', i)} benda_langit")
            for ov in sc.get("overlays", []):
                if isinstance(ov, dict) and ov.get("gerak") not in (
                        None, "overlay_animasi", "animasi"):
                    missing.append(f"scene {sc.get('id', i)} overlay "
                                   f"gerak={ov.get('gerak')} (asap/kabut harus "
                                   f"overlay animasi berubah bentuk)")
            ter = sc.get("terrain")
            for _lname, _lay in self.terrain_layers(sc):
                need(_lay.get("file"),
                     f"scene {sc.get('id', i)} terrain {_lname}")
            for ov in sc.get("overlays", []):
                need(ov.get("file") if isinstance(ov, dict) else ov,
                     f"scene {sc.get('id', i)} overlay")
            for cue in sc.get("sfx_cues", []):
                need(f"assets/sfx/{cue['file']}",
                     f"scene {sc.get('id', i)} sfx")
            chars = sc.get("characters", [])
            # Duplikasi tokoh sama: dua sprite identitas sama hanya
            # boleh bila rentang tampilnya tidak tumpang tindih
            # (mis. wujud asli keluar sebelum wujud halusinasi masuk)
            # atau scene menandai allow_duplicate_sprites (canon dua
            # wujud). Tumpang tindih = ditolak.
            if not sc.get("allow_duplicate_sprites"):
                _dur_sc = sc["end"] - sc["start"]
                for _a in range(len(chars)):
                    for _b in range(_a + 1, len(chars)):
                        _ca, _cb = chars[_a], chars[_b]
                        if (sprite_identity(_ca)
                                != sprite_identity(_cb)):
                            continue
                        _sa = _ca.get("enter_offset") or 0.0
                        _ea = (_ca.get("exit_offset")
                               if _ca.get("exit_offset") is not None
                               else _dur_sc)
                        _sb = _cb.get("enter_offset") or 0.0
                        _eb = (_cb.get("exit_offset")
                               if _cb.get("exit_offset") is not None
                               else _dur_sc)
                        if _sa < _eb - 0.01 and _sb < _ea - 0.01:
                            missing.append(
                                f"scene {sc.get('id', i)}: sprite "
                                f"identitas sama tumpang tindih "
                                f"{Path(_ca['file']).name} + "
                                f"{Path(_cb['file']).name} (satu tokoh "
                                f"hanya satu sprite visible; atur "
                                f"enter_turn/exit_turn bergantian)")
            _cap_err = sprite_capacity_error(chars)
            if _cap_err:
                missing.append(f"scene {sc.get('id', i)}: {_cap_err} (DITOLAK)")
            for c in chars:
                if c.get("cx") is not None and c.get("width"):
                    # ON-FRAME wajib termasuk margin aman, drift
                    # (maks 96px/2), glide masuk (117px ke tengah,
                    # skala 0,88), dan atas/bawah (Arthur, 2026-12-25)
                    _m = SPRITE_LAYOUT_MARGIN * self.fmt_w / 1920.0
                    _lo = c["cx"] - c["width"] / 2.0
                    _hi = c["cx"] + c["width"] / 2.0
                    if _lo < _m - 1 or _hi > self.fmt_w - _m + 1:
                        missing.append(
                            f"scene {sc.get('id', i)} sprite {c.get('file')} "
                            f"keluar area aman frame x {_lo:.0f}..{_hi:.0f} "
                            f"(margin {_m:.0f}px, DITOLAK)")
                    _drift_half = 48.0 * self.fmt_w / 1920.0
                    if (_lo - _drift_half < -1
                            or _hi + _drift_half > self.fmt_w + 1):
                        missing.append(
                            f"scene {sc.get('id', i)} sprite {c.get('file')} "
                            f"drift slide keluar frame (DITOLAK)")
                    _h = float(c.get("height") or 0)
                    if _h > 1080 - 32:
                        missing.append(
                            f"scene {sc.get('id', i)} sprite {c.get('file')} "
                            f"tinggi {_h:.0f}px keluar frame vertikal "
                            f"(DITOLAK)")
            if sc.get("type") == "illustration_full" and chars:
                missing.append(f"scene {sc.get('id', i)}: ilustrasi full ber-sprite (DITOLAK)")
            if not chars and not ter and sc.get("type") != "illustration_full":
                warns.append(f"scene {sc.get('id', i)}: latar tanpa sprite/terrain/ilustrasi "
                             f"(aturan latar tidak kosong)")
            for c in chars:
                need(c.get("file"), f"scene {sc.get('id', i)} sprite")
                _cap = c.get("max_height", SPRITE_MAX_H)
                if c.get("height", 0) > _cap:
                    warns.append(f"scene {sc.get('id', i)} sprite {c.get('file')} height "
                                 f"{c['height']} > {_cap}, di-clamp")
        # ilustrasi maks 1x dalam timeline yang dimuat
        from collections import Counter
        ills = Counter(sc["background"] for sc in self.scenes
                       if sc.get("type") == "illustration_full")
        for name, n in ills.items():
            if n > 1:
                missing.append(f"ilustrasi {name} tampil {n}x > maks 1x (DITOLAK)")
        for w in warns:
            print(f"PERINGATAN: {w}", flush=True)
        # Standar aset sprite+terrain (STANDAR-ASET.md). Semua
        # masalah dikumpulkan, THENAK satu kali supaya user tahu
        # seluruh yang harus diperbaiki dalam satu kali jalan.
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from validate_assets import validate_paths
        asset_paths = []
        for sc in self.scenes:
            for _lname, _lay in self.langit_layers(sc):
                asset_paths.append(self.resolve(_lay["file"]))
            asset_paths += [self.resolve(_b["file"])
                            for _b in self.benda_langit_list(sc)]
            for _lname, _lay in self.terrain_layers(sc):
                asset_paths.append(self.resolve(_lay["file"]))
            asset_paths += [self.resolve(c["file"])
                            for c in sc.get("characters", [])]
        _existing = [p for p in sorted(set(asset_paths))
                     if p is not None and Path(p).is_file()]
        bad = validate_paths(_existing)
        missing += [f"aset {p.name}: {'; '.join(f)}" for p, f in bad]
        if missing:
            raise SystemExit("Timeline/aset DITOLAK:\n  " + "\n  ".join(missing))

    # ---------- aset turunan (Pillow, cache) ----------
    def _cache_key(self, *parts):
        h = hashlib.sha256()
        for p in parts:
            h.update(str(p).encode()); h.update(b"|")
        return h.hexdigest()[:16]

    def _asset_stamp(self, path):
        """Sidik jari aset untuk cache turunan + checkpoint.

        Memuat size + mtime (detik) DAN sidik jari isi (8KB awal/
        akhir). Tanpa bagian isi, aset yang diekspor ulang dengan
        ukuran SAMA dalam sedikit yang sama menghasilkan cache
        turunan yang basi (sprite/terrain lama dipakai untuk aset
        baru) dan checkpoint yang dianggap masih valid.
        """
        st = path.stat()
        return (f"{path}:{st.st_size}:{int(st.st_mtime)}:"
                f"{content_fingerprint(path)}")

    def feathered_sprite(self, char):
        with _CACHE_CREATE_LOCK:
            return self._feathered_sprite_unlocked(char)

    def _feathered_sprite_unlocked(self, char):
        from PIL import Image, ImageFilter, ImageChops
        src = self.resolve(char["file"])
        h = int(min(char.get("height", 640), char.get("max_height", SPRITE_MAX_H)) / 1080.0 * self.CH)
        out = self.work / "cache" / f"sprite_{self._cache_key(self._asset_stamp(src), h)}.png"
        if out.exists() and _png_ok(out):
            return out
        if out.exists():
            print(f"cache PNG korup, regenerasi: {out}", flush=True)
            out.unlink()
        im = Image.open(src).convert("RGBA")
        bb = im.getchannel("A").getbbox()
        # atas tidak kepotong (ruang di atas), samping utuh, bawah rapat
        im = im.crop((max(0, bb[0] - 24), max(0, bb[1] - 60),
                      min(im.width, bb[2] + 24), min(im.height, bb[3] + 8)))
        w = max(2, int(im.width * h / im.height))
        im = im.resize((w, h), Image.LANCZOS)
        a = im.getchannel("A").filter(ImageFilter.GaussianBlur(max(1.0, 2.0 * self.ss)))
        fade = max(1, int(h * 0.12))                       # fade bawah 12%
        ramp = Image.new("L", (1, h), 255)
        for y in range(fade):
            ramp.putpixel((0, h - fade + y), int(255 * (1 - y / fade) ** 1.5))
        im.putalpha(ImageChops.multiply(a, ramp.resize((w, h))))
        _atomic_save_image(im, out)
        return out

    def smoke_sprite_clip(self, char, dur):
        with _CACHE_CREATE_LOCK:
            return self._smoke_sprite_clip_unlocked(char, dur)

    def _smoke_sprite_clip_unlocked(self, char, dur):
        """Klip PNG-sequence smoke-dissolve satu sprite (muncul slow).

        Adaptasi template scripts/sprite_transition_template.py
        (effect smoke-dissolve, smoke_scope sprite): alpha sprite
        terkikis noise + gradien bawah, tepi dissolve asap terang,
        puff asap lembut di-mask siluet alpha sprite dilatasi tipis
        (~20px @480p) + blur — asap HANYA di area sprite, bukan satu
        layar. Fade smootherstep + scale 0,88->1 di frame klip; glide
        posisi di overlay ffmpeg. Hilang = klip sama di-reverse.
        Klip dibuat setengah resolusi canvas (asap/dissolve lembut,
        ringan di spek rendah) lalu di-scale bilinear saat overlay.
        Cache per sprite+ukuran+durasi di work/cache, resume aman.
        Return (pattern_path, clip_w_canvas, clip_h_canvas, n_frames).
        """
        import math as _math
        import numpy as np
        from PIL import Image, ImageDraw, ImageFilter
        sp = self.feathered_sprite(char)
        base = _open_png_rgba(sp)
        bw, bh = base.size                      # ukuran di canvas
        k = 0.5                                 # klip setengah canvas
        w, h = max(2, int(bw * k)), max(2, int(bh * k))
        pad = max(8, int(0.09 * max(w, h)))
        cw, ch = w + 2 * pad, h + 2 * pad
        n = max(2, int(round(dur * FPS)))
        key = self._cache_key(self._asset_stamp(sp), bw, bh,
                              f"{dur:.2f}", "smoke-v1")
        clip_dir = self.work / "cache" / f"smoke_{key}"
        done = clip_dir / "done.json"
        if (done.exists()
                and len(list(clip_dir.glob("frame*.png"))) == n
                and _png_ok(clip_dir / "frame0000.png")
                and _png_ok(clip_dir / f"frame{n - 1:04d}.png")):
            return clip_dir / "frame%04d.png", cw / k, ch / k, n
        clip_dir.mkdir(parents=True, exist_ok=True)
        im0 = base.resize((w, h), Image.LANCZOS)
        # field dissolve: noise multi-oktaf + gradien bawah (template)
        rng = np.random.default_rng(7)
        acc = np.zeros((h, w), np.float32); amp = 1.0; tot = 0.0
        for cells in (6, 12, 24, 48):
            small = rng.random((max(2, cells * h // w), cells)).astype(np.float32)
            layer = Image.fromarray((small * 255).astype("uint8")).resize(
                (w, h), Image.BICUBIC)
            acc += np.asarray(layer, np.float32) / 255 * amp
            tot += amp; amp *= 0.55
        noise = acc / tot
        yy = np.linspace(1.0, 0.0, h, dtype=np.float32)[:, None]
        field = 0.62 * noise + 0.38 * yy
        # mask puff: siluet sprite dilatasi tipis + blur (fokus sprite)
        dil = max(3, int(41 * self.H / 480 * k)) | 1
        mask = im0.getchannel("A").filter(ImageFilter.MaxFilter(dil))
        mask = mask.filter(ImageFilter.GaussianBlur(max(2.0, 12 * k)))
        print(f"smoke-dissolve klip {Path(char['file']).name} "
              f"{dur:.1f}dtk {n} frame {cw}x{ch} (cache {clip_dir.name})",
              flush=True)
        for i in range(n):
            u = i / (n - 1)
            vis = u * u * u * (u * (u * 6 - 15) + 10)   # smootherstep
            scale = 0.88 + 0.12 * vis
            # dissolve: alpha terkikis field, tepi mencair cerah
            thr = (1.0 - vis) * 1.25 - 0.12
            keep = np.clip((field - thr) / 0.22, 0, 1)
            arr = np.asarray(im0).astype(np.float32)
            arr[..., 3] *= keep
            edge = (np.clip(1 - np.abs(field - thr) / 0.10, 0, 1)
                    * (arr[..., 3] > 4))
            arr[..., 0] = np.clip(arr[..., 0] + edge * 70, 0, 255)
            arr[..., 1] = np.clip(arr[..., 1] + edge * 62, 0, 255)
            arr[..., 2] = np.clip(arr[..., 2] + edge * 50, 0, 255)
            im = Image.fromarray(arr.astype("uint8"), "RGBA")
            if abs(scale - 1.0) > 0.001:
                im = im.resize((max(2, int(w * scale)),
                                max(2, int(h * scale))), Image.LANCZOS)
            alpha = min(1.0, vis * 1.6 + 0.25)
            if alpha < 0.999:
                im.putalpha(im.getchannel("A").point(
                    lambda v: int(v * alpha)))
            canvas = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            canvas.alpha_composite(
                im, (int(cw / 2 - im.width / 2), int(ch / 2 - im.height / 2)))
            # puff asap fokus area sprite (mask siluet, template)
            strength = _math.sin(_math.pi * min(1.0, max(0.0, vis)))
            if strength > 0.03:
                layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
                prng = np.random.default_rng(99)
                for j in range(52):
                    fx, fy = prng.random(), prng.random()
                    r = (10 + prng.random() * 34) * (0.7 + strength * 0.6) * k * 2
                    x = cw / 2 + (fx - 0.5) * w * 0.80 + _math.sin(vis * 5 + j) * 6 * k
                    y = ch / 2 + (fy - 0.5) * h * 0.92 - vis * ch * 0.07
                    a = int(110 * strength * (0.35 + prng.random() * 0.65))
                    patch = Image.new("RGBA", (int(r * 2.6), int(r * 1.5)),
                                      (0, 0, 0, 0))
                    mx, my = patch.width * 0.22, patch.height * 0.22
                    ImageDraw.Draw(patch).ellipse(
                        [mx, my, patch.width - mx, patch.height - my],
                        fill=(196, 184, 166, a))
                    patch = patch.filter(ImageFilter.GaussianBlur(r * 0.30))
                    layer.alpha_composite(
                        patch, (int(x - patch.width / 2),
                                int(y - patch.height / 2)))
                mask_full = Image.new("L", (cw, ch), 0)
                mask_full.paste(mask.resize(
                    (int(w * scale), int(h * scale)), Image.BILINEAR),
                    (int(cw / 2 - w * scale / 2), int(ch / 2 - h * scale / 2)))
                larr = np.asarray(layer).astype(np.float32)
                larr[..., 3] *= np.asarray(mask_full, np.float32) / 255.0
                canvas.alpha_composite(
                    Image.fromarray(larr.astype("uint8"), "RGBA"), (0, 0))
            _atomic_save_image(canvas, clip_dir / f"frame{i:04d}.png")
        _atomic_write_text(done, json.dumps({"frames": n, "dur": dur}))
        return clip_dir / "frame%04d.png", cw / k, ch / k, n

    def terrain_class(self, src, crop=None):
        """Klasifikasi terrain dari alpha tepi gambar (aturan Arthur 2026-12-21):
        alpha menyentuh tepi atas = menggantung (gorden), menyentuh tepi
        bawah = ground, keduanya = dikunci vertikal. Return dict fraksi
        alpha>10 di tiap tepi + flag hanging/ground."""
        cache = getattr(self, "_terrain_class_cache", None)
        if cache is None:
            cache = self._terrain_class_cache = {}
        key = f"{src}|{crop}"
        if key in cache:
            return cache[key]
        from PIL import Image
        import numpy as np
        with Image.open(src) as im:
            im = im.convert("RGBA")
            if crop:
                im = im.crop(tuple(crop))
            a = np.array(im.getchannel("A"))
        frac = {"top": float((a[0] > 10).mean()),
                "bottom": float((a[-1] > 10).mean()),
                "left": float((a[:, 0] > 10).mean()),
                "right": float((a[:, -1] > 10).mean())}
        cls = {**frac, "hanging": frac["top"] > 0.02,
               "ground": frac["bottom"] > 0.02}
        cls["kind"] = ("both" if cls["hanging"] and cls["ground"] else
                       "hanging" if cls["hanging"] else
                       "ground" if cls["ground"] else "free")
        cache[key] = cls
        return cls

    def terrain_merged(self, ter, tw):
        with _CACHE_CREATE_LOCK:
            return self._terrain_merged_unlocked(ter, tw)

    def _terrain_merged_unlocked(self, ter, tw):
        """Terrain + drop shadow ter-bake, lebar tw (canvas px).
        Return (path, canvas_w, canvas_h, rect) — rect=(x,y,w,h) posisi
        terrain asli di dalam canvas merged (shadow bisa menggesernya)."""
        from PIL import Image, ImageFilter
        import numpy as np
        src = self.resolve(ter["file"])
        sh = ter.get("shadow", {}) or {}
        op = float(sh.get("opacity", 0.45))
        blur = float(sh.get("blur", 16)) * self.ss * self.scale
        off = sh.get("offset", [24, 28])
        ox, oy = int(off[0] * self.ss * self.scale), int(off[1] * self.ss * self.scale)
        spread = float(sh.get("spread", 0)) * self.ss * self.scale
        feather = float(ter.get("feather", 2.0)) * self.ss * self.scale
        crop = ter.get("source_crop")
        iw, ih = (crop[2] - crop[0], crop[3] - crop[1]) if crop else img_size(src)
        th = max(2, int(ih * tw / iw))
        # Rect terrain asli di canvas merged WAJIB sama pada cache
        # miss dan cache hit. Bug lama: cache hit mengembalikan rect
        # tanpa pad shadow, sehingga crop bergeser turun/kiri sebesar
        # pad dan potongan pixel atas terrain terlihat di dalam frame
        # (Arthur, 2026-12-25). Hitung pad/pad_x sekali di sini.
        pad = int(math.ceil(spread + blur * 2)) if spread > 0 else 0
        pad_x = max(0, (self.CW - tw) // 2)
        rect = (pad_x + pad + max(-ox, 0), pad + max(-oy, 0), tw, th)
        darken = float(ter.get("darken", 1.0))
        blur_image = float(ter.get("blur_image", 0.0)) * self.ss * self.scale
        if ter.get("standard_terrain") and crop:
            # Terrain standar UTUH (Arthur, 2026-12-25): bagian atas
            # tidak boleh dipotong — objek gantung utuh demi efek
            # bayangan. source_crop hanya untuk terrain legacy.
            raise SystemExit(
                f"terrain standar {src.name} tidak boleh di-crop "
                f"(source_crop={crop}) — terrain harus utuh (DITOLAK)")
        key = self._cache_key("terrain-rect-v2", self._asset_stamp(src), tw, self.CW, op, round(blur, 1), ox, oy,
                              round(spread, 1),
                              round(feather, 1), ter.get("opacity", 1.0), crop,
                              darken, round(blur_image, 1),
                              json.dumps(ter.get("tone_match") or {}, sort_keys=True),
                              ter.get("offset_y_px", 0))
        out = self.work / "cache" / f"terrain_{key}.png"
        if out.exists() and _png_ok(out):
            return out, *img_size(out), rect
        if out.exists():
            print(f"cache terrain PNG korup, regenerasi: {out}",
                  flush=True)
            out.unlink()
        im = Image.open(src).convert("RGBA")
        if crop:
            im = im.crop(tuple(crop))
        im = im.resize((tw, th), Image.LANCZOS)
        tm = ter.get("tone_match") or {}
        if tm.get("target_rgb"):  # tone_match opsional dari timeline
            rgb = np.array(im).astype("float32")
            m = rgb[..., 3] > 32
            if m.any():
                mean = rgb[..., :3][m].mean(axis=0)
                shift = (np.array(tm["target_rgb"], "float32") - mean) * float(tm.get("strength", 0.65))
                rgb[..., :3] = np.clip(rgb[..., :3] + shift, 0, 255)
                im = Image.fromarray(rgb.astype("uint8"), "RGBA")
        if darken != 1.0:  # <1 lebih gelap, >1 diterangkan (Arthur: terrain Grey Fog terlalu gelap)
            rgb = np.array(im).astype("float32")
            rgb[..., :3] *= darken
            im = Image.fromarray(np.clip(rgb, 0, 255).astype("uint8"), "RGBA")
        if blur_image > 0:  # blur halus lapis belakang
            im = im.filter(ImageFilter.GaussianBlur(blur_image))
        a = im.getchannel("A")
        if feather > 0:
            a = a.filter(ImageFilter.GaussianBlur(feather))   # feather tepi terrain
        _off_y = float(ter.get("offset_y_px", 0) or 0) * self.CH / 1080.0
        if _off_y > 0 and ter.get("split_side"):
            # terrain split diturunkan: fade tepi atas agar garis potong
            # atas tidak terlihat melintang di frame
            _a = np.array(a).astype("float32")
            _fade = min(th, int(_off_y))
            if _fade > 0:
                _a[:_fade] *= (np.linspace(0.0, 1.0, _fade) ** 1.5)[:, None]
            a = Image.fromarray(np.clip(_a, 0, 255).astype("uint8"))
        top_op = float(ter.get("opacity", 1.0))
        if top_op < 1.0:
            a = a.point(lambda v: int(v * top_op))
        im.putalpha(a)
        # Shadow: siluet alpha di bawah terrain. Bila spread > 0, siluet
        # dilebarkan simetris (dilasi) lalu diblur dengan offset 0, jadi
        # shadow mengelilingi semua sisi objek (kiri/kanan/atas/bawah),
        # bukan hanya jatuh ke kanan-bawah seperti drop shadow offset.
        sa = (np.array(a).astype("float32") * op).astype("uint8")
        shadow_alpha = Image.new("L", (tw + 2 * pad, th + 2 * pad), 0)
        shadow_alpha.paste(Image.fromarray(sa), (pad, pad))
        if spread > 0:
            # Dilasi disk via scipy (jauh lebih cepat dari MaxFilter PIL
            # pada terrain supersample), simetris ke semua arah.
            r = int(round(spread))
            try:
                from scipy import ndimage
                yy, xx = np.ogrid[-r:r + 1, -r:r + 1]
                dilated = ndimage.grey_dilation(
                    np.array(shadow_alpha), footprint=(xx * xx + yy * yy <= r * r))
                shadow_alpha = Image.fromarray(dilated)
            except ImportError:
                # Tanpa scipy: dilasi PIL MaxFilter berulang (lebih lambat,
                # hasil shadow sama sesudah blur).
                for _ in range(max(1, r // 4)):
                    shadow_alpha = shadow_alpha.filter(
                        ImageFilter.MaxFilter(9))
        shadow_alpha = shadow_alpha.filter(ImageFilter.GaussianBlur(blur))
        shadow = Image.new("RGBA", shadow_alpha.size, (0, 0, 0, 0))
        shadow.putalpha(shadow_alpha)
        canvas = Image.new("RGBA", (max(tw, self.CW) + abs(ox) + 8 + 2 * pad,
                                    max(th, self.CH) + abs(oy) + 8 + 2 * pad),
                           (0, 0, 0, 0))
        canvas.alpha_composite(shadow, (pad_x + max(ox, 0), max(oy, 0)))
        canvas.alpha_composite(im, (pad_x + pad + max(-ox, 0),
                                    pad + max(-oy, 0)))
        _atomic_save_image(canvas, out)
        print(f"terrain+shadow {src.name} -> {canvas.size} op={op} blur={blur:.0f} "
              f"offset=({ox},{oy})", flush=True)
        return out, canvas.width, canvas.height, rect

    def bg_travel(self, sc, dur, scene_index=0):
        """Geometri geser latar satu scene (dipakai scene_filter + audit +
        signature checkpoint): axis/sign/travel crop-window latar."""
        CW, CH = self.CW, self.CH
        pan = dict(sc.get("pan", {}) or {})
        is_ill = sc.get("type") == "illustration_full"
        direction = pan.get("direction") or ("right" if scene_index % 2 == 0 else "left")
        zoom = pan.get("zoom", sc.get("zoom"))
        zoom_r = 1.0
        if zoom and len(zoom) == 2 and zoom[0] > 0 and zoom[1] / zoom[0] > 1.005:
            zoom_r = min(zoom[1] / zoom[0], 1.15)
        _bgfile = sc.get("background") or (self.langit_layer(sc) or {}).get("file")
        bw, bh = img_size(self.resolve(_bgfile)) if _bgfile else (BG_H_W, BG_H_H)
        s = max(CW * zoom_r / bw, CH * zoom_r / bh)
        SW, SH = even(bw * s), even(bh * s)
        win_w, win_h = even(CW * zoom_r), even(CH * zoom_r)
        excess_x, excess_y = max(0, SW - win_w), max(0, SH - win_h)
        axis = "y" if direction in ("up", "down") else "x"
        if axis == "x" and excess_x < 40 and excess_y > excess_x:
            axis = "y"; direction = "down" if direction == "right" else "up"
        if axis == "y" and excess_y < 40 and excess_x > excess_y:
            axis = "x"; direction = "right" if direction == "down" else "left"
        excess = excess_x if axis == "x" else excess_y
        _terrain = sc.get("terrain") or {}
        # Terrain standar satu lapis kini di "belakang" (di bawah
        # sprite), bukan "depan". Deteksi wajib membaca kedua layer;
        # bila hanya "depan", travel latar menyusut ke fraksi excess
        # dan crop terrain terkunci di gap transparan tengah aset
        # sehingga terrain praktis tidak terlihat (bug 2026-12-27).
        _tlayers = []
        if isinstance(_terrain, dict):
            for _lname in ("belakang", "depan"):
                _lay = _terrain.get(_lname)
                if isinstance(_lay, list):
                    _tlayers += [x for x in _lay if isinstance(x, dict)]
                elif isinstance(_lay, dict):
                    _tlayers.append(_lay)
        standard_horizontal = bool(
            axis == "x" and not is_ill
            and any(x.get("standard_horizontal") for x in _tlayers)
            and (bw, bh) == (BG_H_W, BG_H_H))
        standard_vertical = bool(
            axis == "y" and not is_ill
            and any(x.get("standard_terrain") for x in _tlayers)
            and (bw, bh) == (BG_V_W, BG_V_H))
        # Slide stabil (Arthur, 2026-12-25): travel = jarak SATU leg
        # penuh, kecepatan konstan config slide.speed_px_s @1080p
        # (override per scene slide_speed_px_s), progress-nya dari
        # slide_progress_expr — scene panjang balik arah (pingpong/
        # reuse) atau ganti alter/ilustrasi, tidak melambat/diam;
        # scene pendek berhenti di tengah leg dengan kecepatan sama,
        # mulai dari ujung supaya cluster terrain masuk frame.
        slide_mode = str(sc.get("slide_mode")
                         or self.slide_continuation).lower()
        if slide_mode not in SLIDE_MODES:
            slide_mode = "pingpong"
        speed_ref = float(sc.get("slide_speed_px_s")
                          or pan.get("speed_px_s")
                          or self.slide_speed)
        if "travel_px" in pan:
            travel = abs(float(pan["travel_px"])) * self.ss * zoom_r
        elif standard_horizontal or standard_vertical:
            # latar 3 frame travel penuh 3840px @FHD (vertikal
            # 2160px), terrain setengahnya lewat parallax 0,5.
            travel = excess
        else:
            # ilustrasi/aset non-standar: leg = fraksi kelebihan
            # seperti sebelumnya, kecepatan dibatasi supaya leg
            # tidak lebih cepat dari acuan 60 dtk (tidak osilasi
            # cepat saat pingpong di scene panjang).
            frac = float(pan.get("travel", BG_TRAVEL_FRAC))
            travel = frac * excess
            if not sc.get("slide_speed_px_s") and not pan.get("speed_px_s"):
                one_way_ref = travel / max(self.ss * self.scale * zoom_r, 1e-6)
                speed_ref = min(speed_ref, max(8.0, one_way_ref / 60.0))
        travel = min(travel, excess)
        if slide_mode == "single-slow" and not (
                sc.get("slide_speed_px_s") or pan.get("speed_px_s")):
            # satu leg penuh sepanjang scene: kecepatan tengah leg
            # konstan = travel/(durasi-ease)
            one_way_ref = travel / max(self.ss * self.scale * zoom_r, 1e-6)
            speed_ref = one_way_ref / max(dur - self.slide_ease, 1.0)
        if slide_mode == "legacy":
            # perilaku lama: travel menyusut agar rata-rata <= speed
            travel = min(travel, speed_ref * dur
                         * self.ss * self.scale * zoom_r)
        speed_canvas = speed_ref * self.ss * self.scale * zoom_r
        sign = 1 if direction in ("right", "down") else -1
        return {"direction": direction, "axis": axis, "sign": sign,
                "travel": travel, "travel_out": travel / zoom_r,
                "zoom_r": zoom_r, "SW": SW, "SH": SH,
                "win_w": win_w, "win_h": win_h,
                "excess_x": excess_x, "excess_y": excess_y,
                "excess": excess, "is_ill": is_ill,
                "standard_horizontal": standard_horizontal,
                "standard_vertical": standard_vertical,
                "slide_mode": slide_mode,
                "slide_speed_ref": speed_ref,
                "slide_speed_canvas": speed_canvas,
                "slide_ease": self.slide_ease,
                "slide_leg_seconds": (travel / speed_canvas + self.slide_ease
                                      if speed_canvas > 0 else dur)}

    def terrain1_derived_strip(self, lay):
        with _CACHE_CREATE_LOCK:
            return self._terrain1_derived_strip_unlocked(lay)

    def _terrain1_derived_strip_unlocked(self, lay):
        """Terrain1 turunan (Arthur 2026-12-22): crop strip atas/bawah
        dari terrain2, di-zoom, hanya sebagian kecil tepi frame.
        Aset asli tidak diedit; hasil cache PNG selebar CW*zoom dan
        setinggi <= strip_frac*CH, tepi dalam di-feather fade agar
        tidak kepotong melayang di tengah. Return (path, w, h)."""
        from PIL import Image, ImageFilter
        import numpy as np
        src = self.resolve(lay.get("derived_from") or lay["file"])
        edge = lay.get("edge", "bottom")
        zoom = float(lay.get("zoom", 1.6))
        strip_frac = min(0.18, max(0.06, float(lay.get("strip_frac", 0.14))))
        band_frac = min(0.35, max(0.10, float(lay.get("band_frac", 0.20))))
        tw = even(self.CW * max(1.15, zoom))
        cap_h = max(8, int(strip_frac * self.CH))
        key = self._cache_key(self._asset_stamp(src), edge, zoom,
                              strip_frac, band_frac, tw, cap_h)
        out = self.work / "cache" / f"terrain1turunan_{key}.png"
        if out.exists() and _png_ok(out):
            return out, *img_size(out)
        if out.exists():
            print(f"cache terrain1 PNG korup, regenerasi: {out}",
                  flush=True)
            out.unlink()
        im = Image.open(src).convert("RGBA")
        iw, ih = im.size
        band = max(8, int(ih * band_frac))
        im = im.crop((0, ih - band, iw, ih) if edge == "bottom"
                     else (0, 0, iw, band))
        th = max(2, int(im.height * tw / im.width))
        im = im.resize((tw, th), Image.LANCZOS)
        if th > cap_h:  # jaga strip kecil: ambil sisi tepi frame saja
            im = im.crop((0, th - cap_h, tw, th) if edge == "bottom"
                         else (0, 0, tw, cap_h))
            th = cap_h
        # feather tepi dalam: alpha fade ke 0 di sisi menghadap tengah
        a = np.array(im.getchannel("A")).astype("float32")
        fade = max(4, int(th * 0.55))
        ramp = np.ones(th, "float32")
        if edge == "bottom":      # dalam = atas strip
            ramp[:fade] = np.linspace(0.0, 1.0, fade) ** 1.5
        else:                     # dalam = bawah strip
            ramp[th - fade:] = np.linspace(1.0, 0.0, fade) ** 1.5
        a *= ramp[:, None]
        a *= float(lay.get("opacity", 0.96))
        im.putalpha(Image.fromarray(np.clip(a, 0, 255).astype("uint8")))
        _atomic_save_image(im, out)
        print(f"terrain1 turunan {src.name} edge={edge} zoom={zoom} "
              f"strip={tw}x{th} ({th/self.CH:.1%} tinggi frame)", flush=True)
        return out, tw, th

    def _terrain_follow_anchor(self, tpath, axis, frame_len, travel):
        with _CACHE_CREATE_LOCK:
            return self._terrain_follow_anchor_unlocked(
                tpath, axis, frame_len, travel)

    def _terrain_follow_anchor_unlocked(self, tpath, axis, frame_len,
                                        travel):
        """Anchor awal follow-background dari profil alpha terrain.

        Aset terrain standar punya cluster di kedua tepi file dan gap
        transparan tengah lebih lebar dari frame, jadi crop rect apa
        adanya (slide-appear) membuat terrain hilang di tengah leg.
        Follow memakai pola virtual kontinu [terrain][terrain mirror]
        pada sumbu slide: sambungan mirror membuat cluster tepi utuh,
        bukan potongan file melayang di frame. Anchor s0 dipilih yang
        memaksimalkan alpha terrain minimum yang terlihat selama fase
        e=0..1, lalu posisi crop virtual = s0 + travel*e persis fase
        latar. Jadi terrain bergerak saat latar bergerak, arah dan
        reversal sama, speed = travel terrain / travel latar (0,5).
        Return (s0, visible_min, visible_mean) fraksi alpha frame.
        """
        key = (str(tpath), axis, int(frame_len), round(float(travel), 1))
        cache = getattr(self, "_terrain_follow_cache", None)
        if cache is None:
            cache = self._terrain_follow_cache = {}
        if key in cache:
            return cache[key]
        import numpy as np
        try:
            im = _open_png_rgba(tpath)
            alpha = np.asarray(im.getchannel("A"),
                               dtype=np.float64) / 255.0
        except SystemExit:
            raise
        except Exception as e:
            raise SystemExit(
                f"PNG terrain cache korup/tidak terbaca: {tpath} ({e})")
        profile = alpha.sum(axis=0) if axis == "x" else alpha.sum(axis=1)
        length = len(profile)
        pattern = np.concatenate([profile, profile[::-1]])
        # prefix sum pola mirror untuk skor crop cepat
        prefix = np.concatenate([[0.0], np.cumsum(pattern)])
        frame_len = int(frame_len)
        travel = float(travel)
        max_s0 = max(0.0, 2.0 * length - frame_len - travel)
        # skor dinormalisasi ke luas frame canvas
        denom = max(1.0, float(self.CW * self.CH))
        best = None
        step = max(1.0, length / 512.0)
        candidates = np.arange(0.0, max_s0 + step, step)
        if len(candidates) == 0:
            candidates = np.array([0.0])
        phases = np.linspace(0.0, 1.0, 21)
        for s0 in candidates:
            starts = np.clip((s0 + travel * phases).astype(int),
                             0, 2 * length - frame_len)
            vals = (prefix[starts + frame_len] - prefix[starts]) / denom
            third = frame_len // 3
            center = (prefix[starts + 2 * third]
                      - prefix[starts + third]) / denom
            center_frac = float((center / np.maximum(vals, 1e-9)).mean())
            # Jangan maksimalkan alpha: anchor lama memilih cluster
            # paling dominan di tengah frame (pohon gelap menutupi
            # sprite). Target coverage terrain ~10% frame, minimum
            # tetap terlihat, massa alpha di sepertiga tengah dibatasi
            # supaya cluster tetap di tepi (aturan terrain Arthur).
            score = (2.0 * min(float(vals.min()), 0.06)
                     - 0.5 * abs(float(vals.mean()) - 0.10)
                     - 0.20 * max(0.0, center_frac - 0.25),
                     float(vals.min()), float(vals.mean()))
            if best is None or score > best[0]:
                best = (score, float(s0), float(vals.min()),
                        float(vals.mean()))
        result = (best[1], best[2], best[3])
        cache[key] = result
        return result

    def terrain_mirrored(self, plan):
        with _CACHE_CREATE_LOCK:
            return self._terrain_mirrored_unlocked(plan)

    def _terrain_mirrored_unlocked(self, plan):
        """Salinan mirror terrain merged pada sumbu slide (cache)."""
        src = Path(plan["path"])
        axis = plan["axis"]
        key = self._cache_key(self._asset_stamp(src), "terrain-mirror-v1",
                              axis)
        out = self.work / "cache" / f"terrain_mirror_{key}.png"
        if out.exists() and _png_ok(out):
            return out
        if out.exists():
            print(f"cache mirror PNG korup, regenerasi: {out}",
                  flush=True)
            out.unlink()
        from PIL import Image
        im = _open_png_rgba(src)
        im = im.transpose(Image.FLIP_LEFT_RIGHT if axis == "x"
                          else Image.FLIP_TOP_BOTTOM)
        _atomic_save_image(im, out)
        return out

    def terrain_plan(self, sc, dur, scene_index=0, layer=None):
        """Rencana geser terrain satu scene dengan CLAMP TEPI (Arthur
        2026-12-21). Return None bila scene tanpa terrain; selain itu dict
        berisi path merged, kelas terrain, tx/ty awal-akhir (canvas px,
        posisi crop-window di canvas merged), travel, dan legacy_* (geometri
        sebelum clamp, untuk audit + invalidasi checkpoint yang berubah).

        Aturan: tepi potong terrain selalu di luar frame.
        - hanging (alpha sentuh atas): crop ty >= rect_y, terrain tidak
          turun sampai potongan atasnya terlihat di dalam frame.
        - ground (alpha sentuh bawah): crop ty <= rect_y+rect_h-CH, terrain
          tidak naik sampai potongan bawahnya terlihat.
        - both: hanya geser di interval [rect_y, rect_y+rect_h-CH]
          tempat kedua tepi potong tetap di luar frame.
        Horizontal sama: tx di dalam [rect_x, rect_x+rect_w-CW]."""
        if layer is not None:
            ter = layer
        else:
            layers = self.terrain_layers(sc)
            if not layers:
                return None
            ter = layers[-1][1]  # default lapis depan (audit lama)
        CW, CH = self.CW, self.CH
        bg = self.bg_travel(sc, dur, scene_index)
        axis, sign = bg["axis"], bg["sign"]
        # KOMBINASI PERTAMA: terrain double di-pan parallax melintasi
        # kanvas mengikuti arah latar (belakang 0,9 / depan 1,8),
        # horizontal maupun vertikal sesuai dimensi terrain+arah latar.
        # Satu-satunya koreksi: clamp tepi potongan (di bawah).
        parallax = float(ter.get("parallax", 1.8))
        desired = (bg["travel_out"] * parallax if ter.get("standard_terrain")
                   else max(bg["travel_out"] * parallax, 5.0 * dur * self.ss))
        src = self.resolve(ter["file"])
        cls = self.terrain_class(src, ter.get("source_crop"))
        _crop = ter.get("source_crop")
        iw, ih = ((_crop[2]-_crop[0], _crop[3]-_crop[1])
                  if _crop else img_size(src))
        # skala: berbasis lebar/tinggi (terrain vertikal dipad
        # transparan di terrain_merged bila lebih sempit dari canvas)
        standard_v = bool(ter.get("standard_terrain") and axis == "y"
                          and ih > iw and bg.get("standard_vertical"))
        if standard_v:
            # Standar vertikal: aset 1984x2160 dipasang 1:1 terhadap
            # frame 1920x1080, margin kiri-kanan 32+32, tinggi tampil
            # 2 frame, travel 1080px, gap antar-objek >=1080px.
            tw = even(CW * iw / 1920.0)
        elif ter.get("standard_horizontal") and axis == "x" and iw >= ih:
            # Standar baru: aset 3840x1152 dipasang 1:1 terhadap frame
            # 1920x1080 (diskala hanya oleh supersample/output). Lebar
            # tampil = frame + travel terrain maks (1920), TIDAK
            # diperlebar lagi; seluruh lebar aset terpakai ujung ke
            # ujung, jarak antar-objek >=1920px (1 frame).
            tw = even(CW * iw / 1920.0)
            # = CW*3840/1920; tinggi tampil CH*1152/1080 (margin 36+36)
        else:
            tw_req = int(float(ter.get("scale", 1.5)) *
                         (CH * iw / ih if ih > iw else CW))
            tw_for_h = int(math.ceil(CH * iw / ih))
            if ter.get("split_side"):
                tw = even(tw_req)
            else:
                tw = even(max(tw_req, tw_for_h,
                              CW + abs(desired) + 16 if axis == "x" and iw >= ih else 0))
        tpath, tw_full, th_full, rect = self.terrain_merged(ter, tw)
        rx, ry, rw, rh = rect
        excess_x = max(0, rw - CW)
        excess_y = rh - CH
        anchor_y = float(ter.get("anchor_y", 0.5))
        # standar horizontal: margin vertikal simetris dari rect terrain
        # (1152-1080)/2=36, bukan dari canvas merged+shadow
        ty_anchor = (ry + max(0, rh - CH) / 2.0
                     if ter.get("standard_terrain")
                     else ry + anchor_y * max(0, th_full - CH))
        # interval ty yang diizinkan clamp tepi + validitas crop
        if ter.get("standard_terrain"):
            # Frame wajib tetap di dalam rect terrain asli pada kedua
            # sumbu, apa pun kelas alpha-nya: potongan atas/bawah
            # tidak boleh masuk frame (Arthur, 2026-12-25).
            lo_y, hi_y = float(ry), float(ry + excess_y)
        else:
            lo_y = max(0.0, float(ry) if cls["hanging"] else 0.0)
            hi_y = min(float(th_full - CH),
                       float(ry + excess_y) if cls["ground"] else float(th_full - CH))
        if hi_y < lo_y:      # terrain lebih pendek dari frame: kunci tengah
            lo_y = hi_y = max(0.0, (th_full - CH) / 2.0)
        if axis == "x":
            travel_x = min(desired, excess_x)
            # Range crop kontinu mengikuti fase slide global: p=0 di
            # tx_lo, p=1 di tx_hi. Travel < excess di-center (atau
            # anchor eksplisit), bukan reset ke ujung tiap scene.
            anchor_x = ter.get("anchor_x")
            if anchor_x is None:
                anchor_x = {"kiri": 0.0, "kanan": 1.0}.get(
                    ter.get("split_side"), 0.5)
            anchor_x = min(1.0, max(0.0, float(anchor_x)))
            tx_lo = rx + anchor_x * max(0.0, excess_x - travel_x)
            tx_hi = tx_lo + travel_x
            tx_start, tx_end = tx_lo, tx_hi
            travel_y = 0.0
            ty_start = ty_end = min(max(ty_anchor, lo_y), hi_y)
            ty_lo = ty_hi = ty_start
        else:
            travel_x = 0.0
            tx_lo = tx_hi = rx + excess_x / 2.0
            tx_start = tx_end = tx_lo
            # termasuk both: geser hanya di interval aman clamp
            travel_y = min(desired, max(0.0, hi_y - lo_y))
            ty_lo = lo_y + max(0.0, (hi_y - lo_y - travel_y) / 2.0)
            ty_hi = ty_lo + travel_y
            ty_start, ty_end = ty_lo, ty_hi
        # TERRAIN UTUH + tepi potongan tidak masuk frame (Arthur,
        # 2026-12-25): bagian atas terrain tidak pernah di-crop di
        # terrain_merged (objek gantung utuh demi efek bayangan);
        # crop-window slide wajib tetap di dalam rect terrain asli
        # pada kedua ujung slide, sehingga kaki/titik gantung dan
        # tepi potongan file selalu di luar frame. Pelanggaran =
        # ditolak, bukan dirender.
        if ter.get("standard_terrain"):
            for _tx in (tx_start, tx_end):
                if not (rx - 0.5 <= _tx <= rx + excess_x + 0.5):
                    raise SystemExit(
                        f"terrain {Path(ter['file']).name} tepi potongan "
                        f"samping masuk frame tx={_tx:.0f} di luar "
                        f"[{rx:.0f},{rx + excess_x:.0f}] (DITOLAK)")
            for _ty in (ty_start, ty_end):
                if not (ry - 0.5 <= _ty <= ry + excess_y + 0.5):
                    raise SystemExit(
                        f"terrain {Path(ter['file']).name} tepi potongan "
                        f"atas/bawah masuk frame ty={_ty:.0f} di luar "
                        f"[{ry:.0f},{ry + excess_y:.0f}] — objek gantung/"
                        f"kaki terrain tampil di frame (DITOLAK)")
        if ter.get("standard_terrain"):
            # Semua pixel terrain yang tampil on-frame + terrain lebih
            # lambat dari latar (Arthur, 2026-12-25). Crop-window di
            # kedua ujung fase wajib di dalam rect terrain asli; tepi
            # potongan atas/bawah/kiri/kanan hanya boleh tepat di
            # batas frame atau di luar frame, tidak melayang di dalam.
            if parallax >= 1.0:
                raise SystemExit(
                    f"terrain {Path(ter['file']).name} parallax={parallax} "
                    f">=1 — terrain harus lebih lambat dari latar (DITOLAK)")
            _travel_ter = travel_x if axis == "x" else travel_y
            _travel_bg = max(1.0, bg["travel_out"])
            if _travel_ter >= _travel_bg:
                raise SystemExit(
                    f"terrain {Path(ter['file']).name} travel "
                    f"{_travel_ter:.0f}px >= latar {_travel_bg:.0f}px — "
                    f"terrain harus lebih lambat dari latar (DITOLAK)")
            if not (rx - 0.5 <= tx_lo and tx_hi <= rx + excess_x + 0.5
                    and ry - 0.5 <= ty_lo and ty_hi <= ry + excess_y + 0.5):
                raise SystemExit(
                    f"terrain {Path(ter['file']).name} crop keluar rect "
                    f"terrain tx=[{tx_lo:.0f},{tx_hi:.0f}] "
                    f"ty=[{ty_lo:.0f},{ty_hi:.0f}] rect=({rx:.0f},{ry:.0f},"
                    f"{rw:.0f},{rh:.0f}) frame={CW}x{CH} (DITOLAK)")
        # geometri lama (sebelum clamp) untuk audit/invalidasi checkpoint:
        # tw lama selalu diperlebar sebesar travel yang diinginkan, juga
        # untuk pan vertikal (terrain ikut membesar), dan ty vertikal lama
        # bisa keluar interval aman sehingga tepi potong terlihat di frame.
        legacy_tw = even(max(tw_req if "tw_req" in locals() else tw, CW + abs(desired) + 16))
        legacy_rh = max(2, int(ih * legacy_tw / iw))
        legacy_th_full = legacy_rh + (th_full - rh)
        legacy_excess_x = max(0, legacy_tw - CW)
        legacy_travel = min(desired, legacy_excess_x)
        if axis == "x":
            legacy_tx = ((legacy_excess_x - sign * legacy_travel) / 2.0,
                         (legacy_excess_x + sign * legacy_travel) / 2.0)
            legacy_ty = (min(max(anchor_y * max(0, legacy_th_full - CH), 0.0),
                             max(0, legacy_th_full - CH)),) * 2
        else:
            legacy_tx = (legacy_excess_x / 2.0,) * 2
            ls = max(0.0, (legacy_th_full - CH - abs(legacy_travel)) / 2.0)
            legacy_ty = (ls, ls + sign * legacy_travel)
        animation = terrain_animation_mode(
            sc, getattr(self, "terrain_animation", "reference"))
        if animation not in TERRAIN_ANIMATIONS:
            raise SystemExit(
                f"terrain_animation tidak dikenal: {animation} "
                f"(pilih {TERRAIN_ANIMATIONS})")
        follow_offset = follow_visible_min = follow_visible_mean = None
        if animation == "follow-background":
            _frame_len = CW if axis == "x" else CH
            _travel = travel_x if axis == "x" else travel_y
            try:
                follow_offset, follow_visible_min, \
                    follow_visible_mean = self._terrain_follow_anchor(
                        tpath, axis, _frame_len, _travel)
            except SystemExit:
                # Cache lama setengah tertulis dari crash jobs paralel:
                # hapus cache terrain itu, regenerasi sekali, coba lagi.
                if not _png_ok(tpath):
                    print(f"cache terrain korup, regenerasi sekali: "
                          f"{tpath}", flush=True)
                    try:
                        Path(tpath).unlink()
                    except FileNotFoundError:
                        pass
                    self._terrain_follow_cache = {}
                    tpath, tw_full, th_full, rect = \
                        self.terrain_merged(ter, tw)
                    follow_offset, follow_visible_min, \
                        follow_visible_mean = \
                        self._terrain_follow_anchor(
                            tpath, axis, _frame_len, _travel)
                else:
                    raise
            _length = tw_full if axis == "x" else th_full
            if not (0.0 <= follow_offset
                    and follow_offset + _travel + _frame_len
                    <= 2.0 * _length + 0.5):
                raise SystemExit(
                    f"terrain {Path(ter['file']).name} follow-background "
                    f"anchor={follow_offset:.0f} keluar pola mirror "
                    f"panjang={2.0 * _length:.0f} (DITOLAK)")
        differs = (abs(tx_start - legacy_tx[0]) > 0.5 or
                   abs(tx_end - legacy_tx[1]) > 0.5 or
                   abs(ty_start - legacy_ty[0]) > 0.5 or
                   abs(ty_end - legacy_ty[1]) > 0.5)
        return {"ter": ter, "path": tpath, "tw_full": tw_full,
                "th_full": th_full, "rect": rect, "cls": cls,
                "axis": axis, "sign": sign, "parallax": parallax,
                "desired": desired, "tw": tw,
                "tx": (tx_start, tx_end), "ty": (ty_start, ty_end),
                "tx_range": (tx_lo, tx_hi), "ty_range": (ty_lo, ty_hi),
                "travel_x": travel_x, "travel_y": travel_y,
                "legacy_tx": legacy_tx, "legacy_ty": legacy_ty,
                "legacy_travel": legacy_travel, "legacy_tw": legacy_tw,
                "legacy_rect": (0, 0, legacy_tw, legacy_rh),
                "animation": animation,
                "follow_offset": follow_offset,
                "follow_visible_min": follow_visible_min,
                "follow_visible_mean": follow_visible_mean,
                "differs": differs, "bg": bg}

    def overlay_cached(self, ov):
        with _CACHE_CREATE_LOCK:
            return self._overlay_cached_unlocked(ov)

    def _overlay_cached_unlocked(self, ov):
        """Overlay alpha WebM dipakai dari sumber resolusi penuh.

        Cache setengah resolusi + CRF30 lama menghapus garis hujan tipis:
        frame final terlihat tanpa overlay walau opacity 0,9. Sumber
        1920x1080 langsung di-scale lanczos ke output di filter ambient
        supaya streak/alpha halus tetap terlihat di atas sprite.
        """
        return self.resolve(ov["file"])

    def _lighting_floor(self, grade, sprite=False):
        """Clamp grade ke lighting floor config (Arthur, 2026-12-25:
        lighting tidak terlalu gelap). brightness tidak boleh di
        bawah floor, saturasi tidak di bawah floor, scene gelap
        (brightness floor tercapai / weather malam) gamma minimal
        gamma_floor supaya detail bayangan tetap terbaca."""
        if not grade:
            return grade
        light = getattr(self, "lighting", {}) or {}
        floor_b = light.get("sprite_min_brightness" if sprite
                            else "min_brightness", -0.06)
        floor_s = light.get("saturation_floor", 0.72)
        gamma_floor = light.get("gamma_floor", 1.08)
        # Ceiling anti-silau (Arthur 2026-12-27): preset siang/
        # cahaya suci lama brightness 0,14-0,15 + gamma 1,15-1,18
        # menumpuk dengan sky/sun/glare. Batas lembut scene1 yang
        # disetujui Arthur: brightness 0,08, gamma 1,10.
        max_b = float(light.get("max_brightness", 0.08))
        max_g = float(light.get("max_gamma", 1.10))
        max_s = float(light.get("max_saturation", 1.15))
        dark = [False]
        def _clamp(m):
            key, val = m.group(1), float(m.group(2))
            if key == "brightness" and val < floor_b:
                dark[0] = True
                return f"brightness={floor_b:.3f}"
            if key == "brightness" and val < 0:
                dark[0] = True
            if key == "brightness" and val > max_b:
                return f"brightness={max_b:.3f}"
            if key == "saturation" and val < floor_s:
                return f"saturation={floor_s:.3f}"
            if key == "saturation" and val > max_s:
                return f"saturation={max_s:.3f}"
            if key == "gamma" and val > max_g:
                return f"gamma={max_g:.3f}"
            return m.group(0)
        grade = re.sub(r"(brightness|saturation|gamma)=(-?[0-9.]+)",
                       _clamp, grade)
        if dark[0] and not sprite:
            m = re.search(r"gamma=([0-9.]+)", grade)
            if m and float(m.group(1)) < gamma_floor:
                grade = grade.replace(m.group(0), f"gamma={gamma_floor:.3f}")
            elif not m:
                grade = grade.replace(
                    "eq=", f"eq=gamma={gamma_floor:.3f}:", 1)
        return grade

    def weather_grade(self, sc):
        """Grade eksplisit timeline (environment/sky preset), di-clamp
        lighting floor. Indoor tanpa grade eksplisit memakai lift
        generik config lighting."""
        if sc.get("type") == "illustration_full":
            return None, None
        grade = sc.get("grade")
        sprite_grade = sc.get("sprite_grade")
        if sc.get("indoor") and not grade:
            light = getattr(self, "lighting", {}) or {}
            return (f"eq=brightness={light.get('indoor_brightness', 0.03):.3f}"
                    f":gamma={light.get('indoor_gamma', 1.06):.3f}"
                    f":saturation=1.05",
                    self._lighting_floor(sprite_grade, sprite=True))
        return (self._lighting_floor(grade),
                self._lighting_floor(sprite_grade, sprite=True))

    def sky_base_png(self, meta):
        with _CACHE_CREATE_LOCK:
            return self._sky_base_png_unlocked(meta)

    def _sky_base_png_unlocked(self, meta):
        from PIL import Image
        import numpy as np
        top = tuple(meta.get("base_top") or (40, 50, 80))
        bot = tuple(meta.get("base_bottom") or (110, 125, 150))
        out = self.work / "cache" / f"skybase_{self._cache_key(top, bot, self.CW, self.CH)}.png"
        if out.exists() and _png_ok(out):
            return out
        if out.exists():
            out.unlink()
        t = np.linspace(0, 1, self.CH, dtype=np.float32)[:, None, None]
        arr = (np.array(top, np.float32)[None, None, :] * (1 - t) +
               np.array(bot, np.float32)[None, None, :] * t)
        arr = np.repeat(arr, self.CW, axis=1)
        _atomic_save_image(Image.fromarray(
            np.dstack([arr, np.full((self.CH, self.CW), 255, np.float32)])
            .astype(np.uint8), "RGBA"), out)
        return out

    def sky_fade_mask(self, fade_px):
        with _CACHE_CREATE_LOCK:
            return self._sky_fade_mask_unlocked(fade_px)

    def _sky_fade_mask_unlocked(self, fade_px):
        from PIL import Image
        import numpy as np
        fade = max(8, int(fade_px))
        out = self.work / "cache" / f"skyfade_{self._cache_key(fade, self.CW, self.CH)}.png"
        if out.exists() and _png_ok(out):
            return out
        if out.exists():
            out.unlink()
        y = np.arange(self.CH, dtype=np.float32)
        a = np.clip(y / fade, 0, 1)
        a = a * a * (3 - 2 * a) * 255
        _atomic_save_image(Image.fromarray(
            np.repeat(a[:, None], self.CW, axis=1).astype(np.uint8),
            "L"), out)
        return out

    def label_png(self):
        with _CACHE_CREATE_LOCK:
            return self._label_png_unlocked()

    def _label_png_unlocked(self):
        from PIL import Image, ImageDraw, ImageFont
        out = self.work / "cache" / f"label_{self._cache_key(self.label, self.W)}.png"
        if out.exists() and _png_ok(out):
            return out
        if out.exists():
            out.unlink()
        k = self.W / 1920.0                  # label skala ikut lebar output (320p)
        im = Image.new("RGBA", (self.W, max(28, int(96 * k))), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                                      max(11, int(34 * k)))
        except Exception:
            font = ImageFont.load_default()
        tw = d.textlength(self.label, font=font)
        d.rounded_rectangle([28 * k, 20 * k, 28 * k + tw + 44 * k, 76 * k],
                            radius=max(3, int(12 * k)), fill=(0, 0, 0, 150))
        d.text((50 * k, 30 * k), self.label, font=font, fill=(255, 215, 130, 255))
        _atomic_save_image(im, out)
        return out

    def scene_title_png(self, text):
        with _CACHE_CREATE_LOCK:
            return self._scene_title_png_unlocked(text)

    def _scene_title_png_unlocked(self, text):
        """Title label per scene (Arthur 2026-12-22: supaya mudah koreksi).
        Bar gelap + teks emas di bawah label global, skala ikut lebar output."""
        from PIL import Image, ImageDraw, ImageFont
        out = self.work / "cache" / f"scenetitle_{self._cache_key(text, self.W)}.png"
        if out.exists() and _png_ok(out):
            return out
        if out.exists():
            out.unlink()
        k = self.W / 1920.0
        im = Image.new("RGBA", (self.W, max(30, int(104 * k))), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                                      max(13, int(44 * k)))
        except Exception:
            font = ImageFont.load_default()
        tw = d.textlength(text, font=font)
        d.rounded_rectangle([28 * k, 16 * k, 28 * k + tw + 48 * k, 88 * k],
                            radius=max(3, int(12 * k)), fill=(0, 0, 0, 170))
        d.text((52 * k, 28 * k), text, font=font, fill=(255, 226, 150, 255))
        _atomic_save_image(im, out)
        return out

    def efek_cahaya_clip(self, efek):
        with _CACHE_CREATE_LOCK:
            return self._efek_cahaya_clip_unlocked(efek)

    def _efek_cahaya_clip_unlocked(self, efek):
        """Clip loop overlay cahaya ANIMASI (glow berdenyut / sinar
        berputar / flicker) 720x720 alpha webm, cache. Cahaya normalnya
        gerak (Arthur 2026-12-21): bukan sprite glow statis."""
        tipe = str(efek.get("tipe", "glow"))
        warna = tuple(int(x) for x in efek.get("warna", [255, 220, 150])[:3])
        periode = max(1.0, float(efek.get("periode", 4.0)))
        key = self._cache_key("efekcahaya", tipe, warna, round(periode, 2))
        out = self.work / "cache" / f"efekcahaya_{key}.webm"
        if out.exists() and probe_dur(out) > 0.5:
            return out
        if out.exists():
            out.unlink()
        import numpy as np
        S, fps = 720, FPS
        frames = int(round(periode * fps))
        yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
        cx = cy = S / 2
        d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / (S / 2)
        ang = np.arctan2(yy - cy, xx - cx)
        radial = np.exp(-(d ** 2) * 3.2) * np.clip(1 - d, 0, 1) ** 0.7
        rng = np.random.default_rng(42)
        flick = rng.uniform(0.72, 1.0, frames)
        flick = np.convolve(np.r_[flick[-3:], flick, flick[:3]],
                            np.ones(5) / 5, mode="valid")[:frames]
        raw = bytearray()
        for i in range(frames):
            ph = 2 * np.pi * i / frames
            if tipe == "sinar" or tipe == "suci":
                rays = (np.sin(ang * 12 + ph) * .5 + .5) ** 3
                a = radial * (.35 + .65 * rays) * (.8 + .2 * np.sin(ph * 2))
                if tipe == "suci":
                    a = np.maximum(a, radial * .55 * (.85 + .15 * np.sin(ph)))
            elif tipe == "flicker":
                a = radial * flick[i] * (1 + .08 * np.sin(ang * 3 + ph * 3))
            else:  # glow berdenyut + napas halus tidak simetris
                a = radial * (.78 + .22 * np.sin(ph)) \
                    * (1 + .07 * np.sin(ang * 2 - ph))
            rgb = np.array(warna, np.float32)[None, None, :] \
                * np.ones((S, S, 1), np.float32)
            frame = np.dstack([rgb, np.clip(a, 0, 1) * 255]).astype(np.uint8)
            frame[a < .004] = 0
            raw += frame.tobytes()
        tmp = out.with_name(f".{out.name}.{os.getpid()}."
                            f"{threading.get_ident()}."
                            f"{uuid.uuid4().hex}.tmp.webm")
        cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo",
               "-pix_fmt", "rgba", "-s", f"{S}x{S}", "-r", str(fps),
               "-i", "-", "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p",
               "-b:v", "0", "-crf", "28", "-an", str(tmp)]
        proc = subprocess.run(cmd, input=bytes(raw), capture_output=True)
        if proc.returncode != 0:
            try:
                tmp.unlink()
            except FileNotFoundError:
                pass
            raise SystemExit("efek_cahaya clip gagal: "
                             + proc.stderr.decode()[-1000:])
        os.replace(tmp, out)
        return out

    # ---------- filter scene ----------
    def scene_filter(self, sc, idx, inputs, filters, hb, ha, scene_index):
        """Tambah input+filter satu scene; kembalikan (label, durasi render)."""
        CW, CH = self.CW, self.CH
        dur = sc["end"] - sc["start"] + hb + ha
        is_ill = sc.get("type") == "illustration_full"
        pan = dict(sc.get("pan", {}) or {})
        bg = self.bg_travel(sc, dur, scene_index)
        direction, axis, sign = bg["direction"], bg["axis"], bg["sign"]
        SW, SH, win_w, win_h = bg["SW"], bg["SH"], bg["win_w"], bg["win_h"]
        excess_x, excess_y, excess = bg["excess_x"], bg["excess_y"], bg["excess"]
        travel, zoom_r = bg["travel"], bg["zoom_r"]
        # Progress slide kecepatan stabil + fase kontinu antar-scene
        # (Arthur, 2026-12-25): posisi akhir scene sebelumnya adalah
        # posisi awal scene ini pada sumbu yang sama. Terrain memakai
        # fase yang sama dengan travel parallax 0,5, jadi masuk/
        # bergerak kontinu dan selalu setengah kecepatan latar.
        _slide_mode = bg.get("slide_mode", "pingpong")
        _alt_path = None
        if _slide_mode == "alter":
            _alt_path = sc.get("background_alt")
        elif _slide_mode == "illustration":
            _alt_path = sc.get("illustration_alt") or sc.get("background_alt")
        if _slide_mode in ("alter", "illustration") and not _alt_path:
            print(f"scene {sc.get('id', idx)} slide_mode={_slide_mode} "
                  f"tanpa file alt — fallback pingpong", flush=True)
            _slide_mode = "pingpong"
        _phase = sc.get("_slide_phase") or {}
        _p_start = float(_phase.get("p_start", 0.0 if sign > 0 else 1.0))
        _p_end = float(_phase.get("p_end", _p_start))
        sign = int(_phase.get("direction", sign))
        direction = (("right" if sign > 0 else "left") if axis == "x"
                     else ("down" if sign > 0 else "up"))
        _scene_dur = max(0.01, sc["end"] - sc["start"])
        if pan.get("ease") == "legacy" or _slide_mode == "legacy":
            _dist_edge = (1.0 - _p_start) if sign > 0 else _p_start
            _dist = min(1.0, _dist_edge)
            _u = f"clip((t-{hb:.3f})/{_scene_dur:.4f},0,1)"
            slide_e = f"clip({_p_start:.6f}+{sign * _dist:.6f}*{smoother_expr(_u)},0,1)"
            _t_switch = hb + _scene_dur
        else:
            slide_e = slide_progress_expr(
                _scene_dur + ha, max(travel, 1.0),
                float(_phase.get("speed_canvas", bg["slide_speed_canvas"])),
                bg["slide_ease"],
                "reuse" if _slide_mode == "reuse" else "pingpong",
                self.slide_reuse_factor, t0=hb,
                start_frac=_p_start, start_direction=sign,
                ramp_in=bool(_phase.get("ramp_in", True)),
                ramp_out_end=bool(_phase.get("ramp_out_end", False)),
                leg_index0=int(_phase.get("leg_index", 0)),
                single_leg=bool(_phase.get("single_leg")),
                single_leg_seconds=(_scene_dur
                                    if _phase.get("single_leg")
                                    else None))
            _fle = _phase.get("first_leg_end")
            _t_switch = hb + float(_fle) if _fle is not None else None
        _visual = {"right": "left", "left": "right",
                   "down": "up", "up": "down"}[direction]
        print(f"scene {sc.get('id', idx)} slide {_slide_mode} "
              f"kecepatan={float(_phase.get('speed_ref', bg['slide_speed_ref'])):.0f}px/dtk@1080p "
              f"fase={_p_start:.3f}->{_p_end:.3f} crop-pan={direction} "
              f"isi-geser={_visual} "
              f"leg={bg['slide_leg_seconds']:.1f}dtk durasi={dur:.1f}dtk"
              + (f" alt={Path(_alt_path).name} di t={_t_switch:.1f}dtk"
                 if _alt_path and _t_switch is not None else ""),
              flush=True)
        cur = None
        # --- urutan lapis baru: langit sprite belakang -> depan ->
        #     latar panjang -> terrain belakang -> sprite -> terrain
        #     depan -> overlay weather (Arthur 2026-12-21) ---
        _lang_layers = self.langit_layers(sc)
        _benda = self.benda_langit_list(sc)
        _efek = self.efek_cahaya_list(sc, _benda)
        if _lang_layers or _benda or _efek or not sc.get("background"):
            # alas gradasi weather di belakang sprite langit transparan
            _meta = _lang_layers[0][1] if _lang_layers else {}
            base_png = self.sky_base_png(_meta)
            bi = len([i for i in inputs if i == "-i"])
            inputs += ["-i", str(base_png)]
            filters.append(f"[{bi}:v]loop=loop=-1:size=1:start=0,fps={FPS},"
                           f"format=rgba[skybase{idx}]")
            cur = f"skybase{idx}"
        # --- efek cahaya ANIMASI (glow/sinar/flicker berdenyut) di
        #     belakang benda langit; cahaya bukan sprite statis ---
        for _ei, _ef in enumerate(_efek):
            _clip = self.efek_cahaya_clip(_ef)
            _esz = even(_ef["ukuran"] / self.fmt_w * CW)
            _ex = _ef["cx"] * CW - _esz / 2
            _ey = _ef["cy"] * CH - _esz / 2
            _ii = len([i for i in inputs if i == "-i"])
            inputs += ["-stream_loop", "-1", "-c:v", "libvpx-vp9",
                       "-i", str(_clip)]
            filters.append(
                f"[{_ii}:v]fps={FPS},scale={_esz}:{_esz}:flags=bilinear,"
                f"format=rgba,colorchannelmixer=aa={_ef['opacity']:.3f}"
                f"[efek{idx}_{_ei}]")
            _nxt = f"skyov{idx}_efek{_ei}"
            filters.append(f"[{cur}][efek{idx}_{_ei}]overlay="
                           f"x={_ex:.0f}:y={_ey:.0f}[{_nxt}]")
            cur = _nxt
            print(f"scene {sc.get('id', idx)} efek_cahaya {_ef['tipe']} "
                  f"animasi periode={_ef['periode']:.1f}dtk "
                  f"ukuran={_ef['ukuran']:.0f}px", flush=True)
        # --- benda langit sprite padat DIAM (parallax 0): awan slide
        #     melewati depannya, bulan/matahari tidak ikut geser ---
        for _bi, _b in enumerate(_benda):
            _bw0, _bh0 = img_size(self.resolve(_b["file"]))
            _stem = Path(_b["file"]).stem
            # ukuran = diameter badan; badan disc = 80% kanvas sprite
            _disp_w = _b["ukuran"] if _stem == "stars_default_01" \
                else _b["ukuran"] / 0.8
            _bw = even(_disp_w / self.fmt_w * CW)
            _bh = even(_bw * _bh0 / _bw0)
            _drift = abs(bg["travel_out"]) * _b["parallax"]
            _bx = _b["cx"] * CW - _bw / 2
            _by = _b["cy"] * CH - _bh / 2
            _ii = len([i for i in inputs if i == "-i"])
            inputs += ["-i", str(self.resolve(_b["file"]))]
            filters.append(
                f"[{_ii}:v]scale={_bw}:{_bh}:flags=lanczos,"
                f"loop=loop=-1:size=1:start=0,fps={FPS},format=rgba,"
                + (f"{self._lighting_floor(sc['celestial_grade'])},"
                   if sc.get("celestial_grade")
                   else "eq=saturation=1.05:contrast=1.00,")
                + f"colorchannelmixer=aa={_b['opacity']:.3f}"
                f"[benda{idx}_{_bi}]")
            _nxt = f"skyov{idx}_benda{_bi}"
            filters.append(
                f"[{cur}][benda{idx}_{_bi}]overlay="
                f"x='({_bx:.1f}+{_drift:.1f}*{slide_e})':y={_by:.0f}:eval=frame"
                f"[{_nxt}]")
            cur = _nxt
            print(f"scene {sc.get('id', idx)} benda_langit {_stem} "
                  f"diam parallax={_b['parallax']} "
                  f"ukuran={_b['ukuran']:.0f}px posisi=({_b['cx']:.2f},"
                  f"{_b['cy']:.2f})", flush=True)
        # --- awan sprite double lapis: gerak SLIDE horizontal saja ---
        for _lname, _lang in _lang_layers:
            lw, lh = img_size(self.resolve(_lang["file"]))
            # skala: tinggi sprite = 1,5x frame (awan atas, bawah
            # transparan), lebar ekstra = jarak slide horizontal
            lscale = max(CH * 1.5 / lh, CW / lw)
            LW, LH = even(lw * lscale), even(lh * lscale)
            lex = max(0, LW - CW)
            # arah slide dari dimensi: lebar = horizontal
            ltravel = min(lex, abs(bg["travel_out"]) * float(_lang["parallax"])
                          + 90 * self.ss * float(_lang["parallax"]))
            lstart = (lex - ltravel) / 2.0
            li = len([i for i in inputs if i == "-i"])
            inputs += ["-i", str(self.resolve(_lang["file"]))]
            filters.append(
                f"[{li}:v]scale={LW}:{LH}:flags=lanczos,"
                f"loop=loop=-1:size=1:start=0,fps={FPS},"
                f"crop=w={CW}:h={CH}:x='({lstart:.1f}+{ltravel:.1f}*{slide_e})'"
                f":y='{int(CH * 0.12)}',format=rgba,"  # awan dinaikkan sedikit
                + (f"{self._lighting_floor(sc['sky_grade'])},"
                   if sc.get("sky_grade") else "")
                + f"colorchannelmixer=aa={float(_lang.get('opacity', 1.0)):.3f}"
                + f"[langit{idx}_{_lname}]")
            nxt = f"skyov{idx}_{_lname}"
            filters.append(f"[{cur}][langit{idx}_{_lname}]overlay=0:0[{nxt}]")
            cur = nxt
            print(f"scene {sc.get('id', idx)} awan-{_lname} gerak=slide "
                  f"{Path(_lang['file']).name} weather={_lang.get('weather')} "
                  f"parallax={_lang['parallax']} "
                  f"travel={ltravel / self.ss:.0f}px", flush=True)
        # --- latar: cover canvas (+headroom zoom), crop-window pan kontinu ---
        if sc.get("background"):
            bg_path = self.resolve(sc["background"])
            # Fase kontinu: p=0..1 memetakan range travel yang
            # di-center di dalam excess latar. Frame selalu di dalam
            # latar; posisi tidak reset di batas scene.
            start_pos = (excess - travel) / 2.0
            pos_expr = f"({start_pos:.1f}+{travel:.1f}*{slide_e})"
            cx_expr = pos_expr if axis == "x" else f"{excess_x / 2:.1f}"
            cy_expr = pos_expr if axis == "y" else f"{excess_y / 2:.1f}"
            bg_idx = len([i for i in inputs if i == "-i"])
            inputs += ["-i", str(bg_path)]
            _grade, _sprite_grade = self.weather_grade(sc)
            chain = (f"[{bg_idx}:v]scale={SW}:{SH}:flags=lanczos,"
                     # tanpa grade weather: jangan digelapkan lagi
                     # (lighting floor, Arthur 2026-12-25)
                     f"{_grade or 'eq=brightness=0.00:saturation=1.05'},"
                     f"loop=loop=-1:size=1:start=0,fps={FPS},"
                     f"crop=w={win_w}:h={win_h}:x='{cx_expr}':y='{cy_expr}'")
            if zoom_r > 1.005:
                _fx = float(pan.get("focus_x", 0.5))
                _fy = float(pan.get("focus_y", 0.5))
                chain += (f",zoompan=z='1+{zoom_r - 1:.4f}*on/{max(1, int(dur * FPS))}'"
                          f":x='iw*{_fx:.3f}-(iw/zoom/2)':y='ih*{_fy:.3f}-(ih/zoom/2)':d=1:s={CW}x{CH}:fps={FPS}")
            chain += f",format=rgba[bg{idx}]"
            filters.append(chain)
            if cur and _lang_layers:
                # sky-fade: bagian atas latar meluruh transparan agar
                # sprite langit di belakangnya terlihat (awan 3D)
                # sky_fade_px = px @1080p referensi -> skala ke canvas
                _fade = float(_lang_layers[0][1].get("sky_fade_px", 700 if _benda else 380)) * CH / 1080.0
                if _fade > 8:
                    mask = self.sky_fade_mask(_fade)
                    mi = len([i for i in inputs if i == "-i"])
                    inputs += ["-i", str(mask)]
                    filters.append(f"[{mi}:v]loop=loop=-1:size=1:start=0,"
                                   f"fps={FPS},format=gray[bgmask{idx}]")
                    filters.append(f"[bg{idx}][bgmask{idx}]alphamerge[bgf{idx}]")
                    filters.append(f"[{cur}][bgf{idx}]overlay=0:0[bgov{idx}]")
                    cur = f"bgov{idx}"
                else:
                    filters.append(f"[{cur}][bg{idx}]overlay=0:0[bgov{idx}]")
                    cur = f"bgov{idx}"
            elif cur:  # latar di atas alas/langit
                filters.append(f"[{cur}][bg{idx}]overlay=0:0[bgov{idx}]")
                cur = f"bgov{idx}"
            else:
                cur = f"bg{idx}"
        # --- kelanjutan alter/ilustrasi: leg pertama habis ->
        #     crossfade halus ke latar alter/ilustrasi tepat di ujung
        #     balik, slide lanjut berbalik arah kecepatan sama
        #     (terrain + sprite tetap di atasnya; ilustrasi full
        #     tanpa sprite tetap scene illustration tersendiri) ---
        if _alt_path and cur and _t_switch is not None and _t_switch < hb + _scene_dur - 0.5:
            _aw, _ah = img_size(self.resolve(_alt_path))
            _as = max(CW * zoom_r / _aw, CH * zoom_r / _ah)
            _aSW, _aSH = even(_aw * _as), even(_ah * _as)
            _aex = max(0, (_aSW - win_w) if axis == "x" else (_aSH - win_h))
            _atravel = min(travel, _aex) if _aex > 0 else travel
            _astart = (_aex - _atravel) / 2.0
            # Alt mengikuti trajectory pingpong yang sama persis
            # (crossfade tepat di ujung balik leg pertama): kamera
            # berbalik arah, scenery berganti, terrain/awan tetap
            # sinkron parallax — tidak ada lompatan posisi.
            _apos = f"({_astart:.1f}+{_atravel:.1f}*{slide_e})"
            _acx = _apos if axis == "x" else f"{max(0, _aSW - win_w) / 2:.1f}"
            _acy = _apos if axis == "y" else f"{max(0, _aSH - win_h) / 2:.1f}"
            _ai = len([i for i in inputs if i == "-i"])
            inputs += ["-i", str(self.resolve(_alt_path))]
            _agrade, _ = self.weather_grade(sc)
            filters.append(
                f"[{_ai}:v]scale={_aSW}:{_aSH}:flags=lanczos,"
                f"{_agrade or 'eq=brightness=0.00:saturation=1.05'},"
                f"loop=loop=-1:size=1:start=0,fps={FPS},"
                f"crop=w={win_w}:h={win_h}:x='{_acx}':y='{_acy}',"
                f"format=rgba,fade=t=in:st={_t_switch:.3f}:d=1.5:alpha=1"
                f"[bgalt{idx}]")
            filters.append(f"[{cur}][bgalt{idx}]overlay=0:0:"
                           f"enable='gte(t,{_t_switch:.3f})'[bgaltov{idx}]")
            cur = f"bgaltov{idx}"
        travel_out = bg["travel_out"]       # jarak geser latar dlm canvas px
        # --- terrain parallax + drop shadow + CLAMP TEPI (di atas latar,
        #     di bawah sprite): tepi potong terrain selalu di luar frame ---
        def _terrain_overlay(lname, lay, cur):
            nonlocal inputs, filters
            # offset_y_px: geser terrain vertikal di frame, px @1080p
            # referensi, positif = turun (Arthur 2026-12-22: Scene 4
            # tanah terlalu tinggi, terrain diturunkan).
            _off_y = float(lay.get("offset_y_px", 0) or 0) * CH / 1080.0
            if lay.get("derived_from"):
                # terrain1 turunan: strip kecil tepi atas/bawah frame,
                # slide paling lambat, tidak menutupi sprite tengah
                spath, sw_, sh_ = self.terrain1_derived_strip(lay)
                excess = max(0, sw_ - CW)
                tpar = float(lay.get("parallax", 0.18))
                ttravel = min(excess, abs(bg["travel_out"]) * tpar
                              + 18 * self.ss * tpar)
                x0 = -(excess - ttravel) / 2.0
                x1 = x0 - ttravel
                ypos = (CH - sh_ if lay.get("edge", "bottom") == "bottom"
                        else 0) + _off_y
                ti = len([i for i in inputs if i == "-i"])
                inputs += ["-i", str(spath)]
                _tgrade, _ = self.weather_grade(sc)
                filters.append(f"[{ti}:v]loop=loop=-1:size=1:start=0,"
                               f"fps={FPS},format=rgba"
                               + (f",{_tgrade}" if _tgrade else "")
                               + f"[ter{idx}_{lname}]")
                nxt = f"ovt{idx}_{lname}"
                filters.append(f"[{cur}][ter{idx}_{lname}]overlay="
                               f"x='({x0:.1f}+{x1-x0:.1f}*{slide_e})':y={ypos}"
                               f":eval=frame[{nxt}]")
                print(f"scene {sc.get('id', idx)} terrain1-turunan "
                      f"dari {Path(lay['derived_from']).name} "
                      f"edge={lay.get('edge','bottom')} "
                      f"strip_h={sh_/CH:.1%} frame parallax={tpar} "
                      f"travel={ttravel/self.ss:.0f}px (paling lambat)",
                      flush=True)
                return nxt
            plan = self.terrain_plan(sc, dur, scene_index, layer=lay)
            if not plan:
                return cur
            tx0, tx1 = plan.get("tx_range", plan["tx"])
            ty0, ty1 = plan.get("ty_range", plan["ty"])
            _off_x = float(lay.get("offset_x_px", 0) or 0) * CW / 1920.0
            _tgrade, _ = self.weather_grade(sc)
            nxt = f"ovt{idx}_{lname}"
            if plan.get("animation") == "follow-background":
                # Follow-background: crop virtual pola [terrain][mirror]
                # bergerak s0+travel*slide_e, e persis fase slide latar.
                # Overlay normal+mirror bergeser berlawanan crop dengan
                # speed terrain (setengah latar), arah/reversal sama.
                # Sumbu tegak lurus tetap di ty/tx aman rect asli,
                # jadi potongan atas/bawah/samping tidak masuk frame.
                _travel = plan["travel_x"] if axis == "x" else plan["travel_y"]
                _s0 = float(plan["follow_offset"] or 0.0)
                _s_expr = (f"({_s0:.1f}+{_travel:.1f}*{slide_e})"
                           if abs(_travel) > 0.05 else f"{_s0:.1f}")
                _length = plan["tw_full"] if axis == "x" else plan["th_full"]
                _paths = [plan["path"], self.terrain_mirrored(plan)]
                for _ci, _path in enumerate(_paths):
                    ti = len([i for i in inputs if i == "-i"])
                    inputs += ["-i", str(_path)]
                    _label = f"ter{idx}_{lname}f{_ci}"
                    filters.append(
                        f"[{ti}:v]loop=loop=-1:size=1:start=0,fps={FPS},"
                        f"format=rgba"
                        + (f",{_tgrade}" if _tgrade else "")
                        + f"[{_label}]")
                    _base = _ci * _length
                    if axis == "x":
                        _x_expr = f"({_base:.1f}-{_s_expr}+{_off_x:.1f})"
                        _y_expr = f"{-_off_y - ty0:.1f}"
                        # ty0 crop aman: overlay y=-ty0+offset frame
                        _y_expr = f"{_off_y - ty0:.1f}"
                    else:
                        _x_expr = f"{_off_x - tx0:.1f}"
                        _y_expr = f"({_base:.1f}-{_s_expr}+{_off_y:.1f})"
                    _next = nxt if _ci == len(_paths) - 1 else f"{nxt}f{_ci}"
                    filters.append(
                        f"[{cur}][{_label}]overlay=x='{_x_expr}':"
                        f"y='{_y_expr}':eval=frame[{_next}]")
                    cur = _next
            else:
                # slide-appear: perilaku sample sebelumnya, crop rect
                # aset apa adanya mengikuti fase kontinu.
                tx_expr = (f"({tx0:.1f}+{tx1 - tx0:.1f}*{slide_e})"
                           if abs(tx1 - tx0) > 0.05 else f"{tx0:.1f}")
                ty_expr = (f"({ty0:.1f}+{ty1 - ty0:.1f}*{slide_e})"
                           if abs(ty1 - ty0) > 0.05 else f"{ty0:.1f}")
                ti = len([i for i in inputs if i == "-i"])
                inputs += ["-i", str(plan["path"])]
                filters.append(f"[{ti}:v]loop=loop=-1:size=1:start=0,fps={FPS},"
                               f"crop=w={CW}:h={CH}:x='{tx_expr}':y='{ty_expr}'"
                               + (f",format=rgba,{_tgrade}" if _tgrade else "")
                               + f"[ter{idx}_{lname}]")
                filters.append(f"[{cur}][ter{idx}_{lname}]"
                               f"overlay={_off_x:.1f}:{_off_y:.1f}[{nxt}]")
                cur = nxt
            print(f"scene {sc.get('id', idx)} pan {direction} "
                  f"travel={travel_out / self.ss:.0f}px terrain-{lname} "
                  f"{Path(plan['ter']['file']).name} kelas={plan['cls']['kind']} "
                  f"parallax={plan['parallax']} "
                  f"travel_x={plan['travel_x'] / self.ss:.0f}px "
                  f"travel_y={plan['travel_y'] / self.ss:.0f}px "
                  f"terrain_w={plan['tw'] / self.ss:.0f}px "
                  f"kecepatan-terrain={float(_phase.get('speed_ref', bg['slide_speed_ref'])) * ((plan['travel_x'] if axis == 'x' else plan['travel_y']) / max(1.0, bg['travel_out'])):.0f}px/dtk@1080p "
                  f"animasi-terrain={plan.get('animation')} "
                  f"follow-anchor={(plan.get('follow_offset') or 0) / self.ss:.0f}px "
                  f"follow-alpha-min={(plan.get('follow_visible_min') or 0):.3f}"
                  f"{' CLAMP' if plan['differs'] else ''}", flush=True)
            return nxt
        _layers = dict(self.terrain_layers(sc))
        for _ln in sorted(k for k in _layers if k.startswith("belakang")):
            # semua terrain existing = terrain2, di belakang sprite
            cur = _terrain_overlay(_ln, _layers[_ln], cur)
        # --- sprite di atas terrain, center dinamis glide ---
        # Animasi muncul slow (Arthur 2026-12-24): sprite BARU masuk
        # scene fade smootherstep + scale 0,88->1 + glide dari kanan/
        # bawah (medium/character 3,2 dtk, small 3,8, large/monster
        # 4,8). Sprite enter_effect smoke-dissolve fokus area sprite
        # muncul + hilang slow di akhir scene-nya. Sprite berlanjut
        # (identitas sama, alter boleh ganti) tampil penuh, hanya glide
        # center 1,35 dtk bila posisi berubah. Scene pertama: sprite
        # sudah hadir, tanpa animasi masuk.
        scene_dur = sc["end"] - sc["start"]
        # layer timeline: kecil di belakang, besar di depan (stabil).
        _chars = sorted(sc.get("characters", [])[:4],
                        key=lambda c: c.get("layer") or 0)
        _any_active = any(c.get("active") or c.get("highlight")
                          for c in _chars)
        _ident_count = {}
        for _c in _chars:
            _ident_count[sprite_identity(_c)] = \
                _ident_count.get(sprite_identity(_c), 0) + 1
        _switch_ids = {id(_c) for _c in _chars
                       if _ident_count[sprite_identity(_c)] > 1}
        # Jadwal muncul bertahap (Arthur, 2026-12-25): sprite baru
        # TIDAK semua mulai di frame pertama. Urutan = field "order"
        # bila ada, selain itu urutan array; jeda antar sprite =
        # config sprite_stagger_seconds (dikompres bila scene
        # pendek). Jadwal eksplisit enter_turn/enter_at menang.
        # Sprite berlanjut dari scene sebelumnya tidak muncul ulang
        # (kecuali jadwal eksplisit di scene ini).
        def _has_entrance(c):
            return bool(c.get("is_new")) or c.get("enter_offset") is not None
        _new_rank = {id(c): r for r, c in enumerate(sorted(
            (c for c in _chars if _has_entrance(c)
             and c.get("enter_offset") is None),
            key=lambda c: (c.get("order") if c.get("order") is not None
                           else _chars.index(c))))}
        _max_delay = max(0.0, scene_dur - 2.0)
        _stagger = self.sprite_stagger
        if _new_rank and max(_new_rank.values()) * _stagger > _max_delay:
            _stagger = _max_delay / max(_new_rank.values())
        for ci, char in enumerate(_chars):
            sp = self.feathered_sprite(char)
            sp_w, sp_h = img_size(sp)
            _, _sgrade = self.weather_grade(sc)
            grade = f",{_sgrade}" if _sgrade else ""
            if char.get("facing") == "left":
                grade += ",hflip"
            if char.get("active") or char.get("highlight"):
                grade += ",eq=brightness=0.06:saturation=1.08"
            elif _any_active:
                grade += ",eq=brightness=-0.04:saturation=0.92"
            _pos = char.get("position") or {}
            _cy = (float(_pos["y"]) * CH if _pos.get("y") is not None
                   else CH / 2.0)
            # Drift sprite mengikuti perpindahan BERSIH kamera
            # (progress akhir-awal x travel), dibatasi maks 96px
            # @1080p — travel leg penuh 3840px tidak lagi menyeret
            # sprite 614px menempel tepi frame (Arthur, 2026-12-25:
            # sprite wajib on-frame termasuk drift slide).
            _net = _p_end - _p_start
            _drift_cap = 96.0 * self.scale
            _drift = float(char.get(
                "drift_px",
                -_net * abs(travel_out) / self.ss * 0.16))
            _drift = min(max(_drift, -_drift_cap), _drift_cap)
            cx1 = (char.get("cx", self.fmt_w / 2) + _drift / 2) / self.fmt_w * CW
            cx0 = (char.get("cx_prev", char.get("cx", self.fmt_w / 2))
                   - _drift / 2) / self.fmt_w * CW
            # ON-FRAME wajib (Arthur, 2026-12-25): center dibatasi
            # margin aman + lebar sprite aktual (klip asap lebih
            # lebar) untuk posisi akhir, posisi awal/drift, glide
            # masuk, dan glide keluar. Sprite lebih lebar dari area
            # aman = ditolak, bukan dibiarkan keluar frame.
            _eff_w = sp_w * (1.0 + (0.18 * sp_h / max(1, sp_w)
                                    if (char.get("vfx") or
                                        sprite_vfx_default(char)) == "smoke"
                                    else 0.0))
            _marg = SPRITE_LAYOUT_MARGIN / 1920.0 * CW
            _lo, _hi = _marg + _eff_w / 2.0, CW - _marg - _eff_w / 2.0
            if _hi < _lo:
                raise SystemExit(
                    f"scene {sc.get('id', idx)} sprite "
                    f"{Path(char['file']).name} lebar tampil "
                    f"{_eff_w / self.ss:.0f}px > area aman "
                    f"{(CW - 2 * _marg) / self.ss:.0f}px — keluar frame "
                    f"(DITOLAK, kecilkan height_frac/pecah scene)")
            cx1 = min(max(cx1, _lo), _hi)
            cx0 = min(max(cx0, _lo), _hi)
            _marg_y = 16.0 / 1080.0 * CH
            if sp_h > CH - 2 * _marg_y:
                raise SystemExit(
                    f"scene {sc.get('id', idx)} sprite "
                    f"{Path(char['file']).name} tinggi tampil "
                    f"{sp_h / self.ss:.0f}px keluar frame vertikal "
                    f"(DITOLAK)")
            vfx = sprite_vfx_default(char)
            exit_vfx = char.get("exit_vfx") or sprite_exit_vfx(char)
            # Muncul bertahap: scene pertama pun stagger (tidak
            # tiba-tiba semua sudah ada); berlanjut tanpa jadwal =
            # tampil penuh. enter_t = detik lokal scene+handle.
            is_new = _has_entrance(char)
            anim = is_new and vfx != "none"
            if char.get("enter_offset") is not None:
                enter_delay = min(max(float(char["enter_offset"]), 0.0),
                                  max(0.0, scene_dur - 0.5))
            elif is_new:
                enter_delay = _new_rank.get(id(char), 0) * _stagger
            else:
                enter_delay = 0.0
            enter_t = hb + enter_delay
            dur_e = self.sprite_anim_dur.get(char.get("size", "medium"), 3.2)
            dur_e = min(dur_e, max(0.8, scene_dur * 0.6))
            if id(char) in _switch_ids:
                # Ganti wujud tokoh sama: crossfade pendek saja,
                # jangan dua wujud visible bersamaan berdetik-detik.
                dur_e = min(dur_e, 0.35)
            # Hilang: jadwal eksplisit exit_turn/exit_at (semua vfx),
            # atau smoke tidak berlanjut seperti sebelumnya.
            dur_x = dur_e
            if char.get("exit_offset") is not None:
                exit_start = hb + min(max(float(char["exit_offset"]), 0.0),
                                      scene_dur)
                exit_anim = exit_vfx != "none" and exit_start < hb + scene_dur - 0.1
                dur_x = min(dur_x, max(0.5, hb + scene_dur - exit_start))
            else:
                exit_anim = (exit_vfx == "smoke" and anim
                             and not char.get("continues_next", True)
                             and scene_dur > 2 * dur_e + 1.0)
                exit_start = hb + scene_dur - dur_x
            # Glide masuk/keluar dari arah tengah frame, di-clamp
            # supaya posisi awal glide (skala 0,88) tetap on-frame
            # dengan margin aman (Arthur, 2026-12-25).
            dx_from = 52 * CW / 854.0     # glide template 52px @854
            if cx1 > CW / 2.0:
                dx_from = -dx_from
            _start_lo = _marg + _eff_w * 0.88 / 2.0
            _start_hi = CW - _marg - _eff_w * 0.88 / 2.0
            dx_from = min(max(cx1 + dx_from, _start_lo), _start_hi) - cx1
            dy_from = 10 * CH / 480.0
            # bawah sprite saat glide tidak boleh lewat margin bawah
            dy_from = min(dy_from, max(0.0, CH - _marg_y
                                       - (CH / 2.0 + sp_h / 2.0)))
            def _cx_expr(t0, dur, reverse=False):
                u = f"clip((t-{t0:.3f})/{dur:.3f},0,1)"
                _se = smoother_expr(u)
                if reverse:
                    return f"({cx1:.0f}+{dx_from:.0f}*{_se})"
                return f"({cx1 + dx_from:.0f}-{dx_from:.0f}*{_se})"
            def _y_expr(t0, dur, base_h, reverse=False):
                u = f"clip((t-{t0:.3f})/{dur:.3f},0,1)"
                _se = smoother_expr(u)
                if reverse:
                    return f"({_cy:.0f}-h/2+{dy_from:.0f}*{_se})"
                return f"({_cy:.0f}-h/2+{dy_from:.0f}*(1-{_se}))"
            if anim and (vfx == "smoke" or exit_vfx == "smoke"):
                pattern, clip_w, clip_h, _n = self.smoke_sprite_clip(
                    char, dur_e)
                clip_w, clip_h = even(clip_w), even(clip_h)
                # muncul: klip smoke-dissolve + glide masuk
                if vfx != "smoke":
                    # enter fade, exit smoke: tahan tampil sejak enter
                    si = len([i for i in inputs if i == "-i"])
                    inputs += ["-i", str(sp)]
                    filters.append(
                        f"[{si}:v]loop=loop=-1:size=1:start=0,fps={FPS},"
                        f"format=rgba{grade},"
                        f"fade=t=in:st={enter_t:.3f}:d={dur_e:.3f}:alpha=1"
                        f"[sp{idx}_{ci}pre]")
                    nxt = f"ovs{idx}_{ci}pre"
                    filters.append(
                        f"[{cur}][sp{idx}_{ci}pre]overlay="
                        f"x='{cx1:.0f}-w/2':y='{_cy:.0f}-h/2':eval=frame:"
                        f"enable='between(t,{enter_t:.3f},"
                        f"{exit_start if exit_anim else hb + scene_dur + ha:.3f})'"
                        f"[{nxt}]")
                    cur = nxt
                ii = len([i for i in inputs if i == "-i"])
                inputs += ["-framerate", str(FPS), "-i", str(pattern)]
                filters.append(
                    f"[{ii}:v]fps={FPS},scale={clip_w}:{clip_h}:flags=bilinear,"
                    f"format=rgba{grade},setpts=PTS-STARTPTS+{enter_t:.3f}/TB"
                    f"[sp{idx}_{ci}in]")
                nxt = f"ovs{idx}_{ci}in"
                filters.append(
                    f"[{cur}][sp{idx}_{ci}in]overlay="
                    f"x='{_cx_expr(enter_t, dur_e)}-w/2':"
                    f"y='{_y_expr(enter_t, dur_e, clip_h)}':eval=frame:"
                    f"enable='between(t,{enter_t:.3f},"
                    f"{enter_t + dur_e if vfx == 'smoke' else enter_t:.3f})':"
                    f"eof_action=pass[{nxt}]")
                cur = nxt
                # tahan tampil penuh di antara muncul dan hilang
                hold_end = exit_start if exit_anim else hb + scene_dur + ha
                hold_start = (enter_t + dur_e if vfx == "smoke"
                              else enter_t + dur_e)
                si = len([i for i in inputs if i == "-i"])
                inputs += ["-i", str(sp)]
                _hold_fade = (f",fade=t=out:st={exit_start:.3f}"
                              f":d={dur_x:.3f}:alpha=1"
                              if exit_anim and exit_vfx != "smoke" else "")
                filters.append(f"[{si}:v]loop=loop=-1:size=1:start=0,"
                               f"fps={FPS},format=rgba{grade}{_hold_fade}"
                               f"[sp{idx}_{ci}]")
                nxt = f"ovs{idx}_{ci}"
                filters.append(
                    f"[{cur}][sp{idx}_{ci}]overlay=x='{cx1:.0f}-w/2':"
                    f"y='{_cy:.0f}-h/2':eval=frame:"
                    f"enable='between(t,{hold_start:.3f},{hold_end:.3f})'"
                    f"[{nxt}]")
                cur = nxt
                if exit_anim and exit_vfx == "smoke":
                    # hilang slow: klip smoke sama di-reverse + glide keluar
                    ii = len([i for i in inputs if i == "-i"])
                    inputs += ["-framerate", str(FPS), "-i", str(pattern)]
                    filters.append(
                        f"[{ii}:v]fps={FPS},reverse,"
                        f"scale={clip_w}:{clip_h}:flags=bilinear,"
                        f"format=rgba{grade},"
                        f"setpts=PTS-STARTPTS+{exit_start:.3f}/TB"
                        f"[sp{idx}_{ci}out]")
                    nxt = f"ovs{idx}_{ci}out"
                    filters.append(
                        f"[{cur}][sp{idx}_{ci}out]overlay="
                        f"x='{_cx_expr(exit_start, dur_x, reverse=True)}-w/2':"
                        f"y='{_y_expr(exit_start, dur_x, clip_h, reverse=True)}':"
                        f"eval=frame:enable='between(t,{exit_start:.3f},"
                        f"{exit_start + dur_x:.3f})':eof_action=pass[{nxt}]")
                    cur = nxt
                print(f"scene {sc.get('id', idx)} sprite "
                      f"{Path(char['file']).name} smoke-dissolve muncul "
                      f"t={enter_delay:.1f}dtk {dur_e:.1f}dtk" +
                      (f" hilang {dur_x:.1f}dtk" if exit_anim else ""),
                      flush=True)
                continue
            si = len([i for i in inputs if i == "-i"])
            inputs += ["-i", str(sp)]
            if anim:
                # fade alpha slow + scale 0,88->1 smootherstep eval
                # frame + glide posisi smootherstep. Alpha pakai fade
                # linear (geq per-pixel smootherstep terukur 0,05x di
                # 480p, terlalu berat untuk MacBook Air); scale/glide
                # smootherstep yang memberi rasa slow-nya.
                u = f"clip((t-{enter_t:.3f})/{dur_e:.3f},0,1)"
                _se = smoother_expr(u)
                _fade_out = (f",fade=t=out:st={exit_start:.3f}"
                             f":d={dur_x:.3f}:alpha=1" if exit_anim else "")
                filters.append(
                    f"[{si}:v]loop=loop=-1:size=1:start=0,fps={FPS},"
                    f"format=rgba{grade},"
                    f"fade=t=in:st={enter_t:.3f}:d={dur_e:.3f}:alpha=1"
                    f"{_fade_out},"
                    f"scale=w='max(2,iw*(0.88+0.12*{_se}))':"
                    f"h='max(2,ih*(0.88+0.12*{_se}))':eval=frame"
                    f"[sp{idx}_{ci}]")
                cx = _cx_expr(enter_t, dur_e)
                y = _y_expr(enter_t, dur_e, sp_h)
                print(f"scene {sc.get('id', idx)} sprite "
                      f"{Path(char['file']).name} muncul bertahap "
                      f"t={enter_delay:.1f}dtk {dur_e:.1f}dtk fade+glide"
                      + (f" hilang t={exit_start - hb:.1f}dtk"
                         if exit_anim else ""), flush=True)
            else:
                # berlanjut / scene pertama / vfx none: tampil penuh.
                # Legacy internal timeline: enter/exit eksplisit tetap
                # fade 1 dtk seperti sebelumnya.
                fade = ""
                if exit_anim:
                    fade += (f",fade=t=out:st={exit_start:.3f}"
                             f":d={dur_x:.3f}:alpha=1")
                if "enter" in char or "exit" in char:
                    enter = hb + max(0.0, char.get("enter", sc["start"])
                                     - sc["start"])
                    exit_ = hb + min(scene_dur,
                                     char.get("exit", sc["end"]) - sc["start"])
                    if char.get("fade_in", True) and enter > 0.05:
                        fade += (f",fade=t=in:st={max(0.0, enter - 0.5):.2f}"
                                 f":d=1:alpha=1")
                    if char.get("fade_out", True) and exit_ < dur - 0.05:
                        fade += (f",fade=t=out:st={max(0.0, exit_ - 0.5):.2f}"
                                 f":d=1:alpha=1")
                filters.append(f"[{si}:v]loop=loop=-1:size=1:start=0,"
                               f"fps={FPS},format=rgba{grade}{fade}"
                               f"[sp{idx}_{ci}]")
                if abs(cx0 - cx1) < 1:
                    cx = f"{cx1:.0f}"
                else:
                    u = f"clip((t-{hb - 0.675:.3f})/1.35,0,1)"
                    cx = f"({cx0:.0f}+({cx1 - cx0:.0f})*{smoother_expr(u)})"
                y = f"{_cy:.0f}-h/2"
            nxt = f"ovs{idx}_{ci}"
            filters.append(f"[{cur}][sp{idx}_{ci}]overlay=x='{cx}-w/2':"
                           f"y='{y}':eval=frame[{nxt}]")
            cur = nxt
        for _ln in sorted(k for k in _layers if k.startswith("depan")):
            # foreground di depan sprite (double terrain, boleh split)
            cur = _terrain_overlay(_ln, _layers[_ln], cur)
        # --- downscale canvas -> output, overlay ambient, vignette ---
        filters.append(f"[{cur}]scale={self.W}:{self.H}:flags=lanczos[base{idx}]")
        cur = f"base{idx}"
        overlays = list(sc.get("overlays", []))
        for oi, ov in enumerate(overlays):
            if isinstance(ov, str):
                ov = {"file": ov}
            op = float(ov.get("opacity", 0.22))
            # Overlay partikel tipis (hujan/salju/debu) alpha sumbernya
            # rendah; tanpa gain garisnya hilang di encode final CRF33
            # walau sudah di atas sprite. alpha_gain per overlay di
            # timeline menaikkan alpha saja, aset tidak diubah.
            alpha_gain = float(ov.get("alpha_gain", 1.0))
            off = float(ov.get("offset", (sc["start"] % 12.0)))
            src = self.overlay_cached(ov)
            oi_idx = len([i for i in inputs if i == "-i"])
            if src.suffix.lower() == ".webm":
                inputs += ["-ss", f"{off:.2f}", "-stream_loop", "-1",
                           "-c:v", "libvpx-vp9", "-i", str(src)]
                filters.append(f"[{oi_idx}:v]fps={FPS},scale={self.W}:{self.H}:flags=lanczos,"
                               f"format=rgba,colorchannelmixer=aa={op * alpha_gain:.3f}[amb{idx}_{oi}]")
            else:   # mp4 luma lama: screen blend luma saja
                inputs += ["-ss", f"{off:.2f}", "-stream_loop", "-1", "-i", str(src)]
                filters.append(f"[{oi_idx}:v]fps={FPS},scale={self.W}:{self.H}:flags=bilinear,"
                               f"format=gray,format=yuv420p[amb{idx}_{oi}]")
                nxt = f"ova{idx}_{oi}"
                filters.append(f"[{cur}][amb{idx}_{oi}]blend=c0_mode=screen:"
                               f"c0_opacity={op:.3f}:c1_mode=normal:c1_opacity=1:"
                               f"c2_mode=normal:c2_opacity=1[{nxt}]")
                cur = nxt
                continue
            nxt = f"ova{idx}_{oi}"
            _enable = ""
            if ov.get("start_at") is not None or ov.get("end_at") is not None:
                _a = hb + float(ov.get("start_at") or 0.0)
                _b = hb + float(ov.get("end_at") or scene_dur)
                _enable = f":enable='between(t,{_a:.3f},{_b:.3f})'"
            if ov.get("blend") == "screen":
                filters.append(
                    f"[{cur}][amb{idx}_{oi}]blend=all_mode=screen:"
                    # alpha sudah diskala op*alpha_gain di atas;
                    # all_opacity=op lama mengalikan opacity dua kali
                    f"all_opacity=1.000{_enable}[{nxt}]")
            else:
                filters.append(
                    f"[{cur}][amb{idx}_{oi}]overlay=0:0{_enable}[{nxt}]")
            cur = nxt
        # vignette lebih ringan dari PI/4.2 lama (lighting floor:
        # tepi frame jangan terlalu gelap), diatur config lighting.
        filters.append(f"[{cur}]vignette={self.lighting['vignette']},"
                       f"trim=duration={dur:.3f},"
                       f"setpts=PTS-STARTPTS,format=yuv420p[sc{idx}]")
        return f"sc{idx}", dur

    # ---------- segmen ----------
    def render_segment(self, gi, group, scene_offset):
        first = group[0] is self.scenes[0]
        last = group[-1] is self.scenes[-1]
        bounds = []          # transisi per sisi di tiap batas dalam segmen
        seg_dur = sum(s["end"] - s["start"] for s in group)
        if not first:
            seg_dur += self.trans_side(group[0])
        if not last:
            seg_dur += self.trans_side(self.scenes[scene_offset + len(group)])
        out = self.work / "segments" / f"seg{gi:03d}.mp4"
        meta = out.with_suffix(".json")
        stamps = []
        # Sidik jari isi aset: verifikasi checkpoint tidak hanya
        # size+mtime (detik), tapi juga isi 8KB awal/akhir file.
        # Aset di-ekspor ulang dengan ukuran sama dalam sedetik yang
        # sama TIDAK boleh memakai checkpoint basi.
        fingerprints = {}

        def _stamp_asset(path):
            ap = self.resolve(path)
            stamps.append(self._asset_stamp(ap))
            fingerprints[str(ap)] = content_fingerprint(ap)
        for sc in group:
            for p in [sc.get("background"), sc.get("background_alt"),
                      sc.get("illustration_alt")] + \
                    [lay["file"] for _n, lay in self.langit_layers(sc)] + \
                    [b["file"] for b in self.benda_langit_list(sc)] + \
                    [lay["file"] for _n, lay in self.terrain_layers(sc)]:
                if p:
                    _stamp_asset(p)
            for c in sc.get("characters", []):
                _stamp_asset(c["file"])
            for ov in sc.get("overlays", []):
                if isinstance(ov, dict) and ov.get("file"):
                    _stamp_asset(ov["file"])
        # Signature clamp terrain: hanya scene yang geometri terrain-nya
        # BERUBAH oleh clamp tepi (2026-12-21) yang menginvalidasi
        # checkpoint lama; scene yang geometrinya sama persis tetap skip.
        clamp_sig = []
        for i, sc in enumerate(group):
            if sc.get("terrain"):
                hb = self.trans_side(sc) if not (first and i == 0) else 0.0
                if i < len(group) - 1:
                    ha = self.trans_side(group[i + 1])
                elif not last:
                    ha = self.trans_side(self.scenes[scene_offset + len(group)])
                else:
                    ha = 0.0
                plan = self.terrain_plan(
                    sc, sc["end"] - sc["start"] + hb + ha, scene_offset + i)
                if plan and plan["differs"]:
                    clamp_sig.append([sc.get("id"), "terrain-clamp-v3",
                                      [round(v, 1) for v in plan["tx"]],
                                      [round(v, 1) for v in plan["ty"]],
                                      plan["tw"]])
        payload = [VERSION, self.mode, self.W, self.H, self.ss, group, stamps,
                   hashlib.sha256(json.dumps(
                       self.cfg, sort_keys=True, default=str).encode()
                   ).hexdigest(),
                   self.seg_crf, self.seg_preset, self.fps,
                   self.transition_type, self.transition_duration,
                   self.sprite_anim_dur,
                   self.slide_speed, self.slide_continuation,
                   self.terrain_animation,
                   self.slide_ease, self.slide_reuse_factor,
                   self.sprite_stagger, self.lighting]
        if clamp_sig:      # segmen tak terdampak: hash lama tetap berlaku
            payload.append(clamp_sig)
        h = hashlib.sha256(json.dumps(
            payload, sort_keys=True, default=str).encode()).hexdigest()
        if out.exists() and meta.exists():
            try:
                m = json.loads(meta.read_text())
                fresh = checkpoint_fresh(m, fingerprints)
                if (m["hash"] == h and fresh
                        and abs(probe_dur(out) - seg_dur) < 0.6):
                    print(f"segmen {gi + 1}/{len(self.seg_groups)} checkpoint skip", flush=True)
                    _pr = getattr(self, "progress", None)
                    if _pr is not None:
                        _pr.update(gi, 1.0,
                                   f"segmen {gi + 1}/{len(self.seg_groups)} checkpoint")
                    return out, seg_dur
                if m.get("hash") == h and not fresh:
                    print(f"segmen {gi + 1}/{len(self.seg_groups)} checkpoint "
                          "BASI (isi aset berubah) -> render ulang", flush=True)
            except Exception:
                pass
        inputs, filters, labels = [], [], []
        for i, sc in enumerate(group):
            hb = self.trans_side(sc) if not (first and i == 0) else 0.0
            if i < len(group) - 1:
                ha = self.trans_side(group[i + 1])
            elif not last:
                ha = self.trans_side(self.scenes[scene_offset + len(group)])
            else:
                ha = 0.0
            label, d = self.scene_filter(sc, i, inputs, filters, hb, ha,
                                         scene_offset + i)
            labels.append((label, d, hb))
        cur, acc = labels[0][0], labels[0][1]
        for i, (label, d, hb) in enumerate(labels[1:], 1):
            nxt = f"xf{i}"
            xf = 2 * hb
            filters.append(f"[{cur}][{label}]xfade=transition=fade:"
                           f"duration={xf:.3f}:offset={acc - xf:.3f}[{nxt}]")
            acc = acc + d - xf
            cur = nxt
        # Transisi scene/context: crossfade biasa di rantai xfade di
        # atas. Tidak ada overlay asap/fog-wipe yang menyapu frame.
        script = self.work / f"filter_seg{gi:03d}.txt"
        script.write_text(";\n".join(filters))
        t0 = time.time()
        with Phase("render segmen"):
            run(["ffmpeg", "-y", "-v", "error", *filter_threads(), *inputs,
                 fc_opt(), str(script), "-map", f"[{cur}]",
                 "-t", f"{seg_dur:.3f}", "-an", "-c:v", "libx264",
                 "-preset", self.seg_preset, "-crf", self.seg_crf,
                 "-pix_fmt", "yuv420p", "-r", str(FPS), str(out)],
                f"segmen {gi + 1}/{len(self.seg_groups)}", total_s=seg_dur,
                progress_cb=(lambda frac, _gi=gi: self.progress.update(
                    _gi, frac,
                    f"segmen {_gi + 1}/{len(self.seg_groups)} render"))
                if getattr(self, "progress", None) is not None else None)
        _atomic_write_text(meta, json.dumps(
            {"hash": h, "duration": seg_dur, "content": fingerprints}))
        _pr = getattr(self, "progress", None)
        if _pr is not None:
            _pr.update(gi, 1.0,
                       f"segmen {gi + 1}/{len(self.seg_groups)} selesai")
        print(f"segmen {gi + 1}/{len(self.seg_groups)} selesai {seg_dur:.1f}dtk video "
              f"dalam {time.time() - t0:.0f}dtk", flush=True)
        return out, seg_dur

    # ---------- audio + subtitle ----------
    def _sfx_ranges(self):
        """Cue SFX semua scene ter-render -> (oneshots, loop_ranges).

        Loop scene berurutan file sama digabung satu rentang kontinu
        (tidak restart di sambungan scene, mis. hujan
        scene berurutan)."""
        oneshots, loops = [], {}
        for sc in self.scenes:
            for cue in sc.get("sfx_cues", []):
                if cue["kind"] == "loop":
                    ranges = loops.setdefault(cue["file"], [])
                    if ranges and cue["start"] <= ranges[-1][1] + 0.01:
                        ranges[-1][1] = max(ranges[-1][1], cue["end"])
                    else:
                        # Loop sama yang muncul lagi di scene tidak
                        # berurutan WAJIB rentang baru; dict satu
                        # rentang/file lama menimpa kemunculan awal
                        # (bar-ambience scene4 hilang oleh scene14,
                        # rain scene9 oleh scene19, dst).
                        ranges.append([cue["start"], cue["end"], cue])
                else:
                    oneshots.append(cue)
        return oneshots, [(fn, r[0], r[1], r[2])
                          for fn, ranges in loops.items()
                          for r in ranges]

    def _music_cues(self):
        cues = []
        part = (self.tl.get("parts") or {}).get(self.part) or {}
        cues.extend(part.get("music_cues") or [])
        for scene in self.scenes:
            cues.extend(scene.get("music_cues") or [])
        return cues

    def build_audio(self, layers="full", language=None,
                    out_name="mix.wav", progress_base=81.0,
                    progress_span=3.0):
        """Mix narasi + musik timeline + cue SFX timeline (Arthur 2026-12-24).

        Tingkat suara HANYA dari assets/sfx/sfx_config.json via
        sfx_config.py: narasi/musik/singleshot/loop dari config SFX, singleshot 100% tanpa ducking (hanya narasi pause saat oneshot, musik+loop lanjut),
        thunder masuk 0%->100% smoothstep 1 dtk, loop rain masuk dari
        0% naik 2,5 dtk ke config+10% (12,5%) settle ke 2,5%, keluar
        2 dtk ke 0%, loop berurutan kontinu, musik TETAP lanjut saat
        hujan (music_off_during_loop false). Master SFX full-level
        tidak diedit. Anti pecah/break: narasi adeclick 2 pass +
        de-esser lembut, mastering kompresor+makeup HANYA main
        (narasi+musik), singleshot/thunder bypass, loop gain setara
        makeup, final gain KONSTAN ke -16 LUFS (TP dibatasi -1 dB,
        bukan loudnorm dynamic) + safety limiter lookahead."""
        if layers not in ("full", "narrator", "bgm-sfx"):
            raise SystemExit(f"layers audio tidak dikenal: {layers}")
        lang = str(language or self.language).lower()
        out = self.work / out_name
        cfg = self.sfx_cfg
        turns = self.turns
        if lang != self.language:
            rows = self._language_rows(lang)
            turns = []
            for t in self.turns:
                row = rows.get(int(t["n"]))
                if row is None:
                    raise SystemExit(
                        f"manifest bahasa {lang} tidak punya turn {t['n']}")
                turns.append({**t, "file": row.get("file"),
                              "subtitle": row.get("text", "")})
        turn_files = [(t, self.resolve(t["file"])) for t in turns if t.get("file")]
        # manifest bisa menyebut .wav padahal file narasi .flac (dan
        # sebaliknya): coba ekstensi audio lain dengan stem sama
        # sebelum turn dinyatakan silence.
        def _existing(p):
            if p.exists():
                return p
            for ext in (".flac", ".wav", ".mp3", ".m4a", ".ogg"):
                alt = p.with_suffix(ext)
                if alt.exists():
                    return alt
            return p
        have = [(t, _existing(p)) for t, p in turn_files
                if _existing(p).exists()]
        if layers != "bgm-sfx" and len(have) < len(turns):
            raise SystemExit(
                f"audio narator bahasa {lang} belum lengkap: "
                f"{len(have)}/{len(turns)} turn punya file. "
                "Rekam/finalisasi voice bahasa itu dulu; mode "
                "subtitle dan video tetap bisa jalan.")
        music = self.tl.get("music", {}) or {}
        music_path = self.resolve(music.get("file")) if music.get("file") else None
        if music_path and not music_path.exists():
            print(f"PERINGATAN: musik tidak ada: {music.get('file')}", flush=True)
            music_path = None
        oneshots, loop_ranges = (self._sfx_ranges()
                                 if layers != "narrator" else ([], []))
        sfx_files = sorted({c["file"] for c in oneshots}
                           | {fn for fn, *_ in loop_ranges})

        def _audio_fp(path):
            """Sidik jari media untuk checkpoint audio: size+mtime
            (detik) PLUS isi 8KB awal/akhir. Tanpa sidik jari isi,
            narasi/SFX/musik yang di-rekam ulang dengan ukuran sama
            dalam sedetik yang sama akan memakai checkpoint basi
            (audio lama tersalin ke output)."""
            try:
                return self._asset_stamp(path)
            except OSError:
                return f"{path}:missing"

        h = hashlib.sha256(json.dumps(
            [VERSION, layers, lang, round(self.duration, 3),
             [(t.get("n"), t["start"], t["end"], str(p),
               _audio_fp(p)) for t, p in have],
             str(music_path),
             _audio_fp(music_path) if music_path else None,
             getattr(self, "sfx_cfg_path", None), cfg, oneshots,
             [(fn, a, b) for fn, a, b, _c in loop_ranges],
             self._music_cues(),
             hashlib.sha256(json.dumps(
                 self.cfg, sort_keys=True, default=str).encode()
             ).hexdigest(),
             [_audio_fp(self.resolve(
                 f"{self._asset_dir('sfx_dir', 'assets/sfx')}/{fn}"))
              for fn in sfx_files]], default=str).encode()).hexdigest()
        meta = self.work / (Path(out_name).stem + ".json")
        # Checkpoint audio: meta mungkin rusak/terpotong (render
        #|Matikan mendadak) -> JANGAN crash, render ulang saja.
        if out.exists() and meta.exists():
            try:
                if json.loads(meta.read_text())["hash"] == h:
                    print("audio checkpoint skip", flush=True)
                    return out
            except Exception:
                print("PERINGATAN: meta audio rusak, render ulang audio",
                      flush=True)
        # Silence WAJIB sama channel dengan file narasi. Concat
        # demuxer mengambil parameter stream dari file PERTAMA:
        # render full mulai dengan silence stereo sedangkan turn
        # narasi mono, sehingga frame mono berikutnya terbaca
        # sebagai stereo dan durasi narasi jadi dua kali lipat
        # (2053,7 dtk untuk timeline 1027,35 dtk; scene 18-19
        # naratornya hilang/tertinggal jauh, Arthur 2026-12-27).
        # Render scene langsung mulai dengan turn mono sehingga
        # tidak kena. Nama cache memuat channel agar silence
        # stereo lama di work/ tidak terpakai lagi.
        narr_channels = 1
        if have:
            r = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "a:0",
                 "-show_entries", "stream=channels", "-of", "csv=p=0",
                 str(have[0][1])], capture_output=True, text=True)
            try:
                narr_channels = max(1, int(r.stdout.strip()))
            except Exception:
                narr_channels = 1
        sil_layout = "mono"
        sil_cache = {}
        def sil(sec):
            # Silence WAJIB FLAC frame_size 4096, sama format dengan
            # narasi 775 FLAC: concat demuxer campuran WAV+FLAC rusak
            # senyap (durasi runtuh, rc tetap 0) — blocker child
            # kompres narasi 2026-12-24, fix terverifikasi mereka.
            key = round(sec, 3)
            if key not in sil_cache:
                p = self.work / f"sil_{sil_layout}_{int(key * 1000)}.flac"
                if not p.exists():
                    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                         "-i", f"anullsrc=r={self.sample_rate}:cl={sil_layout}",
                         "-t", str(key),
                         "-c:a", "flac", "-frame_size", "4096", str(p)])
                sil_cache[key] = p
            return sil_cache[key]
        # Normalisasi SEMUA turn ke FLAC uniform mono frame_size
        # 4096 di cache. Akar bug scene18-19/subtitle drift ID:
        # concat demuxer memakai max_blocksize file pertama sebagai
        # cap; turn FLAC berikutnya dengan blocksize lebih besar
        # frame-nya dibuang diam-diam (rc tetap 0, stderr
        # "blocksize > cap/decode_frame() failed"), durasi narasi
        # runtuh jauh sebelum scene akhir. Silence saja tidak cukup
        # karena scene tunggal mulai dengan turn pertama.
        def _uniform_flac_key(src):
            # Kunci cache WAJIB memuat sidik jari ISI, bukan cuma
            # size+mtime (detik): narasi direkam ulang dengan durasi
            # sama dalam sedetik yang sama akan memakai FLAC cache
            # LAMA -> narator menyanyikan versi lama.
            key = hashlib.sha256(
                f"{src}|{self._asset_stamp(src)}|"
                f"{content_fingerprint(src)}|{self.sample_rate}"
                .encode()).hexdigest()[:24]
            return self.work / "cache" / f"narr_uniform_{key}.flac"

        _flac_jobs = [(p, _uniform_flac_key(p)) for _t, p in have]
        with Phase("audio: normalisasi FLAC narasi"):
            uniform_flac_batch(_flac_jobs, sample_rate=self.sample_rate)
        have = [(t, _uniform_flac_key(p)) for t, p in have]
        parts, cursor = [], 0.0
        for t, p in have:
            if t["start"] > cursor + 0.01:
                parts.append(sil(round(t["start"] - cursor, 3)))
            parts.append(p)
            cursor = t["end"]
        if cursor < self.duration - 0.01:
            parts.append(sil(round(self.duration - cursor, 3)))
        if not parts:
            parts = [sil(round(self.duration, 3))]
        lst = self.work / f"narration_concat_{lang}_{layers}.txt"
        lst.write_text("\n".join(f"file '{p}'" for p in parts))
        dur = self.duration
        # Concat narasi WAJIB dirender dulu ke WAV stereo tunggal.
        # Langsung memakai concat demuxer (FLAC mono per turn +
        # silence stereo) sebagai input filter graph mix membuat
        # amix/adeclick memakan sampel di tiap batas file: narasi
        # bergeser makin awal ~0,3 dtk/turn (preview 2026-12-27
        # scene 1 turn 8 maju 2,5 dtk, oneshot menimpa narasi,
        # subtitle lepas). Transcode sederhana concat->WAV tepat
        # durasinya; WAV itu yang masuk mix.
        narr_raw = self.work / f"narration_concat_{lang}_{layers}_raw.wav"
        with Phase("audio: concat narasi"):
            _out, _err = run(["ffmpeg", "-y", "-v", "error", "-f", "concat",
                 "-safe", "0", "-i", str(lst), "-af",
                 f"aresample={self.sample_rate},asetpts=PTS-STARTPTS",
                 "-ar", str(self.sample_rate), "-ac", "2",
                 "-c:a", "pcm_s16le", str(narr_raw)],
                "audio: concat narasi ke WAV stereo",
                total_s=dur, base_pct=progress_base,
                span_pct=progress_span * 0.15)
        if "decode_frame" in _err or "blocksize" in _err:
            raise SystemExit(
                "concat narasi: ffmpeg membuang frame FLAC "
                "(blocksize/decode_frame di stderr); render dihentikan, "
                "narator tidak boleh hilang diam-diam.")
        concat_dur = probe_dur(narr_raw)
        if abs(concat_dur - dur) > 0.25:
            raise SystemExit(
                f"concat narasi rusak: durasi {concat_dur:.2f} dtk, "
                f"timeline {dur:.2f} dtk. Cek channel/sample-rate "
                "file narasi vs silence; render dihentikan agar "
                "narator tidak hilang di scene akhir.")
        # Staging narasi: "inline" = trim/pad langsung di graph mix
        # (hemat satu pass WAV penuh), "wav" = jalur lama
        # (concat -> WAV -> trim/pad WAV) yang dipakai sebagai
        # REFERENSI pembanding di test regresi: kedua jalur wajib
        # menghasilkan berkas WAV yang identik byte per byte.
        _staging = (os.environ.get("LOTM_NARR_STAGING", "inline")
                    or "inline").strip().lower()
        if _staging == "wav":
            narr_wav = self.work / f"narration_concat_{lang}_{layers}.wav"
            run(["ffmpeg", "-y", "-v", "error", "-i", str(narr_raw), "-af",
                 f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
                 f"apad=whole_dur={dur:.3f}",
                 "-ar", str(self.sample_rate), "-ac", "2",
                 "-c:a", "pcm_s16le", str(narr_wav)])
            narr_input, narr_pre = narr_wav, ""
        else:
            # Trim/pad narasi DI DALAM graph mix: sampel sama dengan
            # jalur WAV (rantai atrim->asetpts->apad identik), tanpa
            # menulis+ membaca ulang WAV stereo sepanjang part.
            narr_input = narr_raw
            narr_pre = (f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
                        f"apad=whole_dur={dur:.3f},")
        inputs = ["-i", str(narr_input)]
        filt = [f"[0:a]{narr_pre}aresample={self.sample_rate},{NARR_CHAIN},"
                f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
                f"volume={0.0 if layers == 'bgm-sfx' else float(cfg['narration_volume']):.3f}[narr]"]
        main_inputs = ["narr"]
        if music_path and layers != "narrator":
            mi = len([i for i in inputs if i == "-i"])
            inputs += ["-i", str(music_path)]
            # Musik pendek: copy berikutnya masuk crossfade
            # 3 dtk sebelum copy habis, jangan putus mendadak (break).
            mdur = probe_dur(music_path) or dur
            xf = 3.0
            step = max(mdur - xf, 1.0)
            copies = []
            k = 0
            while k * step < dur:
                copies.append(k)
                k += 1
            if len(copies) == 1:
                filt.append(f"[{mi}:a]aresample={self.sample_rate}[mus0]")
            else:
                filt.append(f"[{mi}:a]aresample={self.sample_rate},asplit={len(copies)}"
                            + "".join(f"[mus{k}]" for k in copies))
            copy_labels = []
            for k in copies:
                start_k = k * step
                seg = min(mdur, dur - start_k + (xf if k < copies[-1] else 0))
                chain = f"[mus{k}]atrim=0:{seg:.3f},asetpts=PTS-STARTPTS"
                if k == 0:
                    # fade-in HANYA copy pertama; afade sesudah amix
                    # membunuh semua copy loop berikutnya (bug Rites
                    # senyap sesudah putaran pertama, Arthur 2026-12-27)
                    chain += ",afade=t=in:st=0:d=1.2"
                if k > 0:
                    chain += f",afade=t=in:st=0:d={xf}"
                if k < copies[-1]:
                    chain += f",afade=t=out:st={step:.3f}:d={xf}"
                if start_k > 0:
                    chain += f",adelay={int(start_k * 1000)}|{int(start_k * 1000)}"
                chain += f"[musf{k}]"
                filt.append(chain)
                copy_labels.append(f"musf{k}")
            mult = (music_loop_multiplier_expr(
                        [(r[1], r[2]) for r in loop_ranges], cfg)
                    if music_loop_multiplier_expr else "1")
            fade_out = (f",afade=t=out:st={max(dur - 2.5, 0):.3f}:d=2.5"
                        if dur > 5 else "")
            filt.append(
                "".join(f"[{x}]" for x in copy_labels)
                + f"amix=inputs={len(copy_labels)}:duration=longest:"
                  f"dropout_transition=0:normalize=0,atrim=0:{dur:.3f},"
                  f"volume='{float(music.get('gain', cfg['music_volume'])):.3f}*{mult}':eval=frame"
                  f"{fade_out}[music]")
            main_inputs.append("music")
        for mi2, cue in enumerate(
                self._music_cues() if layers != "narrator" else []):
            cue_path = self.resolve(cue["file"])
            if not cue_path or not cue_path.exists():
                print(f"PERINGATAN: music cue tidak ada: {cue['file']}",
                      flush=True)
                continue
            a = max(0.0, float(cue.get("start_at") or 0.0))
            b = min(dur, float(cue.get("end_at") or dur))
            if b <= a:
                continue
            ii = len([i for i in inputs if i == "-i"])
            inputs += (["-stream_loop", "-1"] if cue.get("loop", True)
                       else []) + ["-i", str(cue_path)]
            vol = float(cue.get("volume", cfg["music_volume"]))
            chain = (f"[{ii}:a]aresample={self.sample_rate},"
                     f"atrim=0:{b - a:.3f},asetpts=PTS-STARTPTS")
            if cue.get("fade_in_seconds"):
                chain += f",afade=t=in:st=0:d={float(cue['fade_in_seconds']):.3f}"
            if cue.get("fade_out_seconds"):
                fo = float(cue["fade_out_seconds"])
                chain += f",afade=t=out:st={max(0.0, b - a - fo):.3f}:d={fo:.3f}"
            if cue.get("ducking"):
                # ducking generik: volume turun saat turn narasi aktif
                ranges = "+".join(
                    f"between(t,{t['start']:.2f},{t['end']:.2f})"
                    for t in self.turns
                    if t["end"] > a and t["start"] < b) or "0"
                chain += (f",volume='{vol:.3f}*(1-0.45*min(1,{ranges}))'"
                          f":eval=frame")
            else:
                chain += f",volume={vol:.3f}"
            if a > 0:
                chain += f",adelay={int(a * 1000)}|{int(a * 1000)}"
            lab = f"muscue{mi2}"
            filt.append(chain + f"[{lab}]")
            main_inputs.append(lab)
            print(f"music cue {cue['file']} t={a:.1f}-{b:.1f}dtk "
                  f"volume={vol:g} ducking={bool(cue.get('ducking'))}",
                  flush=True)
        filt.append("".join(f"[{x}]" for x in main_inputs)
                    + f"amix=inputs={len(main_inputs)}:duration=longest:"
                      f"dropout_transition=0:normalize=0,atrim=0:{dur:.3f},"
                      f"{MAIN_COMP}[main]")
        # --- cue SFX: input per file unik, asplit per cue/rentang ---
        sfx_idx = {}
        for fn in sfx_files:
            sfx_idx[fn] = len([i for i in inputs if i == "-i"])
            if fn.startswith("looping/"):
                inputs += ["-stream_loop", "-1", "-i",
                           str(self.resolve(f"{self._asset_dir('sfx_dir', 'assets/sfx')}/{fn}"))]
            else:
                inputs += ["-i", str(self.resolve(f"{self._asset_dir('sfx_dir', 'assets/sfx')}/{fn}"))]
        cue_counts = {}
        for cue in oneshots:
            cue_counts[cue["file"]] = cue_counts.get(cue["file"], 0) + 1
        for fn, *_ in loop_ranges:
            cue_counts[fn] = cue_counts.get(fn, 0) + 1
        split_labels = {}
        for fi, (fn, cnt) in enumerate(cue_counts.items()):
            if cnt == 1:
                split_labels[fn] = [f"{sfx_idx[fn]}:a"]
            else:
                # Label harus unik antar-file juga, bukan hanya
                # antar-cue file yang sama.
                labs = [f"sfxsrc{fi}_{j}" for j in range(cnt)]
                filt.append(f"[{sfx_idx[fn]}:a]asplit={cnt}"
                            + "".join(f"[{x}]" for x in labs))
                split_labels[fn] = labs
        used = {}
        def next_src(fn):
            j = used.get(fn, 0)
            used[fn] = j + 1
            return split_labels[fn][j]
        shot_labels = []
        for ci, cue in enumerate(oneshots):
            start = max(cue["start"], 0.0)
            expr = (singleshot_volume_expr(start, cue["file"], cfg)
                    if singleshot_volume_expr
                    else f"{float(cfg['singleshot_volume']):.3f}")
            lab = f"shot{ci}"
            mult = float(1.0 if cue.get("volume") is None else cue["volume"])
            chain = (f"[{next_src(cue['file'])}]aresample={self.sample_rate}")
            if cue.get("fade_in_seconds"):
                chain += f",afade=t=in:st=0:d={float(cue['fade_in_seconds']):.3f}"
            if cue.get("fade_out_seconds"):
                fo = float(cue["fade_out_seconds"])
                sdur = probe_dur(self.resolve(
                    f"{self._asset_dir('sfx_dir', 'assets/sfx')}/{cue['file']}"))
                chain += (f",afade=t=out:st={max(0.0, sdur - fo):.3f}"
                          f":d={fo:.3f}")
            if cue.get("pan") is not None:
                chain += f",stereotools=balance_in={float(cue['pan']):.3f}"
            chain += (f",adelay={int(start * 1000)}|{int(start * 1000)},"
                      f"volume='{mult:.3f}*({expr})':eval=frame[{lab}]")
            filt.append(chain)
            shot_labels.append(lab)
            print(f"sfx oneshot {cue['file']} di t={start:.2f}dtk "
                  f"(cue_turn {cue.get('cue_turn')}, narasi pause "
                  f"{cue.get('pause_seconds')}dtk)", flush=True)
        loop_labels = []
        for li, (fn, a, b, cue) in enumerate(loop_ranges):
            expr = (loop_volume_expr(a, b, cfg) if loop_volume_expr
                    else f"{float(cfg['loop_volume']):.3f}")
            lab = f"loop{li}"
            # gain setara makeup main supaya balance config tetap;
            # envelope transisi dari sfx_config.py
            mult = float(1.0 if cue.get("volume") is None else cue["volume"])
            pan = (f",stereotools=balance_in={float(cue['pan']):.3f}"
                   if cue.get("pan") is not None else "")
            filt.append(f"[{next_src(fn)}]aresample={self.sample_rate},"
                        f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS{pan},"
                        f"volume='{MAIN_MAKEUP}*{mult:.3f}*({expr})'"
                        f":eval=frame[{lab}]")
            loop_labels.append(lab)
            print(f"sfx loop {fn} kontinu t={a:.2f}-{b:.2f}dtk "
                  f"(volume config {cfg['loop_volume']:.3f}, masuk/keluar halus)", flush=True)
        main_lab = "main"
        extra = list(loop_labels)
        if shot_labels:
            filt.append("".join(f"[{x}]" for x in shot_labels)
                        + f"amix=inputs={len(shot_labels)}:duration=longest:"
                          f"dropout_transition=0:normalize=0,"
                          f"apad=whole_dur={dur:.3f},atrim=0:{dur:.3f}[shots]")
            # TIDAK ada ducking main oleh oneshot (Arthur 2026-12-27):
            # hanya narasi yang pause, itu pun hanya saat oneshot;
            # musik + loop tetap jalan. sidechaincompress lama menahan
            # gain narasi+musik turun permanen sesudah oneshot pertama
            # sehingga loop terdengar 100% dan narasi/musik hilang.
            # limiter khusus oneshot: beberapa master oneshot peak-nya
            # di atas 0 dBFS (thunder +0,7, splash +2,0, wind +1,8)
            # sehingga bypass makeup tetap clipping/kresek dan
            # menghantam safety limiter final.
            filt.append(f"[shots]{SAFETY_LIMITER}[shots_mix]")
            extra = ["shots_mix"] + extra
        mix_in = [main_lab] + extra
        filt.append("".join(f"[{x}]" for x in mix_in)
                    + f"amix=inputs={len(mix_in)}:duration=longest:"
                      f"dropout_transition=0:normalize=0,"
                      f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS[premaster]")
        raw = self.work / (Path(out_name).stem + "_raw.wav")
        script = self.work / f"filter_audio_{lang}_{layers}.txt"
        script.write_text(";\n".join(filt))
        with Phase("audio: mix narasi+musik+SFX"):
            run(["ffmpeg", "-y", "-v", "error", *inputs,
                 fc_opt(), str(script), "-map", "[premaster]",
                 "-ar", str(self.sample_rate), "-ac", "2",
                 "-c:a", "pcm_s16le", str(raw)],
                "audio: mix narasi+musik+SFX",
                total_s=dur, base_pct=progress_base + progress_span * 0.15,
                span_pct=progress_span * 0.65)
        with Phase("audio: loudnorm measure"):
            _, err = run(["ffmpeg", "-hide_banner", "-i", str(raw), "-vn",
                          "-af", f"loudnorm=I={self.loudness_lufs:g}:TP={self.true_peak_db:g}:LRA=11:print_format=json",
                          "-f", "null", "-"], "audio: loudnorm measure",
                          total_s=dur,
                          base_pct=progress_base + progress_span * 0.80,
                          span_pct=progress_span * 0.12)
        m = json.loads(re.search(r"\{\s*\"input_i\".*?\n\}", err, re.S).group(0))
        # Gain KONSTAN (bukan loudnorm dynamic = break, dan thunder
        # tidak dihantam ulang kompresor/limiter mastering): naik ke
        # -16 LUFS sebatas TP -1 dB, lalu safety limiter lookahead.
        try:
            gain_db = min(self.loudness_lufs - float(m["input_i"]),
                          -1.0 - float(m["input_tp"]))
        except Exception:
            gain_db = 0.0
        if layers != "full":
            # Stem terpisah mempertahankan balance mix asli supaya
            # narrator + video(bgm+sfx) bisa digabung lagi tanpa
            # salah satu layer jadi terlalu keras/pelan.
            gain_db = 0.0
        gain_db = max(-12.0, min(12.0, gain_db))
        with Phase("audio: gain + limiter"):
            run(["ffmpeg", "-y", "-v", "error", "-i", str(raw),
                 "-af", f"volume={gain_db:.2f}dB,{SAFETY_LIMITER},aresample={self.sample_rate}",
                 "-ar", str(self.sample_rate), "-ac", "2", str(out)],
                "audio: gain konstan + limiter",
                total_s=dur, base_pct=progress_base + progress_span * 0.92,
                span_pct=progress_span * 0.08)
        _atomic_write_text(meta, json.dumps(
            {"hash": h, "loudnorm_measured": m,
             "constant_gain_db": gain_db,
             "oneshots": oneshots,
             "loop_ranges": loop_ranges}))
        # Guard akhir: durasi audio hasil mix harus sama dengan
        # timeline. Kalau lebih pendek, narator/SFX hilang di scene
        # akhir — gagal loudly, jangan diam-diam saja.
        self._check_audio_duration(out, dur)
        print(f"audio mix {probe_dur(out):.2f}s premaster "
              f"I={m['input_i']} LUFS TP={m['input_tp']} dB, "
              f"gain konstan {gain_db:+.2f} dB -> target -16 LUFS, "
              f"sfx {len(oneshots)} oneshot + {len(loop_ranges)} loop",
              flush=True)
        return out

    def _check_audio_duration(self, out, dur):
        """Durasi audio hasil mix harus sama dengan timeline; kalau
        lebih pendek, narator/SFX hilang di scene akhir — gagal
        loudly, jangan diam-diam saja."""
        got = probe_dur(out)
        if abs(got - dur) > 0.35:
            raise SystemExit(
                f"audio mix tidak lengkap: durasi {got:.2f} dtk vs "
                f"timeline {dur:.2f} dtk. Render dihentikan agar "
                "narator tidak hilang di scene akhir.")
        return got

    def build_subtitles(self, language=None):
        """Subtitle FILE TERPISAH (aturan Arthur 2026-12-21): video bersih
        tanpa subtitle burned. Menghasilkan ASS (PlayRes 1920x1080, 46pt,
        bawah maks 2 baris, istilah kunci emas) + SRT timing sama persis.
        Return (ass_path, srt_path) di work/; assemble() menyalinnya ke
        output/ sejajar nama video."""
        def ts_ass(s):
            return f"{int(s // 3600)}:{int(s % 3600 // 60):02d}:{s % 60:05.2f}"
        def ts_srt(s):
            ms = int(round(s * 1000))
            return (f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:"
                    f"{ms // 1000 % 60:02d},{ms % 1000:03d}")
        def wrap(text):
            # maks 2 baris: chunk dibatasi <=104 char, wrap 54 char/baris
            words, lines, cur = text.split(), [], ""
            for w in words:
                if len(cur) + len(w) + 1 > 54 and cur:
                    lines.append(cur); cur = w
                else:
                    cur = (cur + " " + w).strip()
            if cur:
                lines.append(cur)
            return lines[:2] if len(lines) <= 2 else [lines[0], " ".join(lines[1:])]
        def chunks(text):
            if len(text) <= 104:
                return [text]
            words, out, cur = text.split(), [], ""
            for w in words:
                if len(cur) + len(w) + 1 > 100 and cur:
                    out.append(cur); cur = w
                else:
                    cur = (cur + " " + w).strip()
            if cur:
                out.append(cur)
            return out
        ass = ["[Script Info]", "ScriptType: v4.00+", "PlayResX: 1920",
               "PlayResY: 1080", "", "[V4+ Styles]",
               "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
               "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
               "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
               "MarginL, MarginR, MarginV, Encoding",
               f"Style: Default,Arial,{self.subtitle_pt},&H00FFFFFF,&H000000FF,&H00000000,&H64000000,"
               "-1,0,0,0,100,100,0,0,1,3,1,2,120,120,48,1", "",
               "[Events]",
               "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
        lang = str(language or self.language).lower()
        turns = self.turns
        if lang != self.language:
            rows = self._language_rows(lang)
            turns = []
            for t in self.turns:
                row = rows.get(int(t["n"]))
                if row is None:
                    raise SystemExit(
                        f"manifest bahasa {lang} tidak punya turn {t['n']}")
                turns.append({**t, "subtitle": row.get("text", ""),
                              "speaker": row.get("speaker", t.get("speaker"))})
        srt, cue = [], 0
        for t in turns:
            text = (t.get("subtitle") or "").strip()
            if not any(c.isalnum() for c in text):
                continue
            label, color, inner = speaker_label(t.get("speaker"))
            prefix = f"{label}: " if label else ""
            cs = chunks(prefix + text)
            total = sum(len(c) for c in cs) or 1
            cur = t["start"]
            for ci, c in enumerate(cs):
                end = min(t["end"], cur + (t["end"] - t["start"]) * len(c) / total)
                lines = wrap(c)
                gold = ([] if label else
                        t.get("gold") or gold_for(
                            c, getattr(self, "subtitle_key_terms", [])))
                glines = list(lines)  # SRT tetap polos tanpa tag ASS
                for g in gold:
                    glines = [re.sub(re.escape(g),
                                     r"{\\c&H004DD7FF&}" + g + r"{\\c&H00FFFFFF&}",
                                     ln, flags=re.I) for ln in glines]
                if label and ci == 0 and glines:
                    glines[0] = re.sub(
                        "^" + re.escape(prefix),
                        r"{\\b1\\c&H00" + color + r"&}" + prefix +
                        r"{\\b0\\c&H00FFFFFF&}",
                        glines[0], count=1)
                if inner:
                    glines = [r"{\i1}" + ln + r"{\i0}" for ln in glines]
                ass.append(f"Dialogue: 0,{ts_ass(cur)},{ts_ass(end)},Default,,0,0,0,,"
                           + "\\N".join(glines))
                cue += 1
                srt += [str(cue), f"{ts_srt(cur)} --> {ts_srt(end)}",
                        *lines, ""]
                cur = end
        ass_path = self.work / f"subtitle-{lang}.ass"
        srt_path = self.work / f"subtitle-{lang}.srt"
        ass_path.write_text("\n".join(ass) + "\n", encoding="utf-8")
        srt_path.write_text("\n".join(srt), encoding="utf-8")
        print(f"subtitle terpisah: {cue} cue ASS {self.subtitle_pt}pt + SRT "
              f"(video bersih tanpa subtitle burned)", flush=True)
        return ass_path, srt_path

    # ---------- final ----------
    def _output_stem(self, suffix=""):
        if self.scene_sel:
            sel = "-".join(f"scene{n:03d}" for n in self.scene_sel)
            ctx = re.sub(r"[^a-z0-9-]+", "-",
                         self.context_name.lower()).strip("-")
            if ctx.startswith((f"{self.part}-",)):
                base = f"context-{ctx}"
            else:
                base = (f"context-{self.part}-"
                        f"{ctx + '-' if ctx else ''}{sel}")
        elif self.mode == "production":
            base = f"production-{self.part}"
        elif self.mode == "draft":
            base = f"draft-{self.part}"
        else:
            base = f"{self.mode}-{self.part}"
        return f"{base}-{self.language}-{self.render_mode}{suffix}"

    def assemble(self, seg_files, audio, subtitles, mux_subtitle=None,
                 out_name=None):
        if out_name:
            out = self.output_dir / out_name
        elif self.out_override:
            out = Path(os.path.expanduser(self.out_override))
            if not out.is_absolute():
                out = ROOT / out
        else:
            out = self.output_dir / (
                f"{self._output_stem()}-{self.W}x{self.H}.mp4")
        out.parent.mkdir(parents=True, exist_ok=True)
        # Checkpoint output final: encode CRF33 satu pass atas part
        # penuh itu mahal (puluhan menit). Kalau segmen + audio +
        # subtitle + parameter encode tidak berubah, output yang sudah
        # ada dipakai lagi (resume) — tidak render ulang final.
        final_meta = out.with_suffix(".final.json")
        _seg_ids = [(str(f), self._asset_stamp(f),
                     content_fingerprint(f)) for f, _ in seg_files]
        _sub_ids = [(str(s), self._asset_stamp(s),
                     content_fingerprint(s)) for s in subtitles]
        final_hash = hashlib.sha256(json.dumps(
            [VERSION, self.mode, self.part, self.language, self.render_mode,
             self.W, self.H, self.fps, self.fin_crf, self.fin_preset,
             self.audio_bitrate, self.sample_rate,
             round(self.duration, 3), bool(mux_subtitle),
             _seg_ids, self._asset_stamp(audio),
             content_fingerprint(audio), _sub_ids],
            sort_keys=True, default=str).encode()).hexdigest()
        if not self._final_checkpoint(out, final_hash):
            self._encode_final(seg_files, audio, mux_subtitle, out,
                               final_hash, final_meta)
        print(f"100.0% selesai {out} dur={probe_dur(out):.2f}s "
              f"size={out.stat().st_size}", flush=True)
        import shutil
        for sub in subtitles:
            _lang = sub.stem.rsplit("-", 1)[-1]
            dest = out.with_name(
                f"{out.stem}-{_lang}{sub.suffix}"
                if _lang in LANGUAGES else out.with_suffix(sub.suffix).name)
            shutil.copyfile(sub, dest)
            print(f"subtitle terpisah: {dest} size={dest.stat().st_size}",
                  flush=True)
        return out

    def _final_checkpoint(self, out, final_hash):
        """True bila output final boleh dipakai apa adanya.

        Encode final (CRF33 atas part penuh) mahal; kalau segmen +
        audio + subtitle + parameter encode sama persis, output yang
        sudah ada dipakai lagi (resume) tanpa render ulang."""
        meta = out.with_suffix(".final.json")
        if not (out.exists() and meta.exists()):
            return False
        try:
            m = json.loads(meta.read_text())
        except Exception:
            return False
        if m.get("hash") != final_hash:
            return False
        return abs(probe_dur(out) - self.duration) < 1.0

    def _encode_final(self, seg_files, audio, mux_subtitle, out,
                      final_hash, final_meta):
        """Encode final (segmen + audio [+ subtitle track]) jadi file
        output. Dipisah dari assemble() supaya checkpoint output final
        bisa melewati encode ini tanpa mengubah hasil visual/audio."""
        inputs = []
        for f, _ in seg_files:
            inputs += ["-i", str(f)]
        # batas segmen: scene pertama grup berikutnya menentukan transisi
        offsets, gi = [], 0
        for g in self.seg_groups[:-1]:
            gi += len(g)
            offsets.append(self.trans_side(self.scenes[gi]))
        label_idx = None
        title_idxs = []
        if self.mode in ("preview", "proof"):
            label_idx = len(seg_files)
            inputs += ["-i", str(self.label_png())]
            for i, sc in enumerate(self.scenes):
                title = sc.get("title") or sc.get("label")
                if title:
                    title_idxs.append((len(seg_files) + 1 + len(title_idxs),
                                       title, sc["start"], sc["end"]))
                    inputs += ["-i", str(self.scene_title_png(title))]
        audio_idx = len(seg_files) + (1 if label_idx is not None else 0) + len(title_idxs)
        inputs += ["-i", str(audio)]
        subtitle_idx = None
        if mux_subtitle:
            subtitle_idx = audio_idx + 1
            inputs += ["-i", str(mux_subtitle)]
        filters = []
        cur, acc = "0:v", seg_files[0][1]
        for i, (_, d) in enumerate(seg_files[1:], 1):
            xf = 2 * offsets[i - 1]
            nxt = f"fxf{i}"
            filters.append(f"[{cur}][{i}:v]xfade=transition=fade:duration={xf:.3f}:"
                           f"offset={acc - xf:.3f}[{nxt}]")
            acc = acc + d - xf
            cur = nxt
        if label_idx is not None:
            filters.append(f"[{label_idx}:v]loop=loop=-1:size=1:start=0,fps={FPS}[lbl]")
            filters.append(f"[{cur}][lbl]overlay=0:0[vlab]")
            cur = "vlab"
            # title per scene di bawah label global, tampil hanya di rentang scene-nya
            title_y = max(28, int(96 * self.W / 1920.0))
            for j, (tidx, _title, t0, t1) in enumerate(title_idxs):
                filters.append(f"[{tidx}:v]loop=loop=-1:size=1:start=0,fps={FPS}[ttl{j}]")
                filters.append(
                    f"[{cur}][ttl{j}]overlay=0:{title_y}:"
                    f"enable='between(t,{t0:.3f},{max(t0, t1 - 0.01):.3f})'[vttl{j}]")
                cur = f"vttl{j}"
        # subtitle TIDAK dibakar ke video (aturan Arthur 2026-12-21):
        # file ASS/SRT terpisah diekspor sejajar nama video di bawah.
        filters.append(f"[{cur}]format=yuv420p[vout]")
        script = self.work / "filter_final.txt"
        script.write_text(";\n".join(filters))
        with Phase("encode final"):
            run(["ffmpeg", "-y", "-v", "error", *filter_threads(), *inputs,
             fc_opt(), str(script),
             "-map", "[vout]", "-map", f"{audio_idx}:a",
             *([ "-map", f"{subtitle_idx}:s",
                 "-c:s", "mov_text",
                 "-metadata:s:s:0", f"language={self.language}",
                 "-metadata:s:s:0",
                 f"title={'Bahasa Indonesia' if self.language == 'id' else 'English'}"]
               if subtitle_idx is not None else []),
             "-t", f"{self.duration:.3f}",
             "-c:v", "libx264", "-preset", self.fin_preset, "-crf", self.fin_crf,
             "-pix_fmt", "yuv420p", "-r", str(FPS),
             "-c:a", "aac", "-b:a", self.audio_bitrate, "-ar", str(self.sample_rate), "-ac", "2",
             "-movflags", "+faststart", str(out)],
            "final encode bersih + AAC256", total_s=self.duration,
            base_pct=85, span_pct=15)
        _atomic_write_text(final_meta, json.dumps(
            {"hash": final_hash, "duration": self.duration}))
        return out

    # ---------- render per segment merge-ready + merge stream-copy ----------
    def segment_bounds(self):
        """[(start,end)] tiap segmen dari timeline (batas scene)."""
        return [(g[0]["start"], g[-1]["end"]) for g in self.seg_groups]

    def render_merge_ready_segment(self, gi, outdir=None):
        """Render satu segmen sebagai file merge-ready: potongan persis
        [start,end) video final (termasuk separuh crossfade biasa di
        kedua batas, dari checkpoint segmen tetangga) + audio slice, encode
        parameter identik antar-segmen (960x540 draft, CRF final,
        yuv420p 30fps, AAC 256k 48kHz stereo, keyframe di frame 0)
        sehingga merge cukup stream-copy tanpa re-encode."""
        offsets, n = [], 0
        for g in self.seg_groups:
            offsets.append(n); n += len(g)
        idxs = [j for j in (gi - 1, gi, gi + 1)
                if 0 <= j < len(self.seg_groups)]
        seg_files = {j: self.render_segment(j, self.seg_groups[j],
                                            offsets[j]) for j in idxs}
        audio = self.build_audio()
        start, end = self.segment_bounds()[gi]
        hb = 0.0 if gi == 0 else self.trans_side(self.seg_groups[gi][0])
        # rantai xfade checkpoint tetangga -> trim ke [start,end)
        inputs, filters = [], []
        for j in idxs:
            inputs += ["-i", str(seg_files[j][0])]
        cur, acc = "0:v", seg_files[idxs[0]][1]
        # waktu mulai rantai: batas segmen pertama di rantai - handle-nya
        chain_start = self.segment_bounds()[idxs[0]][0] - (
            0.0 if idxs[0] == 0 else self.trans_side(self.seg_groups[idxs[0]][0]))
        for k, j in enumerate(idxs[1:], 1):
            xf = 2 * self.trans_side(self.seg_groups[j][0])
            nxt = f"sxf{k}"
            filters.append(f"[{cur}][{k}:v]xfade=transition=fade:"
                           f"duration={xf:.3f}:offset={acc - xf:.3f}[{nxt}]")
            acc = acc + seg_files[j][1] - xf
            cur = nxt
        trim0 = start - chain_start
        filters.append(f"[{cur}]trim=start={trim0:.3f}:duration={end-start:.3f},"
                       f"setpts=PTS-STARTPTS,format=yuv420p[vout]")
        audio_idx = len(idxs)
        inputs += ["-i", str(audio)]
        filters.append(f"[{audio_idx}:a]atrim=start={start:.3f}:end={end:.3f},"
                       f"asetpts=PTS-STARTPTS[aout]")
        outdir = Path(outdir) if outdir else ROOT / "output" / "segments" / self.part
        outdir.mkdir(parents=True, exist_ok=True)
        out = outdir / f"seg{gi:03d}.mp4"
        script = self.work / f"filter_mergeseg{gi:03d}.txt"
        script.write_text(";\n".join(filters))
        run(["ffmpeg", "-y", "-v", "error", *filter_threads(),
             *inputs, fc_opt(), str(script),
             "-map", "[vout]", "-map", "[aout]",
             "-t", f"{end-start:.3f}",
             "-c:v", "libx264", "-preset", self.fin_preset,
             "-crf", self.fin_crf, "-pix_fmt", "yuv420p", "-r", str(FPS),
             "-g", "250", "-sc_threshold", "0",
             "-force_key_frames", "expr:eq(n,0)",
             "-video_track_timescale", "30000",
             "-c:a", "aac", "-b:a", self.audio_bitrate, "-ar", str(self.sample_rate), "-ac", "2",
             "-movflags", "+faststart", str(out)],
            f"segment merge-ready {gi+1}/{len(self.seg_groups)}",
            total_s=end - start)
        print(f"segment {gi+1} [{start:.2f}-{end:.2f}] -> {out} "
              f"dur={probe_dur(out):.3f}s size={out.stat().st_size}",
              flush=True)
        return out

    def merge_segments(self, segdir=None, out=None):
        """Merge stream-copy semua segNNN.mp4 merge-ready jadi part utuh.
        Cek parameter encode identik + durasi total + sambungan."""
        segdir = Path(segdir) if segdir else self.output_dir / "segments" / self.part
        files = sorted(segdir.glob("seg*.mp4"))
        if len(files) != len(self.seg_groups):
            raise SystemExit(f"merge: {len(files)} file segment di {segdir}, "
                             f"harap {len(self.seg_groups)}")
        def params(f):
            r = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries",
                 "stream=codec_name,width,height,pix_fmt,r_frame_rate,"
                 "sample_rate,channels", "-of", "json", str(f)],
                capture_output=True, text=True)
            return json.loads(r.stdout)["streams"]
        base = params(files[0])
        total = 0.0
        for f in files:
            if params(f) != base:
                raise SystemExit(f"merge: parameter encode beda di {f.name}")
            total += probe_dur(f)
        out = Path(out) if out else ROOT / "output" / \
            f"draft-v5g02-{self.part}-{self.W}x{self.H}-merged.mp4"
        lst = self.work / "merge_list.txt"
        lst.write_text("".join(f"file '{f.resolve()}'\n" for f in files))
        run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
             "-i", str(lst), "-c", "copy", "-movflags", "+faststart",
             str(out)], "merge stream-copy", total_s=total)
        dur = probe_dur(out)
        print(f"merge {len(files)} segment stream-copy -> {out} "
              f"dur={dur:.3f}s (jumlah segment {total:.3f}s, "
              f"timeline {self.duration:.3f}s) size={out.stat().st_size}",
              flush=True)
        if abs(dur - self.duration) > 1.0:
            raise SystemExit("merge: durasi hasil beda >1dtk dari timeline")
        return out


    def run_all(self):
        """Render penuh. Ringkasan profiling per fase dicetak di
        akhir (LOTM_PROFILE=1) — alat untuk Enhancement-1
        (profiling dulu, baru optimasi)."""
        try:
            return self._run_all()
        finally:
            print_profile()

    def _run_all(self):
        print(f"mode={self.mode} part={self.part} scenes={len(self.scenes)} "
              f"segments={len(self.seg_groups)} duration={self.duration:.1f}s "
              f"out={self.W}x{self.H} canvas={self.CW}x{self.CH} (SS={self.ss}) "
              f"jobs={self.jobs}", flush=True)
        offsets, n = [], 0
        for g in self.seg_groups:
            offsets.append(n); n += len(g)
        # Progress granular: bobot segmen = durasi video segmen,
        # persen 0..80 naik mengikuti frame tiap segmen.
        _weights = []
        for _gi, _g in enumerate(self.seg_groups):
            _w = sum(s["end"] - s["start"] for s in _g)
            if _gi > 0:
                _w += self.trans_side(_g[0])
            if _gi < len(self.seg_groups) - 1:
                _w += self.trans_side(self.scenes[offsets[_gi] + len(_g)])
            _weights.append(_w)
        self.progress = RenderProgress(_weights, span_pct=80.0)
        print(f"0.0% mulai render {len(self.seg_groups)} segmen "
              f"({sum(_weights):.1f}dtk video terpilih)", flush=True)
        if self.jobs > 1 and len(self.seg_groups) > 1:
            with ThreadPoolExecutor(max_workers=self.jobs) as ex:
                seg_files = list(ex.map(
                    lambda a: self.render_segment(a[0], a[1], a[2]),
                    [(i, g, offsets[i]) for i, g in enumerate(self.seg_groups)]))
        else:
            seg_files = [self.render_segment(i, g, offsets[i])
                         for i, g in enumerate(self.seg_groups)]
        print("80.0% semua segmen selesai", flush=True)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        if self.render_mode == "video":
            print("81.0% audio video: BGM + SFX saja, tanpa narator; "
                  "pause oneshot mengikuti timing bahasa "
                  f"{self.language}", flush=True)
            audio = self.build_audio(
                layers="bgm-sfx", out_name="mix-bgm-sfx.wav",
                progress_base=81.0, progress_span=4.0)
            return self.assemble(seg_files, audio, [])
        if self.render_mode == "all":
            print("81.0% semua elemen terpisah: video BGM+SFX, "
                  "narator EN+ID, subtitle EN+ID", flush=True)
            video_audio = self.build_audio(
                layers="bgm-sfx", out_name="mix-bgm-sfx.wav",
                progress_base=81.0, progress_span=1.3)
            video = self.assemble(
                seg_files, video_audio, [],
                out_name=(f"{self._output_stem('-video-bgm-sfx')}"
                          f"-{self.W}x{self.H}.mp4"))
            outputs = [video]
            import shutil
            for _li, lang in enumerate(LANGUAGES):
                narr = self.build_audio(
                    layers="narrator", language=lang,
                    out_name=f"mix-narrator-{lang}.wav",
                    progress_base=82.3 + _li * 1.3, progress_span=1.3)
                dest = self.output_dir / (
                    f"{self._output_stem(f'-narrator-{lang}')}.wav")
                shutil.copyfile(narr, dest)
                outputs.append(dest)
                for sub in self.build_subtitles(language=lang):
                    sdest = self.output_dir / (
                        f"{self._output_stem(f'-subtitle-{lang}')}"
                        f"{sub.suffix}")
                    shutil.copyfile(sub, sdest)
                    outputs.append(sdest)
            for out in outputs:
                print(f"output terpisah: {out} "
                      f"size={out.stat().st_size}", flush=True)
            return outputs
        print("81.0% tahap audio: mix narasi + musik + SFX", flush=True)
        audio = self.build_audio()
        print("84.0% tahap subtitle terpisah", flush=True)
        with Phase("subtitle terpisah"):
            subtitles = self.build_subtitles()
        print("85.0% tahap assembling + final encode", flush=True)
        if self.render_mode == "merge-all":
            # Tepat satu bahasa: narator + subtitle bahasa terpilih
            # ikut di-mux sebagai track subtitle pilihan (bukan
            # burned); file ASS/SRT terpisah tetap diekspor.
            return self.assemble(seg_files, audio, subtitles,
                                 mux_subtitle=subtitles[1])
        return self.assemble(seg_files, audio, subtitles)

    def run_audio_or_subtitle_only(self):
        self.output_dir.mkdir(parents=True, exist_ok=True)
        import shutil
        outputs = []
        if self.render_mode == "narrator":
            audio = self.build_audio(
                layers="narrator",
                out_name=f"mix-narrator-{self.language}.wav",
                progress_base=0.0, progress_span=100.0)
            dest = self.output_dir / f"{self._output_stem()}.wav"
            shutil.copyfile(audio, dest)
            outputs.append(dest)
        if self.render_mode in ("narrator", "subtitle"):
            for sub in self.build_subtitles():
                dest = self.output_dir / (
                    f"{self._output_stem()}-{self.language}{sub.suffix}"
                    if self.render_mode == "subtitle" else
                    f"{self._output_stem()}{sub.suffix}")
                # narrator: subtitle sejajar nama WAV; subtitle saja:
                # nama memuat bahasa dua kali tidak perlu.
                if self.render_mode == "subtitle":
                    dest = self.output_dir / f"{self._output_stem()}{sub.suffix}"
                shutil.copyfile(sub, dest)
                outputs.append(dest)
        for out in outputs:
            print(f"100.0% selesai {out} size={out.stat().st_size}",
                  flush=True)
        return outputs



def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")[:48].strip("-")


def _merge_context_outputs(files, out):
    """Gabung render Context yang menyeberang Part jadi satu file.

    Tiap segmen Part dirender terpisah oleh Renderer part-nya, lalu
    digabung stream-copy (parameter encode sama) + subtitle ASS/SRT
    digeser sesuai durasi segmen sebelumnya."""
    out = Path(out); out.parent.mkdir(parents=True, exist_ok=True)
    lst = out.with_suffix(".concat.txt")
    lst.write_text("".join(f"file '{Path(f).resolve()}'\n" for f in files))
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
         "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(out)],
        "gabung context antar-part stream-copy",
        total_s=sum(probe_dur(f) for f in files))
    # subtitle SRT: nomor ulang + offset waktu
    def _srt_time(v):
        h, m, rest = v.split(":"); sec, ms = rest.split(",")
        return int(h) * 3600 + int(m) * 60 + int(sec) + int(ms) / 1000
    srt_out, cue, offset = [], 0, 0.0
    ass_head, ass_events, offset = None, [], 0.0
    for f in files:
        dur = probe_dur(f)
        srt = Path(f).with_suffix(".srt")
        if srt.exists():
            blocks = re.split(r"\n\s*\n", srt.read_text(encoding="utf-8").strip())
            for block in blocks:
                lines = block.strip().splitlines()
                if len(lines) < 2 or "-->" not in lines[1]:
                    continue
                a, b = [x.strip() for x in lines[1].split("-->")]
                cue += 1
                srt_out += [str(cue),
                            f"{ts_srt(_srt_time(a) + offset)} --> "
                            f"{ts_srt(_srt_time(b) + offset)}",
                            *lines[2:], ""]
        ass = Path(f).with_suffix(".ass")
        if ass.exists():
            for line in ass.read_text(encoding="utf-8").splitlines():
                if line.startswith("Dialogue:"):
                    fields = line.split(",", 9)
                    def _ass_time(v):
                        h, m, rest = v.split(":"); sec, cs = rest.split(".")
                        return int(h) * 3600 + int(m) * 60 + int(sec) + int(cs) / 100
                    fields[1] = ts_ass(_ass_time(fields[1]) + offset)
                    fields[2] = ts_ass(_ass_time(fields[2]) + offset)
                    ass_events.append(",".join(fields))
                elif ass_head is None and not line.startswith("Dialogue:"):
                    pass
            if ass_head is None:
                head = []
                for line in ass.read_text(encoding="utf-8").splitlines():
                    if line.startswith("Dialogue:"):
                        break
                    head.append(line)
                ass_head = head
        offset += dur
    if srt_out:
        out.with_suffix(".srt").write_text("\n".join(srt_out), encoding="utf-8")
    if ass_head is not None:
        out.with_suffix(".ass").write_text(
            "\n".join(ass_head + ass_events) + "\n", encoding="utf-8")
    print(f"context antar-part selesai {out} dur={probe_dur(out):.2f}s "
          f"size={out.stat().st_size}", flush=True)
    return out

def main():
    ap = argparse.ArgumentParser(description="Renderer video cerita (timeline.json + config rendering generik)")
    ap.add_argument("mode", choices=["production", "draft", "preview", "proof"],
                    help="production=FHD 1920x1080 segmen CRF18 -> final CRF33")
    ap.add_argument("part", nargs="?", default="part1",
                    help="partN sesuai timeline (part1, part2, ...)")
    ap.add_argument("--timeline", default=None,
                    help="default timeline.json (proof: timeline.example.json)")
    ap.add_argument("--seconds", type=float, default=0,
                    help="batasi durasi (preview default 50)")
    ap.add_argument("--start", type=float, default=0,
                    help="mulai dari detik ini di part (preview potongan representatif)")
    ap.add_argument("--config", default=None,
                    help="file config render (default config.json root project; "
                         "resolusi/jobs/CRF/dll diatur di sana)")
    ap.add_argument("--width", type=int, default=0,
                    help="lebar output, menang atas config resolution.width "
                         "(draft default 960, preview/proof 1920)")
    ap.add_argument("--height", type=int, default=0,
                    help="tinggi output, menang atas config resolution.height")
    ap.add_argument("--ss", type=float, default=0,
                    help="faktor supersample canvas (default 1.5)")
    ap.add_argument("--jobs", type=int, default=None,
                    help="segmen paralel (default dari config.json, 2)")
    ap.add_argument("--out", default="")
    ap.add_argument("--scene", default="",
                    help="render per konteks: satu scene part ini, mis. "
                         "--scene 3 (output context-<part>-scene003-*.mp4)")
    ap.add_argument("--scenes", default="",
                    help="render per konteks: beberapa scene, mis. "
                         "--scenes 3-5 atau --scenes 3,7 (tidak harus urut)")
    ap.add_argument("--context", default="",
                    help="render Context bernomor per Part (Group > Part > "
                         "Context > Scene), mis. --context part1:1, "
                         "--context part1:1-3, --context part2:1,2,3; "
                         "alias lama juga bisa")
    ap.add_argument("--list-scenes", action="store_true",
                    help="daftar scene part ini (nomor + label), lalu keluar")
    ap.add_argument("--list-contexts", action="store_true",
                    help="daftar Context bernomor Part ini, lalu keluar")
    ap.add_argument("--list-all-contexts", action="store_true",
                    help="dengan --list-contexts: tampilkan semua Part")
    ap.add_argument("--exact-slice", action="store_true",
                    help="render scene persis potongan video final "
                         "(sprite scene pertama tidak stagger ulang)")
    ap.add_argument("--segment", default="",
                    help="render segment merge-ready tertentu: N atau N-M (1-based)")
    ap.add_argument("--merge-segments", action="store_true",
                    help="merge stream-copy output/segments/<part>/seg*.mp4")
    ap.add_argument("--language", choices=list(LANGUAGES), default=None,
                    help="bahasa narasi/subtitle: id atau en "
                         "(default config.language / timeline)")
    ap.add_argument("--render-mode", choices=list(RENDER_MODES),
                    default=None,
                    help="narrator|subtitle|video|merge|all|merge-all "
                         "(default config.render_mode / merge)")
    ap.add_argument("--dummy-manifest", action="store_true",
                    help="uji scene pendek tanpa manifest narasi "
                         "(timing dummy + narasi silence, bukan final)")
    ap.add_argument("--dummy-turn-seconds", type=float, default=1.2,
                    help="durasi per turn dummy (default 1,2 dtk)")
    ap.add_argument("--seg-preset", default="",
                    help="preset x264 segmen (production default veryfast)")
    ap.add_argument("--final-preset", default="",
                    help="preset x264 final (default config encode.final_preset)")
    ap.add_argument("--seg-crf", default="",
                    help="CRF segmen (default config encode.segment_crf)")
    ap.add_argument("--final-crf", default="",
                    help="CRF final (default config encode.final_crf)")
    a = ap.parse_args()
    # Timeline sederhana timeline.json adalah input renderer dinamis
    # (Arthur 2026-12-23/24); nama lama hanya fallback bila ada.
    if a.timeline:
        timeline = a.timeline
    elif a.mode == "proof":
        timeline = "timeline.example.json"
    elif (ROOT / "timeline.json").exists():
        timeline = "timeline.json"
    elif a.mode in ("production", "draft"):
        timeline = f"timeline-{a.part}.json"
    else:
        timeline = "timeline-preview.json"
    # --- Hierarki Part > Context > Scene: grouping Context data
    # cerita di timeline.json parts.<part>.contexts; nomor Context
    # mulai lagi tiap Part, render ./render.sh context part1 1. ---
    cfg_peek = load_render_config(a.config)
    tl_peek = {}
    _tlp = ROOT / timeline
    if _tlp.exists():
        try:
            tl_peek = json.loads(_tlp.read_text())
        except Exception:
            tl_peek = {}
    if tl_peek.get("schema") == "story-2" and validate_timeline:
        validate_timeline(tl_peek)
    if a.part not in (tl_peek.get("parts") or {}) and not a.context:
        raise SystemExit(
            f"part {a.part} tidak ada di timeline; "
            f"tersedia {sorted(tl_peek.get('parts') or {})}")
    # Pre-flight: tool eksternal + manifest narasi diperiksa SEBELUM
    # render panjang, supaya tidak gigih 2 jam lalu gagal di akhir.
    if not (a.list_scenes or a.list_contexts):
        preflight_env()
    context_list = normalize_contexts(tl_peek)
    _lang_peek = str(a.language or cfg_peek.get("language")
                     or (tl_peek.get("audio") or {}).get(
                         "default_language") or "en").lower()
    _spec_peek = ((tl_peek.get("audio") or {}).get("languages") or {}
                  ).get(_lang_peek) or {}
    _manifest = ROOT / (_spec_peek.get("narration_manifest")
                        or (tl_peek.get("audio") or {}).get(
                            "narration_manifest",
                            "assets/narration/manifest.json"))
    if _manifest.exists():
        context_durations(context_list, tl_peek,
                          json.loads(_manifest.read_text()))
    if not (a.list_scenes or a.list_contexts) and tl_peek:
        _mode_peek = str(a.render_mode or cfg_peek.get("render_mode")
                         or "merge").lower()
        _need_langs = (sorted((tl_peek.get("audio") or {}).get(
            "languages") or {}) if _mode_peek == "all" else [_lang_peek])
        preflight_manifest(_tlp, tl_peek, _need_langs,
                           dummy=a.dummy_manifest)
    if a.list_contexts:
        print("Part > Context > Scene (grouping dari timeline.json)")
        print("Penomoran context: mulai lagi tiap Part")
        _list_parts = (sorted((tl_peek.get("parts") or {}))
                       if a.list_all_contexts else [a.part])
        for part in _list_parts:
            part_contexts = [c for c in context_list if c["part"] == part]
            total_scenes = len(tl_peek["parts"][part].get("scenes") or [])
            print(f"\n{part} ({len(part_contexts)} context, {total_scenes} scene)")
            for c in part_contexts:
                dur = c.get("duration", 0.0)
                print(f"  context {c['id']}: {c['label']} "
                      f"[{part} scene {c['scenes'][0]}-{c['scenes'][-1]}] "
                      f"~{int(dur // 60)}:{int(dur % 60):02d}")
        print("\nRender: ./render.sh context part1 1 | "
              "./render.sh context part1 1-3 | ./render.sh context part2 1,2,3")
        print("Opsi tambahan di belakang, mis. "
              "./render.sh context part2 2 --width 854 --ss 1.0 --jobs 1")
        return
    if a.list_scenes:
        part = (tl_peek.get("parts") or {}).get(a.part) or {}
        for i, sc in enumerate(part.get("scenes") or [], 1):
            ctx = next((c for c in context_list
                        if c["part"] == a.part and i in c["scenes"]), None)
            print(f"{a.part} scene {i} (context {ctx['id'] if ctx else '-'}): "
                  f"{sc.get('label', '')} (turns {sc.get('turns')})")
        print(f"Render scene: ./render.sh scene {a.part} <nomor>")
        print(f"Render context: ./render.sh context {a.part} <nomor>  "
              f"(daftar: ./render.sh list-contexts {a.part})")
        return
    scene_sel = parse_scene_selection(a.scenes or a.scene)
    context_name = a.context
    selected_contexts = []
    if a.context:
        _m = re.fullmatch(r"(part[0-9]+):([0-9]+(?:-[0-9]+)?(?:,[0-9]+(?:-[0-9]+)?)*)",
                          a.context)
        if _m:
            _part, _spec = _m.groups()
            for cid in parse_scene_selection(_spec):
                matches = [c for c in context_list
                           if c["part"] == _part and c["id"] == cid]
                if not matches:
                    raise SystemExit(
                        f"context {_part} {cid} tidak ada "
                        f"(daftar: ./render.sh list-contexts {_part})")
                selected_contexts.append(matches[0])
        elif re.fullmatch(r"[0-9]+(?:-[0-9]+)?(?:,[0-9]+(?:-[0-9]+)?)*", a.context):
            raise SystemExit(
                "nomor Context mulai lagi tiap Part, sebut Part-nya: "
                "./render.sh context part1 1 atau ./render.sh context part2 1")
        else:
            matches = [c for c in context_list
                       if a.context in c["aliases"]
                       or _slug(c["label"]) == _slug(a.context)]
            if not matches:
                raise SystemExit(
                    f"context '{a.context}' tidak ada "
                    f"(daftar: ./render.sh list-contexts)")
            selected_contexts = matches[:1]
        a.part = selected_contexts[0]["part"]
        scene_sel = [n for c in selected_contexts for n in c["scenes"]]
        if len(selected_contexts) == 1:
            c = selected_contexts[0]
            context_name = f"{c['part']}-{c['id']:02d}-{_slug(c['label'])}"
        else:
            context_name = (f"{a.part}-" + "-".join(
                f"{c['id']:02d}" for c in selected_contexts))
    r = Renderer(a.mode, a.part, timeline, a.seconds, a.start, a.width,
                 a.ss, a.jobs, a.out, dummy_manifest=a.dummy_manifest,
                 dummy_turn_seconds=a.dummy_turn_seconds,
                 seg_preset=a.seg_preset, final_preset=a.final_preset,
                 height=a.height, seg_crf=a.seg_crf, final_crf=a.final_crf,
                 config=a.config, scene_sel=scene_sel,
                 context_name=context_name, exact_slice=a.exact_slice,
                 language=a.language, render_mode=a.render_mode)
    if a.segment:
        lo, _, hi = a.segment.partition("-")
        for gi in range(int(lo) - 1, int(hi or lo)):
            r.render_merge_ready_segment(gi)
    elif a.merge_segments:
        r.merge_segments(out=a.out or None)
    elif r.render_mode in ("narrator", "subtitle"):
        r.run_audio_or_subtitle_only()
    else:
        r.run_all()


if __name__ == "__main__":
    main()
