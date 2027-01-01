"""Assembly, encode final, mode all, dan langkah donasi.

Bagian restruktur v0.07: kode dipindah apa adanya dari render_v5.py
agar tiap lapisan mudah dibaca; perilaku dan output tidak diubah.
"""
import argparse, hashlib, json, math, os, re, shutil, subprocess, sys, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from .state import VERSION
from .util import FPS, _atomic_write_text, fc_opt
from .timeline import language_label, language_stream_code
from .process import Phase, RenderProgress, content_fingerprint, filter_threads, print_profile, probe_dur, run


class PipelineMixin:
    """Lapisan pipeline Renderer (method dipindah apa adanya dari render_v5)."""

    def _output_stem(self, suffix=""):
        if self.scene_sel:
            sel = "-".join(f"scene{n:03d}" for n in self.scene_sel)
            ctx = re.sub(r"[^a-z0-9-]+", "-",
                         self.context_name.lower()).strip("-")
            if ctx.startswith((f"{self.part}-",)):
                base = f"context-{ctx}"
            else:
                base = (f"context-{self.part}-"
                        f"{ctx + '-' if ctx else ''}{sel}")
        elif self.mode == "production":
            base = f"production-{self.part}"
        elif self.mode == "draft":
            base = f"draft-{self.part}"
        else:
            base = f"{self.mode}-{self.part}"
        return (f"{base}-{self.language}-{self.render_mode}"
                + ("-portrait" if getattr(self, "portrait", False) else "")
                + suffix)

    def _assemble_chunked(self, seg_files, audio, subtitles, out,
                          mux_subtitle=None):
        """Final assembly checkpoint per segmen (fix 2026-12-30).

        Jalur lama: satu final encode monolitik seluruh part (51 mnt
        FHD, preset fast) tanpa checkpoint; VM restart di 94,6%
        membuang seluruh final encode. Di sini tiap segmen di-encode
        final (CRF/preset final, video-only) sebagai chunk persis
        [start,end) termasuk separuh crossfade kedua batas dari
        segmen tetangga, di-cache hash di work/final-video-chunks/;
        restart hanya kehilangan chunk yang sedang jalan. Chunk
        digabung stream-copy (keyframe di frame 0, parameter identik)
        dan audio utuh di-encode AAC sekali saat mux terakhir,
        sehingga tidak ada celah priming AAC per chunk."""
        bounds = self.segment_bounds()
        chunk_dir = self.work / "final-video-chunks"
        chunk_dir.mkdir(parents=True, exist_ok=True)
        chunks = []
        for gi, (start, end) in enumerate(bounds):
            idxs = [j for j in (gi - 1, gi, gi + 1)
                    if 0 <= j < len(seg_files)]
            payload = [VERSION, "final-chunk-v1", self.W, self.H,
                       self.fin_crf, self.fin_preset, FPS,
                       round(start, 3), round(end, 3),
                       [(self._asset_stamp(Path(seg_files[j][0])),
                         content_fingerprint(Path(seg_files[j][0])))
                        for j in idxs],
                       [round(seg_files[j][1], 3) for j in idxs],
                       self.transition_type, self.transition_duration]
            h = hashlib.sha256(json.dumps(
                payload, sort_keys=True, default=str).encode()).hexdigest()
            chunk = chunk_dir / f"chunk{gi:03d}.mp4"
            meta = chunk.with_suffix(".json")
            if chunk.exists() and meta.exists():
                try:
                    m = json.loads(meta.read_text())
                    if (m["hash"] == h
                            and abs(probe_dur(chunk) - (end - start)) < 0.6):
                        print(f"final chunk {gi + 1}/{len(bounds)} "
                              f"checkpoint skip", flush=True)
                        chunks.append(chunk)
                        continue
                except Exception:
                    pass
            inputs, filters = [], []
            for j in idxs:
                inputs += ["-i", str(seg_files[j][0])]
            cur, acc = "0:v", seg_files[idxs[0]][1]
            chain_start = bounds[idxs[0]][0] - (
                0.0 if idxs[0] == 0
                else self.trans_side(self.seg_groups[idxs[0]][0]))
            for k, j in enumerate(idxs[1:], 1):
                xf = 2 * self.trans_side(self.seg_groups[j][0])
                nxt = f"cxf{k}"
                filters.append(
                    f"[{cur}][{k}:v]xfade=transition=fade:"
                    f"duration={xf:.3f}:offset={acc - xf:.3f}[{nxt}]")
                acc = acc + seg_files[j][1] - xf
                cur = nxt
            trim0 = start - chain_start
            filters.append(
                f"[{cur}]trim=start={trim0:.3f}:duration={end-start:.3f},"
                f"setpts=PTS-STARTPTS,format=yuv420p[vout]")
            script = self.work / f"filter_finalchunk{gi:03d}.txt"
            script.write_text(";\n".join(filters))
            tmp = chunk.with_suffix(".tmp.mp4")
            run(["ffmpeg", "-y", "-v", "error",
                 *filter_threads(), *inputs,
                 fc_opt(), str(script),
                 "-map", "[vout]", "-t", f"{end-start:.3f}", "-an",
                 "-c:v", "libx264", "-preset", self.fin_preset,
                 "-crf", self.fin_crf, "-pix_fmt", "yuv420p",
                 "-r", str(FPS), "-g", "250", "-sc_threshold", "0",
                 "-force_key_frames", "expr:eq(n,0)",
                 "-video_track_timescale", "30000", str(tmp)],
                f"final chunk {gi + 1}/{len(bounds)}",
                total_s=end - start,
                base_pct=85 + 14 * gi / len(bounds),
                span_pct=14 / len(bounds))
            tmp.replace(chunk)
            _atomic_write_text(meta, json.dumps(
                {"hash": h, "duration": end - start}))
            print(f"final chunk {gi + 1}/{len(bounds)} selesai "
                  f"[{start:.2f}-{end:.2f}] dur={probe_dur(chunk):.3f}s",
                  flush=True)
            chunks.append(chunk)
        lst = self.work / "final_chunk_list.txt"
        lst.write_text("".join(
            f"file '{c.resolve()}'\n" for c in chunks))
        inputs = ["-f", "concat", "-safe", "0", "-i", str(lst)]
        _next_idx = 1
        audio_idx = subtitle_idx = None
        if audio:
            audio_idx = _next_idx; _next_idx += 1
            inputs += ["-i", str(audio)]
        if mux_subtitle:
            subtitle_idx = _next_idx
            inputs += ["-i", str(mux_subtitle)]
        run(["ffmpeg", "-y", "-v", "error", *inputs,
             "-map", "0:v",
             *([ "-map", f"{audio_idx}:a"] if audio else ["-an"]),
             *([ "-map", f"{subtitle_idx}:s", "-c:s", "mov_text",
                 "-metadata:s:s:0",
                 f"language={language_stream_code(self.language)}",
                 "-metadata:s:s:0",
                 f"title={language_label(self.language, self.language_specs.get(self.language))}"]
               if mux_subtitle else []),
             "-t", f"{self.duration:.3f}",
             "-c:v", "copy",
             *([ "-c:a", "aac", "-b:a", self.audio_bitrate,
                 "-ar", str(self.sample_rate), "-ac", "2"]
               if audio else []),
             "-movflags", "+faststart", str(out)],
            "final mux stream-copy" + (" + AAC256" if audio else " bisu"),
            total_s=self.duration, base_pct=99, span_pct=1)
        dur = probe_dur(out)
        if abs(dur - self.duration) > 1.0:
            raise SystemExit(
                f"final chunked: durasi {dur:.3f}s beda >1dtk dari "
                f"timeline {self.duration:.3f}s")
        return out

    def assemble(self, seg_files, audio, subtitles, mux_subtitle=None,
                 out_name=None):
        if out_name:
            out = self.output_dir / out_name
        elif self.out_override:
            out = Path(os.path.expanduser(self.out_override))
            if not out.is_absolute():
                out = self.project_root / out
        else:
            out = self.output_dir / (
                f"{self._output_stem()}-{self.W}x{self.H}.mp4")
        out.parent.mkdir(parents=True, exist_ok=True)
        # Checkpoint output final: encode CRF33 satu pass atas part
        # penuh itu mahal (puluhan menit). Kalau segmen + audio +
        # subtitle + parameter encode tidak berubah, output yang sudah
        # ada dipakai lagi (resume) — tidak render ulang final.
        final_meta = out.with_suffix(".final.json")
        _seg_ids = [(str(f), self._asset_stamp(f),
                     content_fingerprint(f)) for f, _ in seg_files]
        _sub_ids = [(str(s), self._asset_stamp(s),
                     content_fingerprint(s)) for s in subtitles]
        final_hash = hashlib.sha256(json.dumps(
            [VERSION, self.mode, self.part, self.language, self.render_mode,
             self.W, self.H, self.fps, self.fin_crf, self.fin_preset,
             self.audio_bitrate, self.sample_rate,
             round(self.duration, 3), bool(mux_subtitle),
             getattr(self, 'ss', None), getattr(self, 'transition_type', None),
             getattr(self, 'transition_duration', None),
             hashlib.sha256(json.dumps(
                 getattr(self, 'cfg', {}), sort_keys=True, default=str).encode()
             ).hexdigest(),
             [round(d, 3) for _f, d in seg_files],
             (self.segment_bounds()
              if len(seg_files) == len(getattr(self, "seg_groups", []))
              and all(g and "start" in g[0] and "end" in g[-1]
                      for g in self.seg_groups) else None),
             (str(mux_subtitle), self._asset_stamp(mux_subtitle),
              content_fingerprint(mux_subtitle)) if mux_subtitle else None,
             [sc.get("title") or sc.get("label")
              for sc in getattr(self, 'scenes', [])]
             if self.mode in ("preview", "proof") else None,
             _seg_ids,
             (self._asset_stamp(audio), content_fingerprint(audio))
             if audio else None, _sub_ids],
            sort_keys=True, default=str).encode()).hexdigest()
        if not self._final_checkpoint(out, final_hash):
            if (self.mode in ("production", "draft")
                    and len(seg_files) > 1
                    and len(getattr(self, "seg_groups", []))
                    == len(seg_files)
                    and all(g and "start" in g[0] and "end" in g[-1]
                            for g in self.seg_groups)):
                # Final per chunk checkpoint: restart hanya kehilangan
                # chunk berjalan, bukan encode monolitik seluruh part.
                with Phase("encode final chunked"):
                    self._assemble_chunked(
                        seg_files, audio, subtitles, out,
                        mux_subtitle=mux_subtitle)
                _atomic_write_text(final_meta, json.dumps(
                    {"hash": final_hash, "duration": self.duration}))
            else:
                self._encode_final(seg_files, audio, mux_subtitle, out,
                                   final_hash, final_meta)
        print(f"100.0% selesai {out} dur={probe_dur(out):.2f}s "
              f"size={out.stat().st_size}", flush=True)
        import shutil
        for sub in subtitles:
            _lang = next((x for x in sorted(self.all_languages(),
                                             key=len, reverse=True)
                          if sub.stem.endswith("-" + x)), None)
            dest = out.with_name(
                f"{out.stem}-{_lang}{sub.suffix}"
                if _lang else out.with_suffix(sub.suffix).name)
            shutil.copyfile(sub, dest)
            print(f"subtitle terpisah: {dest} size={dest.stat().st_size}",
                  flush=True)
        return out

    def _final_checkpoint(self, out, final_hash):
        """True bila output final boleh dipakai apa adanya.

        Encode final (CRF33 atas part penuh) mahal; kalau segmen +
        audio + subtitle + parameter encode sama persis, output yang
        sudah ada dipakai lagi (resume) tanpa render ulang."""
        meta = out.with_suffix(".final.json")
        if not (out.exists() and meta.exists()):
            return False
        try:
            m = json.loads(meta.read_text())
        except Exception:
            return False
        if m.get("hash") != final_hash:
            return False
        return abs(probe_dur(out) - self.duration) < 1.0

    def _encode_final(self, seg_files, audio, mux_subtitle, out,
                      final_hash, final_meta):
        """Encode final (segmen + audio [+ subtitle track]) jadi file
        output. Dipisah dari assemble() supaya checkpoint output final
        bisa melewati encode ini tanpa mengubah hasil visual/audio."""
        inputs = []
        for f, _ in seg_files:
            inputs += ["-i", str(f)]
        # batas segmen: scene pertama grup berikutnya menentukan transisi
        offsets, gi = [], 0
        for g in self.seg_groups[:-1]:
            gi += len(g)
            offsets.append(self.trans_side(self.scenes[gi]))
        label_idx = None
        title_idxs = []
        if self.mode in ("preview", "proof"):
            label_idx = len(seg_files)
            inputs += ["-i", str(self.label_png())]
            for i, sc in enumerate(self.scenes):
                title = sc.get("title") or sc.get("label")
                if title:
                    title_idxs.append((len(seg_files) + 1 + len(title_idxs),
                                       title, sc["start"], sc["end"]))
                    inputs += ["-i", str(self.scene_title_png(title))]
        audio_idx = None
        _next_idx = len(seg_files) + (1 if label_idx is not None else 0) + len(title_idxs)
        if audio:
            audio_idx = _next_idx; _next_idx += 1
            inputs += ["-i", str(audio)]
        subtitle_idx = None
        if mux_subtitle:
            subtitle_idx = _next_idx
            inputs += ["-i", str(mux_subtitle)]
        filters = []
        cur, acc = "0:v", seg_files[0][1]
        for i, (_, d) in enumerate(seg_files[1:], 1):
            xf = 2 * offsets[i - 1]
            nxt = f"fxf{i}"
            filters.append(f"[{cur}][{i}:v]xfade=transition=fade:duration={xf:.3f}:"
                           f"offset={acc - xf:.3f}[{nxt}]")
            acc = acc + d - xf
            cur = nxt
        if label_idx is not None:
            filters.append(f"[{label_idx}:v]loop=loop=-1:size=1:start=0,fps={FPS}[lbl]")
            filters.append(f"[{cur}][lbl]overlay=0:0[vlab]")
            cur = "vlab"
            # title per scene di bawah label global, tampil hanya di rentang scene-nya
            title_y = max(28, int(96 * self.W / 1920.0))
            for j, (tidx, _title, t0, t1) in enumerate(title_idxs):
                filters.append(f"[{tidx}:v]loop=loop=-1:size=1:start=0,fps={FPS}[ttl{j}]")
                filters.append(
                    f"[{cur}][ttl{j}]overlay=0:{title_y}:"
                    f"enable='between(t,{t0:.3f},{max(t0, t1 - 0.01):.3f})'[vttl{j}]")
                cur = f"vttl{j}"
        # subtitle TIDAK dibakar ke video (aturan Arthur 2026-12-21):
        # file ASS/SRT terpisah diekspor sejajar nama video di bawah.
        filters.append(f"[{cur}]format=yuv420p[vout]")
        script = self.work / "filter_final.txt"
        script.write_text(";\n".join(filters))
        with Phase("encode final"):
            run(["ffmpeg", "-y", "-v", "error", *filter_threads(), *inputs,
             fc_opt(), str(script),
             "-map", "[vout]",
             *([ "-map", f"{audio_idx}:a"] if audio else ["-an"]),
             *([ "-map", f"{subtitle_idx}:s",
                 "-c:s", "mov_text",
                 "-metadata:s:s:0",
                 f"language={language_stream_code(self.language)}",
                 "-metadata:s:s:0",
                 f"title={language_label(self.language, self.language_specs.get(self.language))}"]
               if subtitle_idx is not None else []),
             "-t", f"{self.duration:.3f}",
             "-c:v", "libx264", "-preset", self.fin_preset, "-crf", self.fin_crf,
             "-pix_fmt", "yuv420p", "-r", str(FPS),
             *([ "-c:a", "aac", "-b:a", self.audio_bitrate,
                 "-ar", str(self.sample_rate), "-ac", "2"]
               if audio else []),
             "-movflags", "+faststart", str(out)],
            "final encode bersih" + (" + AAC256" if audio else " bisu"),
            total_s=self.duration,
            base_pct=85, span_pct=15)
        _atomic_write_text(final_meta, json.dumps(
            {"hash": final_hash, "duration": self.duration}))
        return out

    def segment_bounds(self):
        """[(start,end)] tiap segmen dari timeline (batas scene)."""
        return [(g[0]["start"], g[-1]["end"]) for g in self.seg_groups]

    def render_merge_ready_segment(self, gi, outdir=None):
        """Render satu segmen sebagai file merge-ready: potongan persis
        [start,end) video final (termasuk separuh crossfade biasa di
        kedua batas, dari checkpoint segmen tetangga) + audio slice, encode
        parameter identik antar-segmen (960x540 draft, CRF final,
        yuv420p 30fps, AAC 256k 48kHz stereo, keyframe di frame 0)
        sehingga merge cukup stream-copy tanpa re-encode."""
        offsets, n = [], 0
        for g in self.seg_groups:
            offsets.append(n); n += len(g)
        idxs = [j for j in (gi - 1, gi, gi + 1)
                if 0 <= j < len(self.seg_groups)]
        seg_files = {j: self.render_segment(j, self.seg_groups[j],
                                            offsets[j]) for j in idxs}
        audio = self.build_audio()
        start, end = self.segment_bounds()[gi]
        hb = 0.0 if gi == 0 else self.trans_side(self.seg_groups[gi][0])
        # rantai xfade checkpoint tetangga -> trim ke [start,end)
        inputs, filters = [], []
        for j in idxs:
            inputs += ["-i", str(seg_files[j][0])]
        cur, acc = "0:v", seg_files[idxs[0]][1]
        # waktu mulai rantai: batas segmen pertama di rantai - handle-nya
        chain_start = self.segment_bounds()[idxs[0]][0] - (
            0.0 if idxs[0] == 0 else self.trans_side(self.seg_groups[idxs[0]][0]))
        for k, j in enumerate(idxs[1:], 1):
            xf = 2 * self.trans_side(self.seg_groups[j][0])
            nxt = f"sxf{k}"
            filters.append(f"[{cur}][{k}:v]xfade=transition=fade:"
                           f"duration={xf:.3f}:offset={acc - xf:.3f}[{nxt}]")
            acc = acc + seg_files[j][1] - xf
            cur = nxt
        trim0 = start - chain_start
        filters.append(f"[{cur}]trim=start={trim0:.3f}:duration={end-start:.3f},"
                       f"setpts=PTS-STARTPTS,format=yuv420p[vout]")
        audio_idx = len(idxs)
        inputs += ["-i", str(audio)]
        filters.append(f"[{audio_idx}:a]atrim=start={start:.3f}:end={end:.3f},"
                       f"asetpts=PTS-STARTPTS[aout]")
        outdir = (Path(outdir) if outdir else
                  self.output_dir / "segments" / self.part)
        outdir.mkdir(parents=True, exist_ok=True)
        out = outdir / f"seg{gi:03d}.mp4"
        script = self.work / f"filter_mergeseg{gi:03d}.txt"
        script.write_text(";\n".join(filters))
        run(["ffmpeg", "-y", "-v", "error", *filter_threads(),
             *inputs, fc_opt(), str(script),
             "-map", "[vout]", "-map", "[aout]",
             "-t", f"{end-start:.3f}",
             "-c:v", "libx264", "-preset", self.fin_preset,
             "-crf", self.fin_crf, "-pix_fmt", "yuv420p", "-r", str(FPS),
             "-g", "250", "-sc_threshold", "0",
             "-force_key_frames", "expr:eq(n,0)",
             "-video_track_timescale", "30000",
             "-c:a", "aac", "-b:a", self.audio_bitrate, "-ar", str(self.sample_rate), "-ac", "2",
             "-movflags", "+faststart", str(out)],
            f"segment merge-ready {gi+1}/{len(self.seg_groups)}",
            total_s=end - start)
        print(f"segment {gi+1} [{start:.2f}-{end:.2f}] -> {out} "
              f"dur={probe_dur(out):.3f}s size={out.stat().st_size}",
              flush=True)
        return out

    def merge_segments(self, segdir=None, out=None):
        """Merge stream-copy semua segNNN.mp4 merge-ready jadi part utuh.
        Cek parameter encode identik + durasi total + sambungan."""
        segdir = Path(segdir) if segdir else self.output_dir / "segments" / self.part
        files = sorted(segdir.glob("seg*.mp4"))
        if len(files) != len(self.seg_groups):
            raise SystemExit(f"merge: {len(files)} file segment di {segdir}, "
                             f"harap {len(self.seg_groups)}")
        def params(f):
            r = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries",
                 "stream=codec_name,width,height,pix_fmt,r_frame_rate,"
                 "sample_rate,channels", "-of", "json", str(f)],
                capture_output=True, text=True)
            return json.loads(r.stdout)["streams"]
        base = params(files[0])
        total = 0.0
        for f in files:
            if params(f) != base:
                raise SystemExit(f"merge: parameter encode beda di {f.name}")
            total += probe_dur(f)
        out = Path(out) if out else self.output_dir / \
            f"draft-v5g02-{self.part}-{self.W}x{self.H}-merged.mp4"
        lst = self.work / "merge_list.txt"
        lst.write_text("".join(f"file '{f.resolve()}'\n" for f in files))
        run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
             "-i", str(lst), "-c", "copy", "-movflags", "+faststart",
             str(out)], "merge stream-copy", total_s=total)
        dur = probe_dur(out)
        print(f"merge {len(files)} segment stream-copy -> {out} "
              f"dur={dur:.3f}s (jumlah segment {total:.3f}s, "
              f"timeline {self.duration:.3f}s) size={out.stat().st_size}",
              flush=True)
        if abs(dur - self.duration) > 1.0:
            raise SystemExit("merge: durasi hasil beda >1dtk dari timeline")
        return out

    def _verify_all_outputs(self, silent_video, full_mixes,
                            subtitle_files, merged_video):
        """Verifikasi durasi output mode all (Arthur 2026-12-31).

        Video bisu, tiap full mix, subtitle, dan video gabungan
        bahasa terpilih wajib match durasi timeline; mismatch =
        berhenti dengan laporan, bukan output drift diam-diam."""
        problems = []
        def _check(label, path, tolerance):
            dur = probe_dur(path)
            print(f"verifikasi durasi {label}: {dur:.3f} dtk "
                  f"(timeline {self.duration:.3f} dtk)", flush=True)
            if abs(dur - self.duration) > tolerance:
                problems.append(
                    f"{label} {Path(path).name} durasi {dur:.3f} dtk, "
                    f"timeline {self.duration:.3f} dtk")
            return dur
        _check("video bisu", silent_video, 1.0)
        _probe = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "a",
             "-show_entries", "stream=index", "-of", "csv=p=0",
             str(silent_video)], capture_output=True, text=True)
        if (_probe.stdout or "").strip():
            problems.append(
                f"video bisu {Path(silent_video).name} masih punya "
                "stream audio")
        for lang, path in full_mixes.items():
            _check(f"full mix {lang}", path, 0.35)
        _check(f"video gabungan {self.language}", merged_video, 1.0)
        for lang, paths in subtitle_files.items():
            for path in paths:
                if Path(path).suffix.lower() != ".srt":
                    continue
                ends = re.findall(
                    r"-->\s*(\d+):(\d+):(\d+),(\d+)",
                    Path(path).read_text(encoding="utf-8"))
                if not ends:
                    problems.append(f"subtitle {lang} {Path(path).name} "
                                    "tidak punya cue")
                    continue
                h, m, sec, ms = (int(x) for x in ends[-1])
                last = h * 3600 + m * 60 + sec + ms / 1000.0
                print(f"verifikasi subtitle {lang}: cue terakhir "
                      f"selesai {last:.3f} dtk "
                      f"(timeline {self.duration:.3f} dtk)", flush=True)
                if last > self.duration + 0.35:
                    problems.append(
                        f"subtitle {lang} {Path(path).name} cue "
                        f"terakhir {last:.3f} dtk melewati timeline "
                        f"{self.duration:.3f} dtk")
        if problems:
            raise SystemExit(
                "render-mode all: output tidak match durasi:\n  "
                + "\n  ".join(problems))
        return True

    def run_all(self):
        """Render penuh. Ringkasan profiling per fase dicetak di
        akhir (LOTM_PROFILE=1) — alat untuk Enhancement-1
        (profiling dulu, baru optimasi)."""
        try:
            result = self._run_all()
            self._donation_step(result)
            return result
        finally:
            print_profile()

    def _donation_step(self, result):
        """Potongan thanks donasi sesudah render part penuh.

        Hanya production part penuh (bukan scene/context/draft/
        preview). Tanpa screenshot = tidak ada apa-apa, video utama
        apa adanya. Ada screenshot: potongan thanks terpisah
        parameter persis final utama dibuat di output/; append
        (config donation.append / --donation-append) menggabung
        stream-copy jadi file baru, video utama tidak disentuh.
        Mode all/video: hanya potongan terpisah (durasi track
        YouTube tidak boleh berubah diam-diam)."""
        if self.mode != "production" or self.scene_sel:
            return None
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import donation as don_mod
        dcfg = don_mod.donation_config(self.cfg)
        enabled = (dcfg.get("enabled", True)
                   if self.donation_opt is None else self.donation_opt)
        if not enabled:
            return None
        images = don_mod.find_donation_images(
            self.project_root, self.cfg,
            explicit=self.donation_image)
        if not images:
            print("donasi: tidak ada screenshot di "
                  f"{dcfg.get('dir') or 'assets/donation'}; "
                  "video apa adanya tanpa potongan thanks",
                  flush=True)
            return None
        music = self.tl.get("music", {}) or {}
        out = self.output_dir / (
            f"thanks-donation-{self.part}-{self.language}-"
            f"{self.W}x{self.H}.mp4")
        info = don_mod.render_thanks_segment(
            self.project_root, self.cfg, out, images,
            music_file=music.get("file"),
            music_volume=music.get("gain"),
            narration_file=self.donation_narration,
            width=self.W, height=self.H, fps=self.fps,
            work_dir=self.work / "donation")
        append = (dcfg.get("append", False)
                  if self.donation_append_opt is None
                  else self.donation_append_opt)
        main_out = result if isinstance(result, Path) else None
        if append and main_out is not None:
            joined = main_out.with_name(
                main_out.stem + "-with-donation.mp4")
            don_mod.concat_copy(main_out, info["path"], joined)
            print("donasi: hasil gabungan stream-copy "
                  f"{joined} (video utama tetap {main_out})",
                  flush=True)
        elif append:
            print("donasi: append diminta tapi mode "
                  f"{self.render_mode} menghasilkan track terpisah; "
                  "potongan thanks tidak digabung otomatis, "
                  "gabung manual -c copy (README)", flush=True)
        else:
            print("donasi: potongan thanks terpisah siap gabung "
                  "-c copy (README); video utama tidak diubah",
                  flush=True)
        return info

    def _run_all(self):
        print(f"mode={self.mode} part={self.part} scenes={len(self.scenes)} "
              f"segments={len(self.seg_groups)} duration={self.duration:.1f}s "
              f"out={self.W}x{self.H} canvas={self.CW}x{self.CH} (SS={self.ss}) "
              f"jobs={self.jobs}", flush=True)
        offsets, n = [], 0
        for g in self.seg_groups:
            offsets.append(n); n += len(g)
        # Progress granular: bobot segmen = durasi video segmen,
        # persen 0..80 naik mengikuti frame tiap segmen.
        _weights = []
        for _gi, _g in enumerate(self.seg_groups):
            _w = sum(s["end"] - s["start"] for s in _g)
            if _gi > 0:
                _w += self.trans_side(_g[0])
            if _gi < len(self.seg_groups) - 1:
                _w += self.trans_side(self.scenes[offsets[_gi] + len(_g)])
            _weights.append(_w)
        self.progress = RenderProgress(_weights, span_pct=80.0)
        print(f"0.0% mulai render {len(self.seg_groups)} segmen "
              f"({sum(_weights):.1f}dtk video terpilih)", flush=True)
        if self.jobs > 1 and len(self.seg_groups) > 1:
            with ThreadPoolExecutor(max_workers=self.jobs) as ex:
                seg_files = list(ex.map(
                    lambda a: self.render_segment(a[0], a[1], a[2]),
                    [(i, g, offsets[i]) for i, g in enumerate(self.seg_groups)]))
        else:
            seg_files = [self.render_segment(i, g, offsets[i])
                         for i, g in enumerate(self.seg_groups)]
        print("80.0% semua segmen selesai", flush=True)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        if self.render_mode == "video":
            print("81.0% audio video: BGM + SFX saja, tanpa narator; "
                  "pause oneshot mengikuti timing bahasa "
                  f"{self.language}", flush=True)
            audio = self.build_audio(
                layers="bgm-sfx", out_name="mix-bgm-sfx.wav",
                progress_base=81.0, progress_span=4.0)
            return self.assemble(seg_files, audio, [])
        if self.render_mode == "all":
            # Mode all YouTube (Arthur 2026-12-31): satu video BISU,
            # full mix narator+BGM+SFX terpisah per bahasa, subtitle
            # terpisah per bahasa, plus video gabungan dengan full
            # mix bahasa terpilih (--language). Bahasa mengikuti
            # timeline: lama id+en, baru id+en+en-gb (EN Amerika
            # tetap, en-gb tambahan terpisah, tidak menimpa).
            langs = self.all_languages()
            print("81.0% semua elemen terpisah: video bisu, full mix "
                  + "+".join(langs) + ", subtitle "
                  + "+".join(langs)
                  + f", gabungan {self.language}", flush=True)
            import shutil
            full_mixes, subtitle_files, outputs = {}, {}, []
            _span = 13.0 / max(1, len(langs))
            for _li, lang in enumerate(langs):
                mix = self.build_audio(
                    layers="full", language=lang,
                    out_name=f"mix-full-{lang}.wav",
                    progress_base=81.0 + _li * _span,
                    progress_span=_span)
                dest = self._encode_audio_output(
                    mix, self.output_dir /
                    self._output_stem(f'-audio-full-{lang}'))
                full_mixes[lang] = dest
                outputs.append(dest)
                subtitle_files[lang] = []
                for sub in self.build_subtitles(language=lang):
                    sdest = self.output_dir / (
                        f"{self._output_stem(f'-subtitle-{lang}')}"
                        f"{sub.suffix}")
                    shutil.copyfile(sub, sdest)
                    subtitle_files[lang].append(sdest)
                    outputs.append(sdest)
            silent_video = self.assemble(
                seg_files, None, [],
                out_name=(f"{self._output_stem('-video-silent')}"
                          f"-{self.W}x{self.H}.mp4"))
            merged_video = self.assemble(
                seg_files, full_mixes[self.language], [],
                out_name=(f"{self._output_stem(f'-merged-{self.language}')}"
                          f"-{self.W}x{self.H}.mp4"))
            outputs = [silent_video, merged_video] + outputs
            self._verify_all_outputs(silent_video, full_mixes,
                                     subtitle_files, merged_video)
            for out in outputs:
                print(f"output terpisah: {out} "
                      f"size={out.stat().st_size}", flush=True)
            return outputs
        print("81.0% tahap audio: mix narasi + musik + SFX", flush=True)
        audio = self.build_audio()
        print("84.0% tahap subtitle terpisah", flush=True)
        with Phase("subtitle terpisah"):
            subtitles = self.build_subtitles()
        print("85.0% tahap assembling + final encode", flush=True)
        if self.render_mode == "merge-all":
            # Tepat satu bahasa: narator + subtitle bahasa terpilih
            # ikut di-mux sebagai track subtitle pilihan (bukan
            # burned); file ASS/SRT terpisah tetap diekspor.
            return self.assemble(seg_files, audio, subtitles,
                                 mux_subtitle=subtitles[1])
        return self.assemble(seg_files, audio, subtitles)
