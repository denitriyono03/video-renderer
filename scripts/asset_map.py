#!/usr/bin/env python3
"""Asset mapping JSON: kunci pendek -> nama file lengkap (v0.08).

Arthur (2027-01-01): mood umum (horror/funny/war/...) dan field
general lain cukup disebut kunci pendeknya di timeline; nama file
lengkapnya (``nama_kondisi.png`` dsb) hidup di satu file mapping,
jadi ganti file cukup ubah mapping, timeline tidak disentuh banyak.

Sumber mapping, urutan menang dari bawah ke atas:

1. ``asset_map`` inline di timeline.json (opsional),
2. ``asset_map`` (atau ``assets``) di config.json project/code,
3. file ``assets.json`` di root project group (utama),
   atau file yang ditunjuk ``timeline.assets.mapping_file`` /
   ``config.asset_map_file``.

Format ``assets.json`` di folder project (sejajar timeline.json):

    {
      "bgm": {
        "horror": "assets/bgm/unseen-horrors_kevin-macleod.mp3",
        "funny":  {"file": "assets/bgm/sneaky-snitch.mp3",
                   "volume": 0.35, "credit": "Kevin MacLeod CC BY 4.0"},
        "war": "assets/bgm/five-armies.mp3",
        "sad": "assets/bgm/anguish.mp3",
        "tense": "assets/bgm/volatile-reaction.mp3",
        "calm": "assets/bgm/echoes-of-time.mp3",
        "mystery": "assets/bgm/investigations.mp3",
        "epic": "assets/bgm/heroic-age.mp3"
      },
      "background": {"hotel": "assets/backgrounds/hotel_malam_hujan.png"},
      "terrain":    {"hotel": "assets/terrain/hotel_depan_malam.png"},
      "sprite":     {"klein": "assets/characters/klein/klein_biasa.png"},
      "overlay":    {"hujan": "assets/overlays/rain_window.webm"},
      "sky":        {"malam": "assets/sky/langit_malam_biru.png"},
      "celestial":  {"bulan": "assets/sky/bulan_crimson.png"},
      "sfx":        {"pintu": "assets/sfx/oneshot/door_wood_creak.wav",
                     "hujan": "assets/sfx/looping/rain.wav"},
      "music":      {"rites": "assets/music/rites_kevin-macleod.mp3"},
      "donation":   {"saweria": "assets/donation/saweria-20261224.png"}
    }

Timeline lalu cukup: ``"mood": "horror"``, ``"background": "hotel"``,
``"sprites": [{"file": "klein"}]``, ``"sfx": [{"file": "pintu"}]``.

Kategori sah: bgm, background, illustration, terrain, sprite,
overlay, sky, celestial, sfx, music, donation. Alias kategori
Indonesia/Inggris diterima (mood->bgm, latar->background,
karakter->sprite, musik->music, donasi->donation, ...). Mood
Inggris umum juga alias ke mood lama (horror->horor, funny->lucu,
war->perang, sad->sedih, tense->tegang, calm->tenang,
mystery->misteri, epic->epik) bila kunci Inggrisnya sendiri tidak
didefinisikan, jadi config bgm.tracks lama tetap jalan.

Backward compatible penuh: nilai yang bukan kunci mapping dibiarkan
apa adanya (nama file lengkap lama tetap jalan, tanpa assets.json
perilaku persis v0.07). Perilaku SFX tidak diubah; mapping SFX
hanya mengganti nama file cue sebelum renderer membacanya.

Kunci pendek yang dimaksud tapi tidak ada di mapping dilaporkan
check.sh (lihat ``mapping_errors``): hanya bila project memang
memakai mapping (assets.json/inline/config) dan nilainya kunci
telanjang tanpa folder/ekstensi, supaya nama file lama tidak
salah dituduh.
"""
import copy
import json
from pathlib import Path

CATEGORIES = (
    "bgm", "background", "illustration", "terrain", "sprite",
    "overlay", "sky", "celestial", "sfx", "music", "donation",
)
CATEGORY_ALIASES = {
    "mood": "bgm", "moods": "bgm", "tracks": "bgm",
    "latar": "background", "backgrounds": "background",
    "ilustrasi": "illustration", "illustrations": "illustration",
    "terrains": "terrain",
    "karakter": "sprite", "character": "sprite",
    "characters": "sprite", "sprites": "sprite",
    "overlays": "overlay",
    "langit": "sky", "celestials": "celestial",
    "musik": "music", "donasi": "donation",
}
# Mood umum Inggris -> mood lama Indonesia (config bgm.tracks lama).
MOOD_ALIASES = {
    "war": "perang", "battle": "perang", "horror": "horor",
    "funny": "lucu", "comedy": "lucu", "sad": "sedih",
    "tense": "tegang", "tension": "tegang", "suspense": "tegang",
    "calm": "tenang", "peaceful": "tenang", "mystery": "misteri",
    "mysterious": "misteri", "epic": "epik",
}
# Kategori yang nama file lamanya selalu berekstensi: kunci
# telanjang tanpa ekstensi di kategori ini = kunci mapping yang
# hilang (bila project memakai mapping). Overlay/sky/celestial
# dikecualikan: nama stem tanpa ekstensi memang konvensi lama.
STRICT_CATEGORIES = {
    "background", "illustration", "terrain", "sprite", "sfx",
    "music", "bgm",
}
_META_KEYS = {"_keterangan", "_comment", "keterangan", "note"}


def normalize_key(value):
    return str(value or "").strip().lower().replace(" ", "-")


def canonical_category(name):
    key = normalize_key(name)
    if key in CATEGORIES:
        return key
    return CATEGORY_ALIASES.get(key)


def _entry_file(entry):
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict):
        return entry.get("file") or entry.get("path")
    return None


def normalize_mapping(raw, source="assets.json"):
    """Mapping mentah -> {kategori: {kunci: entry}} tervalidasi.

    Entry teks path, atau object {file, volume, credit} (bgm).
    Kategori/kunci tidak dikenal = error jelas, bukan diam-diam
    diabaikan, supaya salah ketik ketahuan di check.sh."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise SystemExit(
            f"asset mapping ({source}) harus object JSON "
            f"kategori->kunci->file, dapat {type(raw).__name__}")
    out = {}
    for cat_name, table in raw.items():
        if cat_name in _META_KEYS:
            continue
        cat = canonical_category(cat_name)
        if cat is None:
            raise SystemExit(
                f"asset mapping ({source}): kategori {cat_name!r} "
                f"tidak dikenal; sah: {sorted(CATEGORIES)} "
                f"(alias: {sorted(CATEGORY_ALIASES)})")
        if not isinstance(table, dict):
            raise SystemExit(
                f"asset mapping ({source}): {cat_name} harus object "
                "kunci->file")
        dest = out.setdefault(cat, {})
        for key, entry in table.items():
            if key in _META_KEYS:
                continue
            k = normalize_key(key)
            if not k:
                raise SystemExit(
                    f"asset mapping ({source}): kunci kosong di {cat}")
            if isinstance(entry, dict):
                extra = sorted(set(entry) - {"file", "path", "volume",
                                             "credit"})
                if extra:
                    raise SystemExit(
                        f"asset mapping ({source}): {cat}.{key} field "
                        f"tidak dikenal {extra}; sah file/volume/credit")
                if entry.get("volume") is not None and (
                        isinstance(entry["volume"], bool)
                        or not isinstance(entry["volume"], (int, float))
                        or not 0 <= float(entry["volume"]) <= 2):
                    raise SystemExit(
                        f"asset mapping ({source}): {cat}.{key}.volume "
                        "harus angka 0..2")
            if not str(_entry_file(entry) or "").strip():
                raise SystemExit(
                    f"asset mapping ({source}): {cat}.{key} wajib "
                    "path file non-kosong")
            if k in dest and dest[k] != entry:
                raise SystemExit(
                    f"asset mapping ({source}): kunci {cat}.{k} "
                    "didefinisikan dua kali berbeda (alias bentrok?)")
            dest[k] = entry
    return out


def merge_mappings(*mappings):
    """Gabung mapping; yang belakangan menang per kunci."""
    out = {}
    for mapping in mappings:
        for cat, table in (mapping or {}).items():
            out.setdefault(cat, {}).update(table)
    return out


def _read_json(path, source):
    try:
        return json.loads(Path(path).read_text())
    except Exception as e:
        raise SystemExit(f"asset mapping rusak ({source}): {e}")


def load_asset_map(project_root=None, cfg=None, timeline=None):
    """Mapping efektif project. {} bila project tidak memakai mapping.

    Sumber (menang belakangan): timeline.asset_map inline,
    config.asset_map/assets, file assets.json root project atau
    file yang ditunjuk mapping_file/asset_map_file."""
    root = Path(project_root) if project_root else None
    layers = []
    tl = timeline or {}
    if isinstance(tl, dict) and tl.get("asset_map") is not None:
        layers.append(normalize_mapping(tl["asset_map"],
                                        "timeline.asset_map"))
    cfg = cfg or {}
    for key in ("asset_map", "assets"):
        if isinstance(cfg, dict) and cfg.get(key) is not None:
            layers.append(normalize_mapping(cfg[key],
                                            f"config.{key}"))
            break
    file_rel = None
    if isinstance(cfg, dict) and cfg.get("asset_map_file"):
        file_rel = cfg["asset_map_file"]
    assets_cfg = tl.get("assets") if isinstance(tl, dict) else None
    if isinstance(assets_cfg, dict) and assets_cfg.get("mapping_file"):
        file_rel = assets_cfg["mapping_file"]
    if root is not None:
        candidates = [root / file_rel] if file_rel else \
            [root / "assets.json"]
        for cand in candidates:
            if cand.is_file():
                layers.append(normalize_mapping(
                    _read_json(cand, str(cand)), str(cand)))
            elif file_rel:
                raise SystemExit(
                    f"asset mapping file ditunjuk tapi tidak ada: {cand}")
    return merge_mappings(*layers)


def lookup(mapping, category, key):
    """Entry mapping untuk kunci, atau None. Mood Inggris alias
    ke mood lama bila kunci Inggrisnya tidak didefinisikan."""
    cat = canonical_category(category) or category
    table = (mapping or {}).get(cat) or {}
    k = normalize_key(key)
    if k in table:
        return table[k]
    if cat == "bgm" and k in MOOD_ALIASES:
        return table.get(MOOD_ALIASES[k])
    if cat == "music":  # musik umum boleh menunjuk track bgm
        return lookup(mapping, "bgm", key)
    if cat == "bgm":
        return ((mapping or {}).get("music") or {}).get(k)
    return None


def resolve_value(mapping, category, value):
    """Nilai timeline -> nama file lengkap bila kunci mapping,
    selain itu nilai apa adanya (backward compatible)."""
    if not isinstance(value, str) or not value.strip():
        return value
    entry = lookup(mapping, category, value)
    if entry is None:
        return value
    return _entry_file(entry) or value


def _is_bare_key(value):
    v = str(value or "").strip()
    return bool(v) and "/" not in v and "\\" not in v \
        and "." not in v


def expand_timeline(timeline, mapping):
    """(timeline_baru, errors) — salinan timeline dengan semua
    field file/mood kunci pendek diganti nama file lengkap.

    Timeline asli tidak diubah. errors = kunci pendek yang
    dimaksud tapi tidak ada di mapping (untuk check.sh); render
    memakai hasil expand apa adanya, nama file lama lolos."""
    tl = copy.deepcopy(timeline)
    errors = []
    if not mapping:
        return tl, errors

    def expand(category, value, json_path):
        if not isinstance(value, str) or not value.strip():
            return value
        entry = lookup(mapping, category, value)
        if entry is not None:
            return _entry_file(entry) or value
        if category in STRICT_CATEGORIES and _is_bare_key(value):
            errors.append(
                f"mapping hilang [{category}] {value!r} di "
                f"{json_path}: tambahkan ke assets.json "
                f"\"{category}\": {{\"{normalize_key(value)}\": "
                "\"path/file.lengkap\"} atau tulis nama file "
                "lengkap di timeline")
        return value

    def expand_file_field(obj, category, json_path, field="file"):
        if isinstance(obj, dict) and obj.get(field) is not None:
            obj[field] = expand(category, obj[field],
                                f"{json_path}.{field}")
        return obj

    def expand_cues(cues, category, json_path):
        for i, cue in enumerate(cues or []):
            if isinstance(cue, str):
                cues[i] = expand(category, cue, f"{json_path}[{i}]")
            else:
                expand_file_field(cue, category, f"{json_path}[{i}]")

    def expand_bgm(obj, json_path):
        if not isinstance(obj, dict):
            return
        # mood kunci umum (horror/funny/...) dibiarkan sebagai mood;
        # resolusi mood->file terjadi di bgm.py lewat tracks yang
        # sudah digabung mapping. Di sini hanya file/track override
        # kunci pendek yang diekspansi.
        raw = obj.get("bgm")
        if isinstance(raw, dict):
            for field in ("file", "track"):
                if raw.get(field) is not None:
                    raw[field] = expand("bgm", raw[field],
                                        f"{json_path}.bgm.{field}")

    def expand_sky(sky, json_path):
        if not isinstance(sky, dict):
            return
        for i, layer in enumerate(sky.get("layers") or []):
            if isinstance(layer, str):
                sky["layers"][i] = expand(
                    "sky", layer, f"{json_path}.sky.layers[{i}]")
            else:
                expand_file_field(layer, "sky",
                                  f"{json_path}.sky.layers[{i}]")

    def expand_celestial(items, json_path):
        if isinstance(items, (str, dict)):
            items = [items]
            single = True
        else:
            single = False
        for i, item in enumerate(items or []):
            if isinstance(item, str):
                items[i] = expand("celestial", item,
                                  f"{json_path}[{i}]")
            else:
                expand_file_field(item, "celestial",
                                  f"{json_path}[{i}]")
        return items[0] if single and items else items

    audio = tl.get("audio")
    if isinstance(audio, dict):
        if audio.get("music_file") is not None:
            audio["music_file"] = expand("music", audio["music_file"],
                                         "$.audio.music_file")
        expand_cues(audio.get("music_cues"), "music",
                    "$.audio.music_cues")
    for name, preset in (tl.get("sky_presets") or {}).items():
        if isinstance(preset, dict):
            expand_sky(preset.get("sky"), f"$.sky_presets.{name}")
            if preset.get("celestial_bodies") is not None:
                preset["celestial_bodies"] = expand_celestial(
                    preset["celestial_bodies"],
                    f"$.sky_presets.{name}.celestial_bodies")
    for part_key, part in (tl.get("parts") or {}).items():
        if not isinstance(part, dict):
            continue
        pp = f"$.parts.{part_key}"
        expand_bgm(part, pp)
        expand_cues(part.get("music_cues"), "music",
                    f"{pp}.music_cues")
        for ctx in part.get("contexts") or []:
            if isinstance(ctx, dict):
                expand_bgm(ctx, f"{pp}.contexts")
                expand_cues(ctx.get("music_cues"), "music",
                            f"{pp}.contexts.music_cues")
        for si, scene in enumerate(part.get("scenes") or []):
            if not isinstance(scene, dict):
                continue
            sp = f"{pp}.scenes[{si}]"
            kind = "illustration" if scene.get("illustration") \
                else "background"
            if scene.get("background") is not None:
                scene["background"] = expand(
                    kind, scene["background"], f"{sp}.background")
            if scene.get("background_alt") is not None:
                scene["background_alt"] = expand(
                    "background", scene["background_alt"],
                    f"{sp}.background_alt")
            if scene.get("illustration_alt") is not None:
                scene["illustration_alt"] = expand(
                    "illustration", scene["illustration_alt"],
                    f"{sp}.illustration_alt")
            if scene.get("terrain") is not None:
                scene["terrain"] = expand("terrain", scene["terrain"],
                                          f"{sp}.terrain")
            sprites = scene.get("sprites") or []
            for i, entry in enumerate(sprites):
                if isinstance(entry, str):
                    sprites[i] = expand("sprite", entry,
                                        f"{sp}.sprites[{i}]")
                else:
                    expand_file_field(entry, "sprite",
                                      f"{sp}.sprites[{i}]")
            expand_sky(scene.get("sky"), sp)
            if scene.get("celestial_bodies") is not None:
                scene["celestial_bodies"] = expand_celestial(
                    scene["celestial_bodies"],
                    f"{sp}.celestial_bodies")
            overlays = scene.get("overlays") or []
            for i, ov in enumerate(overlays):
                if isinstance(ov, str):
                    overlays[i] = expand("overlay", ov,
                                         f"{sp}.overlays[{i}]")
                else:
                    expand_file_field(ov, "overlay",
                                      f"{sp}.overlays[{i}]")
            # SFX: hanya nama file cue diganti; timing/volume/pan/
            # pause tidak disentuh sama sekali.
            expand_cues(scene.get("sfx"), "sfx", f"{sp}.sfx")
            # sync_with_sprite boleh menyebut kunci sprite pendek.
            sprite_files = {
                (e.get("file") if isinstance(e, dict) else e)
                for e in sprites}
            for cue in scene.get("sfx") or []:
                if isinstance(cue, dict) and cue.get("sync_with_sprite"):
                    target = cue["sync_with_sprite"]
                    if target not in sprite_files:
                        cue["sync_with_sprite"] = resolve_value(
                            mapping, "sprite", target)
            expand_cues(scene.get("music_cues"), "music",
                        f"{sp}.music_cues")
            expand_bgm(scene, sp)
    return tl, errors


def bgm_tracks_from_mapping(mapping):
    """Track BGM dari mapping: {mood: entry} siap gabung ke
    config bgm.tracks. Kunci Inggris dan alias Indonesianya
    dua-duanya didaftarkan supaya mood timeline lama/baru jalan."""
    tracks = {}
    for key, entry in ((mapping or {}).get("bgm") or {}).items():
        tracks[key] = entry
        for en, idn in MOOD_ALIASES.items():
            if key == en:
                tracks.setdefault(idn, entry)
            elif key == idn:
                tracks.setdefault(en, entry)
    return tracks


def apply_mapping_to_config(cfg, mapping):
    """Config efektif: bgm.tracks digabung mapping (mapping menang),
    donation.image/music_file/narration_file kunci pendek
    diekspansi, bgm.default_track kunci pendek diekspansi.
    Config asli tidak diubah."""
    cfg = copy.deepcopy(cfg or {})
    if not mapping:
        return cfg
    tracks = bgm_tracks_from_mapping(mapping)
    if tracks:
        bgm = cfg.setdefault("bgm", {})
        if isinstance(bgm, dict):
            merged = dict(bgm.get("tracks") or {})
            merged.update(tracks)
            bgm["tracks"] = merged
            if bgm.get("default_track"):
                bgm["default_track"] = resolve_value(
                    mapping, "bgm", bgm["default_track"])
    don = cfg.get("donation")
    if isinstance(don, dict):
        img = don.get("image")
        if isinstance(img, str):
            don["image"] = resolve_value(mapping, "donation", img)
        elif isinstance(img, list):
            don["image"] = [resolve_value(mapping, "donation", x)
                            if isinstance(x, str) else x for x in img]
        for field, cat in (("music_file", "music"),
                           ("narration_file", "donation")):
            if don.get(field):
                don[field] = resolve_value(mapping, cat, don[field])
    return cfg


def mapping_errors(mapping, project_root, timeline=None):
    """Error mapping untuk check.sh: file hasil mapping hilang,
    plus kunci pendek timeline yang tidak ada di mapping."""
    errors = []
    if not mapping:
        return errors
    root = Path(project_root) if project_root else None
    if root is not None:
        for cat in sorted(mapping):
            for key in sorted(mapping[cat]):
                rel = _entry_file(mapping[cat][key])
                if rel and not Path(rel).is_absolute() \
                        and not (root / rel).is_file():
                    errors.append(
                        f"asset hilang [mapping {cat}.{key}]: {rel}")
    if timeline is not None:
        _expanded, expand_errors = expand_timeline(timeline, mapping)
        errors.extend(expand_errors)
    return errors


def mood_errors(timeline, cfg, mapping):
    """Mood timeline yang tidak ketemu track-nya (mapping/config).

    Hanya dicek bila BGM dinamis enabled; flat Rites tidak peduli
    mood. Mood 'off' selalu sah."""
    bcfg = (cfg or {}).get("bgm") or {}
    if not bcfg.get("enabled"):
        return []
    known = set()
    for key in (bcfg.get("tracks") or {}):
        known.add(normalize_key(key))
    for key in bgm_tracks_from_mapping(mapping):
        known.add(normalize_key(key))
    errors = []

    def check_mood(value, json_path):
        mood = normalize_key(value)
        if not mood or mood in ("off", "none", "mati",
                                "tanpa-musik", "silence"):
            return
        if mood in known or MOOD_ALIASES.get(mood) in known:
            return
        errors.append(
            f"mapping hilang [bgm mood] {value!r} di {json_path}: "
            f"tambahkan ke assets.json \"bgm\" atau config "
            f"bgm.tracks (tersedia: {sorted(known) or 'kosong'})")

    def scan(obj, json_path):
        if not isinstance(obj, dict):
            return
        if obj.get("mood") is not None:
            check_mood(obj["mood"], f"{json_path}.mood")
        raw = obj.get("bgm")
        if isinstance(raw, str):
            check_mood(raw, f"{json_path}.bgm")
        elif isinstance(raw, dict) and raw.get("mood") is not None \
                and not raw.get("file") and not raw.get("track"):
            check_mood(raw["mood"], f"{json_path}.bgm.mood")

    for part_key, part in ((timeline or {}).get("parts") or {}).items():
        if not isinstance(part, dict):
            continue
        pp = f"$.parts.{part_key}"
        scan(part, pp)
        for ctx in part.get("contexts") or []:
            scan(ctx, f"{pp}.contexts")
        for si, scene in enumerate(part.get("scenes") or []):
            scan(scene, f"{pp}.scenes[{si}]")
    dm = bcfg.get("default_mood")
    if dm and normalize_key(dm) not in known \
            and MOOD_ALIASES.get(normalize_key(dm)) not in known:
        errors.append(
            f"bgm.default_mood {dm!r} tidak ada di assets.json bgm "
            "atau config bgm.tracks")
    return errors
