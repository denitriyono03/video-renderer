#!/usr/bin/env python3
"""Check dinamis satu folder project group (Arthur 2026-12-31).

Membaca timeline.json project itu sendiri, lalu memeriksa semua
yang dirujuknya, tanpa hardcode nama group/scene/bahasa:
- bahasa minimal 1, daftar bahasa dari timeline
- asset per kategori: latar, ilustrasi, terrain, sprite, overlay,
  sky, celestial, musik, SFX, config SFX
- manifest narator + file audio + teks subtitle per bahasa
- turn manifest lengkap per part dan durasi slot match antar bahasa
- config.json generik dari folder code; override per project
  opsional, tidak wajib ada

    python3 -m app.controller.check_project --project ../group-02
Exit 0 lolos, 1 ada yang hilang/rusak (dilaporkan per kategori).
"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[2]
from ..repository.config import load_render_config  # noqa: E402
from ..repository.timeline import (manifest_duration_mismatches,  # noqa: E402
                                   manifest_rel_for, timeline_languages)
from ..repository.asset_map import (apply_mapping_to_config,  # noqa: E402
                                    load_asset_map, mapping_errors,
                                    mood_errors)
from ..repository.timeline_schema import asset_refs, validate_timeline  # noqa: E402

CATEGORY_LABELS = {
    "background": "latar", "illustration": "ilustrasi",
    "terrain": "terrain", "sprite": "sprite", "overlay": "overlay",
    "sky": "sky", "celestial": "celestial", "music": "musik",
    "sfx": "sfx", "sfx_config": "config sfx",
    "narration_manifest": "manifest narator",
    "narration": "audio narator",
}


def check_project(project):
    project = Path(project).expanduser().resolve()
    errors, warnings = [], []
    tl_path = project / "timeline.json"
    if not tl_path.is_file():
        return [f"timeline.json tidak ada di {project}"], warnings, {}
    try:
        tl = json.loads(tl_path.read_text())
        validate_timeline(tl)
    except Exception as e:
        return [f"timeline.json rusak/tidak valid: {e}"], warnings, {}
    try:
        languages = timeline_languages(tl)
    except SystemExit as e:
        return [str(e)], warnings, {}
    codes = [c for c, _ in languages]

    # Config generik folder code; override project opsional.
    override = project / "config.json"
    try:
        cfg = load_render_config(None, project)
        config_source = ("override project" if override.is_file()
                         else "generik folder code")
    except SystemExit as e:
        errors.append(str(e))
        cfg, config_source = {}, "rusak"

    # Asset mapping (v0.08): assets.json/config/inline. Kunci
    # pendek timeline yang tidak ada di mapping, file hasil
    # mapping yang hilang, dan mood tanpa track dilaporkan di
    # sini sebelum render panjang.
    try:
        asset_mapping = load_asset_map(project, cfg=cfg, timeline=tl)
    except SystemExit as e:
        errors.append(str(e))
        asset_mapping = {}
    if asset_mapping:
        cfg = apply_mapping_to_config(cfg, asset_mapping)
        errors.extend(mapping_errors(asset_mapping, project, tl))
        errors.extend(mood_errors(tl, cfg, asset_mapping))

    # BGM dinamis: track config wajib ada di project bila enabled.
    _bgm = cfg.get("bgm") or {}
    if _bgm.get("enabled"):
        for _mood, _track in sorted((_bgm.get("tracks") or {}).items()):
            _file = (_track if isinstance(_track, str)
                     else (_track or {}).get("file"))
            if not _file:
                errors.append(
                    f"bgm.tracks.{_mood} tidak punya file track")
            elif not (project / _file).is_file():
                errors.append(
                    f"asset hilang [bgm {_mood}]: {_file}")
        _dt = _bgm.get("default_track")
        if _dt and not (project / _dt).is_file():
            errors.append(f"asset hilang [bgm default]: {_dt}")
        _dm = _bgm.get("default_mood")
        if _dm and _dm not in (_bgm.get("tracks") or {}):
            errors.append(
                f"bgm.default_mood {_dm!r} tidak ada di bgm.tracks")

    # Asset rujukan timeline per kategori.
    refs = asset_refs(tl, project)
    # Manifest bahasa layout default/lama yang tidak disebut eksplisit
    # di timeline tetap wajib ada.
    seen_paths = {r["path"] for r in refs}
    for code in codes:
        rel = manifest_rel_for(tl, code, project)
        if rel not in seen_paths:
            refs.append({"path": rel, "kind": "narration_manifest",
                         "refs": [f"$.audio.languages.{code}"]})
    by_category = defaultdict(lambda: {"total": 0, "missing": []})
    for ref in refs:
        cat = CATEGORY_LABELS.get(ref["kind"], ref["kind"])
        by_category[cat]["total"] += 1
        if not (project / ref["path"]).is_file():
            by_category[cat]["missing"].append(ref["path"])
    for cat in sorted(by_category):
        for path in sorted(by_category[cat]["missing"]):
            errors.append(f"asset hilang [{cat}]: {path}")

    # Narator + subtitle per bahasa, turn lengkap, durasi match.
    parts = tl.get("parts") or {}
    expected = {}
    for part_key, part in parts.items():
        scenes = part.get("scenes") or []
        if scenes:
            expected[int(part_key.replace("part", ""))] = \
                int(scenes[-1]["turns"][1])
    rows_by_lang = {}
    for code in codes:
        rel = manifest_rel_for(tl, code, project)
        mp = project / rel
        if not mp.is_file():
            continue  # sudah dilaporkan sebagai asset hilang
        try:
            rows = json.loads(mp.read_text())
        except Exception as e:
            errors.append(f"manifest narator [{code}] rusak: {rel} ({e})")
            continue
        if not isinstance(rows, list) or not rows:
            errors.append(f"manifest narator [{code}] kosong: {rel}")
            continue
        rows_by_lang[code] = rows
        for part_no, want in sorted(expected.items()):
            got = sorted(int(r["n"]) for r in rows
                         if int(r.get("part") or 0) == part_no)
            if got != list(range(1, want + 1)):
                errors.append(
                    f"narator [{code}] part{part_no}: turn "
                    f"{len(got)}/{want}, harus 1..{want} tepat sekali")
        for row in rows:
            label = f"[{code}] part{row.get('part')} turn {row.get('n')}"
            if float(row.get("duration") or 0) <= 0:
                errors.append(f"durasi narator {label} <= 0")
            if not str(row.get("text") or "").strip():
                warnings.append(f"teks subtitle {label} kosong")
            f = row.get("file")
            if f and not (project / f).is_file():
                # ekstensi audio alternatif stem sama diterima renderer
                alt = [Path(f).with_suffix(e) for e in
                       (".flac", ".wav", ".mp3", ".m4a", ".ogg")]
                if not any((project / a).is_file() for a in alt):
                    errors.append(f"asset hilang [audio narator {code}]: {f}")
    if len(rows_by_lang) > 1:
        base_code = codes[0] if codes[0] in rows_by_lang else \
            next(iter(rows_by_lang))
        for part_no in sorted(expected):
            base = {int(r["n"]): r for r in rows_by_lang[base_code]
                    if int(r.get("part") or 0) == part_no}
            for code, rows in rows_by_lang.items():
                if code == base_code:
                    continue
                other = {int(r["n"]): r for r in rows
                         if int(r.get("part") or 0) == part_no}
                for msg in manifest_duration_mismatches(
                        base, other, sorted(base)):
                    errors.append(
                        f"durasi tidak match part{part_no} "
                        f"{code} vs {base_code}: {msg}")
    info = {"project": str(project), "languages": codes,
            "config_source": config_source,
            "asset_map": {k: len(v) for k, v in
                          sorted(asset_mapping.items())},
            "categories": {k: {"total": v["total"],
                               "missing": len(v["missing"])}
                           for k, v in sorted(by_category.items())},
            "parts": sorted(parts),
            "scenes": sum(len(p.get("scenes") or [])
                          for p in parts.values())}
    return errors, warnings, info


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project", required=True)
    a = ap.parse_args()
    errors, warnings, info = check_project(a.project)
    if info:
        print(f"project: {info['project']}")
        print(f"bahasa ({len(info['languages'])}): "
              f"{', '.join(info['languages'])}")
        print(f"config: {info['config_source']} "
              "(override per project opsional)")
        if info.get("asset_map"):
            print("asset mapping: " + ", ".join(
                f"{k}={v} kunci" for k, v in info["asset_map"].items())
                + " (assets.json/config/inline)")
        print(f"part: {', '.join(info['parts'])}; "
              f"scene: {info['scenes']}")
        for cat, stat in info["categories"].items():
            print(f"asset [{cat}]: {stat['total']} dirujuk, "
                  f"{stat['missing']} hilang")
    for w in warnings:
        print(f"PERINGATAN {w}")
    for e in errors:
        print(f"GAGAL {e}", file=sys.stderr)
    if errors:
        print(f"check project GAGAL: {len(errors)} masalah",
              file=sys.stderr)
        return 1
    print("check project lolos: semua asset rujukan timeline ada, "
          "bahasa/narator/subtitle/durasi match")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
