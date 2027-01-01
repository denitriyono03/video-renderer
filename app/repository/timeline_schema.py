#!/usr/bin/env python3
"""Schema timeline cerita generik ``story-2``.

Timeline adalah satu-satunya tempat data cerita: project, Part,
Context, Scene, aset yang dipilih, sky/celestial/light yang eksplisit,
sprite staging, kamera, overlay, musik, SFX, dan VFX.  Renderer tidak
menebak cerita dari nama weather/sprite.  ``config.json`` tetap hanya
parameter rendering.

Validator ini sengaja tanpa dependensi eksternal supaya aman di Mac
Arthur.  Error selalu menyebut path JSON, misalnya
``parts.part2.scenes[31].sfx[0].sync_with_sprite``.
"""
import json
import re
from pathlib import Path

SCHEMA = "story-2"
RENDERER_VERSION = "28.5.0-story2"

ROOT_KEYS = {
    "schema", "renderer_version", "project", "arrangement", "assets",
    "asset_map", "audio", "subtitle", "sprite_close_pairs",
    "sky_presets", "parts",
}
PROJECT_KEYS = {"title", "volume", "group", "chapters", "language", "note"}
ARRANGEMENT_KEYS = {"date", "basis", "note"}
ASSET_KEYS = {
    "background_dir", "illustration_dir", "terrain_dir", "character_dir",
    "sky_dir", "overlay_dir", "sfx_dir", "manifest", "mapping_file",
}
AUDIO_KEYS = {
    "music_file", "music_gain", "sfx_config", "narration_manifest",
    "music_cues", "languages", "default_language",
}
# Bahasa dinamis: kode BCP-47 apa pun, minimal 1 di timeline.
LANGUAGES = {"id", "en", "en-gb"}  # contoh lama, bukan batas
LANGUAGE_RE = re.compile(r"^[a-z]{2,3}(?:-[a-z0-9]{2,8})*$")
LANGUAGE_KEYS = {"narration_manifest", "label", "dir"}


def normalize_language(value):
    v = str(value or "").strip().lower().replace("_", "-")
    return {"engb": "en-gb"}.get(v, v)


def is_valid_language(value):
    return bool(LANGUAGE_RE.fullmatch(normalize_language(value)))

SUBTITLE_KEYS = {"key_terms", "speaker_styles"}
PART_KEYS = {"title", "chapters", "contexts", "scenes", "music_cues",
             "mood", "bgm"}
CONTEXT_KEYS = {"label", "scenes", "aliases", "music_cues", "note",
                "mood", "bgm"}
SCENE_KEYS = {
    "label", "turns", "background", "background_alt", "illustration",
    "illustration_alt", "terrain", "sprites", "direction", "environment",
    "sky", "celestial_bodies", "light_effects", "overlays", "camera",
    "slide_mode", "slide", "terrain_animation", "transition", "sfx",
    "music_cues", "vfx_cues", "sprite_close", "allow_duplicate_sprites",
    "note", "portrait_layout", "mood", "bgm",
}
SPRITE_KEYS = {
    "file", "identity", "size", "scale", "height", "height_frac", "order",
    "enter_turn", "enter_at", "exit_turn", "exit_at", "enter_effect",
    "exit_effect", "position", "layer", "facing", "active", "highlight",
    "close", "monster", "cluster",
}
POSITION_KEYS = {"x", "y", "anchor"}
SKY_KEYS = {
    "preset", "layers", "base_top", "base_bottom", "sky_fade_px", "force",
    "grade", "sprite_grade", "sky_grade", "celestial_grade",
}
SKY_LAYER_KEYS = {"file", "role", "parallax", "opacity"}
CELESTIAL_KEYS = {
    "file", "cx", "cy", "size", "opacity", "parallax", "effect",
}
LIGHT_KEYS = {"type", "color", "cx", "cy", "size", "opacity", "period"}
OVERLAY_KEYS = {
    "file", "opacity", "alpha_gain", "blend", "start_at", "end_at", "start_turn",
    "end_turn", "offset",
}
CAMERA_KEYS = {"keyframes", "zoom_from", "zoom_to", "focus_x", "focus_y"}
KEYFRAME_KEYS = {"at", "at_turn", "zoom", "focus_x", "focus_y", "slide_phase"}
SLIDE_KEYS = {"mode", "speed_px_s", "terrain_animation"}
SFX_KEYS = {
    "file", "at", "cue_turn", "after_turn", "sync_with_sprite",
    "pause_narration", "pause", "pause_seconds", "volume", "pan",
    "fade_in_seconds", "fade_out_seconds",
}
MUSIC_CUE_KEYS = {
    "file", "start_at", "end_at", "start_turn", "end_turn", "volume",
    "fade_in_seconds", "fade_out_seconds", "ducking", "loop",
}
VFX_CUE_KEYS = {
    "effect", "target_sprite", "sync_with_sprite", "sync_with_sfx",
    "at", "at_turn", "duration_seconds",
}
ENVIRONMENT_KEYS = {"name", "indoor", "grade", "sprite_grade", "sky_preset",
                    "time_of_day", "grade_preset"}
SKY_PRESET_KEYS = {
    "indoor", "sky", "celestial_bodies", "light_effects", "grade",
    "sprite_grade", "sky_grade", "celestial_grade", "time_of_day",
}
# Waktu adegan eksplisit di timeline (Arthur, 2026-12-25): pagi cerah
# lembut, siang paling terang, sore sepia hangat, malam biru dalam.
# Indoor/Grey Fog/underworld boleh tanpa time_of_day.
TIME_OF_DAY = {"morning", "day", "afternoon", "night"}

DIRECTIONS = {"left", "right", "up", "down"}
SLIDE_MODES = {"pingpong", "reuse", "alter", "illustration", "legacy",
               "single-slow"}
TERRAIN_ANIMATIONS = {"reference", "slide-appear", "follow-background"}
SPRITE_SIZES = {"small", "medium", "large"}
SPRITE_EFFECTS = {
    "fade", "smoke-dissolve", "none", "glass-shatter", "burn",
    "particle", "melt", "freeze", "petrified", "bats",
}
# Efek yang benar-benar dirender production saat ini.  Nama lain tetap
# divalidasi sebagai enum, tetapi validator menolaknya sampai renderer
# mendukungnya; jangan diam-diam mengganti efek yang diminta timeline.
SUPPORTED_SPRITE_EFFECTS = {"fade", "smoke-dissolve", "none"}
VFX_EFFECTS = SPRITE_EFFECTS - {"fade", "none"}
LIGHT_TYPES = {"glow", "rays", "flicker", "holy"}
BLENDS = {"normal", "screen"}


class TimelineError(SystemExit):
    pass


def _err(path, msg):
    raise TimelineError(f"timeline schema {path}: {msg}")


def _obj(value, path):
    if not isinstance(value, dict):
        _err(path, f"harus object, dapat {type(value).__name__}")
    return value


def _arr(value, path, *, min_len=0):
    if not isinstance(value, list):
        _err(path, f"harus array, dapat {type(value).__name__}")
    if len(value) < min_len:
        _err(path, f"minimal {min_len} item")
    return value


def _unknown(obj, allowed, path):
    extra = sorted(set(obj) - allowed)
    if extra:
        _err(path, f"field tidak dikenal/salah ketik {extra}; "
                   f"field sah: {sorted(allowed)}")


def _str(value, path, *, required=False):
    if value is None and not required:
        return None
    if not isinstance(value, str) or (required and not value.strip()):
        _err(path, "harus string tidak kosong" if required else "harus string")
    return value


def _bool(value, path):
    if not isinstance(value, bool):
        _err(path, "harus true/false")
    return value


def _num(value, path, lo=None, hi=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _err(path, "harus angka")
    value = float(value)
    if lo is not None and value < lo:
        _err(path, f"harus >= {lo}, dapat {value:g}")
    if hi is not None and value > hi:
        _err(path, f"harus <= {hi}, dapat {value:g}")
    return value


def _int(value, path, lo=None, hi=None):
    if isinstance(value, bool) or not isinstance(value, int):
        _err(path, "harus integer")
    if lo is not None and value < lo:
        _err(path, f"harus >= {lo}, dapat {value}")
    if hi is not None and value > hi:
        _err(path, f"harus <= {hi}, dapat {value}")
    return value


def _enum(value, allowed, path):
    if value not in allowed:
        _err(path, f"nilai {value!r} tidak dikenal; pilih {sorted(allowed)}")
    return value


def _range2(value, path):
    value = _arr(value, path, min_len=2)
    if len(value) != 2:
        _err(path, "harus tepat [awal, akhir]")
    a = _int(value[0], f"{path}[0]", 1)
    b = _int(value[1], f"{path}[1]", 1)
    if b < a:
        _err(path, f"akhir {b} lebih kecil dari awal {a}")
    return a, b


def _color(value, path):
    value = _arr(value, path, min_len=3)
    if len(value) != 3:
        _err(path, "warna harus [r,g,b]")
    return [_int(v, f"{path}[{i}]", 0, 255) for i, v in enumerate(value)]


def sprite_identity(entry):
    """Identitas staging: field eksplisit menang, selain itu token nama."""
    if isinstance(entry, str):
        entry = {"file": entry}
    if entry.get("identity"):
        return str(entry["identity"])
    return Path(str(entry.get("file", ""))).name.split("_")[0]


def _validate_music_cues(cues, path):
    for i, cue in enumerate(_arr(cues, path)):
        p = f"{path}[{i}]"
        cue = _obj(cue, p)
        _unknown(cue, MUSIC_CUE_KEYS, p)
        _str(cue.get("file"), f"{p}.file", required=True)
        starts = [k for k in ("start_at", "start_turn") if cue.get(k) is not None]
        ends = [k for k in ("end_at", "end_turn") if cue.get(k) is not None]
        if len(starts) > 1 or len(ends) > 1:
            _err(p, "start/end musik ambigu; pilih *_at atau *_turn")
        for k in ("start_at", "end_at", "fade_in_seconds",
                  "fade_out_seconds"):
            if cue.get(k) is not None:
                _num(cue[k], f"{p}.{k}", 0)
        for k in ("start_turn", "end_turn"):
            if cue.get(k) is not None:
                _int(cue[k], f"{p}.{k}", 1)
        if cue.get("volume") is not None:
            _num(cue["volume"], f"{p}.volume", 0, 2)
        for k in ("ducking", "loop"):
            if cue.get(k) is not None:
                _bool(cue[k], f"{p}.{k}")


BGM_KEYS = {"mood", "file", "track", "volume", "enabled"}


def _validate_bgm(obj, path):
    """Mood/BGM dinamis per Scene/Context/Part (Arthur 2026-12-31).

    mood: teks bebas (perang/horor/lucu/sedih/tegang/tenang/
    misteri/epik, alias umum horror/funny/war/sad/tense/calm/
    mystery/epic, atau 'off'). bgm: teks mood/'off' atau object
    {mood, file/track override, volume, enabled}. Mapping
    mood->track ada di assets.json bgm / config.json bgm.tracks,
    bukan timeline (asset_map inline opsional, lihat asset_map.py)."""
    if obj.get("mood") is not None:
        _str(obj["mood"], f"{path}.mood", required=True)
    raw = obj.get("bgm")
    if raw is None:
        return
    if isinstance(raw, str):
        _str(raw, f"{path}.bgm", required=True)
        return
    raw = _obj(raw, f"{path}.bgm")
    _unknown(raw, BGM_KEYS, f"{path}.bgm")
    for k in ("mood", "file", "track"):
        if raw.get(k) is not None:
            _str(raw[k], f"{path}.bgm.{k}", required=True)
    if raw.get("volume") is not None:
        _num(raw["volume"], f"{path}.bgm.volume", 0, 2)
    if raw.get("enabled") is not None:
        _bool(raw["enabled"], f"{path}.bgm.enabled")


def _validate_sky(sky, path):
    if sky is None:
        return
    sky = _obj(sky, path)
    _unknown(sky, SKY_KEYS, path)
    if sky.get("preset") is not None:
        _str(sky["preset"], f"{path}.preset", required=True)
    for i, layer in enumerate(_arr(sky.get("layers") or [],
                                    f"{path}.layers")):
        p = f"{path}.layers[{i}]"
        if isinstance(layer, str):
            layer = {"file": layer}
        layer = _obj(layer, p)
        _unknown(layer, SKY_LAYER_KEYS, p)
        _str(layer.get("file"), f"{p}.file", required=True)
        if layer.get("role") is not None:
            _enum(layer["role"], {"back", "front"}, f"{p}.role")
        if layer.get("parallax") is not None:
            _num(layer["parallax"], f"{p}.parallax", 0, 2)
        if layer.get("opacity") is not None:
            _num(layer["opacity"], f"{p}.opacity", 0, 1)
    for k in ("base_top", "base_bottom"):
        if sky.get(k) is not None:
            _color(sky[k], f"{path}.{k}")
    if sky.get("sky_fade_px") is not None:
        _num(sky["sky_fade_px"], f"{path}.sky_fade_px", 0, 2160)
    if sky.get("force") is not None:
        _bool(sky["force"], f"{path}.force")
    for k in ("grade", "sprite_grade", "sky_grade", "celestial_grade"):
        if sky.get(k) is not None:
            _str(sky[k], f"{path}.{k}")


def _validate_celestial(items, path):
    if items is None:
        return
    if isinstance(items, (str, dict)):
        items = [items]
    for i, item in enumerate(_arr(items, path)):
        p = f"{path}[{i}]"
        if isinstance(item, str):
            item = {"file": item}
        item = _obj(item, p)
        _unknown(item, CELESTIAL_KEYS, p)
        _str(item.get("file"), f"{p}.file", required=True)
        for k in ("cx", "cy"):
            if item.get(k) is not None:
                _num(item[k], f"{p}.{k}", -0.5, 1.5)
        if item.get("size") is not None:
            _num(item["size"], f"{p}.size", 1, 4000)
        if item.get("opacity") is not None:
            _num(item["opacity"], f"{p}.opacity", 0, 1)
        if item.get("parallax") is not None:
            _num(item["parallax"], f"{p}.parallax", 0, 2)
        if item.get("effect") is not None:
            eff = _obj(item["effect"], f"{p}.effect")
            _unknown(eff, LIGHT_KEYS, f"{p}.effect")
            _validate_light(eff, f"{p}.effect")


def _validate_light(item, path):
    if isinstance(item, str):
        item = {"type": item}
    item = _obj(item, path)
    _unknown(item, LIGHT_KEYS, path)
    _enum(item.get("type", "glow"), LIGHT_TYPES, f"{path}.type")
    if item.get("color") is not None:
        _color(item["color"], f"{path}.color")
    for k in ("cx", "cy"):
        if item.get(k) is not None:
            _num(item[k], f"{path}.{k}", -0.5, 1.5)
    if item.get("size") is not None:
        _num(item["size"], f"{path}.size", 1, 5000)
    if item.get("opacity") is not None:
        _num(item["opacity"], f"{path}.opacity", 0, 1)
    if item.get("period") is not None:
        _num(item["period"], f"{path}.period", 0.1, 60)


def _validate_lights(items, path):
    if items is None:
        return
    if isinstance(items, (str, dict)):
        items = [items]
    for i, item in enumerate(_arr(items, path)):
        _validate_light(item, f"{path}[{i}]")


def _validate_sprite(entry, path, scene_turns):
    if isinstance(entry, str):
        entry = {"file": entry}
    entry = _obj(entry, path)
    _unknown(entry, SPRITE_KEYS, path)
    _str(entry.get("file"), f"{path}.file", required=True)
    if entry.get("identity") is not None:
        _str(entry["identity"], f"{path}.identity", required=True)
    if entry.get("size") is not None:
        _enum(entry["size"], SPRITE_SIZES, f"{path}.size")
    for k, lo, hi in (("scale", 0.05, 3), ("height", 1, 2160),
                      ("height_frac", 0.01, 1.5),
                      ("enter_at", 0, None), ("exit_at", 0, None)):
        if entry.get(k) is not None:
            _num(entry[k], f"{path}.{k}", lo, hi)
    for k in ("order", "enter_turn", "exit_turn"):
        if entry.get(k) is not None:
            _int(entry[k], f"{path}.{k}", 0 if k == "order" else 1)
    for k in ("enter_effect", "exit_effect"):
        if entry.get(k) is not None:
            _enum(entry[k], SPRITE_EFFECTS, f"{path}.{k}")
            if entry[k] not in SUPPORTED_SPRITE_EFFECTS:
                _err(f"{path}.{k}",
                     f"efek {entry[k]!r} belum didukung renderer "
                     f"production; yang didukung "
                     f"{sorted(SUPPORTED_SPRITE_EFFECTS)}")
    if entry.get("position") is not None:
        pos = _obj(entry["position"], f"{path}.position")
        _unknown(pos, POSITION_KEYS, f"{path}.position")
        for k in ("x", "y"):
            if pos.get(k) is not None:
                _num(pos[k], f"{path}.position.{k}", -0.25, 1.25)
        if pos.get("anchor") is not None:
            _enum(pos["anchor"],
                  {"center", "bottom-center", "top-center"},
                  f"{path}.position.anchor")
    if entry.get("layer") is not None:
        _int(entry["layer"], f"{path}.layer", -10, 10)
    if entry.get("facing") is not None:
        _enum(entry["facing"], {"left", "right", "front"},
              f"{path}.facing")
    for k in ("active", "highlight", "close", "monster"):
        if entry.get(k) is not None:
            _bool(entry[k], f"{path}.{k}")
    lo, hi = scene_turns
    for k in ("enter_turn", "exit_turn"):
        if entry.get(k) is not None and not lo <= entry[k] <= hi:
            _err(f"{path}.{k}",
                 f"turn {entry[k]} di luar Scene {lo}-{hi}")
    if (entry.get("enter_at") is not None
            and entry.get("exit_at") is not None
            and entry["exit_at"] <= entry["enter_at"]):
        _err(path, "exit_at harus sesudah enter_at")
    return entry


def _validate_sfx(scene, path):
    sprites = scene.get("sprites") or []
    for i, cue in enumerate(_arr(scene.get("sfx") or [], f"{path}.sfx")):
        p = f"{path}.sfx[{i}]"
        if isinstance(cue, str):
            cue = {"file": cue}
        cue = _obj(cue, p)
        _unknown(cue, SFX_KEYS, p)
        fn = _str(cue.get("file"), f"{p}.file", required=True)
        for k in ("at", "pause_seconds", "fade_in_seconds",
                  "fade_out_seconds"):
            if cue.get(k) is not None:
                _num(cue[k], f"{p}.{k}", 0)
                if k == "pause_seconds" and float(cue[k]) <= 0:
                    _err(f"{p}.{k}", "harus > 0")
        for k in ("cue_turn", "after_turn"):
            if cue.get(k) is not None:
                _int(cue[k], f"{p}.{k}", 1)
        if (cue.get("cue_turn") is not None
                and cue.get("after_turn") is not None
                and cue["cue_turn"] != cue["after_turn"]):
            _err(p, "cue_turn dan after_turn berbeda, ambigu")
        if cue.get("volume") is not None:
            _num(cue["volume"], f"{p}.volume", 0, 2)
        if cue.get("pan") is not None:
            _num(cue["pan"], f"{p}.pan", -1, 1)
        for k in ("pause_narration", "pause"):
            if cue.get(k) is not None:
                _bool(cue[k], f"{p}.{k}")
        if cue.get("sync_with_sprite"):
            conflicts = [k for k in ("at", "cue_turn", "after_turn")
                         if cue.get(k) is not None]
            if conflicts:
                _err(p, f"sync_with_sprite tidak boleh dicampur {conflicts}")
            if fn.startswith("looping/"):
                _err(p, "sync_with_sprite hanya untuk one-shot")
            target = str(cue["sync_with_sprite"]).removeprefix("assets/")
            matches = []
            for entry in sprites:
                if isinstance(entry, str):
                    entry = {"file": entry}
                if str(entry.get("file", "")).removeprefix("assets/") == target:
                    matches.append(entry)
            if len(matches) != 1:
                _err(f"{p}.sync_with_sprite",
                     f"harus menunjuk tepat satu sprite di Scene yang sama, "
                     f"ditemukan {len(matches)}")
            entry = matches[0]
            if (entry.get("enter_turn") is None) == \
                    (entry.get("enter_at") is None):
                _err(p, "sprite sync harus punya tepat satu "
                        "enter_turn atau enter_at")
            pause_narration = cue.get("pause_narration", True)
            if cue.get("pause") is False and pause_narration:
                _err(p, "pause:false konflik dengan pause_narration:true")
            if cue.get("pause") is True and not pause_narration:
                _err(p, "pause:true konflik dengan pause_narration:false")


def _validate_scene(scene, path):
    scene = _obj(scene, path)
    _unknown(scene, SCENE_KEYS, path)
    _str(scene.get("label"), f"{path}.label", required=True)
    turns = _range2(scene.get("turns"), f"{path}.turns")
    _str(scene.get("background"), f"{path}.background", required=True)
    for k in ("background_alt", "illustration_alt", "terrain", "note"):
        if scene.get(k) is not None:
            _str(scene[k], f"{path}.{k}", required=True)
    for k in ("illustration", "sprite_close", "allow_duplicate_sprites"):
        if scene.get(k) is not None:
            _bool(scene[k], f"{path}.{k}")
    _enum(scene.get("direction", "right"), DIRECTIONS,
          f"{path}.direction")
    if scene.get("slide_mode") is not None:
        _enum(scene["slide_mode"], SLIDE_MODES, f"{path}.slide_mode")
    if scene.get("terrain_animation") is not None:
        _enum(scene["terrain_animation"], TERRAIN_ANIMATIONS,
              f"{path}.terrain_animation")
    if scene.get("slide") is not None:
        slide = _obj(scene["slide"], f"{path}.slide")
        _unknown(slide, SLIDE_KEYS, f"{path}.slide")
        if slide.get("mode") is not None:
            _enum(slide["mode"], SLIDE_MODES, f"{path}.slide.mode")
        if slide.get("speed_px_s") is not None:
            _num(slide["speed_px_s"], f"{path}.slide.speed_px_s", 0.1, 1000)
        if slide.get("terrain_animation") is not None:
            _enum(slide["terrain_animation"], TERRAIN_ANIMATIONS,
                  f"{path}.slide.terrain_animation")
    if scene.get("transition") is not None:
        _enum(scene["transition"], {"crossfade", "cut"},
              f"{path}.transition")
    if scene.get("environment") is not None:
        env = scene["environment"]
        if isinstance(env, str):
            _str(env, f"{path}.environment", required=True)
        else:
            env = _obj(env, f"{path}.environment")
            _unknown(env, ENVIRONMENT_KEYS, f"{path}.environment")
            if env.get("name") is not None:
                _str(env["name"], f"{path}.environment.name", required=True)
            if env.get("sky_preset") is not None:
                _str(env["sky_preset"], f"{path}.environment.sky_preset",
                     required=True)
            if env.get("indoor") is not None:
                _bool(env["indoor"], f"{path}.environment.indoor")
            for k in ("grade", "sprite_grade"):
                if env.get(k) is not None:
                    _str(env[k], f"{path}.environment.{k}")
            if env.get("time_of_day") is not None:
                _enum(env["time_of_day"], TIME_OF_DAY,
                      f"{path}.environment.time_of_day")
            if env.get("grade_preset") is not None:
                _str(env["grade_preset"],
                     f"{path}.environment.grade_preset", required=True)
    _validate_sky(scene.get("sky"), f"{path}.sky")
    _validate_celestial(scene.get("celestial_bodies"),
                        f"{path}.celestial_bodies")
    _validate_lights(scene.get("light_effects"), f"{path}.light_effects")
    sprites = [_validate_sprite(s, f"{path}.sprites[{i}]", turns)
               for i, s in enumerate(_arr(scene.get("sprites") or [],
                                           f"{path}.sprites"))]
    if scene.get("portrait_layout") is not None:
        _pl = _obj(scene["portrait_layout"], f"{path}.portrait_layout")
        _unknown(_pl, {"mode", "groups"}, f"{path}.portrait_layout")
        if _pl.get("mode") is not None:
            _enum(_pl["mode"], {"auto", "split", "cluster"},
                  f"{path}.portrait_layout.mode")
        if _pl.get("groups") is not None:
            for _gi, _g in enumerate(_arr(
                    _pl["groups"], f"{path}.portrait_layout.groups")):
                for _ref in _arr(_g, f"{path}.portrait_layout.groups[{_gi}]"):
                    if not isinstance(_ref, (str, int)):
                        _err(f"{path}.portrait_layout.groups[{_gi}]",
                             "anggota kelompok harus identitas sprite "
                             "atau indeks")
    if len(sprites) > 4 and not scene.get("allow_duplicate_sprites"):
        # Kapasitas layout final tetap dicek renderer; schema menolak
        # daftar yang jelas mustahil kecuali pergantian wujud berurutan.
        identities = [sprite_identity(s) for s in sprites]
        if len(set(identities)) > 4:
            _err(f"{path}.sprites",
                 f"{len(set(identities))} identitas sprite > maks 4")
    if not scene.get("allow_duplicate_sprites"):
        for a in range(len(sprites)):
            for b in range(a + 1, len(sprites)):
                if sprite_identity(sprites[a]) != sprite_identity(sprites[b]):
                    continue
                sa = sprites[a].get("enter_turn", turns[0])
                ea = sprites[a].get("exit_turn", turns[1])
                sb = sprites[b].get("enter_turn", turns[0])
                eb = sprites[b].get("exit_turn", turns[1])
                # exit_turn berarti hilang sesudah turn itu; enter turn
                # berikutnya aman.  Rentang turn yang sama = tumpang tindih.
                if sa <= eb and sb <= ea:
                    _err(f"{path}.sprites",
                         f"identitas sama tumpang tindih "
                         f"{sprites[a].get('file')} + "
                         f"{sprites[b].get('file')}; atur enter/exit "
                         f"bergantian atau allow_duplicate_sprites")
    for i, ov in enumerate(_arr(scene.get("overlays") or [],
                                 f"{path}.overlays")):
        p = f"{path}.overlays[{i}]"
        if isinstance(ov, str):
            ov = {"file": ov}
        ov = _obj(ov, p)
        _unknown(ov, OVERLAY_KEYS, p)
        _str(ov.get("file"), f"{p}.file", required=True)
        if ov.get("opacity") is not None:
            _num(ov["opacity"], f"{p}.opacity", 0, 1)
        if ov.get("alpha_gain") is not None:
            _num(ov["alpha_gain"], f"{p}.alpha_gain", 0, 3)
        if ov.get("blend") is not None:
            _enum(ov["blend"], BLENDS, f"{p}.blend")
        for k in ("start_at", "end_at", "offset"):
            if ov.get(k) is not None:
                _num(ov[k], f"{p}.{k}", 0)
        for k in ("start_turn", "end_turn"):
            if ov.get(k) is not None:
                _int(ov[k], f"{p}.{k}", turns[0], turns[1])
        if (ov.get("start_at") is not None and ov.get("end_at") is not None
                and ov["end_at"] <= ov["start_at"]):
            _err(p, "end_at harus sesudah start_at")
    if scene.get("camera") is not None:
        cam = _obj(scene["camera"], f"{path}.camera")
        _unknown(cam, CAMERA_KEYS, f"{path}.camera")
        for k in ("zoom_from", "zoom_to"):
            if cam.get(k) is not None:
                _num(cam[k], f"{path}.camera.{k}", 0.5, 3)
        for k in ("focus_x", "focus_y"):
            if cam.get(k) is not None:
                _num(cam[k], f"{path}.camera.{k}", 0, 1)
        last_at = -1.0
        for i, kf in enumerate(_arr(cam.get("keyframes") or [],
                                     f"{path}.camera.keyframes")):
            p = f"{path}.camera.keyframes[{i}]"
            kf = _obj(kf, p)
            _unknown(kf, KEYFRAME_KEYS, p)
            if (kf.get("at") is None) == (kf.get("at_turn") is None):
                _err(p, "keyframe harus punya tepat satu at atau at_turn")
            if kf.get("at") is not None:
                at = _num(kf["at"], f"{p}.at", 0)
                if at < last_at:
                    _err(p, "keyframe at harus urut naik")
                last_at = at
            if kf.get("at_turn") is not None:
                _int(kf["at_turn"], f"{p}.at_turn", turns[0], turns[1])
            if kf.get("zoom") is not None:
                _num(kf["zoom"], f"{p}.zoom", 0.5, 3)
            for k in ("focus_x", "focus_y", "slide_phase"):
                if kf.get(k) is not None:
                    _num(kf[k], f"{p}.{k}", 0, 1)
    _validate_sfx(scene, path)
    _validate_bgm(scene, path)
    if scene.get("music_cues") is not None:
        _validate_music_cues(scene["music_cues"], f"{path}.music_cues")
    for i, cue in enumerate(_arr(scene.get("vfx_cues") or [],
                                  f"{path}.vfx_cues")):
        p = f"{path}.vfx_cues[{i}]"
        cue = _obj(cue, p)
        _unknown(cue, VFX_CUE_KEYS, p)
        _enum(cue.get("effect"), VFX_EFFECTS, f"{p}.effect")
        if cue["effect"] not in SUPPORTED_SPRITE_EFFECTS:
            _err(f"{p}.effect",
                 f"VFX {cue['effect']!r} belum didukung renderer "
                 f"production; jangan klaim template sebagai production")
        anchors = [k for k in ("sync_with_sprite", "sync_with_sfx", "at",
                               "at_turn") if cue.get(k) is not None]
        if len(anchors) != 1:
            _err(p, "VFX cue harus punya tepat satu anchor "
                    "sync_with_sprite/sync_with_sfx/at/at_turn")
        if cue.get("at") is not None:
            _num(cue["at"], f"{p}.at", 0)
        if cue.get("at_turn") is not None:
            _int(cue["at_turn"], f"{p}.at_turn", turns[0], turns[1])
        if cue.get("duration_seconds") is not None:
            _num(cue["duration_seconds"], f"{p}.duration_seconds", 0.1, 30)
    return turns


def validate_timeline(timeline, *, root=None, check_assets=False):
    """Validasi story-2.  Return timeline yang sama bila lolos."""
    tl = _obj(timeline, "$")
    _unknown(tl, ROOT_KEYS, "$")
    if tl.get("schema") != SCHEMA:
        _err("$.schema", f"harus {SCHEMA!r}, dapat {tl.get('schema')!r}; "
                         f"migrasi timeline lama dulu")
    if tl.get("renderer_version") is not None:
        _str(tl["renderer_version"], "$.renderer_version", required=True)
    project = _obj(tl.get("project") or {}, "$.project")
    _unknown(project, PROJECT_KEYS, "$.project")
    if tl.get("arrangement") is not None:
        arr = _obj(tl["arrangement"], "$.arrangement")
        _unknown(arr, ARRANGEMENT_KEYS, "$.arrangement")
    assets = _obj(tl.get("assets") or {}, "$.assets")
    _unknown(assets, ASSET_KEYS, "$.assets")
    for k, v in assets.items():
        _str(v, f"$.assets.{k}", required=True)
    if tl.get("asset_map") is not None:
        # Mapping kunci pendek inline (opsional; utama assets.json
        # project). Struktur divalidasi asset_map.normalize_mapping.
        try:
            from .asset_map import normalize_mapping
        except Exception:
            normalize_mapping = None
        if normalize_mapping is not None:
            try:
                normalize_mapping(tl["asset_map"], "timeline.asset_map")
            except SystemExit as e:
                _err("$.asset_map", str(e))
    audio = _obj(tl.get("audio") or {}, "$.audio")
    _unknown(audio, AUDIO_KEYS, "$.audio")
    for k in ("music_file", "sfx_config", "narration_manifest"):
        if audio.get(k) is not None:
            _str(audio[k], f"$.audio.{k}", required=True)
    if audio.get("music_gain") is not None:
        _num(audio["music_gain"], "$.audio.music_gain", 0, 2)
    if audio.get("music_cues") is not None:
        _validate_music_cues(audio["music_cues"], "$.audio.music_cues")
    if audio.get("default_language") is not None and \
            not is_valid_language(audio["default_language"]):
        _err("$.audio.default_language",
             "kode bahasa tidak valid (mis. id, en, en-gb, fr)")
    if audio.get("languages") is not None:
        langs = _obj(audio["languages"], "$.audio.languages")
        if not langs:
            _err("$.audio.languages",
                 "minimal 1 bahasa wajib dideklarasikan")
        seen = set()
        for code, spec in langs.items():
            lp = f"$.audio.languages.{code}"
            if not is_valid_language(code):
                _err(lp, "kode bahasa tidak valid "
                         "(BCP-47, mis. id, en, en-gb, fr, ja)")
            if normalize_language(code) in seen:
                _err(lp, "bahasa duplikat sesudah normalisasi")
            seen.add(normalize_language(code))
            spec = _obj(spec, lp)
            _unknown(spec, LANGUAGE_KEYS, lp)
            # narration_manifest boleh kosong: default layout baru
            # assets/languages/<kode>/manifest.json (layout lama
            # narration-id/narration tetap dibaca renderer).
            if spec.get("narration_manifest") is not None:
                _str(spec["narration_manifest"],
                     f"{lp}.narration_manifest", required=True)
            if spec.get("label") is not None:
                _str(spec["label"], f"{lp}.label")
            if spec.get("dir") is not None:
                _str(spec["dir"], f"{lp}.dir", required=True)
        if audio.get("default_language") is not None and \
                normalize_language(audio["default_language"]) not in seen:
            _err("$.audio.default_language",
                 "default_language harus salah satu audio.languages")
    elif not audio.get("narration_manifest"):
        _err("$.audio.languages",
             "minimal 1 bahasa wajib: isi audio.languages atau "
             "audio.narration_manifest + default_language")
    subtitle = _obj(tl.get("subtitle") or {}, "$.subtitle")
    _unknown(subtitle, SUBTITLE_KEYS, "$.subtitle")
    for i, term in enumerate(_arr(subtitle.get("key_terms") or [],
                                   "$.subtitle.key_terms")):
        _str(term, f"$.subtitle.key_terms[{i}]", required=True)
    for i, pair in enumerate(_arr(tl.get("sprite_close_pairs") or [],
                                   "$.sprite_close_pairs")):
        pair = _arr(pair, f"$.sprite_close_pairs[{i}]", min_len=2)
        if len(pair) != 2:
            _err(f"$.sprite_close_pairs[{i}]", "harus pasangan dua identitas")
        _str(pair[0], f"$.sprite_close_pairs[{i}][0]", required=True)
        _str(pair[1], f"$.sprite_close_pairs[{i}][1]", required=True)
    presets = _obj(tl.get("sky_presets") or {}, "$.sky_presets")
    for name, preset in presets.items():
        p = f"$.sky_presets.{name}"
        preset = _obj(preset, p)
        _unknown(preset, SKY_PRESET_KEYS, p)
        if preset.get("indoor") is not None:
            _bool(preset["indoor"], f"{p}.indoor")
        _validate_sky(preset.get("sky"), f"{p}.sky")
        _validate_celestial(preset.get("celestial_bodies"),
                            f"{p}.celestial_bodies")
        _validate_lights(preset.get("light_effects"), f"{p}.light_effects")
        for k in ("grade", "sprite_grade", "sky_grade",
                  "celestial_grade"):
            if preset.get(k) is not None:
                _str(preset[k], f"{p}.{k}")
        if preset.get("time_of_day") is not None:
            _enum(preset["time_of_day"], TIME_OF_DAY,
                  f"{p}.time_of_day")
    parts = _obj(tl.get("parts"), "$.parts")
    if not parts:
        _err("$.parts", "minimal satu Part")
    for part_key, part in parts.items():
        pp = f"$.parts.{part_key}"
        if not re.fullmatch(r"part[1-9][0-9]*", str(part_key)):
            _err(pp, "nama Part harus part1, part2, ...")
        part = _obj(part, pp)
        _unknown(part, PART_KEYS, pp)
        scenes = _arr(part.get("scenes"), f"{pp}.scenes", min_len=1)
        contexts = _arr(part.get("contexts"), f"{pp}.contexts", min_len=1)
        _validate_bgm(part, pp)
        if part.get("music_cues") is not None:
            _validate_music_cues(part["music_cues"], f"{pp}.music_cues")
        covered = []
        for ci, ctx in enumerate(contexts, 1):
            cp = f"{pp}.contexts[{ci - 1}]"
            ctx = _obj(ctx, cp)
            _unknown(ctx, CONTEXT_KEYS, cp)
            _str(ctx.get("label"), f"{cp}.label", required=True)
            a, b = _range2(ctx.get("scenes"), f"{cp}.scenes")
            if b > len(scenes):
                _err(f"{cp}.scenes",
                     f"Scene {b} melebihi jumlah Scene {len(scenes)}")
            covered.extend(range(a, b + 1))
            for ai, alias in enumerate(_arr(ctx.get("aliases") or [],
                                            f"{cp}.aliases")):
                _str(alias, f"{cp}.aliases[{ai}]", required=True)
            _validate_bgm(ctx, cp)
            if ctx.get("music_cues") is not None:
                _validate_music_cues(ctx["music_cues"], f"{cp}.music_cues")
        if covered != list(range(1, len(scenes) + 1)):
            _err(f"{pp}.contexts",
                 f"Context harus mencakup Scene 1-{len(scenes)} tepat "
                 f"sekali berurutan, dapat {covered}")
        expected_turn = 1
        for si, scene in enumerate(scenes, 1):
            turns = _validate_scene(scene, f"{pp}.scenes[{si - 1}]")
            if turns[0] != expected_turn:
                _err(f"{pp}.scenes[{si - 1}].turns",
                     f"turn bolong/tumpang tindih: mulai {turns[0]}, "
                     f"seharusnya {expected_turn}")
            expected_turn = turns[1] + 1
            env = scene.get("environment")
            preset_name = None
            if isinstance(env, str):
                preset_name = env
            elif isinstance(env, dict):
                preset_name = env.get("sky_preset") or env.get("name")
            sky = scene.get("sky") or {}
            if isinstance(sky, dict) and sky.get("preset"):
                preset_name = sky["preset"]
            if preset_name and preset_name not in presets:
                _err(f"{pp}.scenes[{si - 1}].environment",
                     f"sky preset {preset_name!r} tidak ada di $.sky_presets")
            if isinstance(env, dict):
                grade_preset = env.get("grade_preset")
                if grade_preset and grade_preset not in presets:
                    _err(f"{pp}.scenes[{si - 1}].environment.grade_preset",
                         f"grade preset {grade_preset!r} tidak ada di "
                         f"$.sky_presets")
                tod = env.get("time_of_day")
                for pname in (preset_name, grade_preset):
                    ptod = (presets.get(pname) or {}).get("time_of_day") \
                        if pname else None
                    if tod and ptod and tod != ptod:
                        _err(f"{pp}.scenes[{si - 1}].environment.time_of_day",
                             f"time_of_day {tod!r} bertentangan dengan "
                             f"preset {pname!r} ({ptod!r})")
    if check_assets:
        if root is None:
            _err("$", "check_assets butuh root project")
        missing = [r["path"] for r in asset_refs(tl, root)
                   if not (Path(root) / r["path"]).is_file()]
        if missing:
            _err("$", "aset dirujuk hilang: " + ", ".join(sorted(set(missing))))
    return tl


def _asset_dirs(tl):
    assets = tl.get("assets") or {}
    return {
        "background": assets.get("background_dir", "assets/backgrounds"),
        "illustration": assets.get("illustration_dir", "assets/illustrations"),
        "terrain": assets.get("terrain_dir", "assets/terrain"),
        "character": assets.get("character_dir", "assets/characters"),
        "sky": assets.get("sky_dir", "assets/sky"),
        "overlay": assets.get("overlay_dir", "assets/overlays"),
        "sfx": assets.get("sfx_dir", "assets/sfx"),
    }


def resolve_ref(tl, kind, filename):
    """Path relatif project untuk satu referensi timeline story-2."""
    if not filename:
        return None
    fn = str(filename).replace("\\", "/")
    if fn.startswith("assets/") or fn.startswith("/"):
        return fn.lstrip("/")
    dirs = _asset_dirs(tl)
    if kind == "sprite":
        return f"assets/{fn}" if "/" in fn else f"{dirs['character']}/{fn}"
    if kind == "overlay":
        name = fn if fn.endswith(".webm") else f"{fn}.webm"
        return name if "/" in name else f"{dirs['overlay']}/{name}"
    if kind in ("sky", "celestial"):
        name = fn if fn.endswith(".png") else f"{fn}.png"
        return name if "/" in name else f"{dirs['sky']}/{name}"
    if kind in dirs:
        return f"{dirs[kind]}/{fn}"
    return fn


def asset_refs(tl, root=None):
    """Semua aset yang dirujuk timeline + manifest narasi.

    Return list dict {path, kind, refs:[path JSON...]} unik per path.
    Narasi dibaca dari audio.narration_manifest bila file-nya ada.
    """
    # Kunci pendek asset mapping (assets.json/inline) diekspansi
    # dulu supaya refs menunjuk nama file lengkap sebenarnya.
    try:
        from .asset_map import expand_timeline, load_asset_map
        _mapping = load_asset_map(root, timeline=tl)
        if _mapping:
            tl, _expand_errors = expand_timeline(tl, _mapping)
    except SystemExit:
        raise
    except Exception:
        pass
    refs = {}

    def add(kind, filename, json_path):
        path = resolve_ref(tl, kind, filename)
        if not path:
            return
        item = refs.setdefault(path, {"path": path, "kind": kind,
                                      "refs": []})
        if json_path not in item["refs"]:
            item["refs"].append(json_path)

    audio = tl.get("audio") or {}
    if audio.get("music_file"):
        add("music", audio["music_file"], "$.audio.music_file")
    if audio.get("sfx_config"):
        add("sfx_config", audio["sfx_config"], "$.audio.sfx_config")
    if audio.get("narration_manifest"):
        add("narration_manifest", audio["narration_manifest"],
            "$.audio.narration_manifest")
    for code, spec in (audio.get("languages") or {}).items():
        if isinstance(spec, dict) and spec.get("narration_manifest"):
            add("narration_manifest", spec["narration_manifest"],
                f"$.audio.languages.{code}.narration_manifest")
    for cue in audio.get("music_cues") or []:
        add("music", cue.get("file"), "$.audio.music_cues")

    def preset_assets(preset, path):
        sky = preset.get("sky") or {}
        for layer in sky.get("layers") or []:
            add("sky", layer.get("file") if isinstance(layer, dict) else layer,
                f"{path}.sky.layers")
        for body in preset.get("celestial_bodies") or []:
            add("celestial", body.get("file") if isinstance(body, dict) else body,
                f"{path}.celestial_bodies")

    for name, preset in (tl.get("sky_presets") or {}).items():
        preset_assets(preset, f"$.sky_presets.{name}")
    for part_key, part in (tl.get("parts") or {}).items():
        pp = f"$.parts.{part_key}"
        for cue in part.get("music_cues") or []:
            add("music", cue.get("file"), f"{pp}.music_cues")
        _bgm = part.get("bgm")
        if isinstance(_bgm, dict):
            add("music", _bgm.get("file") or _bgm.get("track"),
                f"{pp}.bgm")
        for ctx in part.get("contexts") or []:
            for cue in ctx.get("music_cues") or []:
                add("music", cue.get("file"), f"{pp}.contexts.music_cues")
            _bgm = ctx.get("bgm")
            if isinstance(_bgm, dict):
                add("music", _bgm.get("file") or _bgm.get("track"),
                    f"{pp}.contexts.bgm")
        for si, scene in enumerate(part.get("scenes") or [], 1):
            sp = f"{pp}.scenes[{si - 1}]"
            kind = "illustration" if scene.get("illustration") else "background"
            add(kind, scene.get("background"), f"{sp}.background")
            add("background", scene.get("background_alt"),
                f"{sp}.background_alt")
            add("illustration", scene.get("illustration_alt"),
                f"{sp}.illustration_alt")
            add("terrain", scene.get("terrain"), f"{sp}.terrain")
            for entry in scene.get("sprites") or []:
                add("sprite", entry.get("file") if isinstance(entry, dict)
                    else entry, f"{sp}.sprites")
            sky = scene.get("sky") or {}
            for layer in sky.get("layers") or []:
                add("sky", layer.get("file") if isinstance(layer, dict)
                    else layer, f"{sp}.sky.layers")
            bodies = scene.get("celestial_bodies") or []
            if isinstance(bodies, (str, dict)):
                bodies = [bodies]
            for body in bodies:
                add("celestial",
                    body.get("file") if isinstance(body, dict) else body,
                    f"{sp}.celestial_bodies")
            for ov in scene.get("overlays") or []:
                add("overlay", ov.get("file") if isinstance(ov, dict) else ov,
                    f"{sp}.overlays")
            for cue in scene.get("sfx") or []:
                add("sfx", cue.get("file") if isinstance(cue, dict) else cue,
                    f"{sp}.sfx")
            for cue in scene.get("music_cues") or []:
                add("music", cue.get("file"), f"{sp}.music_cues")
            _bgm = scene.get("bgm")
            if isinstance(_bgm, dict):
                add("music", _bgm.get("file") or _bgm.get("track"),
                    f"{sp}.bgm")
    if root is not None:
        manifests = []
        if audio.get("narration_manifest"):
            manifests.append((audio["narration_manifest"],
                              "$.audio.narration_manifest"))
        for code, spec in (audio.get("languages") or {}).items():
            if isinstance(spec, dict) and spec.get("narration_manifest"):
                manifests.append(
                    (spec["narration_manifest"],
                     f"$.audio.languages.{code}.narration_manifest"))
        for rel, jp in manifests:
            manifest = Path(root) / rel
            if manifest.is_file():
                try:
                    rows = json.loads(manifest.read_text())
                except Exception:
                    rows = []
                for row in rows if isinstance(rows, list) else []:
                    if isinstance(row, dict) and row.get("file"):
                        add("narration", row["file"], jp)
    return [refs[k] for k in sorted(refs)]
