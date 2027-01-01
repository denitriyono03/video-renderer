#!/usr/bin/env python3
"""Regresi enhance renderer (2026-12-28, Group 14).

Test ini menutup bug yang DIPERBAIKI saat enhance, bukan test
kosmetik. Setiap test dinamai dari gejalanya supaya regresi yang
sama tidak lolos lagi diam-diam.

  1. Normalisasi FLAC narasi batch: opsi encoder harus PER-OUTPUT.
     Opsi global hanya berlaku ke output PERTAMA -> output kedua
     kembali ke blocksize asal (16384) -> concat demuxer membuang
     frame -> narator hilang di scene akhir (bug max_blocksize).
  2. Staging narasi inline (trim/pad di graph mix) harus memberi
     sampel IDENTIK dengan jalur WAV lama.
  3. Scene-jump: music cue harus ikut di-rebase, tidak bunyi di
     detik part lama.
  4. Validasi config: nilai di luar rentang ditolak dengan pesan
     yang menyebut config.json + key + nilai.
  5. Pre-flight: tool eksternal + manifest narasi dicek sebelum
     render panjang.
  6. Checkpoint: aset basi (isi berubah, size/mtime sama) tidak
     boleh dipakai; output final boleh dipakai apa adanya.
  7. Guard durasi audio mix.

Jalankan: ./test.sh  (atau python3 scripts/test_enhance.py)
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import render_v5 as rv  # noqa: E402
from test_regression import fake_renderer, sfx_cfg_or_default  # noqa: E402


def flac(path, frame_size, seconds=2.0, freq=440):
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         f"sine=frequency={freq}:sample_rate=48000", "-t", str(seconds),
         "-ac", "1", "-c:a", "flac", "-frame_size", str(frame_size),
         str(path)], check=True)
    return path


def wav_sine(path, freq=440, seconds=1.0):
    """WAV PCM mono 48k. Ukuran file hanya bergantung durasi,
    bukan isi -> berguna untuk skenario 'tulis ulang dengan
    ukuran sama'."""
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         f"sine=frequency={freq}:sample_rate=48000", "-t", str(seconds),
         "-ac", "1", "-c:a", "pcm_s16le", str(path)], check=True)
    return path


def rewrite_same_size(path, freq):
    """Tulis ulang file dengan durasi sama (ukuran sama) dan
    kembalikan mtime PERSIS -> satu-satunya yang berubah adalah
    isi file. Ini skenario 'aset di-ekspor ulang dalam detik yang
    sama' yang tidak tertangkap size+mtime."""
    st = path.stat()
    wav_sine(path, freq=freq, seconds=1.0)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert path.stat().st_size == st.st_size, "ukuran harus sama"


def streaminfo_blocksize(path):
    """(min_blocksize, max_blocksize) dari STREAMINFO FLAC."""
    b = Path(path).read_bytes()
    assert b[:4] == b"fLaC", "bukan file FLAC"
    off = 4
    hdr = b[off]
    off += 1
    size = int.from_bytes(b[off:off + 3], "big")
    off += 3
    assert (hdr & 0x7F) == 0, "bukan STREAMINFO pertama"
    si = b[off:off + size]
    return (int.from_bytes(si[0:2], "big"),
            int.from_bytes(si[2:4], "big"))


class TestFlacBatchUniform(unittest.TestCase):
    """Bug: normalisasi FLAC narasi multi-output. Opsi encoder
    global (sebelum output pertama) TIDAK berlaku ke output
    kedua -> blocksize 16384 bocor -> concat demuxer buang frame."""

    def test_batch_output_identical_to_single_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            flac(tmp / "a.flac", 8192)
            flac(tmp / "b.flac", 16384)
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(tmp / "a.flac"),
                 "-ar", "48000", "-ac", "1", "-c:a", "flac",
                 "-frame_size", "4096", str(tmp / "single_a.flac")], check=True)
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(tmp / "b.flac"),
                 "-ar", "48000", "-ac", "1", "-c:a", "flac",
                 "-frame_size", "4096", str(tmp / "single_b.flac")], check=True)
            cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(tmp / "a.flac"),
                   "-i", str(tmp / "b.flac")]
            for i, name in enumerate(("batch_a.flac", "batch_b.flac")):
                cmd += ["-map", f"{i}:a", "-ar", "48000", "-ac", "1",
                        "-c:a", "flac", "-frame_size", "4096",
                        str(tmp / name)]
            subprocess.run(cmd, check=True)
            for single, batch in (("single_a.flac", "batch_a.flac"),
                                  ("single_b.flac", "batch_b.flac")):
                self.assertEqual((tmp / single).read_bytes(),
                                 (tmp / batch).read_bytes(),
                                 f"{batch} != {single}")
                self.assertEqual(streaminfo_blocksize(tmp / batch),
                                 (4096, 4096),
                                 f"{batch} blocksize bukan 4096")

    def test_renderer_uses_per_output_encoder_options(self):
        src = "\n".join(q.read_text() for q in sorted((ROOT / "scripts" / "renderer").glob("*.py")))
        # Opsi encoder harus ditulis PER-OUTPUT (tepat sebelum nama
        # file), bukan sebagai opsi global sekali.
        self.assertIn('"-c:a", "flac", "-frame_size", "4096",\n'
                      '                    str(tmp)]', src)
        # Opsi globalSEKALI (setelah -i) = bug: output kedua blocksize
        # asal bocor.
        self.assertNotIn('cmd += ["-ar", str(sample_rate), "-ac", "1",\n'
                         '                        "-c:a", "flac", "-frame_size", "4096"]',
                         src)

    def test_uniform_flac_batch_creates_uniform_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            src = flac(tmp / "a.flac", 8192)
            outp = tmp / "cache" / "u.flac"
            rv.uniform_flac_batch([(src, outp)], sample_rate=48000)
            self.assertTrue(outp.is_file())
            self.assertEqual(streaminfo_blocksize(outp), (4096, 4096))
            # Jalankan lagi: file ada -> tidak di-convert ulang.
            stamp = outp.stat().st_mtime_ns
            rv.uniform_flac_batch([(src, outp)], sample_rate=48000)
            self.assertEqual(outp.stat().st_mtime_ns, stamp)


class TestNarrationStaging(unittest.TestCase):
    """Staging narasi inline (hemat satu pass WAV) wajib memberi
    sampel IDENTIK dengan jalur WAV lama."""

    def _build(self, tmp, staging):
        Path(tmp).mkdir(parents=True, exist_ok=True)
        turns = []
        for i, fs in enumerate((8192, 16384), 1):
            f = flac(Path(tmp) / f"t{i}.flac", fs, seconds=1.0)
            turns.append({"n": i, "start": 0.5 + (i - 1) * 1.0,
                          "end": 0.5 + i * 1.0, "file": str(f)})
        r = fake_renderer(
            language="id", duration=3.0, turns=turns, scenes=[], tl={},
            cfg={}, work=Path(tmp), sample_rate=48000, loudness_lufs=-16.0,
            true_peak_db=-1.0, sfx_cfg=sfx_cfg_or_default(),
            sfx_cfg_path="assets/sfx/sfx_config.json")
        r.resolve = lambda x: Path(x)
        r._asset_stamp = lambda p: f"{Path(p).stat().st_size}"
        r._sfx_ranges = lambda: ([], [])
        r._music_cues = lambda: []
        os.environ["LOTM_NARR_STAGING"] = staging
        try:
            return r.build_audio(layers="narrator", language="id",
                                 out_name="mix.wav")
        finally:
            os.environ.pop("LOTM_NARR_STAGING", None)

    def test_inline_staging_byte_identical_to_wav_staging(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = self._build(Path(tmp) / "a", "inline")
            b = self._build(Path(tmp) / "b", "wav")
            self.assertEqual(Path(a).read_bytes(), Path(b).read_bytes(),
                             "staging inline != staging wav (sampel beda)")


class TestSceneJumpMusicCues(unittest.TestCase):
    """Scene-jump: musik harus ikut di-rebase bersama scene, tidak
    berbunyi di detik part lama."""

    def _renderer(self, tmp):
        sc = [
            {"id": "P1-S001", "start": 0.0, "end": 10.0, "characters": [],
             "sfx_cues": [], "music_cues": [],
             "transition": {"type": "crossfade", "seconds_per_side": 0.6}},
            {"id": "P1-S002", "start": 10.0, "end": 20.0, "characters": [],
             "sfx_cues": [],
             "music_cues": [{"file": "assets/music/rites.mp3",
                             "start_at": 12.0, "end_at": 18.0}],
             "transition": {"type": "crossfade", "seconds_per_side": 0.6}},
            {"id": "P1-S003", "start": 20.0, "end": 30.0, "characters": [],
             "sfx_cues": [], "music_cues": [],
             "transition": {"type": "crossfade", "seconds_per_side": 0.6}},
        ]
        tl = {"parts": {"part1": {"scenes": sc, "turns": [],
                                  "duration": 30.0,
                                  "music_cues": [
                                      {"file": "assets/music/rites.mp3",
                                       "start_at": 25.0, "end_at": 28.0}]}}}
        r = object.__new__(rv.Renderer)
        r.mode = "production"
        r.part = "part1"
        r.tl = tl
        r.scene_sel = [2]
        r.exact_slice = True
        r.context_name = ""
        r.duration = 0.0
        r.scenes = []
        r.turns = []
        return r

    def test_scene_music_cue_rebased_to_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = self._renderer(tmp)
            r._load_scenes(0.0, 0.0)
            self.assertEqual(len(r.scenes), 1)
            cue = r.scenes[0]["music_cues"][0]
            # scene 2 (mulai 10 dtk) dirender dari 0 -> shift -10 dtk
            self.assertAlmostEqual(cue["start_at"], 2.0, places=3)
            self.assertAlmostEqual(cue["end_at"], 8.0, places=3)

    def test_part_music_cue_outside_window_dropped(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = self._renderer(tmp)
            r._load_scenes(0.0, 0.0)
            # cue part 25-28 dtk di luar window scene 2 -> dibuang
            self.assertEqual(r.tl["parts"]["part1"]["music_cues"], [])

    def test_part_music_cue_inside_window_rebased(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = self._renderer(tmp)
            r.tl["parts"]["part1"]["music_cues"] = [
                {"file": "assets/music/rites.mp3",
                 "start_at": 12.0, "end_at": 18.0}]
            r._load_scenes(0.0, 0.0)
            cues = r.tl["parts"]["part1"]["music_cues"]
            self.assertEqual(len(cues), 1)
            self.assertAlmostEqual(cues[0]["start_at"], 2.0, places=3)
            self.assertAlmostEqual(cues[0]["end_at"], 8.0, places=3)


class TestConfigValueValidation(unittest.TestCase):
    """Nilai config di luar rentang harus ditolak SEBELUM render,
    dengan pesan yang menyebut file + key + nilai."""

    def _bad(self, cfg, key):
        with self.assertRaises(SystemExit) as cm:
            rv.validate_render_config(cfg, "config.json")
        self.assertIn(key, str(cm.exception))

    def test_valid_config_passes(self):
        cfg = json.loads((ROOT / "config.json").read_text())
        rv.validate_render_config(cfg, "config.json")

    def test_fps_out_of_range(self):
        self._bad({"fps": 0}, "fps")

    def test_supersample_out_of_range(self):
        self._bad({"supersample": 9.0}, "supersample")

    def test_jobs_negative_is_rejected(self):
        self._bad({"jobs": -1}, "jobs")

    def test_jobs_fractional_is_rejected(self):
        self._bad({"jobs": 2.5}, "jobs")

    def test_jobs_zero_still_accepted(self):
        # Backward compatible: jobs=0 dulu diproses jadi 1 worker,
        # bukan error fatal.
        rv.validate_render_config({"jobs": 0}, "config.json")

    def test_crf_out_of_range(self):
        self._bad({"encode": {"segment_crf": 99}}, "segment_crf")

    def test_sample_rate_out_of_range(self):
        self._bad({"audio": {"sample_rate": 10}}, "sample_rate")

    def test_loudness_out_of_range(self):
        self._bad({"audio": {"loudness_lufs": 5}}, "loudness_lufs")

    def test_oneshot_pause_mode_unknown(self):
        self._bad({"audio": {"oneshot_pause_mode": "duck"}},
                  "oneshot_pause_mode")

    def test_transition_type_unknown(self):
        self._bad({"transition": {"type": "wipe"}}, "transition.type")

    def test_slide_continuation_unknown(self):
        self._bad({"slide": {"continuation": "bogus"}}, "continuation")

    def test_terrain_animation_unknown(self):
        self._bad({"slide": {"terrain_animation": "bogus"}},
                  "terrain_animation")

    def test_error_message_names_file_and_value(self):
        with self.assertRaises(SystemExit) as cm:
            rv.validate_render_config({"fps": 999}, "config.json")
        msg = str(cm.exception)
        self.assertIn("config.json", msg)
        self.assertIn("999", msg)


class TestPreflight(unittest.TestCase):
    """Pre-flight: gagal cepat sebelum render panjang."""

    def test_env_reports_missing_tools(self):
        from unittest import mock
        with mock.patch.object(rv.shutil, "which", return_value=None):
            with self.assertRaises(SystemExit) as cm:
                rv.preflight_env()
        self.assertIn("ffmpeg", str(cm.exception))

    def test_env_passes_with_tools(self):
        with mock_skip_if_no_ffmpeg():
            self.assertTrue(rv.preflight_env())

    def test_manifest_missing_is_reported_with_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            tl = {"audio": {"languages": {"id": {
                "narration_manifest": "assets/narration-id/manifest.json"}}}}
            with self.assertRaises(SystemExit) as cm:
                rv.preflight_manifest(Path(tmp) / "timeline.json", tl, ["id"])
        self.assertIn("manifest.json", str(cm.exception))

    def test_manifest_present_is_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "manifest.json").write_text(json.dumps([{"n": 1}]))
            tl = {"audio": {"languages": {"id": {
                "narration_manifest": str(tmp / "manifest.json")}}}}
            self.assertTrue(rv.preflight_manifest(
                tmp / "timeline.json", tl, ["id"]))

    def test_no_language_declared_is_rejected(self):
        # Arthur 2026-12-31: bahasa dinamis tapi minimal 1 wajib.
        with tempfile.TemporaryDirectory() as tmp:
            tl = {"audio": {}}
            with self.assertRaises(SystemExit) as cm:
                rv.preflight_manifest(
                    Path(tmp) / "timeline.json", tl, ["id"])
            self.assertIn("minimal 1 bahasa", str(cm.exception))

    def test_global_manifest_checked_for_any_language(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            tl = {"audio": {"narration_manifest": "manifest.json",
                            "default_language": "id"}}
            with self.assertRaises(SystemExit) as cm:
                rv.preflight_manifest(tmp / "timeline.json", tl, ["id"])
            self.assertIn("manifest.json", str(cm.exception))

    def test_unknown_language_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            tl = {"audio": {"languages": {"id": {}}}}
            with self.assertRaises(SystemExit) as cm:
                rv.preflight_manifest(Path(tmp) / "timeline.json", tl, ["fr"])
        self.assertIn("fr", str(cm.exception))


class mock_skip_if_no_ffmpeg:
    """Konteks: lewati test kalau ffmpeg tidak ada di mesin."""

    def __enter__(self):
        if not rv.shutil.which("ffmpeg"):
            raise unittest.SkipTest("ffmpeg tidak ada di mesin ini")
        return self

    def __exit__(self, *exc):
        return False


class TestCheckpointIntegrity(unittest.TestCase):
    """Checkpoint: aset basi tidak boleh dipakai; output final
    boleh dipakai apa adanya saat resume."""

    def test_stale_asset_detected_by_content_fingerprint(self):
        fp = {"/a.png": "abc"}
        self.assertTrue(rv.checkpoint_fresh({"content": {"/a.png": "abc"}}, fp))
        self.assertFalse(rv.checkpoint_fresh({"content": {"/a.png": "zzz"}}, fp))

    def test_old_checkpoint_without_content_still_used(self):
        # Backward compatible: checkpoint lama (tanpa sidik jari isi)
        # tetap dipakai supaya tidak render ulang yang valid.
        self.assertTrue(rv.checkpoint_fresh({"hash": "x"}, {"/a.png": "abc"}))

    def test_broken_meta_is_not_fresh(self):
        self.assertFalse(rv.checkpoint_fresh(None, {}))

    def test_content_fingerprint_changes_with_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "f.bin"
            p.write_bytes(b"a" * 100 + b"b" * 100)
            first = rv.content_fingerprint(p)
            p.write_bytes(b"a" * 100 + b"c" * 100)
            self.assertNotEqual(first, rv.content_fingerprint(p))

    def test_probe_dur_cache_invalidated_when_file_rewritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "s.wav"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                            "-i", "anullsrc=r=48000:cl=mono", "-t", "1",
                            "-c:a", "pcm_s16le", str(p)], check=True)
            first = rv.probe_dur(p)
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                            "-i", "anullsrc=r=48000:cl=mono", "-t", "3",
                            "-c:a", "pcm_s16le", str(p)], check=True)
            second = rv.probe_dur(p)
            self.assertAlmostEqual(first, 1.0, delta=0.15)
            self.assertAlmostEqual(second, 3.0, delta=0.15)

    def test_final_output_checkpoint_skips_reencode(self):
        """Encode final (CRF33 atas part penuh) mahal: resume harus
        memakainya output yang sudah ada, bukan render ulang."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            segs = []
            for i in (1, 2):
                s = tmp / f"seg{i}.mp4"
                subprocess.run(
                    ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                     "color=c=black:s=64x64:r=30", "-t", "1",
                     "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt",
                     "yuv420p", "-r", "30", str(s)], check=True)
                segs.append((s, 1.0))
            aud = tmp / "mix.wav"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                            "-i", "anullsrc=r=48000:cl=stereo", "-t", "1.9",
                            "-c:a", "pcm_s16le", str(aud)], check=True)
            scenes = [{"transition": {"type": "cut"}},
                      {"transition": {"type": "cut"}}]
            r = fake_renderer(
                mode="production", part="part1", language="id",
                render_mode="merge", seg_groups=[[s] for s in scenes],
                scenes=scenes, transition_duration=1.2, W=64, H=64,
                fps=30, fin_crf="30", fin_preset="ultrafast",
                audio_bitrate="128k", sample_rate=48000, duration=1.9,
                output_dir=tmp / "out", out_override="",
                scene_sel=None, context_name="", work=tmp,
                lighting={"vignette": "PI/5.5"})
            out = r.assemble(segs, aud, [])
            self.assertTrue(out.is_file())
            stamp = (out.stat().st_size, out.stat().st_mtime_ns)
            out2 = r.assemble(segs, aud, [])
            self.assertEqual((out2.stat().st_size, out2.stat().st_mtime_ns),
                             stamp, "output final di-encode ulang (resume gagal)")

    def test_final_output_checkpoint_rerenders_when_input_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            seg = tmp / "seg.mp4"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                            "-i", "color=c=black:s=64x64:r=30", "-t", "1",
                            "-c:v", "libx264", "-preset", "ultrafast",
                            "-pix_fmt", "yuv420p", "-r", "30", str(seg)],
                           check=True)
            aud = tmp / "mix.wav"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                            "-i", "anullsrc=r=48000:cl=stereo", "-t", "1",
                            "-c:a", "pcm_s16le", str(aud)], check=True)
            r = fake_renderer(
                mode="production", part="part1", language="id",
                render_mode="merge", seg_groups=[[{"transition": {}}]],
                scenes=[{"transition": {}}], transition_duration=1.2, W=64,
                H=64, fps=30, fin_crf="30", fin_preset="ultrafast",
                audio_bitrate="128k", sample_rate=48000, duration=1.0,
                output_dir=tmp / "out", out_override="", scene_sel=None,
                context_name="", work=tmp,
                lighting={"vignette": "PI/5.5"})
            r.assemble([(seg, 1.0)], aud, [])
            out = tmp / "out" / "production-part1-id-merge-64x64.mp4"
            self.assertTrue(out.is_file())
            # audio BERUBAH (isi berbeda -> fingerprint beda) -> hash
            # berubah -> encode ulang. Audio dengan isi IDENTICAL
            # sengaja tidak dipakai: itu bukan perubahan, output
            # lama memang masih valid.
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                            "-i", "anullsrc=r=48000:cl=stereo", "-t", "1.5",
                            "-c:a", "pcm_s16le", str(aud)], check=True)
            before = out.stat().st_mtime_ns
            r.assemble([(seg, 1.0)], aud, [])
            self.assertNotEqual(out.stat().st_mtime_ns, before,
                                "output final tidak di-encode ulang saat "
                                "audio berubah")


class TestAudioDurationGuard(unittest.TestCase):
    def test_short_mix_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "mix.wav"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                            "-i", "anullsrc=r=48000:cl=stereo", "-t", "1",
                            "-c:a", "pcm_s16le", str(p)], check=True)
            r = fake_renderer()
            with self.assertRaises(SystemExit) as cm:
                r._check_audio_duration(p, 5.0)
        self.assertIn("audio mix", str(cm.exception))

    def test_correct_duration_is_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "mix.wav"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                            "-i", "anullsrc=r=48000:cl=stereo", "-t", "2",
                            "-c:a", "pcm_s16le", str(p)], check=True)
            r = fake_renderer()
            self.assertAlmostEqual(r._check_audio_duration(p, 2.0), 2.0,
                                   delta=0.1)


class TestFilterThreads(unittest.TestCase):
    def test_default_uses_ffmpeg_default(self):
        os.environ.pop("LOTM_FILTER_THREADS", None)
        self.assertEqual(rv.filter_threads(), [])

    def test_env_override_wins(self):
        os.environ["LOTM_FILTER_THREADS"] = "6"
        try:
            self.assertEqual(rv.filter_threads(),
                             ["-filter_complex_threads", "6"])
        finally:
            os.environ.pop("LOTM_FILTER_THREADS", None)


class TestProfiler(unittest.TestCase):
    """Enhancement-1: 'profiling dulu'. Profiler harus mengukur
    durasi tiap fase tanpa mengubah hasil render."""

    def setUp(self):
        self._saved = rv._PHASES.copy()
        rv._PHASES.clear()

    def tearDown(self):
        rv._PHASES.clear()
        rv._PHASES.update(self._saved)

    def test_phase_records_duration(self):
        with rv.Phase("uji fase"):
            pass
        items = dict((n, t) for n, t, _c in rv.profile_report())
        self.assertIn("uji fase", items)
        self.assertGreaterEqual(items["uji fase"], 0.0)

    def test_phase_accumulates_same_name(self):
        for _ in range(3):
            with rv.Phase("uji fase"):
                pass
        rows = [(n, t, c) for n, t, c in rv.profile_report()
                if n == "uji fase"]
        self.assertEqual(rows[0][2], 3)

    def test_print_profile_silent_by_default(self):
        import io
        import contextlib
        with rv.Phase("uji fase"):
            pass
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            rv.print_profile()
        self.assertEqual(buf.getvalue(), "")

    def test_print_profile_active_with_env(self):
        import io
        import contextlib
        os.environ["LOTM_PROFILE"] = "1"
        try:
            with rv.Phase("uji fase"):
                pass
            buf = io.StringIO()
            with contextlib.redirect_stderr(buf):
                rv.print_profile()
            self.assertIn("uji fase", buf.getvalue())
        finally:
            os.environ.pop("LOTM_PROFILE", None)


class TestAudioFingerprintCheckpoint(unittest.TestCase):
    """Narasi yang direkam ulang dengan ukuran SAMA (mtime juga
    sama dalam satu detik) harus MENGHANCURKAN checkpoint audio:
    kalau tidak, output masih memuat narasi versi lama."""

    def _renderer(self, tmp, narration):
        turns = [{"n": 1, "start": 0.0, "end": 1.0, "file": str(narration)}]
        r = fake_renderer(
            language="id", duration=1.0, turns=turns, scenes=[], tl={},
            cfg={}, work=Path(tmp), sample_rate=48000, loudness_lufs=-16.0,
            true_peak_db=-1.0, sfx_cfg=sfx_cfg_or_default(),
            sfx_cfg_path="assets/sfx/sfx_config.json")
        r.resolve = lambda x: Path(x)
        r._sfx_ranges = lambda: ([], [])
        r._music_cues = lambda: []
        return r

    def test_same_size_new_content_invalidates_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            nar = tmp / "t.wav"
            wav_sine(nar)
            r = self._renderer(tmp, nar)
            out = r.build_audio(layers="narrator", language="id",
                                out_name="mix.wav")
            before = out.stat().st_mtime_ns
            # Rekam ulang: durasi sama -> ukuran file sama, mtime
            # dikembalikan persis. Hanya ISI yang berubah.
            rewrite_same_size(nar, 880)
            out2 = r.build_audio(layers="narrator", language="id",
                                 out_name="mix.wav")
            self.assertNotEqual(out2.stat().st_mtime_ns, before,
                                "checkpoint audio dipakai lagi untuk "
                                "narasi yang isinya berubah")

    def test_uniform_flac_cache_key_tracks_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            nar = tmp / "t.wav"
            wav_sine(nar)
            r = self._renderer(tmp, nar)
            out = r.build_audio(layers="narrator", language="id",
                                out_name="mix.wav")
            uni = list((tmp / "cache").glob("narr_uniform_*.flac"))
            self.assertTrue(uni, "cache FLAC uniform tidak dibuat")
            rewrite_same_size(nar, 880)
            r.build_audio(layers="narrator", language="id",
                          out_name="mix.wav")
            uni2 = list((tmp / "cache").glob("narr_uniform_*.flac"))
            self.assertEqual(len(uni2), 2,
                             "cache FLAC basi dipakai untuk narasi baru")


if __name__ == "__main__":
    unittest.main(verbosity=2)
