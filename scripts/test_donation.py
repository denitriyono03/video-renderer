#!/usr/bin/env python3
"""Regresi potongan thanks donasi Saweria (Arthur, 2026-12-31).

Menutup: config donation valid/ditolak bila salah, tanpa screenshot
= tidak ada potongan (render apa adanya), screenshot folder/eksplisit
ditemukan, kartu PNG ukuran output, potongan thanks parameter persis
final utama (resolusi/fps/CRF config, AAC 48k stereo, timescale
30000), concat -c copy dengan file parameter sama + durasi jumlah,
subtitle thanks terpisah. Jalankan: ./test.sh
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import donation as don  # noqa: E402
import render_v5 as rv  # noqa: E402

CFG = {
    "resolution": {"width": 640, "height": 360},
    "fps": 30,
    "encode": {"final_crf": 33, "final_preset": "fast"},
    "audio": {"bitrate": "192k", "sample_rate": 48000,
              "loudness_lufs": -16, "true_peak_db": -1},
    "donation": {"enabled": True, "append": False,
                 "dir": "assets/donation", "duration_seconds": 2.5},
}


def _make_image(path, size=(800, 500), color=(250, 246, 238)):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", size, color)
    d = ImageDraw.Draw(im)
    d.rectangle([40, 40, size[0] - 40, 140], fill=(120, 80, 40))
    d.text((60, 80), "SAWERIA CONTOH", fill=(255, 255, 255))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


def _make_wav(path, seconds=3.0, freq=220):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         f"sine=frequency={freq}:sample_rate=48000",
         "-t", str(seconds), "-ac", "2", str(path)],
        check=True, capture_output=True)
    return path


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg tidak ada")
class TestDonation(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="donation-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_config_donation_valid_and_invalid(self):
        rv.validate_render_config(json.loads(json.dumps(CFG)))
        bad = json.loads(json.dumps(CFG))
        bad["donation"]["duration_seconds"] = 999
        with self.assertRaises(SystemExit):
            rv.validate_render_config(bad)
        bad2 = json.loads(json.dumps(CFG))
        bad2["donation"]["append"] = "iya"
        with self.assertRaises(SystemExit):
            rv.validate_render_config(bad2)
        # config bawaan folder code harus selalu valid
        rv.load_render_config(None, ROOT)

    def test_no_image_means_no_segment(self):
        self.assertEqual(
            don.find_donation_images(self.tmp, CFG), [])
        (self.tmp / "assets/donation").mkdir(parents=True)
        self.assertEqual(
            don.find_donation_images(self.tmp, CFG), [])

    def test_find_images_dir_and_explicit(self):
        _make_image(self.tmp / "assets/donation/b.png")
        _make_image(self.tmp / "assets/donation/a.jpg")
        (self.tmp / "assets/donation/catatan.txt").write_text("x")
        found = don.find_donation_images(self.tmp, CFG)
        self.assertEqual([p.name for p in found], ["a.jpg", "b.png"])
        explicit = don.find_donation_images(
            self.tmp, CFG, explicit="assets/donation/b.png")
        self.assertEqual([p.name for p in explicit], ["b.png"])
        with self.assertRaises(SystemExit):
            don.find_donation_images(
                self.tmp, CFG, explicit="assets/donation/hilang.png")

    def test_card_png_size(self):
        img = _make_image(self.tmp / "shot.png")
        card = don.make_card_png([img], self.tmp / "card.png",
                                 640, 360)
        from PIL import Image
        with Image.open(card) as im:
            self.assertEqual(im.size, (640, 360))

    def test_render_segment_params_and_concat_copy(self):
        img = _make_image(self.tmp / "assets/donation/shot.png")
        music = _make_wav(self.tmp / "assets/music.wav")
        out = self.tmp / "output/thanks.mp4"
        info = don.render_thanks_segment(
            self.tmp, CFG, out, [img],
            music_file="assets/music.wav", music_volume=0.4,
            work_dir=self.tmp / "work")
        self.assertAlmostEqual(info["duration"], 2.5, delta=0.35)
        v, a = info["params"]["video"], info["params"]["audio"]
        self.assertEqual((v["codec_name"], v["width"], v["height"],
                          v["pix_fmt"]),
                         ("h264", 640, 360, "yuv420p"))
        self.assertEqual(v["r_frame_rate"], "30/1")
        self.assertEqual(v["time_base"], "1/30000")
        self.assertEqual((a["codec_name"], a["sample_rate"],
                          a["channels"]), ("aac", "48000", 2))
        # "video utama" parameter sama -> concat -c copy sah
        main = self.tmp / "output/main.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
             "color=c=0x2a1f18:s=640x360:r=30", "-f", "lavfi", "-i",
             "sine=frequency=180:sample_rate=48000",
             "-t", "2", "-c:v", "libx264", "-preset", "fast",
             "-crf", "33", "-pix_fmt", "yuv420p", "-r", "30",
             "-g", "250", "-sc_threshold", "0",
             "-force_key_frames", "expr:eq(n,0)",
             "-video_track_timescale", "30000",
             "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
             "-ac", "2", "-movflags", "+faststart", str(main)],
            check=True, capture_output=True)
        joined = don.concat_copy(main, out,
                                 self.tmp / "output/joined.mp4")
        self.assertAlmostEqual(
            joined["duration"],
            joined["main_duration"] + joined["thanks_duration"],
            delta=0.6)

    def test_concat_copy_rejects_mismatched_params(self):
        img = _make_image(self.tmp / "shot.png")
        out = self.tmp / "thanks.mp4"
        don.render_thanks_segment(self.tmp, CFG, out, [img],
                                  work_dir=self.tmp / "work")
        other = self.tmp / "other.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
             "color=c=black:s=320x180:r=30", "-f", "lavfi", "-i",
             "anullsrc=r=48000:cl=stereo", "-t", "1",
             "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-ar", "48000", "-ac", "2", str(other)],
            check=True, capture_output=True)
        with self.assertRaises(SystemExit):
            don.concat_copy(other, out, self.tmp / "joined.mp4")

    def test_narration_extends_duration_and_subtitles(self):
        img = _make_image(self.tmp / "shot.png")
        narr = _make_wav(self.tmp / "narr.wav", seconds=4.0, freq=330)
        cfg = json.loads(json.dumps(CFG))
        cfg["donation"]["narration_text"] = (
            "Terima kasih banyak untuk dukungan kalian. "
            "Sampai jumpa di part berikutnya.")
        out = self.tmp / "thanks-narr.mp4"
        info = don.render_thanks_segment(
            self.tmp, cfg, out, [img], narration_file="narr.wav",
            work_dir=self.tmp / "work")
        self.assertGreaterEqual(info["duration"], 5.8)
        self.assertEqual(len(info["subtitles"]), 2)
        srt = info["subtitles"][0].read_text(encoding="utf-8")
        self.assertIn("Terima kasih banyak", srt)
        self.assertIn("-->", srt)


if __name__ == "__main__":
    unittest.main()
