"""Unit test layout portrait Shorts 9:16 (Arthur, 2026-12-31).

Jalankan: python3 -m unittest scripts.test_portrait -v
Tidak butuh aset project: sprite_aspect di-mock lewat cache.
"""
import unittest

from scripts import render_v5 as rv


def _chars(sizes):
    chars = []
    for i, size in enumerate(sizes):
        c = {"file": f"assets/characters/tokoh{i}_default_{size}_01.png",
             "size": size, "height": 700}
        rv._SPRITE_ASPECT_CACHE[str(rv.ROOT / c["file"])] = 0.55
        chars.append(c)
    return chars


class PortraitLayoutTest(unittest.TestCase):
    def test_satu_center_agak_atas(self):
        chars = rv.layout_sprites_portrait(_chars(["medium"]))
        self.assertAlmostEqual(chars[0]["cx"], 540, delta=2)
        self.assertLess(chars[0]["cy"], 1920 * 0.45)
        self.assertEqual(chars[0]["height"], 860)

    def test_dua_diagonal_berhadapan(self):
        chars = rv.layout_sprites_portrait(_chars(["medium", "medium"]))
        self.assertLess(chars[0]["cx"], 540)
        self.assertGreater(chars[1]["cx"], 540)
        self.assertLess(chars[0]["cy"], chars[1]["cy"])
        # bawah sprite terakhir aman di atas zona subtitle
        self.assertLess(chars[1]["cy"] + chars[1]["height"] / 2,
                        1920 * 0.85)

    def test_tiga_empat_diagonal_bertingkat(self):
        for n in (3, 4):
            chars = rv.layout_sprites_portrait(_chars(["medium"] * n))
            cys = [c["cy"] for c in chars]
            self.assertEqual(cys, sorted(cys))
            self.assertLess(chars[-1]["cy"] + chars[-1]["height"] / 2,
                            1920 * 0.88)
            for c in chars:  # top/sides tidak kepotong + margin
                self.assertGreaterEqual(c["cx"] - c["width"] / 2,
                                        rv.PORTRAIT_MARGIN - 1)
                self.assertLessEqual(c["cx"] + c["width"] / 2,
                                     1080 - rv.PORTRAIT_MARGIN + 1)
                self.assertGreaterEqual(c["cy"] - c["height"] / 2,
                                        rv.PORTRAIT_MARGIN - 1)

    def test_sprite_lebar_diskala_tidak_kepotong(self):
        chars = _chars(["large"])
        rv._SPRITE_ASPECT_CACHE[str(rv.ROOT / chars[0]["file"])] = 1.6
        rv.layout_sprites_portrait(chars)
        self.assertLessEqual(chars[0]["width"],
                             1080 - 2 * rv.PORTRAIT_MARGIN + 1)

    def test_position_override_di_clamp(self):
        chars = _chars(["medium", "medium"])
        chars[0]["position"] = {"x": 0.0, "y": 0.0}
        rv.layout_sprites_portrait(chars)
        self.assertGreaterEqual(chars[0]["cx"] - chars[0]["width"] / 2,
                                rv.PORTRAIT_MARGIN - 1)
        self.assertGreaterEqual(chars[0]["cy"] - chars[0]["height"] / 2,
                                rv.PORTRAIT_MARGIN - 1)


class PortraitSlideHorizontalTest(unittest.TestCase):
    """Slide latar portrait kanan-kiri (Arthur koreksi v3):
    canvas lebih lebar dari frame, axis x, kecepatan 36px/dtk
    @1080 lebar, bukan atas-bawah."""

    def _renderer(self):
        r = object.__new__(rv.Renderer)
        r.portrait = True
        r.CW, r.CH = 1080, 1920
        r.ss, r.scale, r.slide_ease = 1.0, 1.0, 1.2
        return r

    def test_bg_travel_axis_x_canvas_lebar(self):
        r = self._renderer()
        bg = r.bg_travel({}, 20.0, scene_index=0)
        self.assertEqual(bg["axis"], "x")
        self.assertEqual(bg["direction"], "right")
        self.assertEqual(bg["sign"], 1)
        self.assertGreater(bg["SW"], r.CW)          # canvas > frame
        self.assertEqual(bg["SH"], r.CH)
        self.assertEqual(bg["excess_x"], int(bg["travel"]))
        self.assertEqual(bg["excess_y"], 0)
        self.assertAlmostEqual(bg["travel"], r.CW * 2 / 3, delta=2)
        self.assertEqual(bg["slide_speed_ref"], 36.0)
        # leg ~20 dtk: pan satu sisi ke sisi lain selama scene
        self.assertAlmostEqual(bg["slide_leg_seconds"], 21.2, delta=0.5)

    def test_arah_bergantian_dan_override(self):
        r = self._renderer()
        bg = r.bg_travel({}, 20.0, scene_index=1)
        self.assertEqual((bg["direction"], bg["sign"]), ("left", -1))
        bg = r.bg_travel({"pan": {"portrait_direction": "left"}},
                         20.0, scene_index=0)
        self.assertEqual(bg["direction"], "left")
        # arah vertikal lama tidak valid lagi -> default kanan
        bg = r.bg_travel({"pan": {"portrait_direction": "down"}},
                         20.0, scene_index=0)
        self.assertEqual(bg["direction"], "right")


if __name__ == "__main__":
    unittest.main()


class PortraitClusterTest(unittest.TestCase):
    def test_tiga_pisah_kanan_kiri_atas_bawah(self):
        chars = rv.layout_sprites_portrait(_chars(["medium"] * 3))
        self.assertLess(chars[0]["cx"], 540)       # kiri-atas
        self.assertGreater(chars[1]["cx"], 540)    # kanan-atas
        self.assertAlmostEqual(chars[0]["cy"], chars[1]["cy"], delta=2)
        self.assertGreater(chars[2]["cy"], chars[0]["cy"])  # bawah

    def test_empat_grid_kuadran(self):
        chars = rv.layout_sprites_portrait(_chars(["medium"] * 4))
        self.assertLess(chars[0]["cx"], 540)
        self.assertGreater(chars[1]["cx"], 540)
        self.assertLess(chars[2]["cx"], 540)
        self.assertGreater(chars[3]["cx"], 540)
        self.assertLess(chars[0]["cy"], chars[2]["cy"])
        self.assertLess(chars[3]["cy"] + chars[3]["height"] / 2,
                        1920 * 0.85)

    def test_cluster_tiga_kiri_atas_satu_kanan_bawah(self):
        chars = _chars(["medium"] * 4)
        for c in chars[:3]:
            c["cluster"] = "kiri-atas"
        chars[3]["cluster"] = "kanan-bawah"
        rv.layout_sprites_portrait(chars)
        # kelompok = satu unit: anggota berdempetan di sekitar anchor
        self.assertLess(max(c["cy"] for c in chars[:3]), 1920 * 0.45)
        self.assertGreater(chars[3]["cx"], 540)
        self.assertGreater(chars[3]["cy"], 1920 * 0.5)
        # berdempetan: jarak antar anggota < lebar sprite (overlap bahu)
        self.assertLess(chars[1]["cx"] - chars[0]["cx"],
                        chars[0]["width"])

    def test_empat_berdempetan_satu_unit_tengah(self):
        chars = _chars(["medium"] * 4)
        for c in chars:
            c["cluster"] = "tengah"
        rv.layout_sprites_portrait(chars)
        mean_cx = sum(c["cx"] for c in chars) / 4
        mean_cy = sum(c["cy"] for c in chars) / 4
        self.assertAlmostEqual(mean_cx, 540, delta=30)
        self.assertAlmostEqual(mean_cy, 1920 * 0.42, delta=80)
        for c in chars:
            self.assertGreaterEqual(c["cx"] - c["width"] / 2,
                                    rv.PORTRAIT_MARGIN - 1)
            self.assertLessEqual(c["cx"] + c["width"] / 2,
                                 1080 - rv.PORTRAIT_MARGIN + 1)

    def test_groups_timeline_portrait_layout(self):
        chars = _chars(["medium"] * 3)
        rv.layout_sprites_portrait(
            chars, portrait_layout={"mode": "cluster",
                                    "groups": [[0, 1], [2]]})
        self.assertLess(chars[0]["cy"], 1920 * 0.45)
        self.assertLess(chars[1]["cy"], 1920 * 0.45)
        self.assertGreater(chars[2]["cy"], 1920 * 0.5)


class PortraitEnterCenterSmoothTest(unittest.TestCase):
    """v4: sprite muncul dari tengah frame lalu glide ke posisi
    akhir 1,2-1,8 dtk, easing smootherstep, subpixel."""

    def test_durasi_glide_per_ukuran(self):
        self.assertEqual(rv.portrait_enter_dur("small"), 1.2)
        self.assertEqual(rv.portrait_enter_dur("medium"), 1.5)
        self.assertEqual(rv.portrait_enter_dur("large"), 1.8)
        for d in rv.PORTRAIT_ENTER_DUR.values():
            self.assertTrue(1.2 <= d <= 1.8)

    def test_mulai_tengah_ke_posisi_akhir(self):
        cx, cy = rv.portrait_glide_exprs(200, 300, 540, 960, 1.0, 1.5)
        # mulai di tengah frame (270, 480), berakhir (200, 300)
        self.assertIn("270.00+(-70.00)", cx)
        self.assertIn("480.00+(-180.00)", cy)
        # easing smootherstep, bukan linear
        self.assertIn("*6-15", cx)
        self.assertIn("clip((t-1.000)/1.500,0,1)", cx)

    def test_posisi_tengah_tetap_di_tempat(self):
        cx, cy = rv.portrait_glide_exprs(272, 478, 540, 960, 0, 1.5)
        self.assertEqual((cx, cy), ("272.00", "478.00"))

    def test_keluar_balik_ke_tengah(self):
        cx, cy = rv.portrait_glide_exprs(400, 700, 540, 960, 5.0, 1.5,
                                         reverse=True)
        self.assertIn("400.00+(-130.00)", cx)
        self.assertIn("700.00+(-220.00)", cy)

    def test_subpixel_chain_exact(self):
        chain = rv.subpixel_shift_chain("(270.00+(10.00)*0.5)",
                                        "(480.00+(-20.00)*0.5)")
        self.assertIn("crop=w=iw:h=ih", chain)
        self.assertIn("exact=1", chain)
        self.assertIn("floor(", chain)
