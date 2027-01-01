#!/usr/bin/env python3
"""Config tingkat suara SFX generik.

Master SFX tetap full-level; tingkat suara diatur saat merge dari
file config yang ditunjuk timeline audio.sfx_config. Loop masuk/
keluar smoothstep, musik bisa dimatikan selama loop, dan one-shot
tertentu bisa punya entry fade per nama file di config
singleshot_transition.entry_fades.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "assets/sfx/sfx_config.json"


def load_sfx_config(path=None, project_root=None):
    base = Path(project_root) if project_root else ROOT
    p = Path(path) if path else base / "assets/sfx/sfx_config.json"
    if not p.is_absolute():
        p = base / p
    if not p.is_file():
        raise SystemExit(f"config SFX tidak ada: {p} "
                         f"(timeline audio.sfx_config)")
    cfg = json.loads(p.read_text())
    _validate_sfx_config(cfg, p)
    return cfg


def _validate_sfx_config(cfg, path="sfx_config.json"):
    if not isinstance(cfg, dict):
        raise SystemExit(f"config SFX {path} harus object JSON")
    for key in ("narration_volume", "music_volume",
                "singleshot_volume", "loop_volume"):
        v = cfg.get(key)
        if isinstance(v, bool) or not isinstance(v, (int, float)) \
                or not (0.0 <= float(v) <= 2.0):
            raise SystemExit(
                f"config SFX {path}: {key} wajib angka 0..2, dapat {v!r}")
    if not isinstance(cfg.get("music_off_during_loop", False), bool):
        raise SystemExit(
            f"config SFX {path}: music_off_during_loop wajib boolean")
    for sect in ("loop_transition", "singleshot_transition"):
        tr = cfg.get(sect) or {}
        if not isinstance(tr, dict):
            raise SystemExit(f"config SFX {path}: {sect} wajib object")
        for k, v in tr.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool) \
                    and float(v) < 0:
                raise SystemExit(
                    f"config SFX {path}: {sect}.{k} tidak boleh negatif")


def cue_volume(cue, cfg=None):
    cfg = cfg or load_sfx_config()
    if str(cue.get("file", "")).startswith("looping/"):
        return float(cfg["loop_volume"])
    return float(cfg["singleshot_volume"])


def _smoothstep_expr(u):
    return f"({u}*{u}*(3-2*{u}))"


def loop_volume_expr(start, end, cfg=None):
    """Ekspresi volume ffmpeg (eval=frame) untuk satu rentang loop.

    start/end dalam detik absolut di timeline mix. Loop naik halus
    dari 0 smoothstep selama entry_fade_seconds ke loop_volume +
    entry_offset_volume (config+10%, bukan 100% dan bukan lompat
    langsung), lalu smoothstep turun ke loop_volume selama
    settle_seconds, hold, dan smoothstep turun ke 0 selama
    exit_seconds terakhir sebelum end.
    """
    cfg = cfg or load_sfx_config()
    tr = cfg.get("loop_transition", {})
    hold = float(cfg["loop_volume"])
    first = hold + float(tr.get("entry_offset_volume", 0.10))
    entry_fade = max(0.001, float(tr.get("entry_fade_seconds", 3.0)))
    settle = max(0.001, float(tr.get("settle_seconds", 2.0)))
    exit_s = max(0.001, float(tr.get("exit_seconds", 2.0)))
    s, e = float(start), float(end)
    settle_start = s + entry_fade
    settle_end = settle_start + settle
    # Loop pendek: exit wajib selesai tepat di e, tidak bocor
    # melewati akhir cue (entry+settle dipadatkan implisit).
    exit_start = min(max(s, e - exit_s), e)
    u_entry = f"clip((t-{s:.3f})/{entry_fade:.3f},0,1)"
    u_settle = f"clip((t-{settle_start:.3f})/{settle:.3f},0,1)"
    u_exit = f"clip((t-{exit_start:.3f})/{exit_s:.3f},0,1)"
    base = (f"({first:.3f}*{_smoothstep_expr(u_entry)}"
            f"+({hold:.3f}-{first:.3f})*{_smoothstep_expr(u_settle)})")
    return (f"if(lt(t,{s:.3f}),0,"
            f"if(lt(t,{exit_start:.3f}),{base},"
            f"if(lt(t,{e:.3f}),{hold:.3f}*(1-{_smoothstep_expr(u_exit)}),0)))")


def music_loop_multiplier_expr(loop_ranges, cfg=None):
    """Pengali volume back music terhadap rentang loop SFX.

    Arthur 2026-12-24: ketika loop nyala, back music dimatikan.
    Di luar rentang loop pengali 1 (musik normal dari config); masuk
    rentang smoothstep turun ke 0 selama
    music_loop_transition_seconds, tetap 0 selama loop nyala, lalu
    smoothstep naik lagi ke 1 dan selesai tepat di akhir rentang
    (bersamaan loop selesai transisi ke 0%). Rentang tumpang tindih
    digabung dengan pengali minimum.
    """
    cfg = cfg or load_sfx_config()
    ranges = [(float(a), float(b)) for a, b in (loop_ranges or []) if float(b) > float(a)]
    if not ranges or not cfg.get("music_off_during_loop", True):
        return "1"
    trans = float(cfg.get("music_loop_transition_seconds", 2.0))
    parts = []
    for start, end in ranges:
        fade_in_end = min(start + trans, end)
        fade_out_start = max(fade_in_end, end - trans)
        u_in = f"clip((t-{start:.3f})/{max(fade_in_end-start,0.001):.3f},0,1)"
        u_out = f"clip((t-{fade_out_start:.3f})/{max(end-fade_out_start,0.001):.3f},0,1)"
        parts.append(
            f"if(lt(t,{start:.3f}),1,"
            f"if(lt(t,{fade_in_end:.3f}),1-{_smoothstep_expr(u_in)},"
            f"if(lt(t,{fade_out_start:.3f}),0,"
            f"if(lt(t,{end:.3f}),{_smoothstep_expr(u_out)},1))))")
    expr = parts[0]
    for part in parts[1:]:
        expr = f"min({expr},{part})"
    return f"({expr})"


def singleshot_volume_expr(start, cue_file, cfg=None):
    """Ekspresi volume ffmpeg untuk singleshot mulai di start detik.

    Entry fade per nama file dari config
    singleshot_transition.entry_fades: {"nama.wav": {"seconds": 1,
    "from_volume": 0, "to_volume": 1}}. Kunci lama thunder_entry_*
    tetap dibaca untuk file thunder.wav. Lainnya konstan.
    """
    cfg = cfg or load_sfx_config()
    vol = float(cfg["singleshot_volume"])
    tr = cfg.get("singleshot_transition", {})
    entry = (tr.get("entry_fades") or {}).get(Path(str(cue_file)).name)
    if entry is None and str(cue_file).endswith("thunder.wav") \
            and "thunder_entry_fade_seconds" in tr:
        entry = {"seconds": tr.get("thunder_entry_fade_seconds", 1.0),
                 "from_volume": tr.get("thunder_entry_from_volume", 0.0),
                 "to_volume": tr.get("thunder_entry_to_volume", vol)}
    if not entry:
        return f"{vol:.3f}"
    fade = float(entry.get("seconds", 1.0))
    frm = float(entry.get("from_volume", 0.0))
    to = float(entry.get("to_volume", vol))
    s = float(start)
    u = f"clip((t-{s:.3f})/{fade:.3f},0,1)"
    return f"({frm:.3f}+({to:.3f}-{frm:.3f})*{_smoothstep_expr(u)})"
