#!/usr/bin/env python3
"""Regresi mode all tiga bahasa (Arthur 2026-12-31).

Menutup: --language id|en|en-gb, EN Amerika keep + en-gb bahasa
ketiga terpisah, schema timeline en-gb, project lama 2 bahasa tetap
jalan, guard durasi manifest mode all, output mode all = video bisu
+ full mix per bahasa + subtitle per bahasa + gabungan bahasa
terpilih, assemble audio=None (video bisu).
Jalankan: ./test.sh
"""
import copy
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import render_v5 as rv  # noqa: E402
import timeline_schema as ts  # noqa: E402

SRC = "\n".join(q.read_text() for q in sorted((ROOT / "scripts" / "renderer").glob("*.py")))


def rows(*slots):
    return {i + 1: {"duration": d, "pause_after": p}
            for i, (d, p) in enumerate(slots)}


class TestLanguages(unittest.TestCase):
    def test_three_languages(self):
        self.assertEqual(rv.LANGUAGES, ("id", "en", "en-gb"))
        self.assertEqual(ts.LANGUAGES, {"id", "en", "en-gb"})

    def test_normalize_alias(self):
        self.assertEqual(rv.normalize_language("EN-GB"), "en-gb")
        self.assertEqual(rv.normalize_language("en_gb"), "en-gb")
        self.assertEqual(rv.normalize_language("engb"), "en-gb")
        self.assertEqual(rv.normalize_language("id"), "id")
        self.assertEqual(rv.normalize_language("en"), "en")

    def test_config_language_en_gb(self):
        rv.validate_render_config(
            {"language": "en-gb", "render_mode": "all"})
        rv.validate_render_config(
            {"language": "en", "render_mode": "merge"})
        with self.assertRaises(SystemExit):
            rv.validate_render_config({"language": "!!"})

    def test_schema_en_gb_and_old_two_language(self):
        _tlp = Path(os.environ.get("LOTM_TIMELINE")
                    or ROOT / "timeline.json")
        if not _tlp.is_file():
            self.skipTest("timeline project tidak ada (code-only)")
        tl = json.loads(_tlp.read_text())
        ts.validate_timeline(copy.deepcopy(tl))  # lama id+en lolos
        tl3 = copy.deepcopy(tl)
        tl3["audio"]["languages"]["en-gb"] = {
            "label": "English (British)",
            "narration_manifest": "assets/narration-en-gb/manifest.json"}
        ts.validate_timeline(tl3)  # baru id+en+en-gb lolos
        # EN Amerika tetap ada, tidak tertimpa en-gb.
        self.assertEqual(
            tl3["audio"]["languages"]["en"]["narration_manifest"],
            tl["audio"]["languages"]["en"]["narration_manifest"])
        self.assertNotEqual(
            tl3["audio"]["languages"]["en-gb"]["narration_manifest"],
            tl3["audio"]["languages"]["en"]["narration_manifest"])


class TestDurationGuard(unittest.TestCase):
    def test_match_passes(self):
        base = rows((4.0, 0.45), (3.0, 0.45))
        same = rows((4.02, 0.43), (2.98, 0.47))
        self.assertEqual(
            rv.manifest_duration_mismatches(base, same), [])

    def test_per_turn_mismatch_reported(self):
        base = rows((4.0, 0.45), (3.0, 0.45))
        bad = rows((4.6, 0.45), (3.0, 0.45))
        problems = rv.manifest_duration_mismatches(base, bad)
        self.assertTrue(any("turn 1" in x for x in problems))

    def test_cumulative_drift_reported(self):
        base = rows(*[(3.0, 0.45)] * 10)
        bad = rows(*[(3.1, 0.45)] * 10)  # per turn lolos, total +1.0
        problems = rv.manifest_duration_mismatches(base, bad)
        self.assertTrue(any("drift kumulatif" in x for x in problems))

    def test_missing_turn_reported(self):
        problems = rv.manifest_duration_mismatches(
            rows((4.0, 0.45), (3.0, 0.45)), rows((4.0, 0.45)),
            turn_numbers=[1, 2])
        self.assertTrue(any("turn 2 hilang" in x for x in problems))


class TestAllModeSource(unittest.TestCase):
    def test_all_outputs_silent_fullmix_subtitle_merged(self):
        for token in ("-video-silent", "-audio-full-{lang}",
                      "-subtitle-{lang}", "-merged-{self.language}",
                      "layers=\"full\"", "_verify_all_outputs",
                      "_validate_all_language_durations"):
            self.assertIn(token, SRC)
        # Output lama mode all tidak dipakai lagi.
        self.assertNotIn("-video-bgm-sfx", SRC)
        self.assertNotIn("mix-narrator-{lang}", SRC)

    def test_assemble_silent_audio_none(self):
        self.assertIn('"-an"', SRC)
        self.assertIn("if audio else None", SRC)

    def test_normalized_timeline_keeps_audio_languages(self):
        self.assertIn('"audio": tl.get("audio") or {}', SRC)

    def test_merge_mode_kept(self):
        self.assertIn('"merge"', SRC)
        self.assertIn("merge-all", SRC)


if __name__ == "__main__":
    unittest.main()
