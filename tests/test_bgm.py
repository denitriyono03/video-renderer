#!/usr/bin/env python3
"""Regresi BGM dinamis per mood scene (Arthur, 2026-12-31).

Menutup: mapping mood->track config, volume precedence
scene>track>config>gain timeline, default Rites scene tanpa mood,
bgm off = celah senyap, mood tidak dikenal ditolak jelas, scene
berurutan sama digabung kontinu, crossfade graph, schema timeline
mood/bgm scene/context/part, config bgm valid/ditolak, dan
build_audio benar-benar mencampur dua mood bergantian.
Jalankan: ./test.sh
"""
import copy
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.service import bgm  # noqa: E402
import app as rv  # noqa: E402
from app.repository import timeline_schema as ts  # noqa: E402

CFG = {
    "bgm": {
        "enabled": True, "crossfade_seconds": 2.5, "volume": None,
        "default_mood": None, "default_track": None,
        "tracks": {
            "perang": {"file": "assets/bgm/perang.flac",
                       "volume": 0.4, "credit": "orisinal"},
            "horor": "assets/bgm/horor.flac",
            "tenang": {"file": "assets/bgm/tenang.flac",
                       "volume": 0.3},
        },
    }
}


def scenes(*specs):
    out, cursor = [], 0.0
    for spec in specs:
        dur = spec.pop("dur", 10.0)
        out.append({"start": cursor, "end": cursor + dur, **spec})
        cursor += dur
    return out, cursor


class TestBgmPlan(unittest.TestCase):
    def test_mood_mapping_and_default_rites(self):
        sc, dur = scenes({"mood": "perang"}, {}, {"mood": "horor"})
        plan = bgm.plan_bgm_segments(
            sc, CFG, dur, default_file="assets/music/rites.mp3",
            default_volume=0.4)
        self.assertEqual([s["mood"] for s in plan],
                         ["perang", "default", "horor"])
        self.assertEqual(plan[1]["file"], "assets/music/rites.mp3")
        self.assertEqual(plan[0]["volume"], 0.4)

    def test_adjacent_same_mood_merged_continuous(self):
        sc, dur = scenes({"mood": "perang"}, {"mood": "perang"},
                         {"mood": "horor"})
        plan = bgm.plan_bgm_segments(sc, CFG, dur)
        self.assertEqual(len(plan), 2)
        self.assertEqual((plan[0]["start"], plan[0]["end"]), (0.0, 20.0))

    def test_bgm_off_gap_and_volume_precedence(self):
        sc, dur = scenes(
            {"bgm": {"mood": "tenang", "volume": 0.22}},
            {"bgm": "off"},
            {"mood": "tenang"})
        plan = bgm.plan_bgm_segments(sc, CFG, dur,
                                     default_file="rites.mp3",
                                     default_volume=0.4)
        self.assertEqual(len(plan), 2)
        self.assertEqual(plan[0]["volume"], 0.22)   # scene menang
        self.assertEqual(plan[1]["volume"], 0.3)    # track menang
        self.assertEqual((plan[1]["start"], plan[1]["end"]), (20.0, 30.0))

    def test_config_volume_and_default_mood(self):
        cfg = copy.deepcopy(CFG)
        cfg["bgm"]["volume"] = 0.5
        cfg["bgm"]["default_mood"] = "tenang"
        sc, dur = scenes({}, {"mood": "horor"})
        plan = bgm.plan_bgm_segments(sc, cfg, dur,
                                     default_file="rites.mp3",
                                     default_volume=0.4)
        self.assertEqual(plan[0]["mood"], "tenang")
        self.assertEqual(plan[0]["volume"], 0.3)   # track > config
        self.assertEqual(plan[1]["volume"], 0.5)   # config > timeline

    def test_unknown_mood_rejected_clearly(self):
        sc, dur = scenes({"mood": "jazz-fusion"})
        with self.assertRaises(SystemExit) as cm:
            bgm.plan_bgm_segments(sc, CFG, dur)
        self.assertIn("jazz-fusion", str(cm.exception))
        self.assertIn("perang", str(cm.exception))

    def test_override_file_scene(self):
        sc, dur = scenes({"bgm": {"file": "assets/bgm/khusus.flac",
                                  "volume": 0.6}})
        plan = bgm.plan_bgm_segments(sc, CFG, dur)
        self.assertEqual(plan[0]["file"], "assets/bgm/khusus.flac")
        self.assertEqual(plan[0]["volume"], 0.6)

    def test_crossfade_filter_graph(self):
        sc, dur = scenes({"mood": "perang"}, {"mood": "horor"})
        plan = bgm.plan_bgm_segments(sc, CFG, dur)
        inputs, filters, label = bgm.bgm_filter_segments(
            plan, 1, dur, crossfade=2.5, loop_multiplier="1")
        self.assertEqual(label, "bgmdyn")
        self.assertEqual(inputs.count("-stream_loop"), 2)
        joined = ";".join(filters)
        self.assertIn("afade=t=in:st=0:d=2.500", joined)
        self.assertIn("afade=t=out", joined)
        self.assertIn("adelay=8750|8750", joined)  # 10 - 2.5/2

    def test_config_validation(self):
        rv.validate_render_config(copy.deepcopy(CFG))
        bad = copy.deepcopy(CFG)
        bad["bgm"]["crossfade_seconds"] = 99
        with self.assertRaises(SystemExit):
            rv.validate_render_config(bad)
        bad2 = copy.deepcopy(CFG)
        bad2["bgm"]["tracks"]["perang"] = {"volume": 9}
        with self.assertRaises(SystemExit):
            rv.validate_render_config(bad2)
        # config bawaan: bgm ada tapi mati (Rites lama default)
        cfg = rv.load_render_config(None, ROOT)
        self.assertFalse(cfg["bgm"]["enabled"])
        self.assertEqual(
            set(cfg["bgm"]["tracks"]),
            {"perang", "horor", "lucu", "sedih", "tegang",
             "tenang", "misteri", "epik"})

    def test_timeline_schema_mood_bgm(self):
        tl = {
            "schema": "story-2",
            "audio": {"languages": {"id": {}},
                      "music_file": "assets/music/rites.mp3"},
            "sky_presets": {},
            "parts": {"part1": {
                "mood": "misteri",
                "contexts": [{"label": "C1", "scenes": [1, 2],
                              "mood": "tegang"}],
                "scenes": [
                    {"label": "S1", "turns": [1, 1],
                     "background": "a.png", "mood": "perang"},
                    {"label": "S2", "turns": [2, 2],
                     "background": "b.png",
                     "bgm": {"mood": "horor", "volume": 0.3}},
                ]}}}
        ts.validate_timeline(copy.deepcopy(tl))
        bad = copy.deepcopy(tl)
        bad["parts"]["part1"]["scenes"][0]["bgm"] = {"volume": 9}
        with self.assertRaises(ts.TimelineError):
            ts.validate_timeline(bad)
        bad2 = copy.deepcopy(tl)
        bad2["parts"]["part1"]["scenes"][0]["mood"] = 123
        with self.assertRaises(ts.TimelineError):
            ts.validate_timeline(bad2)


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg tidak ada")
class TestBgmBuildAudio(unittest.TestCase):
    def test_build_audio_two_moods_crossfade(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "cache").mkdir()
            # Narasi senyap 12 dtk + dua track nada beda frekuensi
            narr = tmp / "narr.flac"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                 "anullsrc=r=48000:cl=mono", "-t", "12",
                 "-c:a", "flac", "-frame_size", "4096", str(narr)],
                check=True, capture_output=True)
            tracks = {}
            for mood, freq in (("perang", 220), ("horor", 110)):
                p = tmp / f"{mood}.wav"
                subprocess.run(
                    ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                     "-i", f"sine=frequency={freq}:sample_rate=48000",
                     "-t", "4", "-ac", "2", str(p)],
                    check=True, capture_output=True)
                tracks[mood] = {"file": str(p), "volume": 0.5}
            cfg = {"bgm": {"enabled": True, "crossfade_seconds": 2.0,
                           "tracks": tracks}}
            r = object.__new__(rv.Renderer)
            r.language = "id"
            r.duration = 12.0
            r.turns = [{"n": 1, "start": 0.0, "end": 12.0,
                        "file": str(narr)}]
            r.scenes = [
                {"id": "P1-S001", "label": "perang", "start": 0.0,
                 "end": 6.0, "mood": "perang"},
                {"id": "P1-S002", "label": "horor", "start": 6.0,
                 "end": 12.0, "mood": "horor"},
            ]
            r.tl = {"music": {"file": None, "gain": 0.4},
                    "parts": {"part1": {}}}
            r.part = "part1"
            r.cfg = cfg
            r.bgm_opt = None
            r.work = tmp
            r.sample_rate = 48000
            r.loudness_lufs = -16.0
            r.true_peak_db = -1.0
            r.sfx_cfg = {"narration_volume": 1.0, "music_volume": 0.4,
                         "singleshot_volume": 1.0, "loop_volume": 0.1,
                         "music_off_during_loop": False}
            r.sfx_cfg_path = "assets/sfx/sfx_config.json"
            r.resolve = lambda x: Path(x)
            r._asset_stamp = lambda p: str(Path(p).stat().st_size)
            r._sfx_ranges = lambda: ([], [])
            r._music_cues = lambda: []
            out = r.build_audio(layers="full", language="id",
                                out_name="mix-bgm.wav")
            self.assertAlmostEqual(rv.probe_dur(out), 12.0, delta=0.35)
            # Energi nada 220Hz dominan paruh pertama, 110Hz kedua:
            # bandpass + RMS tiap paruh.
            def band_rms(freq, start):
                res = subprocess.run(
                    ["ffmpeg", "-hide_banner", "-ss", str(start),
                     "-t", "4", "-i", str(out), "-af",
                     f"bandpass=f={freq}:w=40,astats=metadata=1:reset=0",
                     "-f", "null", "-"], capture_output=True, text=True)
                m = re.search(r"RMS level dB: (-?[0-9.]+)", res.stderr)
                return float(m.group(1))
            self.assertGreater(band_rms(220, 1), band_rms(110, 1) + 6)
            self.assertGreater(band_rms(110, 7), band_rms(220, 7) + 6)


if __name__ == "__main__":
    unittest.main()
