"""Bahasa, manifest, validasi timeline/SFX, dan konteks scene.

Bagian restruktur v0.07: kode dipindah apa adanya dari render_v5.py
agar tiap lapisan mudah dibaca; perilaku dan output tidak diubah.
"""
import argparse, hashlib, json, math, os, re, shutil, subprocess, sys, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from . import state


LANGUAGES = ("id", "en", "en-gb")
LANGUAGE_LABELS = {"id": "Bahasa Indonesia", "en": "English",
                   "en-gb": "English (British)"}
# Metadata stream MP4 memakai kode ISO 639-2; en/en-gb sama-sama
# "eng", pembedanya title track. Bahasa tak dikenal -> "und".
LANGUAGE_STREAM_CODES = {"id": "ind", "en": "eng", "en-gb": "eng",
                         "fr": "fra", "de": "deu", "es": "spa",
                         "pt": "por", "ja": "jpn", "ko": "kor",
                         "zh": "zho", "ar": "ara", "hi": "hin",
                         "ru": "rus", "it": "ita", "nl": "nld",
                         "ms": "msa", "th": "tha", "vi": "vie"}
LANGUAGE_RE = re.compile(r"^[a-z]{2,3}(?:-[a-z0-9]{2,8})*$")


def normalize_language(value):
    """Kode bahasa kanonis BCP-47 sederhana (en_gb/engb -> en-gb)."""
    v = str(value or "").strip().lower().replace("_", "-")
    return {"engb": "en-gb"}.get(v, v)


def is_valid_language(value):
    return bool(LANGUAGE_RE.fullmatch(normalize_language(value)))


def language_label(code, spec=None):
    if isinstance(spec, dict) and spec.get("label"):
        return str(spec["label"])
    return LANGUAGE_LABELS.get(normalize_language(code),
                               normalize_language(code).upper())


def language_stream_code(code):
    code = normalize_language(code)
    return LANGUAGE_STREAM_CODES.get(code.split("-")[0], "und")


def timeline_languages(tl):
    """[(kode, spec), ...] urutan timeline; error bila 0 bahasa.

    audio.languages adalah sumber kebenaran. Timeline lama tanpa
    languages tapi punya narration_manifest = 1 bahasa
    default_language (atau en). Tanpa keduanya = 0 bahasa, ditolak
    jelas: renderer butuh minimal 1 bahasa."""
    audio = (tl or {}).get("audio") or {}
    langs = audio.get("languages")
    if langs is not None:
        if not isinstance(langs, dict) or not langs:
            raise SystemExit(
                "timeline audio.languages kosong: minimal 1 bahasa "
                "wajib dideklarasikan, mis. {\"id\": {\"label\": "
                "\"Bahasa Indonesia\", \"narration_manifest\": "
                "\"assets/languages/id/manifest.json\"}}")
        out, seen = [], set()
        for raw, spec in langs.items():
            code = normalize_language(raw)
            if not is_valid_language(code):
                raise SystemExit(
                    f"kode bahasa timeline tidak valid: {raw!r} "
                    "(pakai kode BCP-47, mis. id, en, en-gb, fr, ja)")
            if code in seen:
                raise SystemExit(
                    f"bahasa timeline duplikat sesudah normalisasi: {code}")
            seen.add(code)
            out.append((code, spec if isinstance(spec, dict) else {}))
        return out
    if audio.get("narration_manifest"):
        code = normalize_language(audio.get("default_language") or "en")
        if not is_valid_language(code):
            raise SystemExit(f"default_language tidak valid: {code!r}")
        return [(code, {"narration_manifest":
                         audio["narration_manifest"]})]
    raise SystemExit(
        "timeline tidak punya bahasa: isi audio.languages minimal "
        "1 bahasa (mis. id) dengan narration_manifest-nya")


def default_manifest_rel(code):
    """Layout baru: semua file bahasa di assets/languages/<kode>/."""
    return f"assets/languages/{normalize_language(code)}/manifest.json"


def legacy_manifest_rels(code):
    """Layout lama yang tetap dibaca (backward compat)."""
    code = normalize_language(code)
    if code == "id":
        return ["assets/narration-id/manifest.json"]
    if code == "en":
        return ["assets/narration/manifest.json"]
    return [f"assets/narration-{code}/manifest.json"]


def manifest_rel_for(tl, code, project_root=None):
    """Path manifest bahasa: deklarasi timeline menang; tanpa
    deklarasi pakai layout baru, jatuh ke layout lama bila file
    barunya belum ada tapi file lamanya ada."""
    code = normalize_language(code)
    specs = dict(timeline_languages(tl))
    spec = specs.get(code) or {}
    if spec.get("narration_manifest"):
        return spec["narration_manifest"]
    if spec.get("dir"):
        return str(Path(spec["dir"]) / "manifest.json")
    audio = (tl or {}).get("audio") or {}
    if len(specs) == 1 and audio.get("narration_manifest"):
        return audio["narration_manifest"]
    base = Path(project_root) if project_root else state.ROOT
    new = default_manifest_rel(code)
    if (base / new).exists():
        return new
    for old in legacy_manifest_rels(code):
        if (base / old).exists():
            return old
    return new


def manifest_duration_mismatches(base_rows, other_rows,
                                 turn_numbers=None,
                                 per_turn_tolerance=0.20,
                                 cumulative_tolerance=0.35):
    """Bandingkan slot turn (duration+pause_after) dua manifest.

    Mode all memakai satu timing video untuk semua track YouTube,
    jadi manifest bahasa lain wajib match manifest bahasa terpilih.
    Return daftar pesan mismatch (kosong = match); drift tidak boleh
    diam-diam diserap silence/atempo tanpa laporan."""
    def slot(row):
        return float(row.get("duration") or 0.0) + float(
            row.get("pause_after", 0.3) or 0.0)
    wanted = (sorted(turn_numbers) if turn_numbers is not None
              else sorted(set(base_rows) & set(other_rows)))
    problems, drift, worst = [], 0.0, (0.0, None)
    for n in wanted:
        if n not in base_rows or n not in other_rows:
            problems.append(f"turn {n} hilang di salah satu manifest")
            continue
        diff = slot(other_rows[n]) - slot(base_rows[n])
        drift += diff
        if abs(diff) > abs(worst[0]):
            worst = (diff, n)
        if abs(diff) > per_turn_tolerance:
            problems.append(
                f"turn {n} slot beda {diff:+.3f} dtk "
                f"(toleransi {per_turn_tolerance:.2f} dtk)")
    if abs(drift) > cumulative_tolerance:
        problems.append(
            f"drift kumulatif {drift:+.3f} dtk "
            f"(toleransi {cumulative_tolerance:.2f} dtk; "
            f"turn terburuk {worst[1]} {worst[0]:+.3f} dtk)")
    return problems

SLIDE_MODES = ("pingpong", "reuse", "alter", "illustration", "legacy",
               "single-slow")

TERRAIN_ANIMATIONS = ("reference", "slide-appear", "follow-background")

def timeline_uses_webm(tl):
    """True bila timeline memakai overlay (input libvpx-vp9) atau
    merujuk file .webm di mana pun."""
    def _walk(x):
        if isinstance(x, dict):
            if x.get("overlays"):
                return True
            return any(_walk(v) for v in x.values())
        if isinstance(x, list):
            return any(_walk(v) for v in x)
        return isinstance(x, str) and x.lower().endswith(".webm")
    return _walk(tl or {})


def preflight_env(need_vp9=False):
    """Cek tool eksternal yang wajib ada. Error menyebut tool yang
    hilang supaya tidak gigih di tengah render 2 jam."""
    problems = []
    if not shutil.which("ffmpeg"):
        problems.append("ffmpeg tidak ada di PATH (pasang ffmpeg)")
    if not shutil.which("ffprobe"):
        problems.append("ffprobe tidak ada di PATH (pasang ffmpeg)")
    if not problems and need_vp9:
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
    declared = [c for c, _ in timeline_languages(tl)]
    want = [normalize_language(l) for l in (languages or []) if l]
    if not want:
        want = list(declared)
    missing = []
    for lang in want:
        if lang not in declared:
            missing.append(
                f"bahasa {lang} tidak ada di timeline audio.languages; "
                f"tersedia {declared}")
            continue
        rel = manifest_rel_for(tl, lang, Path(tl_path).parent)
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
               "highlight", "enter_effect", "exit_effect", "cluster")}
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
