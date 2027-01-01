#!/usr/bin/env python3
"""Regresi asset mapping JSON v0.08 (Arthur 2027-01-01).

Menutup: assets.json mood umum horror/funny/... ke file BGM,
kunci pendek latar/terrain/sprite/overlay/sky/celestial/sfx/
music/donation, alias kategori + mood Inggris<->Indonesia,
backward compatible nama file lengkap + tanpa mapping, mapping
hilang dilaporkan check_project, config asset_map, inline
timeline, SFX hanya nama file yang berubah.
Jalankan: ./test.sh
"""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.repository import asset_map as am  # noqa: E402
from app.service import bgm  # noqa: E402
from app.controller import check_project as chk  # noqa: E402
import app as rv  # noqa: E402
from app.repository import timeline_schema as ts  # noqa: E402

MAPPING = {
    "bgm": {
        "horror": {"file": "assets/bgm/unseen-horrors.mp3",
                   "volume": 0.35, "credit": "MacLeod"},
        "funny": "assets/bgm/sneaky-snitch.mp3",
        "war": "assets/bgm/five-armies.mp3",
    },
    "background": {"hotel": "assets/backgrounds/hotel_malam.png"},
    "terrain": {"hotel": "assets/terrain/hotel_depan.png"},
    "sprite": {"klein": "assets/characters/klein/klein_biasa.png"},
    "overlay": {"hujan": "assets/overlays/rain_window.webm"},
    "sky": {"malam": "assets/sky/langit_malam.png"},
    "celestial": {"bulan": "assets/sky/bulan_crimson.png"},
    "sfx": {"pintu": "assets/sfx/oneshot/door.wav",
            "hujan": "assets/sfx/looping/rain.wav"},
    "music": {"rites": "assets/music/rites.mp3"},
    "donation": {"saweria": "assets/donation/saweria.png"},
}


def timeline():
    return {
        "schema": "story-2",
        "audio": {"languages": {"id": {}}, "music_file": "rites"},
        "sky_presets": {"malam": {
            "sky": {"layers": [{"file": "malam"}]},
            "celestial_bodies": [{"file": "bulan"}]}},
        "parts": {"part1": {
            "contexts": [{"label": "C1", "scenes": [1, 1]}],
            "scenes": [{
                "label": "S1", "turns": [1, 2], "background": "hotel",
                "terrain": "hotel", "mood": "horror",
                "environment": {"sky_preset": "malam"},
                "sprites": [{"file": "klein", "enter_turn": 1}],
                "overlays": [{"file": "hujan"}],
                "sfx": [{"file": "pintu",
                         "volume": 0.7, "sync_with_sprite": "klein"},
                        {"file": "hujan", "cue_turn": 1}],
            }]}}}


class TestAssetMap(unittest.TestCase):
    def test_expand_short_keys_all_categories(self):
        mapping = am.normalize_mapping(copy.deepcopy(MAPPING))
        tl, errors = am.expand_timeline(timeline(), mapping)
        self.assertEqual(errors, [])
        scene = tl["parts"]["part1"]["scenes"][0]
        self.assertEqual(scene["background"],
                         "assets/backgrounds/hotel_malam.png")
        self.assertEqual(scene["terrain"],
                         "assets/terrain/hotel_depan.png")
        self.assertEqual(scene["sprites"][0]["file"],
                         "assets/characters/klein/klein_biasa.png")
        self.assertEqual(scene["overlays"][0]["file"],
                         "assets/overlays/rain_window.webm")
        self.assertEqual(scene["sfx"][0]["file"],
                         "assets/sfx/oneshot/door.wav")
        self.assertEqual(scene["sfx"][0]["sync_with_sprite"],
                         "assets/characters/klein/klein_biasa.png")
        # SFX: timing/volume tidak disentuh mapping.
        self.assertEqual(scene["sfx"][0]["volume"], 0.7)
        self.assertNotIn("cue_turn", scene["sfx"][0])
        self.assertEqual(tl["audio"]["music_file"],
                         "assets/music/rites.mp3")
        preset = tl["sky_presets"]["malam"]
        self.assertEqual(preset["sky"]["layers"][0]["file"],
                         "assets/sky/langit_malam.png")
        self.assertEqual(preset["celestial_bodies"][0]["file"],
                         "assets/sky/bulan_crimson.png")
        ts.validate_timeline(copy.deepcopy(tl))

    def test_backward_compatible_full_names_and_no_mapping(self):
        tl = timeline()
        tl["parts"]["part1"]["scenes"][0]["background"] = \
            "hotel_malam_kondisi.png"
        mapping = am.normalize_mapping(copy.deepcopy(MAPPING))
        out, errors = am.expand_timeline(copy.deepcopy(tl), mapping)
        self.assertEqual(
            out["parts"]["part1"]["scenes"][0]["background"],
            "hotel_malam_kondisi.png")
        self.assertEqual(errors, [])
        out2, errors2 = am.expand_timeline(copy.deepcopy(tl), {})
        self.assertEqual(out2, tl)
        self.assertEqual(errors2, [])

    def test_missing_key_reported_only_with_mapping(self):
        tl = timeline()
        tl["parts"]["part1"]["scenes"][0]["background"] = "istana"
        mapping = am.normalize_mapping(copy.deepcopy(MAPPING))
        _out, errors = am.expand_timeline(tl, mapping)
        self.assertTrue(any("mapping hilang [background] 'istana'"
                            in e for e in errors))

    def test_mood_aliases_both_directions(self):
        cfg = {"bgm": {"enabled": True, "tracks": {
            "horor": "assets/bgm/horor.flac",
            "funny": "assets/bgm/sneaky.mp3"}}}
        plan = bgm.plan_bgm_segments(
            [{"start": 0, "end": 5, "mood": "horror"},
             {"start": 5, "end": 10, "mood": "lucu"}], cfg, 10)
        self.assertEqual(plan[0]["file"], "assets/bgm/horor.flac")
        self.assertEqual(plan[1]["file"], "assets/bgm/sneaky.mp3")

    def test_mapping_merges_into_config_bgm_and_donation(self):
        cfg = {"bgm": {"enabled": True, "tracks": {
                   "perang": "assets/bgm/perang.flac"}},
               "donation": {"image": "saweria",
                            "music_file": "rites"}}
        mapping = am.normalize_mapping(copy.deepcopy(MAPPING))
        out = am.apply_mapping_to_config(cfg, mapping)
        self.assertEqual(out["bgm"]["tracks"]["horror"]["file"],
                         "assets/bgm/unseen-horrors.mp3")
        # Alias Indonesia ikut terdaftar untuk mood timeline lama.
        self.assertIn("horor", out["bgm"]["tracks"])
        self.assertIn("lucu", out["bgm"]["tracks"])
        self.assertEqual(out["donation"]["image"],
                         "assets/donation/saweria.png")
        self.assertEqual(out["donation"]["music_file"],
                         "assets/music/rites.mp3")
        # Config asli tidak diubah.
        self.assertNotIn("horror", cfg["bgm"]["tracks"])

    def test_category_aliases_and_invalid_rejected(self):
        mapping = am.normalize_mapping(
            {"mood": {"horror": "a.mp3"}, "latar": {"x": "b.png"},
             "karakter": {"klein": "c.png"}, "donasi": {"s": "d.png"}})
        self.assertIn("bgm", mapping)
        self.assertIn("background", mapping)
        self.assertIn("sprite", mapping)
        self.assertIn("donation", mapping)
        with self.assertRaises(SystemExit):
            am.normalize_mapping({"video": {"x": "a.mp4"}})
        with self.assertRaises(SystemExit):
            am.normalize_mapping({"bgm": {"horror": {"volume": 9,
                                                     "file": "a.mp3"}}})

    def test_load_sources_precedence(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "assets.json").write_text(json.dumps(
                {"background": {"hotel": "assets/backgrounds/baru.png"}}))
            tl = {"asset_map": {"background": {
                "hotel": "assets/backgrounds/inline.png",
                "istana": "assets/backgrounds/istana.png"}}}
            cfg = {"asset_map": {"background": {
                "hotel": "assets/backgrounds/config.png"}}}
            mapping = am.load_asset_map(root, cfg=cfg, timeline=tl)
            # assets.json menang, kunci inline lain tetap ada.
            self.assertEqual(mapping["background"]["hotel"],
                             "assets/backgrounds/baru.png")
            self.assertEqual(mapping["background"]["istana"],
                             "assets/backgrounds/istana.png")

    def test_check_project_reports_missing_mapping(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            tl = timeline()
            tl["parts"]["part1"]["scenes"][0]["background"] = "istana"
            (root / "timeline.json").write_text(json.dumps(tl))
            (root / "assets.json").write_text(json.dumps(MAPPING))
            (root / "config.json").write_text(json.dumps(
                {"bgm": {"enabled": True, "tracks": {}}}))
            errors, _warnings, info = chk.check_project(root)
            self.assertTrue(any("mapping hilang [background]"
                                in e for e in errors), errors)
            self.assertTrue(any("asset hilang [mapping bgm.horror]"
                                in e for e in errors), errors)
            self.assertEqual(info["asset_map"]["bgm"], 3)

    def test_config_asset_map_allowed_and_expanded(self):
        cfg = {"asset_map": copy.deepcopy(MAPPING),
               "donation": {"image": "saweria"}}
        rv.validate_render_config(copy.deepcopy(cfg))
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "config.json").write_text(json.dumps(cfg))
            loaded = rv.load_render_config(None, root)
            self.assertEqual(loaded["donation"]["image"],
                             "assets/donation/saweria.png")
            self.assertIn("horror", loaded["bgm"]["tracks"])

    def test_inline_timeline_asset_map_schema(self):
        tl = timeline()
        tl["asset_map"] = copy.deepcopy(MAPPING)
        ts.validate_timeline(copy.deepcopy(tl))
        refs = ts.asset_refs(copy.deepcopy(tl))
        paths = {r["path"] for r in refs}
        self.assertIn("assets/backgrounds/hotel_malam.png", paths)
        self.assertIn("assets/music/rites.mp3", paths)
        bad = timeline()
        bad["asset_map"] = {"video": {"x": "a.mp4"}}
        with self.assertRaises(ts.TimelineError):
            ts.validate_timeline(bad)

    def test_example_file_valid(self):
        raw = json.loads((ROOT / "assets.example.json").read_text())
        mapping = am.normalize_mapping(raw, "assets.example.json")
        for mood in ("horror", "funny", "war", "sad", "tense",
                     "calm", "mystery", "epic"):
            self.assertIn(mood, mapping["bgm"])


if __name__ == "__main__":
    unittest.main()
