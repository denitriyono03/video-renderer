#!/usr/bin/env python3
"""Regresi layout story-video-render + bahasa dinamis (2026-12-31).

Menutup: code terpisah dari project (--project), bahasa dari
timeline minimal 1 boleh >2 kode apa pun, 0 bahasa ditolak,
layout assets/languages/<kode>/ + fallback lama, paket zip versi
naik minor tanpa menimpa, migrasi layout dry-run/apply.
Jalankan: ./test.sh
"""
import copy
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.controller import check_project as chk  # noqa: E402
from app.controller import migrate_project_layout as mig  # noqa: E402
from app.controller import package_release as pkg  # noqa: E402
import app as rv  # noqa: E402
from app.repository import timeline_schema as ts  # noqa: E402


def tl_with_languages(langs):
    _p = Path(os.environ.get("LOTM_TIMELINE") or ROOT / "timeline.json")
    if not _p.is_file():
        raise unittest.SkipTest(
            "timeline project tidak ada (code-only); "
            "./test.sh --project <folder group> untuk test penuh")
    tl = json.loads(_p.read_text())
    tl = copy.deepcopy(tl)
    tl["audio"]["languages"] = langs
    tl["audio"]["default_language"] = next(iter(langs), "id")
    return tl


class TestDynamicLanguages(unittest.TestCase):
    def test_one_language(self):
        tl = tl_with_languages(
            {"fr": {"label": "Français",
                    "narration_manifest":
                    "assets/languages/fr/manifest.json"}})
        ts.validate_timeline(copy.deepcopy(tl))
        self.assertEqual([c for c, _ in rv.timeline_languages(tl)],
                         ["fr"])

    def test_more_than_two_languages_any_code(self):
        langs = {c: {"narration_manifest":
                     f"assets/languages/{c}/manifest.json"}
                 for c in ("id", "en", "en-gb", "ja", "zh-tw")}
        tl = tl_with_languages(langs)
        ts.validate_timeline(copy.deepcopy(tl))
        self.assertEqual([c for c, _ in rv.timeline_languages(tl)],
                         ["id", "en", "en-gb", "ja", "zh-tw"])

    def test_zero_languages_rejected(self):
        tl = tl_with_languages({})
        with self.assertRaises(SystemExit):
            rv.timeline_languages(tl)
        with self.assertRaises(ts.TimelineError):
            ts.validate_timeline(copy.deepcopy(tl))
        tl2 = tl_with_languages({"id": {}})
        del tl2["audio"]["languages"]
        del tl2["audio"]["narration_manifest"]
        with self.assertRaises(SystemExit):
            rv.timeline_languages(tl2)

    def test_invalid_and_duplicate_language_rejected(self):
        with self.assertRaises(SystemExit):
            rv.timeline_languages(tl_with_languages({"!!": {}}))
        with self.assertRaises(SystemExit):
            rv.timeline_languages(
                tl_with_languages({"en_gb": {}, "en-gb": {}}))

    def test_manifest_default_new_layout_and_legacy_fallback(self):
        tl = tl_with_languages({"id": {}, "en": {}, "fr": {}})
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.assertEqual(rv.manifest_rel_for(tl, "fr", root),
                             "assets/languages/fr/manifest.json")
            (root / "assets/narration-id").mkdir(parents=True)
            (root / "assets/narration-id/manifest.json").write_text("[]")
            self.assertEqual(rv.manifest_rel_for(tl, "id", root),
                             "assets/narration-id/manifest.json")
            (root / "assets/languages/id").mkdir(parents=True)
            (root / "assets/languages/id/manifest.json").write_text("[]")
            self.assertEqual(rv.manifest_rel_for(tl, "id", root),
                             "assets/languages/id/manifest.json")


class TestProjectSeparation(unittest.TestCase):
    def test_set_project_root_and_config_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            project = Path(d)
            self.assertEqual(rv.set_project_root(project), project)
            self.assertEqual(rv.ROOT, project)
            # Tanpa config di project: config folder code yang dipakai.
            cfg = rv.load_render_config(None, project)
            self.assertIn("resolution", cfg)
            (project / "config.json").write_text(
                json.dumps({"language": "fr", "render_mode": "all"}))
            cfg = rv.load_render_config(None, project)
            self.assertEqual(cfg["language"], "fr")
        rv.set_project_root(None)
        self.assertEqual(rv.ROOT, rv.CODE_ROOT)


class TestPackaging(unittest.TestCase):
    def test_version_bump_and_zip_name(self):
        self.assertEqual(pkg.zip_name("0.01"),
                         "story_video_render_v0_01.zip")
        self.assertEqual(pkg.bump_version("0.01"), "0.02")
        self.assertEqual(pkg.bump_version("0.09"), "0.10")

    def test_zip_code_only_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            dest, md5 = pkg.build_zip(ROOT, d, "0.01")
            self.assertEqual(dest.name, "story_video_render_v0_01.zip")
            self.assertEqual(len(md5), 32)
            with zipfile.ZipFile(dest) as z:
                names = z.namelist()
            self.assertIn("story-video-render/render.sh", names)
            self.assertIn("story-video-render/app/controller/cli.py",
                          names)
            self.assertIn("story-video-render/app/service/video.py",
                          names)
            self.assertIn("story-video-render/tests/test_regression.py",
                          names)
            self.assertFalse(any("/scripts/" in n for n in names))
            self.assertIn("story-video-render/VERSION", names)
            self.assertFalse(any("timeline.json" in n for n in names))
            self.assertFalse(any("/assets/" in n for n in names))
            with self.assertRaises(SystemExit):
                pkg.build_zip(ROOT, d, "0.01")
            dest2, _ = pkg.build_zip(ROOT, d, pkg.bump_version("0.01"))
            self.assertEqual(dest2.name, "story_video_render_v0_02.zip")


class TestMigration(unittest.TestCase):
    def _project(self, d):
        project = Path(d)
        (project / "assets/narration-id").mkdir(parents=True)
        (project / "assets/narration").mkdir(parents=True)
        (project / "assets/narration-id/manifest.json").write_text(
            json.dumps([{"part": 1, "n": 1, "duration": 1.0,
                         "file": "assets/narration-id/p1_t001.flac"}]))
        (project / "assets/narration-id/p1_t001.flac").write_bytes(b"x")
        (project / "assets/narration/manifest.json").write_text("[]")
        (project / "scripts").mkdir()
        (project / "scripts/render_v5.py").write_text("# lama")
        (project / "app/controller").mkdir(parents=True)
        (project / "app/controller/cli.py").write_text("# code")
        (project / "tests").mkdir()
        (project / "tests/test_regression.py").write_text("# test")
        (project / "render.sh").write_text("#!/bin/sh\n")
        tl = {"audio": {"default_language": "id", "languages": {
            "id": {"narration_manifest":
                   "assets/narration-id/manifest.json"},
            "en": {"narration_manifest":
                   "assets/narration/manifest.json"}}}}
        (project / "timeline.json").write_text(json.dumps(tl))
        return project

    def test_dry_run_changes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            project = self._project(d)
            info = mig.plan(project)
            self.assertEqual(info["languages"], ["en", "id"])
            self.assertTrue((project / "assets/narration-id"
                             / "manifest.json").is_file())
            self.assertFalse((project / "assets/languages").exists())

    def test_apply_moves_languages_and_removes_code(self):
        with tempfile.TemporaryDirectory() as d:
            project = self._project(d)
            mig.apply_plan(project, remove_code=True)
            self.assertTrue((project / "assets/languages/id"
                             / "manifest.json").is_file())
            self.assertTrue((project / "assets/languages/id"
                             / "p1_t001.flac").is_file())
            self.assertTrue((project / "assets/languages/en"
                             / "manifest.json").is_file())
            rows = json.loads((project / "assets/languages/id"
                               / "manifest.json").read_text())
            self.assertEqual(rows[0]["file"],
                             "assets/languages/id/p1_t001.flac")
            tl = json.loads((project / "timeline.json").read_text())
            self.assertEqual(
                tl["audio"]["languages"]["id"]["narration_manifest"],
                "assets/languages/id/manifest.json")
            self.assertTrue((project / "timeline.json.bak-layout")
                            .is_file())
            self.assertFalse((project / "scripts").exists())
            self.assertFalse((project / "app").exists())
            self.assertFalse((project / "tests").exists())
            self.assertFalse((project / "render.sh").exists())


class TestDynamicProjectCheck(unittest.TestCase):
    def test_missing_asset_reported_per_category(self):
        with tempfile.TemporaryDirectory() as d:
            project = Path(d)
            _p = Path(os.environ.get("LOTM_TIMELINE")
                      or ROOT / "timeline.json")
            if not _p.is_file():
                self.skipTest("timeline project tidak ada (code-only)")
            tl = json.loads(_p.read_text())
            (project / "timeline.json").write_text(json.dumps(tl))
            errors, _, info = chk.check_project(project)
            self.assertTrue(info["languages"])
            self.assertTrue(any(e.startswith("asset hilang [latar]:")
                                for e in errors))
            self.assertTrue(any(e.startswith("asset hilang [sprite]:")
                                for e in errors))
            self.assertEqual(info["config_source"],
                             "generik folder code")


if __name__ == "__main__":
    unittest.main()
