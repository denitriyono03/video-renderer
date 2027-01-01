#!/usr/bin/env python3
"""Asset manifest + QC lint + contact sheet untuk timeline story-2.

  python3 -m app.controller.qc manifest          # tulis asset-manifest.json
  python3 -m app.controller.qc check             # schema+manifest+lint
  python3 -m app.controller.qc check --audio-deep
  python3 -m app.controller.qc contact           # work/qc/contact.jpg
  python3 -m app.controller.qc contact --all-scenes --part part1

Contact sheet adalah komposit still cepat (bukan render final):
background di fase slide awal/tengah/akhir + sky/celestial/terrain/
sprite, berlabel Part/Scene.  Grade time_of_day (pagi/siang/sore/
malam) dan alas langit dikomposit aproksimasi PIL; overlay WebM
tidak.  Proof video tetap lewat render.sh scene/context.
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[2]
ROOT = CODE_ROOT  # default project lama menyatu dengan code
from ..repository.timeline_schema import (  # noqa: E402
    RENDERER_VERSION, asset_refs, resolve_ref, validate_timeline)

MANIFEST_SCHEMA = "asset-manifest-1"
IMAGE_KINDS = {"background", "illustration", "terrain", "sprite", "sky",
               "celestial"}
STD_BG = {(5760, 1080), (1920, 3240)}
STD_TERRAIN = {(3840, 1152), (1984, 2160)}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_timeline(root=ROOT):
    tl = json.loads((root / "timeline.json").read_text())
    validate_timeline(tl)
    # Kunci pendek asset mapping diekspansi supaya QC/contact
    # membaca nama file lengkap yang sebenarnya.
    try:
        from ..repository.asset_map import expand_timeline, load_asset_map
        _mapping = load_asset_map(root, timeline=tl)
        if _mapping:
            tl, _errors = expand_timeline(tl, _mapping)
            if _errors:
                raise SystemExit("asset mapping hilang:\n  "
                                 + "\n  ".join(_errors))
    except SystemExit:
        raise
    except Exception:
        pass
    return tl


def image_info(path):
    from PIL import Image
    with Image.open(path) as im:
        im.verify()
    with Image.open(path) as im:
        info = {"width": im.width, "height": im.height,
                "format": im.format, "mode": im.mode}
        if "A" in im.getbands():
            alpha = im.getchannel("A")
            lo, hi = alpha.getextrema()
            info["alpha_min"] = lo
            info["alpha_max"] = hi
            info["alpha_bbox"] = list(alpha.getbbox() or (0, 0, 0, 0))
        return info


def build_manifest(root=ROOT):
    tl = load_timeline(root)
    assets = []
    for ref in asset_refs(tl, root):
        path = root / ref["path"]
        item = {"path": ref["path"], "kind": ref["kind"],
                "refs": ref["refs"]}
        if path.is_file():
            item["size"] = path.stat().st_size
            item["sha256"] = sha256_file(path)
            if ref["kind"] in IMAGE_KINDS or path.suffix.lower() == ".png":
                try:
                    item.update(image_info(path))
                except Exception as e:  # korup: QC check yang melaporkan
                    item["image_error"] = str(e)
        else:
            item["missing"] = True
        assets.append(item)
    timeline_hash = sha256_file(root / "timeline.json")
    return {"schema": MANIFEST_SCHEMA,
            "renderer_version": RENDERER_VERSION,
            "timeline_schema": tl.get("schema"),
            "timeline_sha256": timeline_hash,
            "assets": assets}


def write_manifest(root=ROOT, out=None):
    manifest = build_manifest(root)
    out = Path(out) if out else root / (
        (load_timeline(root).get("assets") or {}).get(
            "manifest", "asset-manifest.json"))
    if not out.is_absolute():
        out = root / out
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    missing = [a["path"] for a in manifest["assets"] if a.get("missing")]
    print(f"asset manifest: {out} ({len(manifest['assets'])} aset, "
          f"{len(missing)} hilang)")
    return manifest, out


def _probe_duration(path):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except Exception:
        return None


def _volume_stats(path):
    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path), "-vn",
         "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True, text=True)
    stats = {}
    for line in r.stderr.splitlines():
        if "mean_volume:" in line:
            stats["mean_db"] = float(line.rsplit(":", 1)[1].split()[0])
        if "max_volume:" in line:
            stats["max_db"] = float(line.rsplit(":", 1)[1].split()[0])
    return stats


def scene_durations(tl, root=ROOT):
    """{(part, scene_no): detik} dari manifest narasi, {} bila dummy."""
    _audio = tl.get("audio") or {}
    _langs = _audio.get("languages") or {}
    _code = _audio.get("default_language") or next(iter(_langs), None)
    _spec = _langs.get(_code) or {}
    manifest_rel = (_spec.get("narration_manifest")
                    or _audio.get("narration_manifest")
                    or (f"assets/languages/{_code}/manifest.json"
                        if _code else None))
    if manifest_rel and not (root / manifest_rel).is_file():
        for _old in (f"assets/narration-{_code}/manifest.json",
                     "assets/narration/manifest.json"):
            if (root / _old).is_file():
                manifest_rel = _old
                break
    if not manifest_rel or not (root / manifest_rel).is_file():
        return {}
    rows = json.loads((root / manifest_rel).read_text())
    out = {}
    for part_key, part in tl["parts"].items():
        part_no = int(part_key.replace("part", ""))
        turns, cursor = {}, 1.0
        for row in sorted((r for r in rows if r.get("part") == part_no),
                          key=lambda r: r["n"]):
            turns[row["n"]] = (cursor, cursor + float(row["duration"]))
            cursor += float(row["duration"]) + float(
                row.get("pause_after", 0.3))
        scenes = part["scenes"]
        for i, scene in enumerate(scenes):
            start = 0.0 if i == 0 else turns[scene["turns"][0]][0]
            end = (turns[scenes[i + 1]["turns"][0]][0]
                   if i + 1 < len(scenes) else cursor + 1.0)
            out[(part_key, i + 1)] = end - start
    return out


def qc_check(root=ROOT, audio_deep=False, require_manifest=True):
    errors, warnings = [], []
    tl = load_timeline(root)
    print(f"OK   schema timeline {tl['schema']} renderer "
          f"{RENDERER_VERSION}")
    refs = asset_refs(tl, root)
    manifest_rel = (tl.get("assets") or {}).get(
        "manifest", "asset-manifest.json")
    manifest_path = root / manifest_rel
    manifest = None
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text())
        if manifest.get("schema") != MANIFEST_SCHEMA:
            errors.append(f"{manifest_rel}: schema manifest salah")
        if manifest.get("timeline_sha256") != sha256_file(
                root / "timeline.json"):
            warnings.append(
                f"{manifest_rel}: timeline berubah sesudah manifest "
                f"dibuat; jalankan python3 -m app.controller.qc manifest")
        by_path = {a["path"]: a for a in manifest.get("assets", [])}
        for ref in refs:
            item = by_path.get(ref["path"])
            path = root / ref["path"]
            if item is None:
                errors.append(f"manifest tidak memuat {ref['path']}")
                continue
            if not path.is_file():
                errors.append(f"aset hilang {ref['path']} "
                              f"(dirujuk {ref['refs']})")
                continue
            if item.get("size") != path.stat().st_size:
                errors.append(f"{ref['path']}: ukuran berubah "
                              f"{item.get('size')} -> {path.stat().st_size}")
            elif item.get("sha256") != sha256_file(path):
                errors.append(f"{ref['path']}: sha256 tidak cocok manifest")
    elif require_manifest:
        errors.append(f"{manifest_rel} belum ada; jalankan "
                      f"python3 -m app.controller.qc manifest")
    # --- lint aset gambar ---
    for ref in refs:
        path = root / ref["path"]
        if not path.is_file():
            if manifest is None:
                errors.append(f"aset hilang {ref['path']}")
            continue
        if ref["kind"] in IMAGE_KINDS or path.suffix.lower() == ".png":
            try:
                info = image_info(path)
            except Exception as e:
                errors.append(f"PNG korup {ref['path']}: {e}")
                continue
            dims = (info["width"], info["height"])
            if ref["kind"] == "background" and dims not in STD_BG:
                warnings.append(
                    f"{ref['path']}: background {dims[0]}x{dims[1]} "
                    f"bukan standar 5760x1080/1920x3240")
            if ref["kind"] == "terrain":
                if dims not in STD_TERRAIN:
                    warnings.append(
                        f"{ref['path']}: terrain {dims[0]}x{dims[1]} "
                        f"bukan standar 3840x1152/1984x2160")
                if "alpha_min" not in info:
                    errors.append(f"{ref['path']}: terrain tanpa alpha")
                elif info["alpha_min"] > 8:
                    warnings.append(
                        f"{ref['path']}: terrain hampir tidak punya "
                        f"area transparan (alpha_min={info['alpha_min']})")
            if ref["kind"] in ("sprite", "sky", "celestial"):
                if "alpha_min" not in info:
                    errors.append(f"{ref['path']}: {ref['kind']} tanpa alpha")
                elif info["alpha_max"] < 200:
                    warnings.append(
                        f"{ref['path']}: alpha maksimum rendah "
                        f"({info['alpha_max']})")
            if ref["kind"] == "sprite" and "alpha_bbox" in info:
                bb = info["alpha_bbox"]
                if bb[0] <= 0 or bb[2] >= info["width"] or bb[1] <= 0:
                    warnings.append(
                        f"{ref['path']}: alpha menyentuh tepi "
                        f"kiri/kanan/atas bbox={bb} (cek sprite kepotong)")
    # --- lint scene: layout, kosong, slide ---
    durations = scene_durations(tl, root)
    try:
        from ..service.layout import (layout_sprites,
                                      sprite_capacity_error)
        from ..repository.timeline import sprite_entry
        have_renderer = True
    except Exception:
        have_renderer = False
    for part_key, part in tl["parts"].items():
        for si, scene in enumerate(part["scenes"], 1):
            label = f"{part_key} scene {si} ({scene['label']})"
            dur = durations.get((part_key, si))
            if dur and not scene.get("sprites") and dur > 20 \
                    and not scene.get("illustration"):
                warnings.append(
                    f"{label}: background kosong {dur:.0f}dtk tanpa sprite")
            # --- lint time_of_day (Arthur, 2026-12-25) ---
            env = scene.get("environment") or {}
            if isinstance(env, dict) and env.get("indoor") is False:
                preset = (tl.get("sky_presets") or {}).get(
                    env.get("grade_preset") or env.get("sky_preset")
                    or env.get("name"), {})
                tod = env.get("time_of_day") or preset.get("time_of_day")
                if not env.get("time_of_day"):
                    warnings.append(
                        f"{label}: outdoor tanpa environment.time_of_day "
                        f"(morning/day/afternoon/night)")
                grade = env.get("grade") or preset.get("grade") or ""
                m = re.search(r"brightness=(-?[0-9.]+)", grade)
                bright = float(m.group(1)) if m else 0.0
                if tod == "day" and bright > 0.08:
                    warnings.append(
                        f"{label}: siang grade brightness={bright:.2f} "
                        f"> 0.08, rawan silau (ceiling renderer 0.08)")
                if tod == "day" and bright < 0.0:
                    warnings.append(
                        f"{label}: siang grade brightness={bright:.2f} "
                        f"< 0, rawan terlihat seperti sore/gelap")
                if tod == "afternoon" and bright > 0.10:
                    warnings.append(
                        f"{label}: sore grade brightness={bright:.2f} "
                        f"> 0.10, rawan seterang siang")
                bodies = scene.get("celestial_bodies") or preset.get(
                    "celestial_bodies") or []
                for body in bodies:
                    fn = body.get("file", "") if isinstance(body, dict) \
                        else str(body)
                    if "sun" in fn and tod == "night":
                        warnings.append(
                            f"{label}: matahari {fn} dengan "
                            f"time_of_day=night")
                    if "moon" in fn and tod in ("morning", "day",
                                                 "afternoon"):
                        warnings.append(
                            f"{label}: bulan {fn} dengan "
                            f"time_of_day={tod}")
            if dur and dur > 62 and not scene.get("slide_mode") \
                    and not (scene.get("slide") or {}).get("mode"):
                warnings.append(
                    f"{label}: durasi {dur:.0f}dtk > leg slide ~60dtk, "
                    f"slide_mode kosong (default pingpong config)")
            if have_renderer and scene.get("sprites"):
                n = len(scene["sprites"])
                height = {1: 740, 2: 700, 3: 680, 4: 640}.get(n, 640)
                chars = [sprite_entry(
                    s, height,
                    character_dir=(tl.get("assets") or {}).get(
                        "character_dir", "assets/characters"))
                    for s in scene["sprites"]]
                cap = sprite_capacity_error(chars)
                if cap:
                    errors.append(f"{label}: {cap}")
                layout_sprites(
                    chars, 1920, close_pairs=tl.get("sprite_close_pairs"),
                    scene_close=bool(scene.get("sprite_close")))
                for char in chars:
                    left = char["cx"] - char["width"] / 2
                    right = char["cx"] + char["width"] / 2
                    if left < 40 or right > 1880:
                        errors.append(
                            f"{label}: sprite {char['file']} keluar "
                            f"frame layout x={left:.0f}..{right:.0f}")
    # --- subtitle/manifest narasi semua bahasa ---
    _audio = tl.get("audio") or {}
    _manifests = {}
    for _code, _spec in (_audio.get("languages") or {}).items():
        _spec = _spec if isinstance(_spec, dict) else {}
        _rel = _spec.get("narration_manifest") or (
            f"{_spec['dir']}/manifest.json" if _spec.get("dir")
            else f"assets/languages/{_code}/manifest.json")
        if not (root / _rel).is_file():
            for _old in (f"assets/narration-{_code}/manifest.json",
                         "assets/narration/manifest.json"
                         if _code == "en" else ""):
                if _old and (root / _old).is_file():
                    _rel = _old
                    break
        _manifests[_code] = _rel
    if not _manifests and _audio.get("narration_manifest"):
        _manifests[_audio.get("default_language") or "default"] = \
            _audio["narration_manifest"]
    _rows_by_lang = {}
    for _code, manifest_rel in sorted(_manifests.items()):
      if manifest_rel and (root / manifest_rel).is_file():
        rows = json.loads((root / manifest_rel).read_text())
        _rows_by_lang[_code] = rows
        for part_key, part in tl["parts"].items():
            part_no = int(part_key.replace("part", ""))
            part_rows = sorted(
                (r for r in rows if r.get("part") == part_no),
                key=lambda r: r["n"])
            expected = part["scenes"][-1]["turns"][1]
            if len(part_rows) != expected or \
                    [r["n"] for r in part_rows] != list(range(1, expected + 1)):
                errors.append(
                    f"{part_key}: manifest narasi {len(part_rows)} turn, "
                    f"timeline butuh 1..{expected} tepat sekali")
            cursor = 1.0
            for row in part_rows:
                if float(row.get("duration") or 0) <= 0:
                    errors.append(f"{part_key} turn {row['n']}: durasi <= 0")
                if float(row.get("pause_after", 0.3)) < 0:
                    errors.append(
                        f"{part_key} turn {row['n']}: pause_after negatif "
                        f"(subtitle overlap)")
                if not str(row.get("text") or "").strip():
                    warnings.append(
                        f"{part_key} turn {row['n']}: teks subtitle kosong")
                cursor += float(row.get("duration") or 0) + float(
                    row.get("pause_after", 0.3))
    if len(_rows_by_lang) > 1:
        _codes = sorted(_rows_by_lang)
        _base = {(r.get("part"), r.get("n")): r
                 for r in _rows_by_lang[_codes[0]]}
        for _code in _codes[1:]:
            _diffs, _missing = [], 0
            for r in _rows_by_lang[_code]:
                b = _base.get((r.get("part"), r.get("n")))
                if b is None:
                    _missing += 1
                else:
                    _diffs.append(abs(float(r.get("duration") or 0)
                                      - float(b.get("duration") or 0)))
            if _missing:
                errors.append(
                    f"timing bahasa {_code}: {_missing} turn tidak ada "
                    f"padanan di {_codes[0]}")
            _over = [d for d in _diffs if d > 0.03]
            if _over:
                warnings.append(
                    f"timing bahasa {_code} vs {_codes[0]}: "
                    f"{len(_over)}/{len(_diffs)} turn beda >0,03 dtk "
                    f"(maks {max(_over):.3f} dtk) — atempo EN di-clamp "
                    f"wajar; render merge per bahasa sinkron dari "
                    f"manifest bahasa itu, mode all (satu timing video "
                    f"untuk dua stem) tidak dijamin sinkron")
    # --- audio clipping/silence terukur ---
    audio_refs = [r for r in refs if r["kind"] in
                  ("music", "sfx") or (audio_deep and r["kind"] == "narration")]
    for ref in audio_refs:
        path = root / ref["path"]
        if not path.is_file():
            continue
        stats = _volume_stats(path)
        if stats.get("max_db", -99) >= -0.1:
            warnings.append(
                f"{ref['path']}: max_volume {stats['max_db']} dB "
                f"(potensi clipping)")
        if stats.get("mean_db", 0) < -60:
            warnings.append(
                f"{ref['path']}: mean_volume {stats['mean_db']} dB "
                f"(nyaris silence)")
    for warning in warnings:
        print(f"PERINGATAN {warning}")
    for error in errors:
        print(f"GAGAL {error}", file=sys.stderr)
    print(f"QC: {len(refs)} aset dirujuk, {len(errors)} gagal, "
          f"{len(warnings)} peringatan")
    return 1 if errors else 0


_SMALL_CACHE = {}


def _open_small(path, max_w=1920):
    """Buka gambar versi kecil ter-cache untuk contact sheet cepat."""
    from PIL import Image
    key = str(path)
    if key not in _SMALL_CACHE:
        with Image.open(path) as im:
            im = im.convert("RGBA")
            if im.width > max_w:
                im = im.resize((max_w, int(im.height * max_w / im.width)))
            _SMALL_CACHE[key] = im
    return _SMALL_CACHE[key].copy()


def _apply_grade(im, grade):
    """Aproksimasi PIL untuk grade ffmpeg eq/colorbalance contact.

    Hanya untuk contact sheet: brightness/gamma/contrast/saturation
    eq + geser kanal colorbalance rs/gs/bs.  Alpha dipertahankan.
    """
    if not grade:
        return im
    import numpy as np
    rgba = im.mode == "RGBA"
    alpha = im.getchannel("A") if rgba else None
    arr = np.asarray(im.convert("RGB"), dtype=np.float32) / 255.0
    params = dict(re.findall(r"(brightness|gamma|contrast|saturation)"
                             r"=(-?[0-9.]+)", grade))
    gamma = float(params.get("gamma", 1.0))
    if gamma != 1.0:
        arr = np.power(np.clip(arr, 0, 1), 1.0 / gamma)
    contrast = float(params.get("contrast", 1.0))
    if contrast != 1.0:
        arr = (arr - 0.5) * contrast + 0.5
    arr = arr + float(params.get("brightness", 0.0))
    sat = float(params.get("saturation", 1.0))
    if sat != 1.0:
        gray = arr.mean(axis=2, keepdims=True)
        arr = gray + (arr - gray) * sat
    for i, key in enumerate(("rs", "gs", "bs")):
        m = re.search(rf"\b{key}=(-?[0-9.]+)", grade)
        if m:
            arr[:, :, i] += float(m.group(1)) * 0.5
    from PIL import Image
    out = Image.fromarray(
        (np.clip(arr, 0, 1) * 255).astype("uint8"), "RGB")
    if rgba:
        out = out.convert("RGBA")
        out.putalpha(alpha)
    return out


def _scale_alpha(im, opacity):
    if opacity is None or float(opacity) >= 0.999:
        return im
    alpha = im.getchannel("A").point(
        lambda a: int(a * float(opacity)))
    im = im.copy()
    im.putalpha(alpha)
    return im


def _composite_scene(tl, scene, phase, width=480, root=ROOT):
    from PIL import Image, ImageDraw
    height = int(width * 9 / 16)
    canvas = Image.new("RGB", (width, height), (40, 50, 80))
    preset = {}
    env = scene.get("environment") or {}
    if isinstance(env, dict) and env.get("sky_preset"):
        preset = (tl.get("sky_presets") or {}).get(env["sky_preset"], {})
    sky = dict(preset.get("sky") or {})
    sky.update(scene.get("sky") or {})
    bodies = scene.get("celestial_bodies")
    if bodies is None:
        bodies = preset.get("celestial_bodies") or []
    env = scene.get("environment") or {}
    if isinstance(env, dict) and env.get("grade_preset"):
        preset = (tl.get("sky_presets") or {}).get(
            env["grade_preset"], preset)
        sky = dict(preset.get("sky") or {})
        sky.update(scene.get("sky") or {})
        bodies = scene.get("celestial_bodies")
        if bodies is None:
            bodies = preset.get("celestial_bodies") or []
    grade = (env.get("grade") if isinstance(env, dict) else None) \
        or preset.get("grade")
    sprite_grade = (env.get("sprite_grade")
                    if isinstance(env, dict) else None) \
        or preset.get("sprite_grade")
    if sky.get("base_top") and sky.get("base_bottom"):
        top, bot = sky["base_top"], sky["base_bottom"]
        for y in range(height):
            t = y / max(1, height - 1)
            color = tuple(int(top[i] * (1 - t) + bot[i] * t)
                          for i in range(3))
            ImageDraw.Draw(canvas).line([(0, y), (width, y)],
                                        fill=color)
    # sky layers + celestial di belakang background
    for layer in sky.get("layers") or []:
        fn = layer.get("file") if isinstance(layer, dict) else layer
        path = root / resolve_ref(tl, "sky", fn)
        if path.is_file():
            if True:
                im = _open_small(path)
                scale = max(width / im.width, height * 1.5 / im.height)
                im = im.resize((int(im.width * scale),
                                int(im.height * scale)))
                x = int((width - im.width) * phase)
                im = _scale_alpha(_apply_grade(
                    im, preset.get("sky_grade")),
                    layer.get("opacity", 1.0)
                    if isinstance(layer, dict) else 1.0)
                canvas.paste(im, (x, -int(height * 0.12)), im)
    for body in bodies:
        if isinstance(body, str):
            body = {"file": body}
        path = root / resolve_ref(tl, "celestial", body["file"])
        if path.is_file():
            if True:
                im = _open_small(path)
                size = int(body.get("size", 320) / 1920 * width)
                im = im.resize((max(8, size), max(8, size)))
                im = _scale_alpha(_apply_grade(
                    im, preset.get("celestial_grade")),
                    body.get("opacity", 1.0))
                canvas.paste(
                    im, (int(body.get("cx", .72) * width - size / 2),
                         int(body.get("cy", .27) * height - size / 2)), im)
    kind = "illustration" if scene.get("illustration") else "background"
    bg_path = root / resolve_ref(tl, kind, scene["background"])
    if bg_path.is_file():
        if True:
            im = _open_small(bg_path)
            scale = max(width / im.width, height / im.height)
            # background standar 3 frame: crop jendela 1 frame di fase
            if im.width >= im.height * 3:
                frame_w = im.width // 3
                x = int((im.width - frame_w) * phase)
                im = im.crop((x, 0, x + frame_w, im.height))
                scale = max(width / im.width, height / im.height)
            elif im.height >= im.width * 1.5:
                frame_h = im.height // 3
                y = int((im.height - frame_h) * phase)
                im = im.crop((0, y, im.width, y + frame_h))
                scale = max(width / im.width, height / im.height)
            im = im.resize((int(im.width * scale), int(im.height * scale)))
            im = _apply_grade(im, grade)
            if sky.get("layers") and im.mode == "RGBA":
                # sky-fade renderer: atas latar meluruh supaya
                # awan/matahari/bulan di belakang terlihat
                fade = int((700 if bodies else 380) * height / 1080)
                alpha = im.getchannel("A")
                px = alpha.load()
                for y in range(min(fade, im.height)):
                    a = int(255 * y / max(1, fade))
                    for x in range(im.width):
                        if px[x, y] > a:
                            px[x, y] = a
                im.putalpha(alpha)
            canvas.paste(im, ((width - im.width) // 2,
                              (height - im.height) // 2), im)
    if scene.get("terrain"):
        path = root / resolve_ref(tl, "terrain", scene["terrain"])
        if path.is_file():
            if True:
                im = _open_small(path)
                if im.width > im.height:
                    frame_w = im.width // 2
                    x = int((im.width - frame_w) * phase)
                    im = im.crop((x, 0, x + frame_w, im.height))
                else:
                    frame_h = im.height // 2
                    y = int((im.height - frame_h) * phase)
                    im = im.crop((0, y, im.width, y + frame_h))
                im = _apply_grade(im.resize((width, height)), grade)
                canvas.paste(im, (0, 0), im)
    sprites = scene.get("sprites") or []
    if sprites:
        try:
            from ..service.layout import layout_sprites
            from ..repository.timeline import sprite_entry
            n = len(sprites)
            base_h = {1: 740, 2: 700, 3: 680, 4: 640}.get(n, 640)
            chars = [sprite_entry(s, base_h) for s in sprites]
            layout_sprites(chars, 1920,
                           close_pairs=tl.get("sprite_close_pairs"))
        except Exception:
            chars = []
        for char in chars:
            path = root / char["file"]
            if not path.is_file():
                continue
            if True:
                im = _open_small(path, 720)
                bb = im.getchannel("A").getbbox()
                if bb:
                    im = im.crop(bb)
                target_h = int(char["height"] / 1080 * height)
                target_w = max(4, int(im.width * target_h / im.height))
                im = im.resize((target_w, target_h))
                cx = int(char["cx"] / 1920 * width)
                im = _apply_grade(im, sprite_grade)
                canvas.paste(im, (cx - target_w // 2,
                                  (height - target_h) // 2), im)
    return canvas


def contact_sheet(root=ROOT, out=None, part=None, all_scenes=False,
                  width=480):
    from PIL import Image, ImageDraw
    tl = load_timeline(root)
    cells = []  # (label, scene, phase)
    for part_key, part_data in tl["parts"].items():
        if part and part_key != part:
            continue
        scenes = part_data["scenes"]
        if all_scenes:
            chosen = list(range(1, len(scenes) + 1))
        else:
            chosen = []
            for ctx in part_data["contexts"]:
                a, b = ctx["scenes"]
                for n in (a, (a + b) // 2, b):
                    if n not in chosen:
                        chosen.append(n)
        for n in chosen:
            for phase, name in ((0.0, "awal"), (0.5, "tengah"),
                                (1.0, "akhir")):
                cells.append((f"{part_key} S{n} {name}: "
                              f"{scenes[n - 1]['label'][:42]}",
                              scenes[n - 1], phase))
    cell_h = int(width * 9 / 16) + 22
    cols = 3
    rows = (len(cells) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * width, rows * cell_h), (20, 20, 20))
    draw = ImageDraw.Draw(sheet)
    for i, (label, scene, phase) in enumerate(cells):
        img = _composite_scene(tl, scene, phase, width, root)
        x, y = (i % cols) * width, (i // cols) * cell_h
        sheet.paste(img, (x, y + 22))
        draw.text((x + 6, y + 5), label, fill=(255, 230, 160))
    out = Path(out) if out else root / "work" / "qc" / "contact.jpg"
    if not out.is_absolute():
        out = root / out
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=86)
    print(f"contact sheet: {out} ({len(cells)} frame, "
          f"{sheet.width}x{sheet.height})")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    manifest = sub.add_parser("manifest")
    manifest.add_argument("--project", default=None)
    check = sub.add_parser("check")
    check.add_argument("--project", default=None)
    check.add_argument("--audio-deep", action="store_true")
    check.add_argument("--no-manifest", action="store_true")
    contact = sub.add_parser("contact")
    contact.add_argument("--project", default=None)
    contact.add_argument("--out", default="")
    contact.add_argument("--part", default="")
    contact.add_argument("--all-scenes", action="store_true")
    contact.add_argument("--width", type=int, default=480)
    args = ap.parse_args()
    project = (Path(args.project).expanduser().resolve()
               if getattr(args, "project", None) else ROOT)
    if args.cmd == "manifest":
        write_manifest(project)
        return 0
    if args.cmd == "check":
        return qc_check(project, audio_deep=args.audio_deep,
                        require_manifest=not args.no_manifest)
    contact_sheet(project, out=args.out or None, part=args.part or None,
                  all_scenes=args.all_scenes, width=args.width)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
