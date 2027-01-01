#!/usr/bin/env python3
"""Potongan thanks donasi Saweria (Arthur, 2026-12-31).

Screenshot donasi ditaruh Arthur di folder project
``assets/donation/`` (atau ditunjuk eksplisit lewat config
``donation.image`` / CLI ``--donation-image``). Tanpa gambar =
render normal apa adanya, tidak ada potongan thanks dibuat.

Potongan thanks dirender TERPISAH dengan parameter encode persis
video utama final (1920x1080, 30fps, H.264 CRF final config,
yuv420p, GOP 250, keyframe frame 0, video_track_timescale 30000,
AAC bitrate config 48kHz stereo) supaya Arthur bisa menggabung
sendiri tanpa render ulang:

    printf "file 'video-utama.mp4'\\nfile 'thanks-donation.mp4'\\n" > gabung.txt
    ffmpeg -f concat -safe 0 -i gabung.txt -c copy -movflags +faststart hasil.mp4

Config ``donation.append=true`` menggabungkan otomatis dengan cara
yang sama (stream-copy, video utama tidak di-encode ulang, hasil
file baru ``*-with-donation.mp4``). Default append=false: potongan
thanks saja yang dibuat, keputusan gabung tetap di Arthur.

Narasi terima kasih OPSIONAL (Arthur belum memutuskan): isi
``donation.narration_file`` (file audio TTS di project) +
``donation.narration_text`` untuk subtitle terpisah potongan ini.
Tanpa narasi: kartu screenshot + musik lanjut saja.
"""
import json
import math
import subprocess
from pathlib import Path

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
# Sama dengan NARR_CHAIN render_v5 (anti sibilance Rushing Jetty);
# disalin di sini supaya modul ini tidak impor melingkar.
NARR_CHAIN = ("deesser=i=0.6:m=0.6:f=0.5,"
              "highshelf=f=6500:g=-3.5,lowpass=f=10000")
SAFETY_LIMITER = ("alimiter=limit=0.89:attack=40:release=400:"
                  "level=false:latency=true")

DONATION_DEFAULTS = {
    "enabled": True,
    "append": False,
    "dir": "assets/donation",
    "image": None,
    "duration_seconds": 8.0,
    "title": "Thanks for supporting us",
    "subtitle": "Terima kasih atas dukungannya",
    "music_file": None,        # None = musik timeline (Rites)
    "music_volume": None,      # None = gain musik timeline/config SFX
    "music_start_seconds": 0.0,
    "narration_file": None,
    "narration_text": None,
    "fade_seconds": 0.8,
}


def donation_config(cfg):
    """Config donation efektif: default code ditimpa config.json."""
    out = dict(DONATION_DEFAULTS)
    section = (cfg or {}).get("donation") or {}
    if isinstance(section, dict):
        out.update({k: v for k, v in section.items() if v is not None
                    or k in ("image", "music_file", "music_volume",
                             "narration_file", "narration_text")})
    return out


def _project_path(project_root, value):
    p = Path(str(value)).expanduser()
    return p if p.is_absolute() else Path(project_root) / p


def find_donation_images(project_root, cfg, explicit=None):
    """Screenshot donasi: eksplisit CLI/config menang; selain itu
    semua gambar di folder donation.dir (urut nama, maks 6 kartu).
    Tidak ada gambar -> [] (render normal apa adanya)."""
    dcfg = donation_config(cfg)
    wanted = explicit or dcfg.get("image")
    if wanted:
        # Kunci pendek asset mapping donation (assets.json)
        # diekspansi; path lengkap lama tetap jalan.
        try:
            from ..repository.asset_map import load_asset_map, resolve_value
            _mapping = load_asset_map(project_root, cfg=cfg)
            if _mapping:
                if isinstance(wanted, str):
                    wanted = resolve_value(_mapping, "donation", wanted)
                elif isinstance(wanted, list):
                    wanted = [resolve_value(_mapping, "donation", w)
                              if isinstance(w, str) else w
                              for w in wanted]
        except SystemExit:
            raise
        except Exception:
            pass
    if wanted:
        if isinstance(wanted, str):
            wanted = [wanted]
        paths = [_project_path(project_root, w) for w in wanted]
        missing = [str(p) for p in paths if not p.is_file()]
        if missing:
            raise SystemExit(
                "screenshot donasi yang ditunjuk tidak ada: "
                + ", ".join(missing))
        return paths[:6]
    folder = _project_path(project_root, dcfg.get("dir")
                           or "assets/donation")
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir()
                  if p.is_file()
                  and p.suffix.lower() in IMAGE_SUFFIXES)[:6]


def _font(size, bold=True):
    from PIL import ImageFont
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold else
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
        if bold else
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
        if bold else "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/Library/Fonts/Arial Bold.ttf" if bold
        else "/Library/Fonts/Arial.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


def make_card_png(images, out, width=1920, height=1080,
                  title="Thanks for supporting us",
                  subtitle="Terima kasih atas dukungannya"):
    """Kartu thanks: latar hangat gelap (palet bumi/emas Phell,
    tidak dominan putih), judul emas, screenshot di kartu putih
    membulat dengan bayangan. Screenshot tidak dipotong isinya
    (contain), hanya diskala."""
    from PIL import Image, ImageDraw, ImageFilter
    width, height = int(width), int(height)
    k = width / 1920.0
    # Gradasi vertikal coklat gelap -> sepia hangat + vignette halus.
    top, bottom = (38, 27, 20), (74, 52, 34)
    grad = Image.new("RGB", (1, height))
    grad.putdata([tuple(int(top[i] + (bottom[i] - top[i])
                            * (y / max(1, height - 1)))
                        for i in range(3)) for y in range(height)])
    card = grad.resize((width, height))
    d = ImageDraw.Draw(card, "RGBA")
    # Lingkaran emas redup dekoratif di belakang kartu.
    cx, cy, r = width // 2, int(height * 0.56), int(430 * k)
    for rr, alpha in ((r, 26), (int(r * 0.78), 20)):
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr],
                  outline=(212, 175, 105, alpha), width=max(2, int(3 * k)))
    title_font = _font(max(20, int(74 * k)), bold=True)
    sub_font = _font(max(14, int(40 * k)), bold=False)
    tw = d.textlength(title, font=title_font)
    d.text(((width - tw) / 2, int(64 * k)), title,
           font=title_font, fill=(240, 205, 140))
    if subtitle:
        sw = d.textlength(subtitle, font=sub_font)
        d.text(((width - sw) / 2, int(158 * k)), subtitle,
               font=sub_font, fill=(232, 216, 190))
    # Area screenshot.
    area_x0, area_y0 = int(260 * k), int(238 * k)
    area_x1, area_y1 = width - int(260 * k), height - int(84 * k)
    n = max(1, len(images))
    cols = 1 if n == 1 else (2 if n <= 4 else 3)
    rows = math.ceil(n / cols)
    gap = int(28 * k)
    cell_w = (area_x1 - area_x0 - gap * (cols - 1)) // cols
    cell_h = (area_y1 - area_y0 - gap * (rows - 1)) // rows
    for i, path in enumerate(images):
        with Image.open(path) as src:
            shot = src.convert("RGB")
        # Contain di dalam sel dengan padding kartu putih.
        pad = int(18 * k)
        shot.thumbnail((cell_w - 2 * pad, cell_h - 2 * pad),
                       Image.LANCZOS)
        bx = area_x0 + (i % cols) * (cell_w + gap)
        by = area_y0 + (i // cols) * (cell_h + gap)
        bw, bh = shot.width + 2 * pad, shot.height + 2 * pad
        bx += (cell_w - bw) // 2
        by += (cell_h - bh) // 2
        shadow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        sd = ImageDraw.Draw(shadow)
        sd.rounded_rectangle(
            [bx + int(10 * k), by + int(16 * k),
             bx + bw + int(10 * k), by + bh + int(16 * k)],
            radius=int(26 * k), fill=(0, 0, 0, 150))
        card.paste(Image.alpha_composite(
            card.convert("RGBA"),
            shadow.filter(ImageFilter.GaussianBlur(max(2, int(14 * k))))
        ).convert("RGB"), (0, 0))
        d = ImageDraw.Draw(card, "RGBA")
        d.rounded_rectangle([bx, by, bx + bw, by + bh],
                            radius=int(26 * k), fill=(250, 246, 238),
                            outline=(212, 175, 105), width=max(2, int(3 * k)))
        card.paste(shot, (bx + pad, by + pad))
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    card.save(out)
    return out


def probe_streams(path):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type,codec_name,width,height,pix_fmt,"
         "r_frame_rate,sample_rate,channels,time_base",
         "-show_entries", "format=duration", "-of", "json", str(path)],
        capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"ffprobe gagal untuk {path}: {r.stderr[-500:]}")
    return json.loads(r.stdout)


def probe_duration(path):
    info = probe_streams(path)
    return float((info.get("format") or {}).get("duration") or 0.0)


def stream_params(path):
    """Parameter yang wajib sama agar concat -c copy sah."""
    info = probe_streams(path)
    out = {}
    for s in info.get("streams", []):
        if s.get("codec_type") == "video" and "video" not in out:
            out["video"] = {k: s.get(k) for k in
                            ("codec_name", "width", "height", "pix_fmt",
                             "r_frame_rate", "time_base")}
        if s.get("codec_type") == "audio" and "audio" not in out:
            out["audio"] = {k: s.get(k) for k in
                            ("codec_name", "sample_rate", "channels",
                             "time_base")}
    out["duration"] = float((info.get("format") or {}).get(
        "duration") or 0.0)
    return out


def _run(cmd, label):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"{label} gagal:\n{(r.stderr or '')[-2000:]}")
    return r


def encode_params(cfg, width=None, height=None, fps=None):
    """Parameter encode final video utama dari config generik."""
    cfg = cfg or {}
    res = cfg.get("resolution") or {}
    enc = cfg.get("encode") or {}
    aud = cfg.get("audio") or {}
    return {
        "width": int(width or res.get("width") or 1920),
        "height": int(height or res.get("height") or 1080),
        "fps": int(fps or cfg.get("fps") or 30),
        "crf": str(enc.get("final_crf", 33)),
        "preset": str(enc.get("final_preset", "fast")),
        "audio_bitrate": str(aud.get("bitrate", "192k")),
        "sample_rate": int(aud.get("sample_rate", 48000)),
        "loudness_lufs": float(aud.get("loudness_lufs", -16)),
        "true_peak_db": float(aud.get("true_peak_db", -1)),
    }


def write_thanks_subtitles(text, duration, stem):
    """Subtitle terpisah potongan thanks (SRT+ASS), timing mulai 0
    di awal potongan. Kalimat dibagi proporsional panjang kata."""
    import re
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip())
                 if s.strip()] or [text.strip()]
    lead = 0.8
    span = max(1.0, duration - lead - 0.6)
    total_words = sum(len(s.split()) for s in sentences) or 1
    cues, cursor = [], lead
    for s in sentences:
        d = span * len(s.split()) / total_words
        cues.append((cursor, min(duration - 0.2, cursor + d), s))
        cursor += d

    def srt_t(v):
        ms = int(round(v * 1000))
        return (f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:"
                f"{ms // 1000 % 60:02d},{ms % 1000:03d}")

    def ass_t(v):
        cs = int(round(v * 100))
        return (f"{cs // 360000}:{cs // 6000 % 60:02d}:"
                f"{cs // 100 % 60:02d}.{cs % 100:02d}")

    stem = Path(stem)
    srt = stem.with_suffix(".srt")
    srt.write_text("".join(
        f"{i}\n{srt_t(a)} --> {srt_t(b)}\n{t}\n\n"
        for i, (a, b, t) in enumerate(cues, 1)), encoding="utf-8")
    ass = stem.with_suffix(".ass")
    ass.write_text(
        "[Script Info]\nTitle: Thanks donasi\nScriptType: v4.00+\n"
        "PlayResX: 1920\nPlayResY: 1080\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, "
        "SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, "
        "MarginV, Encoding\n"
        "Style: Default,Arial,46,&H00FFFFFF,&H000000FF,&H00000000,"
        "&H64000000,0,0,0,0,100,100,0,0,1,2,1,2,60,60,54,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text\n"
        + "".join(f"Dialogue: 0,{ass_t(a)},{ass_t(b)},Default,,0,0,0,,"
                  f"{t}\n" for a, b, t in cues), encoding="utf-8")
    return [srt, ass]


def render_thanks_segment(project_root, cfg, out, images,
                          music_file=None, music_volume=None,
                          narration_file=None, width=None, height=None,
                          fps=None, work_dir=None):
    """Render potongan thanks terpisah, parameter persis final utama.

    Return dict {path, duration, params, subtitles}.
    Musik lanjut (loop, fade-out akhir seperti video utama);
    narasi opsional mulai 0,8 dtk, durasi potongan memanjang
    mengikuti narasi bila perlu.
    """
    project_root = Path(project_root)
    dcfg = donation_config(cfg)
    par = encode_params(cfg, width, height, fps)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(work_dir) if work_dir else out.parent / ".thanks-work"
    work.mkdir(parents=True, exist_ok=True)
    card = make_card_png(images, work / "thanks-card.png",
                         par["width"], par["height"],
                         dcfg.get("title") or "Thanks for supporting us",
                         dcfg.get("subtitle") or "")
    duration = float(dcfg.get("duration_seconds") or 8.0)
    narr_path = None
    if narration_file or dcfg.get("narration_file"):
        narr_path = _project_path(
            project_root, narration_file or dcfg["narration_file"])
        if not narr_path.is_file():
            raise SystemExit(f"narasi thanks tidak ada: {narr_path}")
        duration = max(duration, probe_duration(narr_path) + 2.0)
    fade = min(float(dcfg.get("fade_seconds") or 0.8), duration / 3)
    music_path = None
    music_rel = music_file or dcfg.get("music_file")
    if music_rel:
        music_path = _project_path(project_root, music_rel)
        if not music_path.is_file():
            print(f"PERINGATAN: musik thanks tidak ada: {music_rel}; "
                  "potongan thanks tanpa musik", flush=True)
            music_path = None
    volume = float(music_volume if music_volume is not None
                   else (dcfg.get("music_volume")
                         if dcfg.get("music_volume") is not None
                         else 0.4))
    inputs = ["-loop", "1", "-framerate", str(par["fps"]),
              "-i", str(card)]
    filt = [f"[0:v]scale={par['width']}:{par['height']},"
            f"fps={par['fps']},format=yuv420p,"
            f"fade=t=in:st=0:d={fade:.3f},"
            f"fade=t=out:st={max(0.0, duration - fade):.3f}:"
            f"d={fade:.3f},setpts=PTS-STARTPTS[vout]"]
    audio_labels = []
    idx = 1
    if music_path:
        start = float(dcfg.get("music_start_seconds") or 0.0)
        inputs += ["-stream_loop", "-1"]
        if start > 0:
            inputs += ["-ss", f"{start:.3f}"]
        inputs += ["-i", str(music_path)]
        filt.append(
            f"[{idx}:a]aresample={par['sample_rate']},"
            f"atrim=0:{duration:.3f},asetpts=PTS-STARTPTS,"
            f"afade=t=in:st=0:d=0.5,"
            f"afade=t=out:st={max(0.0, duration - 2.0):.3f}:d=2.0,"
            f"volume={volume:.3f}[music]")
        audio_labels.append("music")
        idx += 1
    if narr_path:
        inputs += ["-i", str(narr_path)]
        # Musik diturunkan saat narasi bicara (ducking tetap sederhana:
        # volume musik sudah rendah; narasi dominan 1.0 + de-esser).
        filt.append(
            f"[{idx}:a]aresample={par['sample_rate']},{NARR_CHAIN},"
            f"adelay=800|800,apad=whole_dur={duration:.3f},"
            f"atrim=0:{duration:.3f},volume=1.0[narr]")
        audio_labels.append("narr")
        idx += 1
    if not audio_labels:
        inputs += ["-f", "lavfi", "-i",
                   f"anullsrc=r={par['sample_rate']}:cl=stereo"]
        filt.append(f"[{idx}:a]atrim=0:{duration:.3f}[music]")
        audio_labels.append("music")
    if len(audio_labels) == 1:
        filt.append(f"[{audio_labels[0]}]aresample={par['sample_rate']},"
                    f"apad=whole_dur={duration:.3f},"
                    f"atrim=0:{duration:.3f}[premaster]")
    else:
        filt.append(
            "".join(f"[{x}]" for x in audio_labels)
            + f"amix=inputs={len(audio_labels)}:duration=longest:"
              f"dropout_transition=0:normalize=0,"
              f"apad=whole_dur={duration:.3f},"
              f"atrim=0:{duration:.3f}[premaster]")
    script = work / "filter_thanks.txt"
    script.write_text(";\n".join(filt))
    raw = work / "thanks-raw.mp4"
    _run(["ffmpeg", "-y", "-v", "error", *inputs,
          ("-filter_complex_script" if _fc_script_ok()
           else "-/filter_complex"), str(script),
          "-map", "[vout]", "-map", "[premaster]",
          "-t", f"{duration:.3f}",
          "-c:v", "libx264", "-preset", par["preset"],
          "-crf", par["crf"], "-pix_fmt", "yuv420p",
          "-r", str(par["fps"]), "-g", "250", "-sc_threshold", "0",
          "-force_key_frames", "expr:eq(n,0)",
          "-video_track_timescale", "30000",
          "-c:a", "aac", "-b:a", par["audio_bitrate"],
          "-ar", str(par["sample_rate"]), "-ac", "2",
          "-movflags", "+faststart", str(raw)],
         "render potongan thanks")
    # Loudness disamakan video utama: gain konstan ke target LUFS
    # (bukan loudnorm dynamic), TP dibatasi, safety limiter.
    # Audio di-encode ulang AAC parameter sama; video stream-copy
    # supaya parameter video tidak berubah sama sekali.
    measured = _measure_loudness(raw, par)
    gain_db = 0.0
    if measured:
        try:
            if narr_path:
                # Narasi dominan: samakan loudness ke target video
                # utama seperti mix utama.
                gain_db = min(
                    par["loudness_lufs"] - float(measured["input_i"]),
                    par["true_peak_db"] - float(measured["input_tp"]))
            else:
                # Musik saja JANGAN di-loudnorm ke -16 LUFS: musik
                # akan jauh lebih keras dari akhir video utama.
                # Di mix utama musik ikut makeup kompresor main
                # 2,55x (+8,1 dB); tiru itu saja, dibatasi TP.
                gain_db = min(8.13, par["true_peak_db"]
                              - float(measured["input_tp"]))
        except Exception:
            gain_db = 0.0
    gain_db = max(-12.0, min(12.0, gain_db))
    tmp = out.with_suffix(".tmp.mp4")
    _run(["ffmpeg", "-y", "-v", "error", "-i", str(raw),
          "-map", "0:v", "-map", "0:a", "-c:v", "copy",
          "-af", f"volume={gain_db:.2f}dB,{SAFETY_LIMITER},"
                 f"aresample={par['sample_rate']}",
          "-c:a", "aac", "-b:a", par["audio_bitrate"],
          "-ar", str(par["sample_rate"]), "-ac", "2",
          "-movflags", "+faststart", str(tmp)],
         "loudness potongan thanks")
    tmp.replace(out)
    subtitles = []
    if narr_path and dcfg.get("narration_text"):
        subtitles = write_thanks_subtitles(
            str(dcfg["narration_text"]), duration,
            out.with_suffix(""))
    params = stream_params(out)
    print(f"potongan thanks: {out} dur={params['duration']:.2f}s "
          f"{par['width']}x{par['height']} {par['fps']}fps "
          f"CRF{par['crf']} AAC {par['audio_bitrate']} "
          f"{par['sample_rate']}Hz gain {gain_db:+.2f}dB "
          f"({len(images)} screenshot"
          f"{', narasi' if narr_path else ', tanpa narasi'})",
          flush=True)
    return {"path": out, "duration": params["duration"],
            "params": params, "subtitles": subtitles,
            "gain_db": gain_db, "loudness": measured}


_FC_OK = None


def _fc_script_ok():
    """ffmpeg lama: -filter_complex_script; baru: -/filter_complex.
    Probe capability sama seperti render_v5.fc_opt."""
    global _FC_OK
    if _FC_OK is None:
        _FC_OK = False
        try:
            p = subprocess.run(
                ["ffmpeg", "-hide_banner", "-nostdin",
                 "-filter_complex_script",
                 "lotm-fc-probe-nonexistent.txt"],
                capture_output=True, text=True, timeout=15)
            err = (p.stderr or "").lower()
            _FC_OK = ("unrecognized option" not in err
                      and "option not found" not in err)
        except Exception:
            pass
    return _FC_OK


def _measure_loudness(path, par):
    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path), "-vn", "-af",
         f"loudnorm=I={par['loudness_lufs']:g}:"
         f"TP={par['true_peak_db']:g}:LRA=11:print_format=json",
         "-f", "null", "-"], capture_output=True, text=True)
    import re
    m = re.search(r"\{\s*\"input_i\".*?\n\}", r.stderr or "", re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None


def concat_copy(main, thanks, out, verify_decode=True):
    """Gabung video utama + potongan thanks stream-copy (-c copy).

    Parameter stream kedua file dicek dulu; beda parameter =
    berhenti dengan laporan, bukan hasil rusak diam-diam.
    """
    main, thanks, out = Path(main), Path(thanks), Path(out)
    pm, pt = stream_params(main), stream_params(thanks)
    problems = []
    for kind in ("video", "audio"):
        if kind not in pm or kind not in pt:
            problems.append(f"stream {kind} hilang di salah satu file")
            continue
        for key in pm[kind]:
            if key == "time_base":
                continue  # dilaporkan, bukan penolak: concat menangani
            if str(pm[kind][key]) != str(pt[kind][key]):
                problems.append(
                    f"{kind}.{key}: utama {pm[kind][key]} vs "
                    f"thanks {pt[kind][key]}")
    if problems:
        raise SystemExit(
            "concat -c copy tidak sah, parameter encode beda:\n  "
            + "\n  ".join(problems)
            + "\nRender potongan thanks dengan config/resolusi yang "
              "sama dengan video utama.")
    out.parent.mkdir(parents=True, exist_ok=True)
    lst = out.parent / f".{out.stem}-concat.txt"
    lst.write_text(f"file '{main.resolve()}'\n"
                   f"file '{thanks.resolve()}'\n")
    tmp = out.with_suffix(".tmp.mp4")
    try:
        _run(["ffmpeg", "-y", "-v", "error", "-f", "concat",
              "-safe", "0", "-i", str(lst), "-c", "copy",
              "-movflags", "+faststart", str(tmp)],
             "concat stream-copy utama+thanks")
    finally:
        lst.unlink(missing_ok=True)
    got = probe_duration(tmp)
    want = pm["duration"] + pt["duration"]
    if abs(got - want) > 0.6:
        tmp.unlink(missing_ok=True)
        raise SystemExit(
            f"hasil concat durasi {got:.2f}s, harap {want:.2f}s "
            f"(utama {pm['duration']:.2f} + thanks "
            f"{pt['duration']:.2f}); file hasil dibuang")
    if verify_decode:
        _run(["ffmpeg", "-v", "error", "-i", str(tmp),
              "-f", "null", "-"], "decode-check hasil concat")
    tmp.replace(out)
    print(f"concat -c copy: {main.name} + {thanks.name} -> {out} "
          f"dur={got:.2f}s (utama {pm['duration']:.2f} + thanks "
          f"{pt['duration']:.2f}), decode bersih", flush=True)
    return {"path": out, "duration": got,
            "main_duration": pm["duration"],
            "thanks_duration": pt["duration"],
            "main_params": pm, "thanks_params": pt}
