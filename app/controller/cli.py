"""Antarmuka command-line renderer.

Lapisan v0.10 (mirip MVC): kode dipindah apa adanya,
perilaku dan output tidak diubah. Peta folder: ARCHITECTURE.md.
"""
import argparse, hashlib, json, math, os, re, shutil, subprocess, sys, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from ..model.state import set_project_root
from ..repository.timeline_schema import validate_timeline
from ..repository.config import RENDER_MODES, _cfg_get, load_render_config
from ..repository.timeline import context_durations, is_valid_language, manifest_rel_for, normalize_contexts, normalize_language, parse_scene_selection, preflight_env, preflight_manifest, timeline_languages, timeline_uses_webm
from ..util.process import probe_dur, run
from ..service.facade import Renderer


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
    ap.add_argument("--project", default=None,
                    help="folder project group (asset + timeline.json saja); "
                         "default folder code ini (project lama menyatu)")
    ap.add_argument("--timeline", default=None,
                    help="timeline relatif thd --project "
                         "(default timeline.json; portrait: "
                         "timeline-portrait.json bila ada)")
    ap.add_argument("--aspect", choices=["landscape", "portrait"],
                    default="landscape",
                    help="landscape 16:9 (default) atau portrait "
                         "Shorts 9:16 1080x1920, sprite diagonal, "
                         "latar utuh crop portrait slide kanan-kiri")
    ap.add_argument("--seconds", type=float, default=0,
                    help="batasi durasi (preview default 50)")
    ap.add_argument("--start", type=float, default=0,
                    help="mulai dari detik ini di part (preview potongan representatif)")
    ap.add_argument("--config", default=None,
                    help="file config render (default <project>/config.json "
                         "bila ada, selain itu config.json folder code)")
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
    ap.add_argument("--language", type=normalize_language, default=None,
                    help="kode bahasa dari timeline audio.languages "
                         "(id, en, en-gb, fr, ...; default timeline)")
    ap.add_argument("--render-mode", choices=list(RENDER_MODES),
                    default=None,
                    help="narrator|subtitle|audio|video|merge|all|merge-all "
                         "(default config.render_mode / merge)")
    ap.add_argument("--audio-format", choices=["wav", "m4a"],
                    default=None,
                    help="format output audio final wav|m4a "
                         "(default config audio.output_format / m4a)")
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
    ap.add_argument("--donation-only", action="store_true",
                    help="render HANYA potongan thanks donasi terpisah "
                         "(screenshot assets/donation atau "
                         "--donation-image), tanpa render video utama; "
                         "parameter persis final utama untuk gabung "
                         "ffmpeg -c copy")
    ap.add_argument("--donation-image", default=None,
                    help="screenshot donasi eksplisit (relatif project); "
                         "default semua gambar assets/donation/")
    ap.add_argument("--donation-narration", default=None,
                    help="file audio narasi terima kasih opsional "
                         "untuk potongan thanks")
    ap.add_argument("--donation-append", action="store_true",
                    default=None,
                    help="gabung potongan thanks ke video utama "
                         "stream-copy sesudah render (file baru "
                         "*-with-donation.mp4)")
    ap.add_argument("--bgm-dynamic", action="store_true",
                    default=None,
                    help="nyalakan BGM dinamis per mood scene "
                         "(config bgm.tracks); default ikut "
                         "config bgm.enabled (mati)")
    ap.add_argument("--no-bgm-dynamic", action="store_true",
                    help="matikan BGM dinamis, musik tunggal "
                         "timeline (Rites) seperti lama")
    ap.add_argument("--no-donation", action="store_true",
                    help="matikan potongan thanks walau screenshot ada")
    a = ap.parse_args()
    if a.language is not None and not is_valid_language(a.language):
        ap.error(f"--language tidak valid: {a.language!r}")
    project_root = set_project_root(a.project)
    if a.donation_only:
        # Potongan thanks saja: tidak butuh manifest narasi/part,
        # cukup config generik + musik timeline bila ada.
        from ..service import donation as don_mod
        cfg = load_render_config(a.config, project_root)
        tl = {}
        _tl = project_root / (a.timeline or "timeline.json")
        if _tl.is_file():
            try:
                tl = json.loads(_tl.read_text())
            except Exception:
                tl = {}
        audio_tl = tl.get("audio") or {}
        images = don_mod.find_donation_images(
            project_root, cfg, explicit=a.donation_image)
        if not images:
            dcfg = don_mod.donation_config(cfg)
            print("donasi: tidak ada screenshot di "
                  f"{dcfg.get('dir') or 'assets/donation'}; "
                  "tidak ada potongan thanks dibuat, video utama "
                  "apa adanya")
            return
        out = Path(a.out).expanduser() if a.out else (
            project_root / str(_cfg_get(cfg, "output_dir",
                                        default="output"))
            / "thanks-donation-1920x1080.mp4")
        if not out.is_absolute():
            out = project_root / out
        par = don_mod.encode_params(
            cfg, width=a.width or None, height=a.height or None)
        if not a.out:
            out = out.with_name(
                f"thanks-donation-{par['width']}x{par['height']}.mp4")
        don_mod.render_thanks_segment(
            project_root, cfg, out, images,
            music_file=audio_tl.get("music_file"),
            music_volume=audio_tl.get("music_gain"),
            narration_file=a.donation_narration,
            width=a.width or None, height=a.height or None)
        print("gabung ke video utama tanpa render ulang:\n"
              "  printf \"file 'video-utama.mp4'\\n"
              f"file '{out.name}'\\n\" > gabung.txt\n"
              "  ffmpeg -f concat -safe 0 -i gabung.txt -c copy "
              "-movflags +faststart hasil.mp4")
        return
    # Timeline sederhana timeline.json adalah input renderer dinamis
    # (Arthur 2026-12-23/24); nama lama hanya fallback bila ada.
    if a.timeline:
        timeline = a.timeline
    elif a.aspect == "portrait" and (
            project_root / "timeline-portrait.json").exists():
        timeline = "timeline-portrait.json"
    elif a.mode == "proof":
        timeline = "timeline.example.json"
    elif (project_root / "timeline.json").exists():
        timeline = "timeline.json"
    elif a.mode in ("production", "draft"):
        timeline = f"timeline-{a.part}.json"
    else:
        timeline = "timeline-preview.json"
    # --- Hierarki Part > Context > Scene: grouping Context data
    # cerita di timeline.json parts.<part>.contexts; nomor Context
    # mulai lagi tiap Part, render ./render.sh context part1 1. ---
    cfg_peek = load_render_config(a.config, project_root)
    tl_peek = {}
    _tlp = Path(timeline) if os.path.isabs(timeline) else project_root / timeline
    if _tlp.exists():
        try:
            tl_peek = json.loads(_tlp.read_text())
        except Exception:
            tl_peek = {}
    if tl_peek.get("schema") == "story-2":
        validate_timeline(tl_peek)
    if a.part not in (tl_peek.get("parts") or {}) and not a.context:
        raise SystemExit(
            f"part {a.part} tidak ada di timeline; "
            f"tersedia {sorted(tl_peek.get('parts') or {})}")
    # Pre-flight: tool eksternal + manifest narasi diperiksa SEBELUM
    # render panjang, supaya tidak gigih 2 jam lalu gagal di akhir.
    if not (a.list_scenes or a.list_contexts):
        preflight_env(need_vp9=timeline_uses_webm(tl_peek))
    context_list = normalize_contexts(tl_peek)
    _declared_peek = ([c for c, _ in timeline_languages(tl_peek)]
                      if tl_peek else [])
    _lang_peek = normalize_language(
        a.language or cfg_peek.get("language")
        or (tl_peek.get("audio") or {}).get("default_language") or "")
    if _lang_peek not in _declared_peek:
        _lang_peek = _declared_peek[0] if _declared_peek else _lang_peek
    _manifest = (project_root / manifest_rel_for(
        tl_peek, _lang_peek, project_root)) if tl_peek else project_root
    if _manifest.exists():
        context_durations(context_list, tl_peek,
                          json.loads(_manifest.read_text()))
    if not (a.list_scenes or a.list_contexts) and tl_peek:
        _mode_peek = str(a.render_mode or cfg_peek.get("render_mode")
                         or "merge").lower()
        _need_langs = (_declared_peek if _mode_peek == "all"
                       else [_lang_peek])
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
                 language=a.language, render_mode=a.render_mode,
                 project=a.project, audio_format=a.audio_format,
                 aspect=a.aspect,
                 donation=False if a.no_donation else None,
                 donation_image=a.donation_image,
                 donation_narration=a.donation_narration,
                 donation_append=a.donation_append,
                 bgm_opt=(False if a.no_bgm_dynamic else
                          True if a.bgm_dynamic else None))
    if a.segment:
        lo, _, hi = a.segment.partition("-")
        for gi in range(int(lo) - 1, int(hi or lo)):
            r.render_merge_ready_segment(gi)
    elif a.merge_segments:
        r.merge_segments(out=a.out or None)
    elif r.render_mode in ("narrator", "subtitle", "audio"):
        r.run_audio_or_subtitle_only()
    else:
        r.run_all()


if __name__ == "__main__":
    main()
