#!/usr/bin/env python3
"""Migrasi layout project group ke struktur baru (Arthur 2026-12-31).

Struktur baru:
- Folder group HANYA asset group + timeline.json (+ config override
  bila perlu). Code renderer tidak lagi disalin per group; render
  dari folder code story-video-render dengan --project <group>.
- Bahasa digroup per folder: assets/languages/<kode>/ berisi
  manifest.json + file audio narator + subtitle sumber bahasa itu.
  Layout lama assets/narration-id (id), assets/narration (en),
  assets/narration-<kode> dipindah ke sana dan path di manifest +
  timeline diperbarui.

    # dry-run (default, tidak mengubah apa pun):
    python3 -m app.controller.migrate_project_layout --project ../group-02
    # terapkan sesudah dry-run disetujui:
    python3 -m app.controller.migrate_project_layout --project ../group-02 --apply

Penghapusan code per group (app/, tests/, scripts/ lama,
render.sh, check.sh, test.sh)
hanya dengan --apply --remove-code, dan hanya file code yang
dikenal; asset/timeline/config tidak disentuh. Timeline lama
di-backup timeline.json.bak-layout sebelum ditulis ulang.
"""
import argparse
import json
import shutil
from pathlib import Path

CODE_FILES = ["render.sh", "check.sh", "test.sh"]
CODE_DIRS = ["app", "tests", "scripts"]  # scripts = layout lama
LEGACY_DIRS = {"id": "assets/narration-id", "en": "assets/narration"}


def legacy_dir(code):
    return LEGACY_DIRS.get(code, f"assets/narration-{code}")


def plan(project):
    project = Path(project)
    tl_path = project / "timeline.json"
    if not tl_path.is_file():
        raise SystemExit(f"timeline.json tidak ada di {project}")
    tl = json.loads(tl_path.read_text())
    audio = tl.get("audio") or {}
    langs = audio.get("languages") or {}
    if not langs and audio.get("narration_manifest"):
        code = str(audio.get("default_language") or "en").lower()
        langs = {code: {"narration_manifest":
                        audio["narration_manifest"]}}
    if not langs:
        raise SystemExit("timeline tidak punya bahasa (minimal 1)")
    moves, timeline_updates = [], {}
    for raw, spec in langs.items():
        code = str(raw).strip().lower().replace("_", "-")
        if code == "engb":
            code = "en-gb"
        spec = spec if isinstance(spec, dict) else {}
        new_dir = f"assets/languages/{code}"
        new_manifest = f"{new_dir}/manifest.json"
        old_manifest = spec.get("narration_manifest") or (
            f"{spec['dir']}/manifest.json" if spec.get("dir")
            else f"{legacy_dir(code)}/manifest.json")
        old_dir = str(Path(old_manifest).parent)
        timeline_updates[code] = new_manifest
        if old_dir == new_dir:
            continue
        src = project / old_dir
        if not src.is_dir():
            moves.append((code, old_dir, new_dir, "SUMBER TIDAK ADA"))
            continue
        for p in sorted(src.rglob("*")):
            if p.is_file():
                rel = p.relative_to(src)
                moves.append((code, str(Path(old_dir) / rel),
                              str(Path(new_dir) / rel), "pindah"))
    code_present = [n for n in CODE_FILES if (project / n).is_file()]
    for _d in CODE_DIRS:
        if (project / _d).is_dir():
            code_present.append(_d + "/")
    return {"project": str(project), "languages": sorted(timeline_updates),
            "moves": moves, "timeline_updates": timeline_updates,
            "code_present": code_present}


def apply_plan(project, remove_code=False):
    project = Path(project)
    info = plan(project)
    # 1. Pindah file bahasa, perbaiki path file di manifest.
    for code, old_rel, new_rel, action in info["moves"]:
        if action != "pindah":
            raise SystemExit(f"sumber bahasa {code} tidak ada: {old_rel}")
        src, dst = project / old_rel, project / new_rel
        if dst.exists():
            raise SystemExit(f"tujuan sudah ada, berhenti: {dst}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
    for code, new_manifest in info["timeline_updates"].items():
        mp = project / new_manifest
        if not mp.is_file():
            continue
        rows = json.loads(mp.read_text())
        old_prefix = legacy_dir(code) + "/"
        new_prefix = f"assets/languages/{code}/"
        changed = False
        for row in rows if isinstance(rows, list) else []:
            f = row.get("file") if isinstance(row, dict) else None
            if isinstance(f, str) and f.startswith(old_prefix):
                row["file"] = new_prefix + f[len(old_prefix):]
                changed = True
        if changed:
            mp.write_text(json.dumps(rows, ensure_ascii=False, indent=1)
                          + "\n")
    # Bersihkan folder bahasa lama yang sudah kosong.
    for code in info["languages"]:
        old = project / legacy_dir(code)
        if old.is_dir() and not any(old.rglob("*")):
            shutil.rmtree(old)
    # 2. Timeline: manifest per bahasa -> layout baru.
    tl_path = project / "timeline.json"
    shutil.copyfile(tl_path, project / "timeline.json.bak-layout")
    tl = json.loads(tl_path.read_text())
    audio = tl.setdefault("audio", {})
    langs = audio.get("languages") or {}
    if not langs:
        code = info["languages"][0]
        langs = {code: {}}
        audio["languages"] = langs
        audio.setdefault("default_language", code)
    for raw, spec in list(langs.items()):
        code = str(raw).strip().lower().replace("_", "-")
        if code == "engb":
            code = "en-gb"
            langs[code] = langs.pop(raw)
            spec = langs[code]
        if isinstance(spec, dict):
            spec["narration_manifest"] = info["timeline_updates"][code]
            spec.pop("dir", None)
    if audio.get("narration_manifest"):
        default = str(audio.get("default_language")
                      or info["languages"][0]).lower()
        audio["narration_manifest"] = info["timeline_updates"].get(
            default, audio["narration_manifest"])
    tl_path.write_text(json.dumps(tl, ensure_ascii=False, indent=1) + "\n")
    # 3. Code per group hanya bila diminta eksplisit.
    removed = []
    if remove_code:
        for name in CODE_FILES:
            p = project / name
            if p.is_file():
                p.unlink()
                removed.append(name)
        for _d in CODE_DIRS:
            _p = project / _d
            if _p.is_dir():
                shutil.rmtree(_p)
                removed.append(_d + "/")
    info["removed_code"] = removed
    return info


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project", required=True)
    ap.add_argument("--apply", action="store_true",
                    help="terapkan (default dry-run)")
    ap.add_argument("--remove-code", action="store_true",
                    help="dengan --apply: hapus code per group")
    a = ap.parse_args()
    project = Path(a.project).expanduser()
    if not a.apply:
        info = plan(project)
        print(f"DRY-RUN migrasi layout {info['project']}")
        print(f"bahasa: {', '.join(info['languages'])}")
        for code, old, new, action in info["moves"]:
            print(f"  [{code}] {action}: {old} -> {new}")
        for code, rel in sorted(info["timeline_updates"].items()):
            print(f"  timeline audio.languages.{code}."
                  f"narration_manifest -> {rel}")
        print(f"code per group terdeteksi: "
              f"{info['code_present'] or 'tidak ada'}"
              " (dihapus hanya dengan --apply --remove-code)")
        print("tidak ada file diubah (dry-run)")
        return 0
    info = apply_plan(project, remove_code=a.remove_code)
    print(f"migrasi diterapkan: {info['project']}")
    print(f"bahasa: {', '.join(info['languages'])}; "
          f"file dipindah: {len(info['moves'])}; "
          f"code dihapus: {info.get('removed_code') or 'tidak'}")
    print("backup timeline: timeline.json.bak-layout")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
