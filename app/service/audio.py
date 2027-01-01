"""Mix narasi, BGM, dan SFX (aturan SFX tidak diubah).

Lapisan v0.10 (mirip MVC): kode dipindah apa adanya,
perilaku dan output tidak diubah. Peta folder: ARCHITECTURE.md.
"""
import argparse, hashlib, json, math, os, re, shutil, subprocess, sys, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from ..repository.sfx_config import loop_volume_expr, music_loop_multiplier_expr, singleshot_volume_expr
from ..repository.timeline_schema import RENDERER_VERSION as VERSION
from ..util.util import _atomic_write_text, fc_opt
from ..repository.timeline import MAIN_COMP, MAIN_MAKEUP, NARR_CHAIN, SAFETY_LIMITER, normalize_language
from ..util.process import Phase, content_fingerprint, probe_dur, run, uniform_flac_batch


class AudioMixin:
    """Lapisan audio Renderer (method dipindah apa adanya dari render_v5)."""

    def _sfx_ranges(self):
        """Cue SFX semua scene ter-render -> (oneshots, loop_ranges).

        Loop scene berurutan file sama digabung satu rentang kontinu
        (tidak restart di sambungan scene, mis. hujan
        scene berurutan)."""
        oneshots, loops = [], {}
        for sc in self.scenes:
            for cue in sc.get("sfx_cues", []):
                if cue["kind"] == "loop":
                    ranges = loops.setdefault(cue["file"], [])
                    if ranges and cue["start"] <= ranges[-1][1] + 0.01:
                        ranges[-1][1] = max(ranges[-1][1], cue["end"])
                    else:
                        # Loop sama yang muncul lagi di scene tidak
                        # berurutan WAJIB rentang baru; dict satu
                        # rentang/file lama menimpa kemunculan awal
                        # (bar-ambience scene4 hilang oleh scene14,
                        # rain scene9 oleh scene19, dst).
                        ranges.append([cue["start"], cue["end"], cue])
                else:
                    oneshots.append(cue)
        return oneshots, [(fn, r[0], r[1], r[2])
                          for fn, ranges in loops.items()
                          for r in ranges]

    def _music_cues(self):
        cues = []
        part = (self.tl.get("parts") or {}).get(self.part) or {}
        cues.extend(part.get("music_cues") or [])
        for scene in self.scenes:
            cues.extend(scene.get("music_cues") or [])
        return cues

    def build_audio(self, layers="full", language=None,
                    out_name="mix.wav", progress_base=81.0,
                    progress_span=3.0):
        """Mix narasi + musik timeline + cue SFX timeline (Arthur 2026-12-24).

        Tingkat suara HANYA dari assets/sfx/sfx_config.json via
        sfx_config.py: narasi/musik/singleshot/loop dari config SFX, singleshot 100% tanpa ducking (hanya narasi pause saat oneshot, musik+loop lanjut),
        thunder masuk 0%->100% smoothstep 1 dtk, loop rain masuk dari
        0% naik 2,5 dtk ke config+10% (12,5%) settle ke 2,5%, keluar
        2 dtk ke 0%, loop berurutan kontinu, musik TETAP lanjut saat
        hujan (music_off_during_loop false). Master SFX full-level
        tidak diedit. Anti pecah/break: narasi adeclick 2 pass +
        de-esser lembut, mastering kompresor+makeup HANYA main
        (narasi+musik), singleshot/thunder bypass, loop gain setara
        makeup, final gain KONSTAN ke -16 LUFS (TP dibatasi -1 dB,
        bukan loudnorm dynamic) + safety limiter lookahead."""
        if layers not in ("full", "narrator", "bgm-sfx"):
            raise SystemExit(f"layers audio tidak dikenal: {layers}")
        lang = normalize_language(language or self.language)
        out = self.work / out_name
        cfg = self.sfx_cfg
        turns = self.turns
        if lang != self.language:
            rows = self._language_rows(lang)
            turns = []
            for t in self.turns:
                row = rows.get(int(t["n"]))
                if row is None:
                    raise SystemExit(
                        f"manifest bahasa {lang} tidak punya turn {t['n']}")
                turns.append({**t, "file": row.get("file"),
                              "subtitle": row.get("text", "")})
        turn_files = [(t, self.resolve(t["file"])) for t in turns if t.get("file")]
        # manifest bisa menyebut .wav padahal file narasi .flac (dan
        # sebaliknya): coba ekstensi audio lain dengan stem sama
        # sebelum turn dinyatakan silence.
        def _existing(p):
            if p.exists():
                return p
            for ext in (".flac", ".wav", ".mp3", ".m4a", ".ogg"):
                alt = p.with_suffix(ext)
                if alt.exists():
                    return alt
            return p
        have = [(t, _existing(p)) for t, p in turn_files
                if _existing(p).exists()]
        if layers != "bgm-sfx" and len(have) < len(turns):
            raise SystemExit(
                f"audio narator bahasa {lang} belum lengkap: "
                f"{len(have)}/{len(turns)} turn punya file. "
                "Rekam/finalisasi voice bahasa itu dulu; mode "
                "subtitle dan video tetap bisa jalan.")
        music = self.tl.get("music", {}) or {}
        music_path = self.resolve(music.get("file")) if music.get("file") else None
        if music_path and not music_path.exists():
            print(f"PERINGATAN: musik tidak ada: {music.get('file')}", flush=True)
            music_path = None
        # BGM dinamis per mood scene (Arthur 2026-12-31): hanya bila
        # config bgm.enabled / --bgm-dynamic. Mati = jalur Rites
        # tunggal lama persis. Scene tanpa mood = default Rites.
        bgm_plan = None
        bgm_crossfade = 2.5
        if layers != "narrator":
            from . import bgm as bgm_mod
            _bcfg = bgm_mod.bgm_config(getattr(self, "cfg", {}) or {})
            _bgm_on = (_bcfg.get("enabled", False)
                       if getattr(self, "bgm_opt", None) is None
                       else self.bgm_opt)
            if _bgm_on:
                bgm_crossfade = float(
                    _bcfg.get("crossfade_seconds", 2.5))
                _default_gain = float(music.get(
                    "gain", cfg.get("music_volume", 0.4)))
                bgm_plan = bgm_mod.plan_bgm_segments(
                    getattr(self, "scenes", []) or [],
                    getattr(self, "cfg", {}) or {}, self.duration,
                    default_file=music.get("file"),
                    default_volume=_default_gain)
                for _seg in bgm_plan:
                    _path = self.resolve(_seg["file"])
                    if not _path or not _path.exists():
                        raise SystemExit(
                            "BGM dinamis: track mood "
                            f"{_seg['mood']} tidak ada: {_seg['file']} "
                            "(salin asset BGM ke project atau perbaiki "
                            "config bgm.tracks)")
                    _seg["file"] = str(_path)
                print("BGM dinamis: "
                      + bgm_mod.describe_plan(bgm_plan)
                      + f" crossfade={bgm_crossfade:g}dtk",
                      flush=True)
        oneshots, loop_ranges = (self._sfx_ranges()
                                 if layers != "narrator" else ([], []))
        sfx_files = sorted({c["file"] for c in oneshots}
                           | {fn for fn, *_ in loop_ranges})

        def _audio_fp(path):
            """Sidik jari media untuk checkpoint audio: size+mtime
            (detik) PLUS isi 8KB awal/akhir. Tanpa sidik jari isi,
            narasi/SFX/musik yang di-rekam ulang dengan ukuran sama
            dalam sedetik yang sama akan memakai checkpoint basi
            (audio lama tersalin ke output)."""
            try:
                return self._asset_stamp(path)
            except OSError:
                return f"{path}:missing"

        h = hashlib.sha256(json.dumps(
            [VERSION, layers, lang, round(self.duration, 3),
             [(t.get("n"), t["start"], t["end"], str(p),
               _audio_fp(p)) for t, p in have],
             str(music_path),
             _audio_fp(music_path) if music_path else None,
             getattr(self, "sfx_cfg_path", None), cfg, oneshots,
             [(fn, a, b) for fn, a, b, _c in loop_ranges],
             self._music_cues(),
             ([[seg["start"], seg["end"], seg["mood"], seg["file"],
                seg["volume"], _audio_fp(Path(seg["file"]))]
               for seg in bgm_plan] if bgm_plan is not None else None),
             bgm_crossfade if bgm_plan is not None else None,
             hashlib.sha256(json.dumps(
                 self.cfg, sort_keys=True, default=str).encode()
             ).hexdigest(),
             [_audio_fp(self.resolve(
                 f"{self._asset_dir('sfx_dir', 'assets/sfx')}/{fn}"))
              for fn in sfx_files]], default=str).encode()).hexdigest()
        meta = self.work / (Path(out_name).stem + ".json")
        # Checkpoint audio: meta mungkin rusak/terpotong (render
        #|Matikan mendadak) -> JANGAN crash, render ulang saja.
        if out.exists() and meta.exists():
            try:
                if json.loads(meta.read_text())["hash"] == h:
                    print("audio checkpoint skip", flush=True)
                    return out
            except Exception:
                print("PERINGATAN: meta audio rusak, render ulang audio",
                      flush=True)
        # Silence WAJIB sama channel dengan file narasi. Concat
        # demuxer mengambil parameter stream dari file PERTAMA:
        # render full mulai dengan silence stereo sedangkan turn
        # narasi mono, sehingga frame mono berikutnya terbaca
        # sebagai stereo dan durasi narasi jadi dua kali lipat
        # (2053,7 dtk untuk timeline 1027,35 dtk; scene 18-19
        # naratornya hilang/tertinggal jauh, Arthur 2026-12-27).
        # Render scene langsung mulai dengan turn mono sehingga
        # tidak kena. Nama cache memuat channel agar silence
        # stereo lama di work/ tidak terpakai lagi.
        narr_channels = 1
        if have:
            r = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "a:0",
                 "-show_entries", "stream=channels", "-of", "csv=p=0",
                 str(have[0][1])], capture_output=True, text=True)
            try:
                narr_channels = max(1, int(r.stdout.strip()))
            except Exception:
                narr_channels = 1
        sil_layout = "mono"
        sil_cache = {}
        def sil(sec):
            # Silence WAJIB FLAC frame_size 4096, sama format dengan
            # narasi 775 FLAC: concat demuxer campuran WAV+FLAC rusak
            # senyap (durasi runtuh, rc tetap 0) — blocker child
            # kompres narasi 2026-12-24, fix terverifikasi mereka.
            key = round(sec, 3)
            if key not in sil_cache:
                p = self.work / f"sil_{sil_layout}_{int(key * 1000)}.flac"
                if not p.exists():
                    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                         "-i", f"anullsrc=r={self.sample_rate}:cl={sil_layout}",
                         "-t", str(key),
                         "-c:a", "flac", "-frame_size", "4096", str(p)])
                sil_cache[key] = p
            return sil_cache[key]
        # Normalisasi SEMUA turn ke FLAC uniform mono frame_size
        # 4096 di cache. Akar bug scene18-19/subtitle drift ID:
        # concat demuxer memakai max_blocksize file pertama sebagai
        # cap; turn FLAC berikutnya dengan blocksize lebih besar
        # frame-nya dibuang diam-diam (rc tetap 0, stderr
        # "blocksize > cap/decode_frame() failed"), durasi narasi
        # runtuh jauh sebelum scene akhir. Silence saja tidak cukup
        # karena scene tunggal mulai dengan turn pertama.
        def _uniform_flac_key(src):
            # Kunci cache WAJIB memuat sidik jari ISI, bukan cuma
            # size+mtime (detik): narasi direkam ulang dengan durasi
            # sama dalam sedetik yang sama akan memakai FLAC cache
            # LAMA -> narator menyanyikan versi lama.
            key = hashlib.sha256(
                f"{src}|{self._asset_stamp(src)}|"
                f"{content_fingerprint(src)}|{self.sample_rate}"
                .encode()).hexdigest()[:24]
            return self.work / "cache" / f"narr_uniform_{key}.flac"

        _flac_jobs = [(p, _uniform_flac_key(p)) for _t, p in have]
        with Phase("audio: normalisasi FLAC narasi"):
            uniform_flac_batch(_flac_jobs, sample_rate=self.sample_rate)
        have = [(t, _uniform_flac_key(p)) for t, p in have]
        # Cursor WAJIB durasi aktual file, bukan t["end"] jadwal:
        # stem bahasa lain (mode all, EN di timing ID) turn-nya bisa
        # lebih panjang dari slot ID (atempo clamp); silence jeda
        # menyerap kelebihan itu. Cursor jadwal membuat silence jeda
        # ditambah penuh sesudah turn panjang, drift menumpuk
        # (+16,4 dtk part1 G02) dan guard concat menolak render.
        parts, cursor = [], 0.0
        for _ti, (t, p) in enumerate(have):
            if cursor > t["start"] + 0.10:
                print(f"PERINGATAN drift audio {lang}: turn {t['n']} "
                      f"mulai {cursor - t['start']:.3f} dtk terlambat "
                      "dari jadwal (file turn sebelumnya lebih panjang "
                      "dari slotnya)", flush=True)
            if t["start"] > cursor + 0.01:
                parts.append(sil(round(t["start"] - cursor, 3)))
                cursor = t["start"]
            parts.append(p)
            cursor += probe_dur(p)
        if cursor < self.duration - 0.01:
            parts.append(sil(round(self.duration - cursor, 3)))
        if not parts:
            parts = [sil(round(self.duration, 3))]
        lst = self.work / f"narration_concat_{lang}_{layers}.txt"
        lst.write_text("\n".join(f"file '{p}'" for p in parts))
        dur = self.duration
        # Concat narasi WAJIB dirender dulu ke WAV stereo tunggal.
        # Langsung memakai concat demuxer (FLAC mono per turn +
        # silence stereo) sebagai input filter graph mix membuat
        # amix/adeclick memakan sampel di tiap batas file: narasi
        # bergeser makin awal ~0,3 dtk/turn (preview 2026-12-27
        # scene 1 turn 8 maju 2,5 dtk, oneshot menimpa narasi,
        # subtitle lepas). Transcode sederhana concat->WAV tepat
        # durasinya; WAV itu yang masuk mix.
        narr_raw = self.work / f"narration_concat_{lang}_{layers}_raw.wav"
        with Phase("audio: concat narasi"):
            _out, _err = run(["ffmpeg", "-y", "-v", "error", "-f", "concat",
                 "-safe", "0", "-i", str(lst), "-af",
                 f"aresample={self.sample_rate},asetpts=PTS-STARTPTS",
                 "-ar", str(self.sample_rate), "-ac", "2",
                 "-c:a", "pcm_s16le", str(narr_raw)],
                "audio: concat narasi ke WAV stereo",
                total_s=dur, base_pct=progress_base,
                span_pct=progress_span * 0.15)
        if "decode_frame" in _err or "blocksize" in _err:
            raise SystemExit(
                "concat narasi: ffmpeg membuang frame FLAC "
                "(blocksize/decode_frame di stderr); render dihentikan, "
                "narator tidak boleh hilang diam-diam.")
        concat_dur = probe_dur(narr_raw)
        if abs(concat_dur - dur) > 0.25:
            raise SystemExit(
                f"concat narasi rusak: durasi {concat_dur:.2f} dtk, "
                f"timeline {dur:.2f} dtk. Cek channel/sample-rate "
                "file narasi vs silence; render dihentikan agar "
                "narator tidak hilang di scene akhir.")
        # Staging narasi: "inline" = trim/pad langsung di graph mix
        # (hemat satu pass WAV penuh), "wav" = jalur lama
        # (concat -> WAV -> trim/pad WAV) yang dipakai sebagai
        # REFERENSI pembanding di test regresi: kedua jalur wajib
        # menghasilkan berkas WAV yang identik byte per byte.
        _staging = (os.environ.get("LOTM_NARR_STAGING", "inline")
                    or "inline").strip().lower()
        if _staging == "wav":
            narr_wav = self.work / f"narration_concat_{lang}_{layers}.wav"
            run(["ffmpeg", "-y", "-v", "error", "-i", str(narr_raw), "-af",
                 f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
                 f"apad=whole_dur={dur:.3f}",
                 "-ar", str(self.sample_rate), "-ac", "2",
                 "-c:a", "pcm_s16le", str(narr_wav)])
            narr_input, narr_pre = narr_wav, ""
        else:
            # Trim/pad narasi DI DALAM graph mix: sampel sama dengan
            # jalur WAV (rantai atrim->asetpts->apad identik), tanpa
            # menulis+ membaca ulang WAV stereo sepanjang part.
            narr_input = narr_raw
            narr_pre = (f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
                        f"apad=whole_dur={dur:.3f},")
        inputs = ["-i", str(narr_input)]
        filt = [f"[0:a]{narr_pre}aresample={self.sample_rate},{NARR_CHAIN},"
                f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
                f"volume={0.0 if layers == 'bgm-sfx' else float(cfg['narration_volume']):.3f}[narr]"]
        main_inputs = ["narr"]
        if bgm_plan is not None and layers != "narrator":
            from . import bgm as bgm_mod
            _mult = (music_loop_multiplier_expr(
                        [(r[1], r[2]) for r in loop_ranges], cfg)
                    if music_loop_multiplier_expr else "1")
            _first = len([i for i in inputs if i == "-i"])
            _inputs, _filters, _label = bgm_mod.bgm_filter_segments(
                bgm_plan, _first, dur, sample_rate=self.sample_rate,
                crossfade=bgm_crossfade, loop_multiplier=_mult)
            inputs += _inputs
            filt += _filters
            if _label:
                main_inputs.append(_label)
        elif music_path and layers != "narrator":
            mi = len([i for i in inputs if i == "-i"])
            inputs += ["-i", str(music_path)]
            # Musik pendek: copy berikutnya masuk crossfade
            # 3 dtk sebelum copy habis, jangan putus mendadak (break).
            mdur = probe_dur(music_path) or dur
            xf = 3.0
            step = max(mdur - xf, 1.0)
            copies = []
            k = 0
            while k * step < dur:
                copies.append(k)
                k += 1
            if len(copies) == 1:
                filt.append(f"[{mi}:a]aresample={self.sample_rate}[mus0]")
            else:
                filt.append(f"[{mi}:a]aresample={self.sample_rate},asplit={len(copies)}"
                            + "".join(f"[mus{k}]" for k in copies))
            copy_labels = []
            for k in copies:
                start_k = k * step
                seg = min(mdur, dur - start_k + (xf if k < copies[-1] else 0))
                chain = f"[mus{k}]atrim=0:{seg:.3f},asetpts=PTS-STARTPTS"
                if k == 0:
                    # fade-in HANYA copy pertama; afade sesudah amix
                    # membunuh semua copy loop berikutnya (bug Rites
                    # senyap sesudah putaran pertama, Arthur 2026-12-27)
                    chain += ",afade=t=in:st=0:d=1.2"
                if k > 0:
                    chain += f",afade=t=in:st=0:d={xf}"
                if k < copies[-1]:
                    chain += f",afade=t=out:st={step:.3f}:d={xf}"
                if start_k > 0:
                    chain += f",adelay={int(start_k * 1000)}|{int(start_k * 1000)}"
                chain += f"[musf{k}]"
                filt.append(chain)
                copy_labels.append(f"musf{k}")
            mult = (music_loop_multiplier_expr(
                        [(r[1], r[2]) for r in loop_ranges], cfg)
                    if music_loop_multiplier_expr else "1")
            fade_out = (f",afade=t=out:st={max(dur - 2.5, 0):.3f}:d=2.5"
                        if dur > 5 else "")
            filt.append(
                "".join(f"[{x}]" for x in copy_labels)
                + f"amix=inputs={len(copy_labels)}:duration=longest:"
                  f"dropout_transition=0:normalize=0,atrim=0:{dur:.3f},"
                  f"volume='{float(music.get('gain', cfg['music_volume'])):.3f}*{mult}':eval=frame"
                  f"{fade_out}[music]")
            main_inputs.append("music")
        for mi2, cue in enumerate(
                self._music_cues() if layers != "narrator" else []):
            cue_path = self.resolve(cue["file"])
            if not cue_path or not cue_path.exists():
                print(f"PERINGATAN: music cue tidak ada: {cue['file']}",
                      flush=True)
                continue
            a = max(0.0, float(cue.get("start_at") or 0.0))
            b = min(dur, float(cue.get("end_at") or dur))
            if b <= a:
                continue
            ii = len([i for i in inputs if i == "-i"])
            inputs += (["-stream_loop", "-1"] if cue.get("loop", True)
                       else []) + ["-i", str(cue_path)]
            vol = float(cue.get("volume", cfg["music_volume"]))
            chain = (f"[{ii}:a]aresample={self.sample_rate},"
                     f"atrim=0:{b - a:.3f},asetpts=PTS-STARTPTS")
            if cue.get("fade_in_seconds"):
                chain += f",afade=t=in:st=0:d={float(cue['fade_in_seconds']):.3f}"
            if cue.get("fade_out_seconds"):
                fo = float(cue["fade_out_seconds"])
                chain += f",afade=t=out:st={max(0.0, b - a - fo):.3f}:d={fo:.3f}"
            if cue.get("ducking"):
                # ducking generik: volume turun saat turn narasi aktif
                ranges = "+".join(
                    f"between(t,{t['start']:.2f},{t['end']:.2f})"
                    for t in self.turns
                    if t["end"] > a and t["start"] < b) or "0"
                chain += (f",volume='{vol:.3f}*(1-0.45*min(1,{ranges}))'"
                          f":eval=frame")
            else:
                chain += f",volume={vol:.3f}"
            if a > 0:
                chain += f",adelay={int(a * 1000)}|{int(a * 1000)}"
            lab = f"muscue{mi2}"
            filt.append(chain + f"[{lab}]")
            main_inputs.append(lab)
            print(f"music cue {cue['file']} t={a:.1f}-{b:.1f}dtk "
                  f"volume={vol:g} ducking={bool(cue.get('ducking'))}",
                  flush=True)
        filt.append("".join(f"[{x}]" for x in main_inputs)
                    + f"amix=inputs={len(main_inputs)}:duration=longest:"
                      f"dropout_transition=0:normalize=0,atrim=0:{dur:.3f},"
                      f"{MAIN_COMP}[main]")
        # --- cue SFX: input per file unik, asplit per cue/rentang ---
        sfx_idx = {}
        for fn in sfx_files:
            sfx_idx[fn] = len([i for i in inputs if i == "-i"])
            if fn.startswith("looping/"):
                inputs += ["-stream_loop", "-1", "-i",
                           str(self.resolve(f"{self._asset_dir('sfx_dir', 'assets/sfx')}/{fn}"))]
            else:
                inputs += ["-i", str(self.resolve(f"{self._asset_dir('sfx_dir', 'assets/sfx')}/{fn}"))]
        cue_counts = {}
        for cue in oneshots:
            cue_counts[cue["file"]] = cue_counts.get(cue["file"], 0) + 1
        for fn, *_ in loop_ranges:
            cue_counts[fn] = cue_counts.get(fn, 0) + 1
        split_labels = {}
        for fi, (fn, cnt) in enumerate(cue_counts.items()):
            if cnt == 1:
                split_labels[fn] = [f"{sfx_idx[fn]}:a"]
            else:
                # Label harus unik antar-file juga, bukan hanya
                # antar-cue file yang sama.
                labs = [f"sfxsrc{fi}_{j}" for j in range(cnt)]
                filt.append(f"[{sfx_idx[fn]}:a]asplit={cnt}"
                            + "".join(f"[{x}]" for x in labs))
                split_labels[fn] = labs
        used = {}
        def next_src(fn):
            j = used.get(fn, 0)
            used[fn] = j + 1
            return split_labels[fn][j]
        shot_labels = []
        for ci, cue in enumerate(oneshots):
            start = max(cue["start"], 0.0)
            expr = (singleshot_volume_expr(start, cue["file"], cfg)
                    if singleshot_volume_expr
                    else f"{float(cfg['singleshot_volume']):.3f}")
            lab = f"shot{ci}"
            mult = float(1.0 if cue.get("volume") is None else cue["volume"])
            chain = (f"[{next_src(cue['file'])}]aresample={self.sample_rate}")
            if cue.get("fade_in_seconds"):
                chain += f",afade=t=in:st=0:d={float(cue['fade_in_seconds']):.3f}"
            if cue.get("fade_out_seconds"):
                fo = float(cue["fade_out_seconds"])
                sdur = probe_dur(self.resolve(
                    f"{self._asset_dir('sfx_dir', 'assets/sfx')}/{cue['file']}"))
                chain += (f",afade=t=out:st={max(0.0, sdur - fo):.3f}"
                          f":d={fo:.3f}")
            if cue.get("pan") is not None:
                chain += f",stereotools=balance_in={float(cue['pan']):.3f}"
            chain += (f",adelay={int(start * 1000)}|{int(start * 1000)},"
                      f"volume='{mult:.3f}*({expr})':eval=frame[{lab}]")
            filt.append(chain)
            shot_labels.append(lab)
            print(f"sfx oneshot {cue['file']} di t={start:.2f}dtk "
                  f"(cue_turn {cue.get('cue_turn')}, narasi pause "
                  f"{cue.get('pause_seconds')}dtk)", flush=True)
        loop_labels = []
        for li, (fn, a, b, cue) in enumerate(loop_ranges):
            expr = (loop_volume_expr(a, b, cfg) if loop_volume_expr
                    else f"{float(cfg['loop_volume']):.3f}")
            lab = f"loop{li}"
            # gain setara makeup main supaya balance config tetap;
            # envelope transisi dari sfx_config.py
            mult = float(1.0 if cue.get("volume") is None else cue["volume"])
            pan = (f",stereotools=balance_in={float(cue['pan']):.3f}"
                   if cue.get("pan") is not None else "")
            filt.append(f"[{next_src(fn)}]aresample={self.sample_rate},"
                        f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS{pan},"
                        f"volume='{MAIN_MAKEUP}*{mult:.3f}*({expr})'"
                        f":eval=frame[{lab}]")
            loop_labels.append(lab)
            print(f"sfx loop {fn} kontinu t={a:.2f}-{b:.2f}dtk "
                  f"(volume config {cfg['loop_volume']:.3f}, masuk/keluar halus)", flush=True)
        main_lab = "main"
        extra = list(loop_labels)
        if shot_labels:
            filt.append("".join(f"[{x}]" for x in shot_labels)
                        + f"amix=inputs={len(shot_labels)}:duration=longest:"
                          f"dropout_transition=0:normalize=0,"
                          f"apad=whole_dur={dur:.3f},atrim=0:{dur:.3f}[shots]")
            # TIDAK ada ducking main oleh oneshot (Arthur 2026-12-27):
            # hanya narasi yang pause, itu pun hanya saat oneshot;
            # musik + loop tetap jalan. sidechaincompress lama menahan
            # gain narasi+musik turun permanen sesudah oneshot pertama
            # sehingga loop terdengar 100% dan narasi/musik hilang.
            # limiter khusus oneshot: beberapa master oneshot peak-nya
            # di atas 0 dBFS (thunder +0,7, splash +2,0, wind +1,8)
            # sehingga bypass makeup tetap clipping/kresek dan
            # menghantam safety limiter final.
            filt.append(f"[shots]{SAFETY_LIMITER}[shots_mix]")
            extra = ["shots_mix"] + extra
        mix_in = [main_lab] + extra
        filt.append("".join(f"[{x}]" for x in mix_in)
                    + f"amix=inputs={len(mix_in)}:duration=longest:"
                      f"dropout_transition=0:normalize=0,"
                      f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS[premaster]")
        raw = self.work / (Path(out_name).stem + "_raw.wav")
        script = self.work / f"filter_audio_{lang}_{layers}.txt"
        script.write_text(";\n".join(filt))
        with Phase("audio: mix narasi+musik+SFX"):
            run(["ffmpeg", "-y", "-v", "error", *inputs,
                 fc_opt(), str(script), "-map", "[premaster]",
                 "-ar", str(self.sample_rate), "-ac", "2",
                 "-c:a", "pcm_s16le", str(raw)],
                "audio: mix narasi+musik+SFX",
                total_s=dur, base_pct=progress_base + progress_span * 0.15,
                span_pct=progress_span * 0.65)
        with Phase("audio: loudnorm measure"):
            _, err = run(["ffmpeg", "-hide_banner", "-i", str(raw), "-vn",
                          "-af", f"loudnorm=I={self.loudness_lufs:g}:TP={self.true_peak_db:g}:LRA=11:print_format=json",
                          "-f", "null", "-"], "audio: loudnorm measure",
                          total_s=dur,
                          base_pct=progress_base + progress_span * 0.80,
                          span_pct=progress_span * 0.12)
        m = json.loads(re.search(r"\{\s*\"input_i\".*?\n\}", err, re.S).group(0))
        # Gain KONSTAN (bukan loudnorm dynamic = break, dan thunder
        # tidak dihantam ulang kompresor/limiter mastering): naik ke
        # -16 LUFS sebatas TP -1 dB, lalu safety limiter lookahead.
        try:
            gain_db = min(self.loudness_lufs - float(m["input_i"]),
                          -1.0 - float(m["input_tp"]))
        except Exception:
            gain_db = 0.0
        if layers != "full":
            # Stem terpisah mempertahankan balance mix asli supaya
            # narrator + video(bgm+sfx) bisa digabung lagi tanpa
            # salah satu layer jadi terlalu keras/pelan.
            gain_db = 0.0
        gain_db = max(-12.0, min(12.0, gain_db))
        with Phase("audio: gain + limiter"):
            run(["ffmpeg", "-y", "-v", "error", "-i", str(raw),
                 "-af", f"volume={gain_db:.2f}dB,{SAFETY_LIMITER},aresample={self.sample_rate}",
                 "-ar", str(self.sample_rate), "-ac", "2", str(out)],
                "audio: gain konstan + limiter",
                total_s=dur, base_pct=progress_base + progress_span * 0.92,
                span_pct=progress_span * 0.08)
        _atomic_write_text(meta, json.dumps(
            {"hash": h, "loudnorm_measured": m,
             "constant_gain_db": gain_db,
             "oneshots": oneshots,
             "loop_ranges": loop_ranges}))
        # Guard akhir: durasi audio hasil mix harus sama dengan
        # timeline. Kalau lebih pendek, narator/SFX hilang di scene
        # akhir — gagal loudly, jangan diam-diam saja.
        self._check_audio_duration(out, dur)
        print(f"audio mix {probe_dur(out):.2f}s premaster "
              f"I={m['input_i']} LUFS TP={m['input_tp']} dB, "
              f"gain konstan {gain_db:+.2f} dB -> target -16 LUFS, "
              f"sfx {len(oneshots)} oneshot + {len(loop_ranges)} loop",
              flush=True)
        # Intermediate WAV per stem ~563MB x3; kuota disk VM penuh
        # karenanya (2026-12-30). Hasil final + hash checkpoint cukup
        # untuk resume; intermediate bisa dibuat ulang. narr_wav
        # hanya ada di staging "wav".
        for _tmp in (narr_raw, locals().get("narr_wav"), raw):
            try:
                if _tmp is not None:
                    _tmp.unlink(missing_ok=True)
            except Exception:
                pass
        return out

    def _check_audio_duration(self, out, dur):
        """Durasi audio hasil mix harus sama dengan timeline; kalau
        lebih pendek, narator/SFX hilang di scene akhir — gagal
        loudly, jangan diam-diam saja."""
        got = probe_dur(out)
        if abs(got - dur) > 0.35:
            raise SystemExit(
                f"audio mix tidak lengkap: durasi {got:.2f} dtk vs "
                f"timeline {dur:.2f} dtk. Render dihentikan agar "
                "narator tidak hilang di scene akhir.")
        return got

    def _encode_audio_output(self, wav, dest_stem):
        """Tulis output audio final sesuai config/CLI format.
        dest_stem tanpa ekstensi; return path .wav/.m4a."""
        dest = Path(str(dest_stem) + "." + self.audio_format)
        if self.audio_format == "m4a":
            return self._encode_m4a(wav, dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".tmp.wav")
        run(["ffmpeg", "-y", "-v", "error", "-i", str(wav),
             "-af", f"apad=whole_dur={self.duration:.3f},"
                    f"atrim=0:{self.duration:.3f}",
             "-c:a", "pcm_s16le",
             "-ar", str(self.sample_rate), "-ac", "2", str(tmp)],
            f"encode wav {dest.name}", total_s=self.duration)
        dur = probe_dur(tmp)
        if abs(dur - self.duration) > 0.35:
            tmp.unlink(missing_ok=True)
            raise SystemExit(
                f"wav {dest.name} durasi {dur:.3f} dtk, timeline "
                f"{self.duration:.3f} dtk")
        tmp.replace(dest)
        return dest

    def _encode_m4a(self, wav, dest):
        """Output audio final .m4a AAC 192kbps stereo (Arthur
        2026-12-31: untuk YouTube, WAV final terlalu besar).
        apad+trim persis durasi timeline menangkal priming AAC."""
        dest = Path(dest); dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".tmp.m4a")
        run(["ffmpeg", "-y", "-v", "error", "-i", str(wav),
             "-af", f"apad=whole_dur={self.duration:.3f},"
                    f"atrim=0:{self.duration:.3f}",
             "-c:a", "aac", "-b:a", "192k",
             "-ar", str(self.sample_rate), "-ac", "2",
             "-movflags", "+faststart", str(tmp)],
            f"encode m4a {dest.name}", total_s=self.duration)
        dur = probe_dur(tmp)
        if abs(dur - self.duration) > 0.35:
            tmp.unlink(missing_ok=True)
            raise SystemExit(
                f"m4a {dest.name} durasi {dur:.3f} dtk, timeline "
                f"{self.duration:.3f} dtk")
        tmp.replace(dest)
        return dest

    def run_audio_or_subtitle_only(self):
        self.output_dir.mkdir(parents=True, exist_ok=True)
        import shutil
        outputs = []
        if self.render_mode == "audio":
            # Audio-only (Arthur 2026-12-31): video sudah ada, jangan
            # render segment video sama sekali. Full mix + stem
            # narator bahasa terpilih (format config) + subtitle.
            full = self.build_audio(
                layers="full", language=self.language,
                out_name=f"mix-full-{self.language}.wav",
                progress_base=0.0, progress_span=45.0)
            outputs.append(self._encode_audio_output(
                full, self.output_dir /
                self._output_stem(f'-audio-full-{self.language}')))
            stem = self.build_audio(
                layers="narrator", language=self.language,
                out_name=f"mix-narrator-{self.language}.wav",
                progress_base=45.0, progress_span=45.0)
            outputs.append(self._encode_audio_output(
                stem, self.output_dir /
                self._output_stem(f'-narrator-{self.language}')))
        if self.render_mode == "narrator":
            audio = self.build_audio(
                layers="narrator",
                out_name=f"mix-narrator-{self.language}.wav",
                progress_base=0.0, progress_span=100.0)
            outputs.append(self._encode_audio_output(
                audio, self.output_dir / self._output_stem()))
        if self.render_mode in ("narrator", "subtitle", "audio"):
            for sub in self.build_subtitles():
                dest = self.output_dir / (
                    f"{self._output_stem()}-{self.language}{sub.suffix}"
                    if self.render_mode == "subtitle" else
                    f"{self._output_stem()}{sub.suffix}")
                # narrator: subtitle sejajar nama m4a; subtitle saja:
                # nama memuat bahasa dua kali tidak perlu.
                if self.render_mode == "subtitle":
                    dest = self.output_dir / f"{self._output_stem()}{sub.suffix}"
                shutil.copyfile(sub, dest)
                outputs.append(dest)
        for out in outputs:
            print(f"100.0% selesai {out} size={out.stat().st_size}",
                  flush=True)
        return outputs
