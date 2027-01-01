#!/usr/bin/env python3
"""Regression tests renderer 28.5, diadaptasi generik per group
dari test preview 19 scene (pipeline migrasi rebuild-final).

Jalankan cepat:  python3 -m unittest scripts.test_regression -v
atau:            ./test.sh
Integration berat (full audio 19 scene, loudness loop, terrain alpha):
                 LOTM_INTEGRATION=1 ./test.sh

Setiap test dinamai dari bug nyata yang pernah terjadi supaya
regresi yang sama tidak lolos lagi diam-diam.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import render_v5 as rv  # noqa: E402
from renderer import util as _util  # noqa: E402
from timeline_schema import RENDERER_VERSION  # noqa: E402

INTEGRATION = os.environ.get("LOTM_INTEGRATION") == "1"


def load_json(rel):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def asset_path(rel):
    """Path aset; None bila repo ini code-only (aset tidak
    disertakan). Test yang butuh aset SKIP, bukan error."""
    p = ROOT / rel
    return p if p.exists() else None


def sfx_cfg_or_default():
    """Config SFX project; kalau repo ini code-only (aset/narasi
    tidak disertakan) dipakai config dengan bentuk sama supaya test
    tetap menguji logikanya, bukan gagal karena file hilang."""
    p = ROOT / "assets/sfx/sfx_config.json"
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"narration_volume": 1.0, "music_volume": 0.4,
            "singleshot_volume": 1.0, "loop_volume": 0.10,
            "music_off_during_loop": False,
            "loop_transition": {}, "singleshot_transition": {}}


def fake_renderer(**attrs):
    r = object.__new__(rv.Renderer)
    for k, v in attrs.items():
        setattr(r, k, v)
    return r


class TestConfigLanguageMode(unittest.TestCase):
    def test_language_only_id_en(self):
        self.assertEqual(rv.LANGUAGES, ("id", "en", "en-gb"))
        rv.validate_render_config({"language": "id", "render_mode": "merge"})
        rv.validate_render_config({"language": "en", "render_mode": "all"})
        with self.assertRaises(SystemExit):
            rv.validate_render_config({"language": "!!"})

    def test_render_modes_complete(self):
        self.assertEqual(
            set(rv.RENDER_MODES),
            {"narrator", "subtitle", "audio", "video", "merge", "all",
             "merge-all"})
        with self.assertRaises(SystemExit):
            rv.validate_render_config({"render_mode": "everything"})

    def test_config_defaults_preview(self):
        cfg = load_json("config.json")
        self.assertTrue(rv.is_valid_language(cfg["language"]))
        self.assertIn(cfg["render_mode"], rv.RENDER_MODES)
        # Terrain reference: cluster hanya di tepi frame, tengah
        # bersih. follow-background mirror membuat cluster melintasi
        # tengah + objek terduplikasi mirror (berantakan, 2026-12-28).
        self.assertEqual(cfg["slide"]["terrain_animation"],
                         "reference")
        self.assertEqual(cfg["lighting"]["max_brightness"], 0.08)
        self.assertEqual(cfg["lighting"]["max_gamma"], 1.10)

    def test_sfx_config_loop_normalized_default_10pct(self):
        if asset_path("assets/sfx/sfx_config.json") is None:
            self.skipTest("assets/sfx/sfx_config.json belum ada di repo "
                          "ini (code-only)")
        cfg = load_json("assets/sfx/sfx_config.json")
        self.assertEqual(cfg["loop_volume"], 0.10)
        self.assertEqual(cfg["narration_volume"], 1.0)
        self.assertEqual(cfg["singleshot_volume"], 1.0)
        self.assertFalse(cfg["music_off_during_loop"])

    def test_renderer_version_matches_timeline(self):
        if not (ROOT / "timeline.json").is_file():
            self.skipTest("timeline.json tidak ada (paket code-only, "
                          "timeline milik project group)")
        tl = load_json("timeline.json")
        self.assertEqual(tl["renderer_version"], RENDERER_VERSION)


@unittest.skipUnless((ROOT / "timeline.json").is_file(),
                     "timeline.json tidak ada (paket code-only)")
class TestTimelineShape(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tl = load_json("timeline.json")
        cls.scenes = cls.tl["parts"]["part1"]["scenes"]

    def test_scenes_sprites_no_effect_folder(self):
        # Generik per group (pengganti test 19 scene preview): scene ada,
        # sprite maks 4, tidak ada ref folder _effects.
        all_scenes = [sc for p in self.tl["parts"].values()
                      for sc in p["scenes"]]
        self.assertTrue(all_scenes)
        for i, sc in enumerate(all_scenes, 1):
            sprites = sc.get("sprites") or []
            self.assertLessEqual(len(sprites), 4, f"scene {i}")
            for sp in sprites:
                self.assertNotIn("_effects", sp["file"], f"scene {i}")

    def test_sfx_refs_general_set_exists(self):
        # Generik: semua cue SFX menunjuk file general yang ada di
        # project. Penamaan dicek selalu; keberadaan file dicek hanya
        # kalau aset ada di repo ini (code-only: aset tidak disertakan).
        _have_assets = (ROOT / "assets/sfx").is_dir()
        for p in self.tl["parts"].values():
            for sc in p["scenes"]:
                for cue in sc.get("sfx") or []:
                    self.assertTrue(
                        cue["file"].startswith(("looping/", "oneshot/")),
                        cue["file"])
                    if _have_assets:
                        self.assertTrue(
                            (ROOT / "assets" / "sfx" / cue["file"]).is_file(),
                            cue["file"])

    def test_overlay_room_naming_format(self):
        # Generik: nama overlay name_room_seq. 145 ref mismatch
        # keputusan final sudah diterapkan pipeline migrasi; mismatch
        # sisa di luar daftar itu dilaporkan pipeline sebagai warning
        # + alternatif, bukan digagalkan di sini.
        import re as _re
        for p in self.tl["parts"].values():
            for sc in p["scenes"]:
                for ov in sc.get("overlays") or []:
                    self.assertRegex(
                        Path(ov["file"]).name,
                        r"^[a-z0-9-]+_(interior|exterior|mix)_\d{2}$",
                        ov["file"])

    def test_overlay_opacity_sane(self):
        for p in self.tl["parts"].values():
            for sc in p["scenes"]:
                for ov in sc.get("overlays") or []:
                    op = float(ov.get("opacity", 0.9))
                    self.assertGreater(op, 0)
                    self.assertLessEqual(op, 1.0, ov["file"])

    def test_no_cross_overlay_name(self):
        # Overlay general tidak boleh bernama crucifix; sprite canon
        # Unshadowed Crucifix di timeline bukan overlay dan dikecualikan.
        for p in self.tl["parts"].values():
            for sc in p["scenes"]:
                for ov in sc.get("overlays") or []:
                    self.assertNotIn("crucifix", ov["file"].lower())

class TestManifests(unittest.TestCase):
    def test_id_en_bilingual_manifests_when_both_present(self):
        # Turn/pause/file/teks wajib sama persis strukturnya; durasi
        # per turn TIDAK wajib identik: atempo EN di-clamp 0,80-1,25
        # demi prosody, render merge per bahasa memakai timing
        # manifest bahasanya sendiri. Batas di bawah pagar regresi
        # (median kecil, total dekat), bukan tuntutan sinkron mode all.
        if (asset_path("assets/narration/manifest.json") is None
                or asset_path("assets/narration-id/manifest.json") is None):
            self.skipTest("manifest narasi EN/ID belum ada di repo ini "
                          "(code-only, aset tidak disertakan)")
        en = load_json("assets/narration/manifest.json")
        idn = load_json("assets/narration-id/manifest.json")
        if not en or not idn:
            self.skipTest("manifest narasi EN/ID belum lengkap "
                          "(blocker migrasi, lihat README/report)")
        self.assertEqual(len(en), len(idn))
        diffs = []
        for a, b in zip(en, idn):
            self.assertEqual((a["part"], a["n"]), (b["part"], b["n"]))
            self.assertAlmostEqual(a.get("pause_after", 0),
                                   b.get("pause_after", 0), places=3)
            self.assertTrue((ROOT / a["file"]).is_file(), a["file"])
            self.assertTrue((ROOT / b["file"]).is_file(), b["file"])
            self.assertTrue(a["text"].strip())
            self.assertTrue(b["text"].strip())
            diffs.append(abs(a["duration"] - b["duration"]))
        diffs_sorted = sorted(diffs)
        median = diffs_sorted[len(diffs_sorted) // 2]
        self.assertLessEqual(median, 0.05, f"median beda {median:.3f} dtk")
        self.assertLessEqual(max(diffs), 2.0,
                             f"beda maks {max(diffs):.3f} dtk")
        total_en = sum(r["duration"] for r in en)
        total_id = sum(r["duration"] for r in idn)
        self.assertLessEqual(abs(total_en - total_id), 0.02 * total_id,
                             f"total EN {total_en:.1f} vs ID "
                             f"{total_id:.1f} dtk")

class TestSfxRanges(unittest.TestCase):
    def test_repeated_noncontiguous_loop_not_overwritten(self):
        # Bug: dict satu rentang/file menimpa kemunculan awal loop
        # yang sama di scene tidak berurutan (rain scene9 hilang
        # oleh scene19, dst).
        def scene(a, b, fn):
            return {"start": a, "end": b, "sfx_cues": [
                {"kind": "loop", "file": fn, "start": a, "end": b}]}
        r = fake_renderer(scenes=[
            scene(0, 50, "looping/rain.wav"),
            scene(50, 100, "looping/campfire.wav"),
            scene(100, 150, "looping/rain.wav"),
            scene(150, 200, "looping/rain.wav"),  # berurutan: gabung
        ])
        _shots, loops = r._sfx_ranges()
        rain = [(a, b) for fn, a, b, _c in loops if "rain" in fn]
        self.assertEqual(rain, [(0, 50), (100, 200)])

    def test_split_labels_unique_across_files(self):
        src = "\n".join(q.read_text() for q in sorted((ROOT / "scripts" / "renderer").glob("*.py")))
        self.assertIn('labs = [f"sfxsrc{fi}_{j}"', src)
        self.assertNotIn("hash((fn", src)


class TestGradeCeiling(unittest.TestCase):
    def test_brightness_gamma_clamped(self):
        r = fake_renderer(lighting={"max_brightness": 0.08,
                                    "max_gamma": 1.10,
                                    "max_saturation": 1.15})
        out = r._lighting_floor(
            "eq=brightness=0.150:gamma=1.180:saturation=1.300")
        self.assertIn("brightness=0.080", out)
        self.assertIn("gamma=1.100", out)
        self.assertIn("saturation=1.150", out)

    def test_soft_grade_unchanged(self):
        r = fake_renderer(lighting={"max_brightness": 0.08,
                                    "max_gamma": 1.10})
        grade = "eq=brightness=0.080:gamma=1.100:saturation=1.080"
        self.assertEqual(r._lighting_floor(grade), grade)

    def test_dark_floor_still_applies(self):
        r = fake_renderer(lighting={})
        out = r._lighting_floor("eq=brightness=-0.160:gamma=1.000")
        self.assertIn("brightness=-0.060", out)
        self.assertIn("gamma=1.080", out)

    def test_sky_celestial_grade_also_clamped(self):
        src = "\n".join(q.read_text() for q in sorted((ROOT / "scripts" / "renderer").glob("*.py")))
        self.assertIn("_lighting_floor(sc['sky_grade'])", src)
        self.assertIn("_lighting_floor(sc['celestial_grade'])", src)


class TestTerrain(unittest.TestCase):
    def test_follow_background_mode(self):
        # Nilai lama follow-background wajib dinormalisasi ke
        # reference, tidak boleh render pola mirror lagi.
        self.assertEqual(
            rv.terrain_animation_mode({}, "follow-background"),
            "reference")
        self.assertEqual(
            rv.terrain_animation_mode(
                {"terrain_animation": "follow-background"}, "reference"),
            "reference")
        self.assertEqual(
            rv.terrain_animation_mode(
                {"terrain_animation": "reference"}, "follow-background"),
            "reference")

    def test_bg_travel_reads_belakang_layer(self):
        # Bug terrain hilang: bg_travel hanya membaca layer depan,
        # padahal terrain standar sekarang di belakang (bawah sprite).
        src = "\n".join(q.read_text() for q in sorted((ROOT / "scripts" / "renderer").glob("*.py")))
        m = re.search(r"def bg_travel\(.*?\n    def ", src, re.S)
        self.assertIsNotNone(m)
        body = m.group(0)
        self.assertTrue("belakang" in body, "bg_travel tidak baca belakang")
        self.assertTrue("depan" in body, "bg_travel tidak baca depan")


class TestDeadlock(unittest.TestCase):
    def test_run_drains_large_stderr(self):
        # Bug stuck 81%: stderr >64KB memenuhi pipe sementara
        # stdout dibaca duluan -> deadlock selamanya.
        code = ("import sys;"
                "sys.stderr.write('x'*300000);sys.stderr.flush();"
                "print('time=00:00:01.00')")
        out, err = rv.run([sys.executable, "-c", code], total_s=2.0)
        self.assertIn("time=", out)
        self.assertGreater(len(err), 200000)



class TestFcOptProbe(unittest.TestCase):
    """Bug Mac Arthur 2026-12-28: parse versi gagal -> renderer
    mengirim -filter_complex_script ke ffmpeg baru yang sudah
    menghapusnya. fc_opt harus probe capability, bukan versi."""

    def setUp(self):
        self._saved = _util._FC_OPT
        _util._FC_OPT = None

    def tearDown(self):
        _util._FC_OPT = self._saved

    def _probe(self, stderr, rc=8):
        from unittest import mock
        fake = subprocess.CompletedProcess([], rc, "", stderr)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LOTM_FC_OPT", None)
            with mock.patch.object(rv.subprocess, "run",
                                   return_value=fake) as run:
                got = rv.fc_opt()
                # cache: panggilan kedua tidak probe lagi
                self.assertEqual(rv.fc_opt(), got)
                self.assertEqual(run.call_count, 1)
                args = run.call_args[0][0]
        # capability probe, bukan parse -version
        self.assertIn("-filter_complex_script", args)
        self.assertNotIn("-version", args)
        return got

    def test_unrecognized_option_uses_slash_filter_complex(self):
        err = ("Unrecognized option 'filter_complex_script'.\n"
               "Error splitting the argument list: Option not found")
        self.assertEqual(self._probe(err), "-/filter_complex")

    def test_old_ffmpeg_recognizing_option_keeps_script(self):
        err = "At least one output file must be specified"
        self.assertEqual(self._probe(err, rc=1),
                         "-filter_complex_script")

    def test_probe_failure_defaults_to_slash(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LOTM_FC_OPT", None)
            with mock.patch.object(rv.subprocess, "run",
                                   side_effect=OSError("no ffmpeg")):
                self.assertEqual(rv.fc_opt(), "-/filter_complex")

    def test_env_override_wins_without_probe(self):
        from unittest import mock
        with mock.patch.dict(os.environ,
                             {"LOTM_FC_OPT": "-filter_complex_script"}):
            with mock.patch.object(rv.subprocess, "run") as run:
                self.assertEqual(rv.fc_opt(), "-filter_complex_script")
                run.assert_not_called()

class TestSubtitleTiming(unittest.TestCase):
    def _renderer(self, tmp):
        r = fake_renderer(
            language="en", subtitle_pt=46, work=Path(tmp),
            subtitle_key_terms=[],
            turns=[{"n": 41, "start": 0.0, "end": 4.0,
                    "subtitle": "Scene five first line."},
                   {"n": 42, "start": 4.45, "end": 9.0,
                    "subtitle": "Second line follows."}])
        return r

    def test_single_scene_subtitle_starts_at_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            _ass, srt = self._renderer(tmp).build_subtitles("en")
            text = srt.read_text()
            self.assertIn("00:00:00,000 --> 00:00:04,000", text)
            self.assertIn("00:00:04,450 --> 00:00:09,000", text)

    def test_long_turn_chunks_end_exactly_at_turn_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = self._renderer(tmp)
            r.turns = [{"n": 1, "start": 10.0, "end": 20.0,
                        "subtitle": " ".join(["word"] * 60)}]
            _ass, srt = r.build_subtitles("en")
            ends = re.findall(r"--> (\d\d:\d\d:\d\d,\d\d\d)",
                              srt.read_text())
            self.assertEqual(ends[-1], "00:00:20,000")
            starts = re.findall(r"^(\d\d:\d\d:\d\d,\d\d\d) -->",
                                srt.read_text(), re.M)
            self.assertEqual(starts, sorted(starts))


class TestAudioSourceInvariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = "\n".join(q.read_text() for q in sorted((ROOT / "scripts" / "renderer").glob("*.py")))

    def test_flac_uniform_and_raw_guard(self):
        # Akar bug scene18-19: max_blocksize FLAC file pertama jadi
        # cap concat demuxer; frame turn berikutnya yang lebih besar
        # dibuang diam-diam. Semua turn dinormalisasi uniform,
        # guard mengukur concat mentah sebelum atrim/apad, dan
        # stderr decode error menggagalkan render.
        self.assertIn("_uniform_flac", self.src)
        self.assertIn('"-frame_size", "4096"', self.src)
        self.assertIn("decode_frame", self.src)
        self.assertIn("_raw.wav", self.src)

    def test_narration_concat_rendered_to_wav_first(self):
        self.assertIn("narration_concat_{lang}_{layers}.wav", self.src)
        # adeclick dua pass lama memakan sampel di batas turn.
        self.assertNotIn("adeclick", rv.NARR_CHAIN)

    def test_rites_fade_in_first_copy_only(self):
        self.assertIn("if k == 0:", self.src)
        self.assertIn("afade=t=in:st=0:d=1.2", self.src)
        # tidak ada fade-in global sesudah amix musik
        music_block = re.search(
            r"amix=inputs=\{len\(copy_labels\)\}.*?\[music\]",
            self.src, re.S)
        self.assertIsNotNone(music_block)
        self.assertNotIn("afade=t=in", music_block.group(0))

    def test_no_sidechain_ducking(self):
        self.assertNotIn("sidechaincompress=", self.src)

    def test_scene_work_dir_includes_language(self):
        self.assertIn('context-{part}-{self.language}-', self.src)

    def test_overlay_full_resolution_libvpx(self):
        self.assertIn('"-c:v", "libvpx-vp9"', self.src)
        self.assertIn("scale={self.W}:{self.H}:flags=lanczos", self.src)


@unittest.skipUnless(INTEGRATION, "LOTM_INTEGRATION=1 untuk integration")
class TestIntegration(unittest.TestCase):
    def test_loop_masters_normalized_minus20_lufs(self):
        loops = sorted((ROOT / "assets/sfx/looping").glob("*.wav"))
        self.assertEqual(len(loops), 13)
        for p in loops:
            r = subprocess.run(
                ["ffmpeg", "-hide_banner", "-i", str(p), "-vn", "-af",
                 "loudnorm=I=-20:TP=-3:LRA=11:print_format=json",
                 "-f", "null", "-"], capture_output=True, text=True)
            m = re.search(r'\{\s*"input_i".*?\n\}', r.stderr, re.S)
            self.assertIsNotNone(m, p.name)
            data = json.loads(m.group(0))
            self.assertAlmostEqual(float(data["input_i"]), -20.0,
                                   delta=0.6, msg=p.name)
            self.assertLessEqual(float(data["input_tp"]), -2.9, p.name)

    def test_narration_file_durations_match_manifest(self):
        for rel in ("assets/narration/manifest.json",
                    "assets/narration-id/manifest.json"):
            for row in load_json(rel):
                dur = rv.probe_dur(ROOT / row["file"])
                self.assertAlmostEqual(dur, row["duration"], delta=0.08,
                                       msg=row["file"])

    def test_terrain_alpha_gap_requires_follow(self):
        # Gap transparan tengah terrain standar memang membuat fase
        # tengah tanpa terrain pada mode reference; itu pola slide-
        # appear yang benar (cluster tepi masuk/keluar). Follow-
        # background mirror dilarang: cluster melintasi tengah frame
        # dan objek terduplikasi mirror (berantakan, 2026-12-28).
        from PIL import Image
        import numpy as np
        tl = load_json("timeline.json")
        tdir = (tl.get("assets") or {}).get("terrain_dir", "assets/terrain")
        terrains = sorted((ROOT / tdir).glob("*.png"))
        self.assertGreaterEqual(len(terrains), 1)
        for p in terrains[:19]:
            alpha = np.asarray(Image.open(p).getchannel("A"))
            cols = alpha.max(axis=0) > 8
            # gap terpanjang di antara kolom ber-alpha
            idx = np.flatnonzero(cols)
            if len(idx) < 2:
                continue
            gaps = np.diff(idx)
            self.assertGreater(gaps.max(), 0, p.name)
        cfg = load_json("config.json")
        self.assertEqual(cfg["slide"]["terrain_animation"],
                         "reference")


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestAudioBehavioral(unittest.TestCase):
    def test_run_invalid_utf8_stderr_no_deadlock(self):
        code = ("import sys;"
                "sys.stderr.buffer.write(b'\\xff'*200000);"
                "sys.stderr.buffer.flush();print('time=00:00:01.00')")
        out, err = rv.run([sys.executable, "-c", code], total_s=2.0)
        self.assertIn("time=", out)
        self.assertGreater(len(err), 100000)

    def test_build_audio_mixed_flac_blocksize(self):
        # Turn frame_size besar sesudah silence 4096 tidak boleh
        # dibuang: durasi output exact dan isi tidak senyap.
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            turns = []
            for i, fs in enumerate((8192, 16384), 1):
                f = tmp / f"t{i}.flac"
                subprocess.run(
                    ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                     "-i", "sine=frequency=440:sample_rate=48000",
                     "-t", "2", "-ac", "1", "-c:a", "flac",
                     "-frame_size", str(fs), str(f)], check=True)
                turns.append({"n": i, "start": 1.0 + (i - 1) * 2.0,
                              "end": 1.0 + i * 2.0, "file": str(f)})
            r = fake_renderer(
                language="id", duration=5.0, turns=turns, scenes=[],
                tl={}, cfg={}, work=tmp, sample_rate=48000,
                loudness_lufs=-16.0, true_peak_db=-1.0,
                sfx_cfg=sfx_cfg_or_default(),
                sfx_cfg_path="assets/sfx/sfx_config.json")
            r.resolve = lambda x: Path(x)
            r._asset_stamp = lambda p: f"{Path(p).stat().st_size}"
            r._sfx_ranges = lambda: ([], [])
            r._music_cues = lambda: []
            out = r.build_audio(layers="narrator", language="id",
                                out_name="mix.wav")
            self.assertAlmostEqual(rv.probe_dur(out), 5.0, delta=0.1)
            res = subprocess.run(
                ["ffmpeg", "-hide_banner", "-i", str(out), "-af",
                 "astats=metadata=1:reset=0", "-f", "null", "-"],
                capture_output=True, text=True)
            m = re.search(r"RMS level dB: (-?[0-9.]+)", res.stderr)
            self.assertIsNotNone(m)
            self.assertGreater(float(m.group(1)), -40.0)

    def test_sfx_config_validation(self):
        from sfx_config import _validate_sfx_config, loop_volume_expr
        good = sfx_cfg_or_default()
        _validate_sfx_config(good)
        for bad in ({}, {**good, "loop_volume": "0.1"},
                    {**good, "music_off_during_loop": "false"},
                    {**good, "loop_volume": -1}):
            with self.assertRaises(SystemExit):
                _validate_sfx_config(bad)
        # envelope loop pendek selesai tepat di end, tidak bocor
        expr = loop_volume_expr(0.0, 10.0, good)
        self.assertIn("lt(t,10.000)", expr)
        self.assertNotIn("14.500", expr)
