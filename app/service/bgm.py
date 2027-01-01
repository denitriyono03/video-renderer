#!/usr/bin/env python3
"""BGM dinamis per mood scene (Arthur, 2026-12-31).

Musik mengikuti mood adegan, bukan satu track sepanjang video.
Mood ditulis di timeline per Scene (atau Context/Part sebagai
warisan, Scene menang):

    {"label": "...", "mood": "perang", ...}
    {"label": "...", "bgm": {"mood": "horor", "volume": 0.3}}
    {"label": "...", "bgm": "off"}                    # tanpa musik
    {"label": "...", "bgm": {"file": "assets/bgm/khusus.flac"}}

Mapping mood -> track + volume/crossfade/on-off di config.json
section ``bgm`` (configurable, tanpa edit code), atau file
``assets.json`` project section ``bgm`` (kunci mood umum
horror/funny/war/sad/tense/calm/mystery/epic; lihat
app/repository/asset_map.py). Mood Inggris alias ke mood lama
(horror->horor, funny->lucu, war->perang, sad->sedih,
tense->tegang, calm->tenang, mystery->misteri, epic->epik)
bila kunci Inggrisnya tidak didefinisikan sendiri:

    "bgm": {
      "enabled": false,
      "crossfade_seconds": 2.5,
      "volume": null,
      "default_mood": null,
      "default_track": null,
      "tracks": {
        "perang": {"file": "assets/bgm/perang.flac",
                   "volume": 0.4, "credit": "..."},
        "horor": "assets/bgm/horor.flac"
      }
    }

Scene tanpa mood memakai default: ``default_mood`` bila diisi,
selain itu ``default_track``, selain itu musik timeline
(``audio.music_file``, Rites) — jadi perilaku lama tetap jadi
default. ``enabled=false`` (default config bawaan) = renderer
persis seperti sebelumnya, satu track Rites; nyalakan hanya
sesudah Arthur review asset BGM dan menyetujuinya.

Pergantian mood crossfade terpusat di batas scene; scene berurutan
mood/track sama digabung satu rentang kontinu (track tidak
restart). Track di-loop seamless (stream_loop) bila scene lebih
panjang dari track.
"""
from pathlib import Path

BGM_DEFAULTS = {
    "enabled": False,
    "crossfade_seconds": 2.5,
    "volume": None,
    "default_mood": None,
    "default_track": None,
    "tracks": {},
}
OFF_WORDS = {"off", "none", "mati", "tanpa-musik", "silence"}
# Mood umum Inggris -> mood lama Indonesia (asset mapping v0.08).
MOOD_ALIASES = {
    "war": "perang", "battle": "perang", "horror": "horor",
    "funny": "lucu", "comedy": "lucu", "sad": "sedih",
    "tense": "tegang", "tension": "tegang", "suspense": "tegang",
    "calm": "tenang", "peaceful": "tenang", "mystery": "misteri",
    "mysterious": "misteri", "epic": "epik",
}


def bgm_config(cfg):
    """Config bgm efektif: default code ditimpa config.json."""
    out = dict(BGM_DEFAULTS)
    section = (cfg or {}).get("bgm") or {}
    if isinstance(section, dict):
        out.update(section)
    if not isinstance(out.get("tracks"), dict):
        out["tracks"] = {}
    return out


def normalize_mood(value):
    return str(value or "").strip().lower().replace(" ", "-")


def track_spec(bcfg, mood):
    """(file, volume|None, credit|None) untuk mood, atau None."""
    tracks = bcfg.get("tracks") or {}
    raw = tracks.get(mood)
    if raw is None and mood in MOOD_ALIASES:
        raw = tracks.get(MOOD_ALIASES[mood])
    if raw is None:
        # Arah sebaliknya: track didefinisikan kunci Inggris,
        # mood timeline lama Indonesia.
        for en, idn in MOOD_ALIASES.items():
            if idn == mood and en in tracks:
                raw = tracks[en]
                break
    if raw is None:
        return None
    if isinstance(raw, str):
        return raw, None, None
    if isinstance(raw, dict):
        return raw.get("file"), raw.get("volume"), raw.get("credit")
    return None


def scene_bgm_spec(scene):
    """Spesifikasi BGM mentah scene: dict {mood,file,volume,enabled}
    atau None bila scene tidak menyebut mood/bgm sama sekali."""
    if not isinstance(scene, dict):
        return None
    raw = scene.get("bgm")
    if raw is None and scene.get("mood") is not None:
        raw = scene.get("mood")
    if raw is None:
        return None
    if isinstance(raw, str):
        mood = normalize_mood(raw)
        if mood in OFF_WORDS:
            return {"enabled": False}
        return {"mood": mood}
    if isinstance(raw, dict):
        spec = dict(raw)
        if spec.get("mood") is not None:
            spec["mood"] = normalize_mood(spec["mood"])
            if spec["mood"] in OFF_WORDS:
                spec["enabled"] = False
        if spec.get("track") and not spec.get("file"):
            spec["file"] = spec["track"]
        return spec
    raise SystemExit(f"bgm scene tidak valid: {raw!r} "
                     "(teks mood, 'off', atau object)")


def resolve_scene_bgm(scene, bcfg, default_file=None,
                      default_volume=0.4, label="scene"):
    """(mood, file, volume) scene, atau None bila musik mati.

    Urutan volume menang: scene bgm.volume > track.volume >
    bgm.volume config > gain musik timeline/config SFX.
    Mood tidak dikenal = error jelas (bukan diam-diam Rites),
    supaya salah ketik mood ketahuan sebelum render panjang.
    """
    spec = scene_bgm_spec(scene)
    if spec is not None and spec.get("enabled") is False:
        return None
    mood = (spec or {}).get("mood")
    file = (spec or {}).get("file")
    volume = (spec or {}).get("volume")
    if mood and not file:
        found = track_spec(bcfg, mood)
        if not found or not found[0]:
            known = sorted((bcfg.get("tracks") or {}).keys())
            raise SystemExit(
                f"BGM dinamis: mood {mood!r} di {label} tidak ada "
                f"di config bgm.tracks (tersedia: {known or 'kosong'}). "
                "Tambahkan mapping mood->track di assets.json bgm / "
                "config.json bgm.tracks atau "
                "perbaiki mood timeline.")
        file, track_volume, _credit = found
        if volume is None:
            volume = track_volume
    if not file:
        default_mood = normalize_mood(bcfg.get("default_mood"))
        if default_mood and default_mood not in OFF_WORDS:
            found = track_spec(bcfg, default_mood)
            if not found or not found[0]:
                raise SystemExit(
                    f"BGM dinamis: default_mood {default_mood!r} "
                    "tidak ada di config bgm.tracks")
            mood = mood or default_mood
            file = found[0]
            if volume is None:
                volume = found[1]
        elif bcfg.get("default_track"):
            file = bcfg["default_track"]
            mood = mood or "default"
        elif default_file:
            file = default_file
            mood = mood or "default"
        else:
            return None
    if volume is None:
        volume = bcfg.get("volume")
    if volume is None:
        volume = default_volume
    return {"mood": mood or "khusus", "file": str(file),
            "volume": float(volume)}


def plan_bgm_segments(scenes, cfg, duration, default_file=None,
                      default_volume=0.4):
    """Rentang BGM kontinu [{start,end,mood,file,volume}].

    Scene berurutan file+volume sama digabung (tidak restart di
    batas scene). Scene bgm off = celah senyap. Awal/akhir di-clamp
    ke [0,duration]; celah sebelum scene pertama/antara scene
    diisi default supaya musik tidak putus tanpa sebab.
    """
    bcfg = bgm_config(cfg)
    segments = []
    cursor = 0.0
    for i, scene in enumerate(scenes or []):
        start = max(0.0, float(scene.get("start") or 0.0))
        end = min(float(duration), float(scene.get("end") or duration))
        if end <= start:
            continue
        if start > cursor + 0.01:
            fill = resolve_scene_bgm({}, bcfg, default_file,
                                     default_volume, label="celah scene")
            if fill:
                segments.append({"start": cursor, "end": start, **fill})
        label = (f"scene {scene.get('id') or i + 1} "
                 f"({scene.get('label') or ''})").strip()
        resolved = resolve_scene_bgm(scene, bcfg, default_file,
                                     default_volume, label=label)
        if resolved:
            segments.append({"start": start, "end": end, **resolved})
        cursor = max(cursor, end)
    if cursor < duration - 0.01:
        fill = resolve_scene_bgm({}, bcfg, default_file,
                                 default_volume, label="ekor part")
        if fill:
            segments.append({"start": cursor, "end": float(duration),
                             **fill})
    merged = []
    for seg in segments:
        if (merged and seg["file"] == merged[-1]["file"]
                and abs(seg["volume"] - merged[-1]["volume"]) < 1e-9
                and abs(seg["start"] - merged[-1]["end"]) < 0.011):
            merged[-1]["end"] = seg["end"]
            if merged[-1]["mood"] != seg["mood"]:
                merged[-1]["mood"] = (merged[-1]["mood"] + "+"
                                      + seg["mood"])
        else:
            merged.append(dict(seg))
    return merged


def bgm_filter_segments(segments, first_input_index, duration,
                        sample_rate=48000, crossfade=2.5,
                        loop_multiplier="1"):
    """(inputs, filters, label) graph ffmpeg BGM dinamis.

    Tiap rentang: stream_loop track, trim, fade-in/out crossfade
    terpusat di batas rentang (overlap separuh crossfade tiap
    sisi), volume rentang. Hasil akhir label [bgmdyn] sudah
    termasuk multiplier loop-SFX (musik meredup saat loop bila
    config SFX memintanya) dan fade-out akhir seperti Rites lama.
    File track harus sudah divalidasi ada oleh pemanggil; path di
    segments boleh absolut/relatif (dipakai apa adanya).
    """
    inputs, filters, labels = [], [], []
    xf = max(0.0, float(crossfade or 0.0))
    for i, seg in enumerate(segments):
        start, end = float(seg["start"]), float(seg["end"])
        ext_start = start if i == 0 else max(0.0, start - xf / 2)
        ext_end = end if i == len(segments) - 1 else min(
            float(duration), end + xf / 2)
        # Celah senyap (bgm off) di antara rentang: jangan overlap
        # masuk celah lebih dari separuh crossfade, fade tetap halus.
        length = max(0.05, ext_end - ext_start)
        idx = first_input_index + i
        inputs += ["-stream_loop", "-1", "-i", str(seg["file"])]
        chain = (f"[{idx}:a]aresample={sample_rate},"
                 f"atrim=0:{length:.3f},asetpts=PTS-STARTPTS")
        if i == 0:
            chain += ",afade=t=in:st=0:d=1.2"
        elif xf > 0:
            chain += f",afade=t=in:st=0:d={xf:.3f}"
        if i < len(segments) - 1 and xf > 0:
            fade_start = max(0.0, (end - xf / 2) - ext_start)
            chain += f",afade=t=out:st={fade_start:.3f}:d={xf:.3f}"
        chain += f",volume={float(seg['volume']):.3f}"
        if ext_start > 0:
            ms = int(round(ext_start * 1000))
            chain += f",adelay={ms}|{ms}"
        lab = f"bgmseg{i}"
        filters.append(chain + f"[{lab}]")
        labels.append(lab)
    if not labels:
        return [], [], None
    fade_out = (f",afade=t=out:st={max(duration - 2.5, 0):.3f}:d=2.5"
                if duration > 5 else "")
    if len(labels) == 1:
        filters.append(
            f"[{labels[0]}]apad=whole_dur={duration:.3f},"
            f"atrim=0:{duration:.3f},"
            f"volume='{loop_multiplier}':eval=frame"
            f"{fade_out}[bgmdyn]")
    else:
        filters.append(
            "".join(f"[{x}]" for x in labels)
            + f"amix=inputs={len(labels)}:duration=longest:"
              f"dropout_transition=0:normalize=0,"
              f"apad=whole_dur={duration:.3f},"
              f"atrim=0:{duration:.3f},"
              f"volume='{loop_multiplier}':eval=frame"
              f"{fade_out}[bgmdyn]")
    return inputs, filters, "bgmdyn"


def describe_plan(segments):
    return "; ".join(
        f"{s['mood']} {s['start']:.1f}-{s['end']:.1f}dtk "
        f"{Path(s['file']).name} vol={s['volume']:g}"
        for s in segments)
