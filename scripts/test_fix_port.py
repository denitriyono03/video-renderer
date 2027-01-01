#!/usr/bin/env python3
"""Regresi port fix 2026-12-30 ke renderer enhance Claude.

Menutup 4 fix yang diport dari project-v5g02 + preflight libvpx
kondisional. Test perilaku, bukan kosmetik:
  1. lotm_env parsing + _group_scenes menghormati LOTM_SEG_TARGET.
  2. _valid_subsegs: partial tail dibuang, legacy diterima.
  3. Cursor concat narasi durasi aktual (sumber + perilaku hitung).
  4. Cleanup intermediate WAV di build_audio (sumber).
  5. _assemble_chunked ada + assemble dispatch chunked production.
  6. timeline_uses_webm + preflight_env(need_vp9=False) tidak
     menuntut libvpx.
Jalankan: ./test.sh
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import render_v5 as rv  # noqa: E402

SRC = "\n".join(q.read_text() for q in sorted((ROOT / "scripts" / "renderer").glob("*.py")))


def make_mp4(path, seconds):
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
         "-i", "color=black:s=64x64:r=30", "-t", str(seconds),
         "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt",
         "yuv420p", str(path)], check=True)
    return path


class TestLotmEnv(unittest.TestCase):
    def test_parse(self):
        env = {"LOTM_SEG_TARGET": "30", "LOTM_SUBSEG": "7",
               "LOTM_SUBSEG_LEGACY": "15,10", "LOTM_SEG_PRESERVE": "5"}
        with mock.patch.dict(os.environ, env):
            self.assertEqual(rv.lotm_env(),
                             {"seg_target": 30.0, "subseg": 7.0,
                              "legacy": [15.0, 10.0], "preserve": 5})

    def test_garbage_is_zero(self):
        with mock.patch.dict(os.environ, {"LOTM_SUBSEG": "abc",
                                          "LOTM_SEG_PRESERVE": "x"}):
            e = rv.lotm_env()
            self.assertEqual(e["subseg"], 0.0)
            self.assertEqual(e["preserve"], 0)

    def test_group_scenes_env_target(self):
        class R:
            mode = "production"
            scenes = [{"start": i * 20.0, "end": (i + 1) * 20.0}
                      for i in range(6)]
        with mock.patch.dict(os.environ, {"LOTM_SEG_TARGET": "30"}):
            groups = rv.Renderer._group_scenes(R())
        # target 30: 2 scene (40dtk) per grup
        self.assertEqual([len(g) for g in groups], [2, 2, 2])


class TestValidSubsegs(unittest.TestCase):
    def _renderer(self):
        return object.__new__(rv.Renderer)

    def test_partial_tail_discarded(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            make_mp4(d / "sub000.mp4", 7)
            make_mp4(d / "sub001.mp4", 7)
            (d / "sub002.mp4").write_bytes(b"partial-no-moov")
            env = {"subseg": 7.0, "legacy": [15.0, 10.0],
                   "preserve": 5, "seg_target": 30.0}
            valid, offset = self._renderer()._valid_subsegs(d, 21.0, env)
            self.assertEqual(len(valid), 2)
            self.assertAlmostEqual(offset, 14.0, delta=0.6)
            self.assertFalse((d / "sub002.mp4").exists())

    def test_legacy_size_accepted(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            make_mp4(d / "sub000.mp4", 10)
            make_mp4(d / "sub001.mp4", 7)
            env = {"subseg": 7.0, "legacy": [15.0, 10.0],
                   "preserve": 5, "seg_target": 30.0}
            valid, offset = self._renderer()._valid_subsegs(d, 17.0, env)
            self.assertEqual(len(valid), 2)
            self.assertAlmostEqual(offset, 17.0, delta=0.6)


class TestCursorAndCleanupSource(unittest.TestCase):
    def test_cursor_actual_duration(self):
        self.assertIn("cursor += probe_dur(p)", SRC)
        self.assertNotIn('cursor = t["end"]', SRC)

    def test_intermediate_cleanup(self):
        self.assertIn("for _tmp in (narr_raw,", SRC)
        self.assertIn("_tmp.unlink(missing_ok=True)", SRC)


class TestChunkedAssemble(unittest.TestCase):
    def test_method_and_dispatch(self):
        self.assertTrue(hasattr(rv.Renderer, "_assemble_chunked"))
        self.assertIn("final-video-chunks", SRC)
        self.assertIn("self._assemble_chunked(", SRC)

    def test_final_hash_covers_mux_and_cfg(self):
        self.assertIn("content_fingerprint(mux_subtitle)", SRC)
        self.assertIn("self.transition_duration", SRC)


class TestPreflightVp9(unittest.TestCase):
    def test_timeline_uses_webm(self):
        self.assertFalse(rv.timeline_uses_webm({"parts": {}}))
        self.assertTrue(rv.timeline_uses_webm(
            {"parts": {"part1": {"scenes": [
                {"overlays": [{"file": "rain"}]}]}}}))
        self.assertTrue(rv.timeline_uses_webm(
            {"x": "assets/overlays/rain.webm"}))

    def test_no_vp9_needed_without_webm(self):
        # ffmpeg ada tapi decoder list kosong: tanpa need_vp9 lolos,
        # dengan need_vp9 gagal menyebut libvpx.
        fake = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        with mock.patch.object(rv.shutil, "which",
                               return_value="/usr/bin/ffmpeg"), \
                mock.patch.object(rv.subprocess, "run",
                                  return_value=fake):
            self.assertTrue(rv.preflight_env(need_vp9=False))
            with self.assertRaises(SystemExit) as cm:
                rv.preflight_env(need_vp9=True)
            self.assertIn("libvpx", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
