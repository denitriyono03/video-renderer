"""Filtergraph dan render segmen video.

Lapisan v0.10 (mirip MVC): kode dipindah apa adanya,
perilaku dan output tidak diubah. Peta folder: ARCHITECTURE.md.
"""
import argparse, hashlib, json, math, os, re, shutil, subprocess, sys, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from ..repository.timeline_schema import RENDERER_VERSION as VERSION
from ..util.util import FPS, _CACHE_CREATE_LOCK, _atomic_save_image, _atomic_write_text, _open_png_rgba, _png_ok, fc_opt
from ..repository.timeline import BG_H_H, BG_H_W, BG_TRAVEL_FRAC, BG_V_H, BG_V_W, SLIDE_MODES, SPRITE_MAX_H, TERRAIN_ANIMATIONS, sprite_exit_vfx, sprite_identity, sprite_vfx_default, terrain_animation_mode
from .layout import PORTRAIT_ENTER_DUR, PORTRAIT_FMT_W, PORTRAIT_MARGIN, SPRITE_LAYOUT_MARGIN, _slide_legs, even, portrait_enter_dur, portrait_glide_exprs, slide_progress_expr, slide_progress_value, smoother_expr, subpixel_shift_chain
from ..util.process import Phase, checkpoint_fresh, content_fingerprint, filter_threads, img_size, lotm_env, probe_dur, run


class VideoMixin:
    """Lapisan video Renderer (method dipindah apa adanya dari render_v5)."""

    def _bg_base_colors(self, path):
        """Base color langit dari warna latar sendiri: rata-rata strip
        atas/bawah latar (aturan sample terakhir)."""
        try:
            from PIL import Image
            with Image.open(path) as im:
                im = im.convert("RGB").resize((64, 64))
                px = list(im.getdata())
            top = px[:64 * 6]; bottom = px[-64 * 6:]
            mean = lambda rows: [round(sum(c[i] for c in rows) / len(rows))
                                 for i in range(3)]
            return {"base_top": mean(top), "base_bottom": mean(bottom)}
        except Exception:
            return {}

    def resolve(self, p):
        """Path aset: absolut, ~/..., atau relatif thd folder timeline.
        Alias terrain: terrain1_<lok>.png (depan) / terrain2_<lok>.png
        (belakang) <-> nama lama terrain-<lok>_depan/_belakang.png,
        dipakai bila file nama yang disebut tidak ada tapi aliasnya ada."""
        if not p:
            return None
        q = Path(os.path.expanduser(p))
        q = q if q.is_absolute() else (self.tl_path.parent / q)
        if not q.exists() and q.parent.name == "terrain":
            m = re.fullmatch(r"terrain-(.+)_(depan|belakang)\.png", q.name)
            if m:
                alt = q.parent / f"terrain{'1' if m.group(2) == 'depan' else '2'}_{m.group(1)}.png"
                if alt.exists():
                    return alt
            m = re.fullmatch(r"terrain([12])_(.+)\.png", q.name)
            if m:
                alt = q.parent / f"terrain-{m.group(2)}_{'depan' if m.group(1) == '1' else 'belakang'}.png"
                if alt.exists():
                    return alt
        return q

    def _double_terrain(self, name):
        """Nama terrain timeline detail -> double lapis terrain1/terrain2
        bila file terrain1_<lokasi>.png + terrain2_<lokasi>.png ada di
        assets/terrain (terrain1=depan/paling atas, terrain2=belakang
        sprite). Nama masukan boleh "terrain-<lokasi>.png",
        "terrain1_<lokasi>.png", "terrain2_<lokasi>.png", atau
        "<lokasi>.png"; nama lama _depan/_belakang dikenali via resolve.
        Selain itu satu lapis file aslinya."""
        stem = name[:-4] if name.endswith(".png") else name
        lok = re.sub(r"^terrain[-_]", "", stem)
        lok = re.sub(r"^(?:[12]_|)", "", lok) if stem.startswith(("terrain1_", "terrain2_")) else lok
        lok = re.sub(r"_(depan|belakang)$", "", lok)
        base = self.tl_path.parent / "assets" / "terrain"
        f1 = f"assets/terrain/terrain1_{lok}.png"
        f2 = f"assets/terrain/terrain2_{lok}.png"
        if self.resolve(f1).exists() and self.resolve(f2).exists():
            # Arthur 2026-12-22: kedua file existing = terrain2 di
            # belakang sprite; terrain1 turunan zoom-crop strip bawah
            # dari terrain2 (f1), render saja, aset tidak diedit.
            return {"belakang": [
                        {"file": f2, "parallax": 0.45, "darken": 0.82,
                         "blur_image": 1.5, "shadow": {"opacity": 0.0},
                         "role": "terrain2"},
                        {"file": f1, "parallax": 0.55, "role": "terrain2",
                         "shadow": {"opacity": 0.30, "blur": 16,
                                    "offset": [24, 28]}}],
                    "depan": {"derived_from": f1, "role": "terrain1_turunan",
                              "edge": "bottom", "zoom": 1.6,
                              "strip_frac": 0.14, "parallax": 0.18}}
        return {"file": f"assets/terrain/{name}"}

    @classmethod
    def sky_name_parts(cls, filename):
        """Parse nama sky standar -> (name, condition, sequence) / None."""
        m = re.fullmatch(r"([a-z]+(?:-[a-z]+)*)_([a-z]+(?:-[a-z]+)*)_(\d{2})\.png",
                         Path(filename).name)
        return m.groups() if m else None

    @staticmethod
    def langit_layers(sc):
        """Sky layers eksplisit timeline story-2 (sudah dinormalisasi
        ke belakang/depan). Indoor tanpa sky kecuali force."""
        lay = sc.get("langit")
        if sc.get("indoor") and not (isinstance(lay, dict)
                                     and lay.get("force")):
            return []
        if not lay:
            return []
        meta = {k: lay[k] for k in ("base_top", "base_bottom",
                                    "sky_fade_px") if k in lay}
        out = []
        for name in ("belakang", "depan"):
            layer = lay.get(name)
            if layer:
                out.append((name, {**meta, **layer}))
        return out

    @classmethod
    def langit_layer(cls, sc):
        layers = cls.langit_layers(sc)
        return layers[0][1] if layers else None

    @classmethod
    def _norm_benda(cls, item):
        """Celestial body timeline -> format internal. Semua posisi,
        ukuran, opacity, parallax, dan effect dari timeline."""
        if isinstance(item, str):
            item = {"file": item}
        item = dict(item)
        f = str(item.get("file") or "")
        if "/" not in f:
            f = f"assets/sky/{f}" + ("" if f.endswith(".png") else ".png")
        item["file"] = f
        item["cx"] = float(item.get("cx", 0.72))
        item["cy"] = float(item.get("cy", 0.27))
        item["ukuran"] = float(item.get("size", item.get("ukuran", 320)))
        item["parallax"] = float(item.get("parallax", 0.0))
        item["opacity"] = float(item.get("opacity", 0.70))
        return item

    @classmethod
    def benda_langit_list(cls, sc):
        lay = sc.get("langit") if isinstance(sc.get("langit"), dict) else {}
        if sc.get("indoor") and not lay.get("force"):
            return []
        raw = sc.get("celestial_bodies") or []
        if isinstance(raw, (str, dict)):
            raw = [raw]
        return [cls._norm_benda(x) for x in raw if x]

    @classmethod
    def efek_cahaya_list(cls, sc, benda=None):
        """Light effects animasi dari timeline: light_effects Scene/
        preset + effect nested tiap celestial body. Tanpa tebakan
        weather/nama file."""
        lay = sc.get("langit") if isinstance(sc.get("langit"), dict) else {}
        if sc.get("indoor") and not lay.get("force"):
            return []
        benda = cls.benda_langit_list(sc) if benda is None else benda
        raw = []
        for body in benda:
            effect = body.get("effect")
            if effect:
                item = dict(effect)
                item.setdefault("cx", body["cx"])
                item.setdefault("cy", body["cy"])
                item.setdefault("size", body["ukuran"] * 2.6)
                raw.append(item)
        lights = sc.get("light_effects") or []
        if isinstance(lights, (str, dict)):
            lights = [lights]
        raw.extend(lights)
        out = []
        for item in raw:
            if isinstance(item, str):
                item = {"type": item}
            item = dict(item)
            b0 = benda[0] if benda else {}
            tipe = item.get("type", item.get("tipe", "glow"))
            item["tipe"] = {"rays": "sinar", "holy": "suci"}.get(
                tipe, tipe)
            item["warna"] = item.get("color", item.get(
                "warna", [255, 220, 150]))
            item["cx"] = float(item.get("cx", b0.get("cx", 0.72)))
            item["cy"] = float(item.get("cy", b0.get("cy", 0.27)))
            item["ukuran"] = float(item.get(
                "size", item.get("ukuran", b0.get("ukuran", 320) * 2.6)))
            item["opacity"] = float(item.get("opacity", 0.6))
            item["periode"] = float(item.get(
                "period", item.get("periode", 4.0)))
            out.append(item)
        return out

    @staticmethod
    def terrain_layers(sc):
        """Terrain (Arthur 2026-12-22): SEMUA terrain existing adalah
        terrain2 = lapis tengah di BELAKANG sprite ("belakang", boleh
        list dua lapis terrain2). Terrain1 tidak ada asetnya: "depan"
        hanya turunan render dari terrain2, di-zoom dan diambil strip
        kecil tepi atas/bawah frame saja:
        {"derived_from": file terrain2, "edge": "top"|"bottom",
         "zoom": 1.6, "strip_frac": 0.14, "parallax": 0.18}
        slide terrain1 paling lambat (< terrain2 < latar), tidak full
        pojok, tidak menutupi sprite. Bentuk lama string/{"file":...}
        = satu lapis terrain2 belakang sprite (bukan depan lagi)."""
        ter = sc.get("terrain")
        if not ter:
            return []
        if isinstance(ter, str):
            ter = {"file": ter}
        if "belakang" in ter or "depan" in ter or "terrain2" in ter \
                or "terrain1_derived" in ter:
            out = []
            belakang = ter.get("belakang", ter.get("terrain2"))
            if belakang:
                if isinstance(belakang, (str, dict)):
                    belakang = [belakang]
                for i, lay in enumerate(belakang):
                    if isinstance(lay, str):
                        lay = {"file": lay}
                    defaults = {"parallax": 0.45 + 0.10 * i,
                                "role": "terrain2"}
                    if i == 0:
                        defaults.update({"darken": 0.82, "blur_image": 1.5,
                                         "shadow": {"opacity": 0.0}})
                    out.append(("belakang" if i == 0 else f"belakang{i+1}",
                                {**defaults, **lay}))
            depan = ter.get("depan", ter.get("terrain1_derived"))
            if depan:
                # depan boleh list: file terrain di-split kiri/kanan
                # (Arthur 2026-12-22) supaya posisi tiap sisi bisa diatur
                # masuk frame saat diperbesar, tidak out frame.
                depan_list = depan if isinstance(depan, list) else [depan]
                for i, d in enumerate(depan_list):
                    if isinstance(d, str):
                        d = {"derived_from": d}
                    lay = {"parallax": 0.18, "edge": "bottom", "zoom": 1.6,
                           "strip_frac": 0.14, "role": "terrain1_turunan",
                           **d}
                    lay.setdefault("file", lay.get("derived_from"))
                    out.append(("depan" if i == 0 else f"depan{i+1}", lay))
            return out
        return [("belakang", {"parallax": 0.45, "role": "terrain2", **ter})]

    def _prepare_slide_phases(self):
        """Fase slide kontinu antar-scene per sumbu (Arthur, 2026-12-25).

        Dulu tiap scene reset progress ke 0 dan arah timeline berganti
        tiap scene, sehingga cluster terrain di ujung kiri/kanan
        berganti mendadak di batas scene (terrain tiba-tiba muncul).
        Sekarang posisi crop akhir scene diteruskan persis ke scene
        berikutnya pada sumbu yang sama; arah hanya berbalik halus
        di ujung leg (pingpong/reuse/alter/illustration), di akhir
        single-slow, atau sesudah legacy mencapai ujung. Direction
        timeline hanya menentukan arah awal rangkaian/sumbu baru.
        Terrain memakai fase yang sama dengan travel parallax 0,5,
        jadi kecepatannya selalu setengah latar pada mode standar."""
        states = {}
        # Anchor fase di awal Context (Arthur, 2026-12-25 13:03):
        # Context = satu adegan utuh, leg slide mulai dari ujung leg
        # di Scene pertama Context supaya cluster terrain tepi aset
        # terlihat dan bergerak masuk/keluar natural selama leg.
        # Di dalam Context fase tetap kontinu antar-Scene; reset
        # hanya di batas Context yang memang ganti adegan/crossfade,
        # bukan reset mendadak di tengah Context.
        _context_starts = {
            c["scenes"][0] for c in getattr(self, "context_list", [])
            if c.get("part") == self.part and c.get("scenes")}
        for idx, sc in enumerate(self.scenes):
            _m = re.search(r"-S(\d+)$", str(sc.get("id", "")))
            _scene_no = int(_m.group(1)) if _m else None
            if _scene_no in _context_starts:
                states = {}
            scene_dur = max(0.01, sc["end"] - sc["start"])
            hb = self.trans_side(sc) if idx > 0 else 0.0
            ha = (self.trans_side(self.scenes[idx + 1])
                  if idx + 1 < len(self.scenes) else 0.0)
            bg = self.bg_travel(sc, scene_dur + hb + ha, idx)
            axis, mode = bg["axis"], bg["slide_mode"]
            if (sc.get("pan") or {}).get("ease") == "legacy":
                mode = "legacy"
            one_way = max(1.0, float(bg["travel"]))
            speed = max(0.1, float(bg["slide_speed_canvas"]))
            state = states.get(axis)
            if state is None:
                direction = bg["sign"]
                p_start = 0.0 if direction > 0 else 1.0
                leg_index, ramp_in = 0, True
            else:
                p_start, direction, leg_index, prev_mode, prev_speed = state
                ramp_in = (mode != prev_mode
                           or abs(speed - prev_speed) > 0.01 * max(speed, prev_speed))
            dist_edge = (1.0 - p_start) if direction > 0 else p_start
            single = mode == "single-slow"
            if single and dist_edge < 0.85:
                # Sisa leg pendek jangan direntangkan sepanjang Scene
                # (kecepatan bisa jatuh ke <10px/dtk dan gerak terrain
                # tidak kelihatan, mis. scene hutan).
                # Selesaikan sisa leg dengan speed stabil lalu
                # pingpong; single-slow penuh hanya bila Scene mulai
                # dekat ujung leg (awal Context/leg).
                single = False
                speed = self.slide_speed * self.ss * self.scale
            if single:
                # Satu leg direntangkan tepat sepanjang Scene:
                # latar dan terrain mulai leg bersamaan dan sampai
                # ujung leg bersamaan di akhir Scene (travel terrain
                # setengah latar, speed terrain setengah latar).
                # Di awal Context fase di ujung leg, jadi ini leg
                # penuh; di tengah Context leg sisa fase kontinu
                # diselesaikan tepat di akhir Scene, tanpa reset.
                dist_edge0 = (1.0 - p_start) if direction > 0 else p_start
                speed = (dist_edge0 * one_way
                         / max(scene_dur - self.slide_ease, 1.0))
            ramp_out_end = idx + 1 == len(self.scenes)
            if mode == "legacy":
                dist = min(1.0, dist_edge)
                p_end = min(1.0, max(0.0, p_start + direction * dist))
                direction_end = (-direction if dist >= dist_edge - 1e-9
                                 else direction)
                leg_index_end = leg_index + (1 if direction_end != direction else 0)
                first_leg_end = scene_dur if dist >= dist_edge - 1e-9 else None
                eff_speed = speed
            else:
                fwd_dur = scene_dur + ha
                legs = _slide_legs(
                    fwd_dur, one_way, speed, self.slide_ease,
                    "reuse" if mode == "reuse" else "pingpong",
                    self.slide_reuse_factor, p_start, direction,
                    ramp_in, ramp_out_end, leg_index, single,
                    scene_dur if single else None)
                p_end = slide_progress_value(
                    scene_dur, fwd_dur, one_way, speed, self.slide_ease,
                    "reuse" if mode == "reuse" else "pingpong",
                    self.slide_reuse_factor, p_start, direction,
                    ramp_in, ramp_out_end, leg_index, single,
                    scene_dur if single else None)
                direction_end, leg_index_end = direction, leg_index
                first_leg_end = None
                for leg in legs:
                    if leg[3] != 0:
                        direction_end = leg[3]
                    if leg[1] <= scene_dur + 1e-6 and leg[3] != 0:
                        # leg selesai di ujung sebelum/di akhir scene:
                        # arah berikutnya berbalik, indeks leg naik.
                        if abs(leg[2] + leg[3] * leg[5]
                               - (1.0 if leg[3] > 0 else 0.0)) < 1e-6:
                            direction_end = -leg[3]
                            leg_index_end += 1
                            if first_leg_end is None:
                                first_leg_end = leg[1]
                    if leg[0] < scene_dur < leg[1] and leg[3] != 0:
                        direction_end = leg[3]
                        break
                eff_speed = legs[0][4] if legs else speed
            sc["_slide_phase"] = {
                "axis": axis, "mode": mode, "p_start": p_start,
                "p_end": p_end, "direction": direction,
                "direction_end": direction_end,
                "leg_index": leg_index, "leg_index_end": leg_index_end,
                "one_way": one_way, "speed_canvas": eff_speed,
                "speed_ref": eff_speed / max(self.ss * self.scale, 1e-6),
                "ramp_in": ramp_in, "ramp_out_end": ramp_out_end,
                "single_leg": bool(single),
                "first_leg_end": first_leg_end,
                "hb": hb, "ha": ha, "scene_dur": scene_dur,
            }
            states[axis] = (p_end, direction_end, leg_index_end, mode, eff_speed)

    def _cache_key(self, *parts):
        h = hashlib.sha256()
        for p in parts:
            h.update(str(p).encode()); h.update(b"|")
        return h.hexdigest()[:16]

    def _asset_stamp(self, path):
        """Sidik jari aset untuk cache turunan + checkpoint.

        Memuat size + mtime (detik) DAN sidik jari isi (8KB awal/
        akhir). Tanpa bagian isi, aset yang diekspor ulang dengan
        ukuran SAMA dalam sedikit yang sama menghasilkan cache
        turunan yang basi (sprite/terrain lama dipakai untuk aset
        baru) dan checkpoint yang dianggap masih valid.
        """
        st = path.stat()
        return (f"{path}:{st.st_size}:{int(st.st_mtime)}:"
                f"{content_fingerprint(path)}")

    def feathered_sprite(self, char):
        with _CACHE_CREATE_LOCK:
            return self._feathered_sprite_unlocked(char)

    def _feathered_sprite_unlocked(self, char):
        from PIL import Image, ImageFilter, ImageChops
        src = self.resolve(char["file"])
        _cap = (max(char.get("max_height", SPRITE_MAX_H), 920)
                if getattr(self, "portrait", False)
                else char.get("max_height", SPRITE_MAX_H))
        h = int(min(char.get("height", 640), _cap)
                / float(self.fmt_h) * self.CH)
        out = self.work / "cache" / f"sprite_{self._cache_key(self._asset_stamp(src), h)}.png"
        if out.exists() and _png_ok(out):
            return out
        if out.exists():
            print(f"cache PNG korup, regenerasi: {out}", flush=True)
            out.unlink()
        im = Image.open(src).convert("RGBA")
        bb = im.getchannel("A").getbbox()
        # atas tidak kepotong (ruang di atas), samping utuh, bawah rapat
        im = im.crop((max(0, bb[0] - 24), max(0, bb[1] - 60),
                      min(im.width, bb[2] + 24), min(im.height, bb[3] + 8)))
        w = max(2, int(im.width * h / im.height))
        im = im.resize((w, h), Image.LANCZOS)
        a = im.getchannel("A").filter(ImageFilter.GaussianBlur(max(1.0, 2.0 * self.ss)))
        fade = max(1, int(h * 0.12))                       # fade bawah 12%
        ramp = Image.new("L", (1, h), 255)
        for y in range(fade):
            ramp.putpixel((0, h - fade + y), int(255 * (1 - y / fade) ** 1.5))
        im.putalpha(ImageChops.multiply(a, ramp.resize((w, h))))
        _atomic_save_image(im, out)
        return out

    def smoke_sprite_clip(self, char, dur):
        with _CACHE_CREATE_LOCK:
            return self._smoke_sprite_clip_unlocked(char, dur)

    def _smoke_sprite_clip_unlocked(self, char, dur):
        """Klip PNG-sequence smoke-dissolve satu sprite (muncul slow).

        Adaptasi template transisi sprite
        (effect smoke-dissolve, smoke_scope sprite): alpha sprite
        terkikis noise + gradien bawah, tepi dissolve asap terang,
        puff asap lembut di-mask siluet alpha sprite dilatasi tipis
        (~20px @480p) + blur — asap HANYA di area sprite, bukan satu
        layar. Fade smootherstep + scale 0,88->1 di frame klip; glide
        posisi di overlay ffmpeg. Hilang = klip sama di-reverse.
        Klip dibuat setengah resolusi canvas (asap/dissolve lembut,
        ringan di spek rendah) lalu di-scale bilinear saat overlay.
        Cache per sprite+ukuran+durasi di work/cache, resume aman.
        Return (pattern_path, clip_w_canvas, clip_h_canvas, n_frames).
        """
        import math as _math
        import numpy as np
        from PIL import Image, ImageDraw, ImageFilter
        sp = self.feathered_sprite(char)
        base = _open_png_rgba(sp)
        bw, bh = base.size                      # ukuran di canvas
        k = 0.5                                 # klip setengah canvas
        w, h = max(2, int(bw * k)), max(2, int(bh * k))
        pad = max(8, int(0.09 * max(w, h)))
        cw, ch = w + 2 * pad, h + 2 * pad
        n = max(2, int(round(dur * FPS)))
        key = self._cache_key(self._asset_stamp(sp), bw, bh,
                              f"{dur:.2f}", "smoke-v1")
        clip_dir = self.work / "cache" / f"smoke_{key}"
        done = clip_dir / "done.json"
        if (done.exists()
                and len(list(clip_dir.glob("frame*.png"))) == n
                and _png_ok(clip_dir / "frame0000.png")
                and _png_ok(clip_dir / f"frame{n - 1:04d}.png")):
            return clip_dir / "frame%04d.png", cw / k, ch / k, n
        clip_dir.mkdir(parents=True, exist_ok=True)
        im0 = base.resize((w, h), Image.LANCZOS)
        # field dissolve: noise multi-oktaf + gradien bawah (template)
        rng = np.random.default_rng(7)
        acc = np.zeros((h, w), np.float32); amp = 1.0; tot = 0.0
        for cells in (6, 12, 24, 48):
            small = rng.random((max(2, cells * h // w), cells)).astype(np.float32)
            layer = Image.fromarray((small * 255).astype("uint8")).resize(
                (w, h), Image.BICUBIC)
            acc += np.asarray(layer, np.float32) / 255 * amp
            tot += amp; amp *= 0.55
        noise = acc / tot
        yy = np.linspace(1.0, 0.0, h, dtype=np.float32)[:, None]
        field = 0.62 * noise + 0.38 * yy
        # mask puff: siluet sprite dilatasi tipis + blur (fokus sprite)
        dil = max(3, int(41 * self.H / 480 * k)) | 1
        mask = im0.getchannel("A").filter(ImageFilter.MaxFilter(dil))
        mask = mask.filter(ImageFilter.GaussianBlur(max(2.0, 12 * k)))
        print(f"smoke-dissolve klip {Path(char['file']).name} "
              f"{dur:.1f}dtk {n} frame {cw}x{ch} (cache {clip_dir.name})",
              flush=True)
        for i in range(n):
            u = i / (n - 1)
            vis = u * u * u * (u * (u * 6 - 15) + 10)   # smootherstep
            scale = 0.88 + 0.12 * vis
            # dissolve: alpha terkikis field, tepi mencair cerah
            thr = (1.0 - vis) * 1.25 - 0.12
            keep = np.clip((field - thr) / 0.22, 0, 1)
            arr = np.asarray(im0).astype(np.float32)
            arr[..., 3] *= keep
            edge = (np.clip(1 - np.abs(field - thr) / 0.10, 0, 1)
                    * (arr[..., 3] > 4))
            arr[..., 0] = np.clip(arr[..., 0] + edge * 70, 0, 255)
            arr[..., 1] = np.clip(arr[..., 1] + edge * 62, 0, 255)
            arr[..., 2] = np.clip(arr[..., 2] + edge * 50, 0, 255)
            im = Image.fromarray(arr.astype("uint8"), "RGBA")
            if abs(scale - 1.0) > 0.001:
                im = im.resize((max(2, int(w * scale)),
                                max(2, int(h * scale))), Image.LANCZOS)
            alpha = min(1.0, vis * 1.6 + 0.25)
            if alpha < 0.999:
                im.putalpha(im.getchannel("A").point(
                    lambda v: int(v * alpha)))
            canvas = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            canvas.alpha_composite(
                im, (int(cw / 2 - im.width / 2), int(ch / 2 - im.height / 2)))
            # puff asap fokus area sprite (mask siluet, template)
            strength = _math.sin(_math.pi * min(1.0, max(0.0, vis)))
            if strength > 0.03:
                layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
                prng = np.random.default_rng(99)
                for j in range(52):
                    fx, fy = prng.random(), prng.random()
                    r = (10 + prng.random() * 34) * (0.7 + strength * 0.6) * k * 2
                    x = cw / 2 + (fx - 0.5) * w * 0.80 + _math.sin(vis * 5 + j) * 6 * k
                    y = ch / 2 + (fy - 0.5) * h * 0.92 - vis * ch * 0.07
                    a = int(110 * strength * (0.35 + prng.random() * 0.65))
                    patch = Image.new("RGBA", (int(r * 2.6), int(r * 1.5)),
                                      (0, 0, 0, 0))
                    mx, my = patch.width * 0.22, patch.height * 0.22
                    ImageDraw.Draw(patch).ellipse(
                        [mx, my, patch.width - mx, patch.height - my],
                        fill=(196, 184, 166, a))
                    patch = patch.filter(ImageFilter.GaussianBlur(r * 0.30))
                    layer.alpha_composite(
                        patch, (int(x - patch.width / 2),
                                int(y - patch.height / 2)))
                mask_full = Image.new("L", (cw, ch), 0)
                mask_full.paste(mask.resize(
                    (int(w * scale), int(h * scale)), Image.BILINEAR),
                    (int(cw / 2 - w * scale / 2), int(ch / 2 - h * scale / 2)))
                larr = np.asarray(layer).astype(np.float32)
                larr[..., 3] *= np.asarray(mask_full, np.float32) / 255.0
                canvas.alpha_composite(
                    Image.fromarray(larr.astype("uint8"), "RGBA"), (0, 0))
            _atomic_save_image(canvas, clip_dir / f"frame{i:04d}.png")
        _atomic_write_text(done, json.dumps({"frames": n, "dur": dur}))
        return clip_dir / "frame%04d.png", cw / k, ch / k, n

    def terrain_class(self, src, crop=None):
        """Klasifikasi terrain dari alpha tepi gambar (aturan Arthur 2026-12-21):
        alpha menyentuh tepi atas = menggantung (gorden), menyentuh tepi
        bawah = ground, keduanya = dikunci vertikal. Return dict fraksi
        alpha>10 di tiap tepi + flag hanging/ground."""
        cache = getattr(self, "_terrain_class_cache", None)
        if cache is None:
            cache = self._terrain_class_cache = {}
        key = f"{src}|{crop}"
        if key in cache:
            return cache[key]
        from PIL import Image
        import numpy as np
        with Image.open(src) as im:
            im = im.convert("RGBA")
            if crop:
                im = im.crop(tuple(crop))
            a = np.array(im.getchannel("A"))
        frac = {"top": float((a[0] > 10).mean()),
                "bottom": float((a[-1] > 10).mean()),
                "left": float((a[:, 0] > 10).mean()),
                "right": float((a[:, -1] > 10).mean())}
        cls = {**frac, "hanging": frac["top"] > 0.02,
               "ground": frac["bottom"] > 0.02}
        cls["kind"] = ("both" if cls["hanging"] and cls["ground"] else
                       "hanging" if cls["hanging"] else
                       "ground" if cls["ground"] else "free")
        cache[key] = cls
        return cls

    def terrain_merged(self, ter, tw):
        with _CACHE_CREATE_LOCK:
            return self._terrain_merged_unlocked(ter, tw)

    def _terrain_merged_unlocked(self, ter, tw):
        """Terrain + drop shadow ter-bake, lebar tw (canvas px).
        Return (path, canvas_w, canvas_h, rect) — rect=(x,y,w,h) posisi
        terrain asli di dalam canvas merged (shadow bisa menggesernya)."""
        from PIL import Image, ImageFilter
        import numpy as np
        src = self.resolve(ter["file"])
        sh = ter.get("shadow", {}) or {}
        op = float(sh.get("opacity", 0.45))
        blur = float(sh.get("blur", 16)) * self.ss * self.scale
        off = sh.get("offset", [24, 28])
        ox, oy = int(off[0] * self.ss * self.scale), int(off[1] * self.ss * self.scale)
        spread = float(sh.get("spread", 0)) * self.ss * self.scale
        feather = float(ter.get("feather", 2.0)) * self.ss * self.scale
        crop = ter.get("source_crop")
        iw, ih = (crop[2] - crop[0], crop[3] - crop[1]) if crop else img_size(src)
        th = max(2, int(ih * tw / iw))
        # Rect terrain asli di canvas merged WAJIB sama pada cache
        # miss dan cache hit. Bug lama: cache hit mengembalikan rect
        # tanpa pad shadow, sehingga crop bergeser turun/kiri sebesar
        # pad dan potongan pixel atas terrain terlihat di dalam frame
        # (Arthur, 2026-12-25). Hitung pad/pad_x sekali di sini.
        pad = int(math.ceil(spread + blur * 2)) if spread > 0 else 0
        pad_x = max(0, (self.CW - tw) // 2)
        rect = (pad_x + pad + max(-ox, 0), pad + max(-oy, 0), tw, th)
        darken = float(ter.get("darken", 1.0))
        blur_image = float(ter.get("blur_image", 0.0)) * self.ss * self.scale
        if ter.get("standard_terrain") and crop:
            # Terrain standar UTUH (Arthur, 2026-12-25): bagian atas
            # tidak boleh dipotong — objek gantung utuh demi efek
            # bayangan. source_crop hanya untuk terrain legacy.
            raise SystemExit(
                f"terrain standar {src.name} tidak boleh di-crop "
                f"(source_crop={crop}) — terrain harus utuh (DITOLAK)")
        key = self._cache_key("terrain-rect-v2", self._asset_stamp(src), tw, self.CW, op, round(blur, 1), ox, oy,
                              round(spread, 1),
                              round(feather, 1), ter.get("opacity", 1.0), crop,
                              darken, round(blur_image, 1),
                              json.dumps(ter.get("tone_match") or {}, sort_keys=True),
                              ter.get("offset_y_px", 0))
        out = self.work / "cache" / f"terrain_{key}.png"
        if out.exists() and _png_ok(out):
            return out, *img_size(out), rect
        if out.exists():
            print(f"cache terrain PNG korup, regenerasi: {out}",
                  flush=True)
            out.unlink()
        im = Image.open(src).convert("RGBA")
        if crop:
            im = im.crop(tuple(crop))
        im = im.resize((tw, th), Image.LANCZOS)
        tm = ter.get("tone_match") or {}
        if tm.get("target_rgb"):  # tone_match opsional dari timeline
            rgb = np.array(im).astype("float32")
            m = rgb[..., 3] > 32
            if m.any():
                mean = rgb[..., :3][m].mean(axis=0)
                shift = (np.array(tm["target_rgb"], "float32") - mean) * float(tm.get("strength", 0.65))
                rgb[..., :3] = np.clip(rgb[..., :3] + shift, 0, 255)
                im = Image.fromarray(rgb.astype("uint8"), "RGBA")
        if darken != 1.0:  # <1 lebih gelap, >1 diterangkan (Arthur: terrain Grey Fog terlalu gelap)
            rgb = np.array(im).astype("float32")
            rgb[..., :3] *= darken
            im = Image.fromarray(np.clip(rgb, 0, 255).astype("uint8"), "RGBA")
        if blur_image > 0:  # blur halus lapis belakang
            im = im.filter(ImageFilter.GaussianBlur(blur_image))
        a = im.getchannel("A")
        if feather > 0:
            a = a.filter(ImageFilter.GaussianBlur(feather))   # feather tepi terrain
        _off_y = float(ter.get("offset_y_px", 0) or 0) * self.CH / 1080.0
        if _off_y > 0 and ter.get("split_side"):
            # terrain split diturunkan: fade tepi atas agar garis potong
            # atas tidak terlihat melintang di frame
            _a = np.array(a).astype("float32")
            _fade = min(th, int(_off_y))
            if _fade > 0:
                _a[:_fade] *= (np.linspace(0.0, 1.0, _fade) ** 1.5)[:, None]
            a = Image.fromarray(np.clip(_a, 0, 255).astype("uint8"))
        top_op = float(ter.get("opacity", 1.0))
        if top_op < 1.0:
            a = a.point(lambda v: int(v * top_op))
        im.putalpha(a)
        # Shadow: siluet alpha di bawah terrain. Bila spread > 0, siluet
        # dilebarkan simetris (dilasi) lalu diblur dengan offset 0, jadi
        # shadow mengelilingi semua sisi objek (kiri/kanan/atas/bawah),
        # bukan hanya jatuh ke kanan-bawah seperti drop shadow offset.
        sa = (np.array(a).astype("float32") * op).astype("uint8")
        shadow_alpha = Image.new("L", (tw + 2 * pad, th + 2 * pad), 0)
        shadow_alpha.paste(Image.fromarray(sa), (pad, pad))
        if spread > 0:
            # Dilasi disk via scipy (jauh lebih cepat dari MaxFilter PIL
            # pada terrain supersample), simetris ke semua arah.
            r = int(round(spread))
            try:
                from scipy import ndimage
                yy, xx = np.ogrid[-r:r + 1, -r:r + 1]
                dilated = ndimage.grey_dilation(
                    np.array(shadow_alpha), footprint=(xx * xx + yy * yy <= r * r))
                shadow_alpha = Image.fromarray(dilated)
            except ImportError:
                # Tanpa scipy: dilasi PIL MaxFilter berulang (lebih lambat,
                # hasil shadow sama sesudah blur).
                for _ in range(max(1, r // 4)):
                    shadow_alpha = shadow_alpha.filter(
                        ImageFilter.MaxFilter(9))
        shadow_alpha = shadow_alpha.filter(ImageFilter.GaussianBlur(blur))
        shadow = Image.new("RGBA", shadow_alpha.size, (0, 0, 0, 0))
        shadow.putalpha(shadow_alpha)
        canvas = Image.new("RGBA", (max(tw, self.CW) + abs(ox) + 8 + 2 * pad,
                                    max(th, self.CH) + abs(oy) + 8 + 2 * pad),
                           (0, 0, 0, 0))
        canvas.alpha_composite(shadow, (pad_x + max(ox, 0), max(oy, 0)))
        canvas.alpha_composite(im, (pad_x + pad + max(-ox, 0),
                                    pad + max(-oy, 0)))
        _atomic_save_image(canvas, out)
        print(f"terrain+shadow {src.name} -> {canvas.size} op={op} blur={blur:.0f} "
              f"offset=({ox},{oy})", flush=True)
        return out, canvas.width, canvas.height, rect

    def _portrait_travel(self):
        """Travel slide horizontal portrait: 2/3 lebar canvas.

        Canvas latar/terrain = CW + travel, crop-window CW
        bergeser kanan-kiri sejauh travel (Arthur koreksi
        2026-12-31 v3: latar horizontal, slide kanan-kiri,
        bukan atas-bawah)."""
        return even(self.CW * 2.0 / 3.0)

    def _portrait_crop(self, src, side, canvas_w, canvas_h, alpha=False):
        """Satu crop portrait UTUH dari aset wide (Arthur koreksi
        2026-12-31: latar tidak dipotong jadi panel). Aset diskala
        menutup canvas_w x canvas_h tanpa gepeng, satu irisan
        dari sisi kiri/kanan/tengah (pan.portrait_side), canvas
        lebih lebar dari frame untuk slide kanan-kiri.
        Tidak ada sambungan/garis panel."""
        from PIL import Image
        im = Image.open(src).convert("RGBA" if alpha else "RGB")
        scale = max(canvas_w / im.width, canvas_h / im.height)
        w = max(canvas_w, int(round(im.width * scale)))
        h = max(canvas_h, int(round(im.height * scale)))
        im = im.resize((w, h), Image.LANCZOS)
        if side == "left":
            x = 0
        elif side == "right":
            x = w - canvas_w
        else:
            x = (w - canvas_w) // 2
        y = (h - canvas_h) // 2
        return im.crop((x, y, x + canvas_w, y + canvas_h))

    def _portrait_side(self, sc, scene_index):
        pan = dict(sc.get("pan", {}) or {})
        side = pan.get("portrait_side") or (
            "left" if scene_index % 2 == 0 else "right")
        return side if side in ("left", "right", "center") else "left"

    def portrait_background(self, sc, scene_index=0):
        """Latar portrait: SATU latar utuh crop portrait, canvas
        (CW+travel) x CH untuk slide horizontal kanan-kiri pelan.
        Aset asli tidak diedit, tidak ada panel/garis sambungan."""
        with _CACHE_CREATE_LOCK:
            src = self.resolve(sc["background"])
            side = self._portrait_side(sc, scene_index)
            CW, CH = self.CW, self.CH
            canvas_w = CW + self._portrait_travel()
            key = self._cache_key("portrait-bg-v3",
                                  self._asset_stamp(src), side, CW, CH)
            out = self.work / "cache" / f"portrait_bg_{key}.png"
            if out.exists() and _png_ok(out):
                return out
            self._portrait_crop(src, side, canvas_w, CH).save(out)
            print(f"portrait latar utuh {src.name} sisi={side} "
                  f"-> {canvas_w}x{CH}", flush=True)
            return out

    def portrait_terrain(self, sc, scene_index=0):
        """Terrain portrait: SATU lapis utuh crop portrait sisi
        sama dengan latar, canvas (CW+travel) x CH transparan,
        slide horizontal parallax setengah searah latar."""
        layers = self.terrain_layers(sc)
        if not layers:
            return None
        lay = layers[0][1]
        if not lay.get("file"):
            return None
        with _CACHE_CREATE_LOCK:
            src = self.resolve(lay["file"])
            side = self._portrait_side(sc, scene_index)
            CW, CH = self.CW, self.CH
            canvas_w = CW + self._portrait_travel()
            key = self._cache_key("portrait-terrain-v3",
                                  self._asset_stamp(src), side, CW, CH)
            out = self.work / "cache" / f"portrait_terrain_{key}.png"
            if out.exists() and _png_ok(out):
                return out
            self._portrait_crop(src, side, canvas_w, CH,
                                alpha=True).save(out)
            print(f"portrait terrain utuh {src.name} sisi={side} "
                  f"-> {canvas_w}x{CH}", flush=True)
            return out

    def bg_travel(self, sc, dur, scene_index=0):
        """Geometri geser latar satu scene (dipakai scene_filter + audit +
        signature checkpoint): axis/sign/travel crop-window latar."""
        CW, CH = self.CW, self.CH
        if getattr(self, "portrait", False):
            # Portrait: SATU latar utuh crop portrait (canvas
            # (CW+travel) x CH, koreksi Arthur latar tidak
            # dipotong panel), slide kanan-kiri pelan travel
            # 2/3 CW, kecepatan stabil 36px/dtk @1080 lebar
            # (terrain setengahnya lewat parallax 0,5 di
            # scene_filter, searah).
            pan = dict(sc.get("pan", {}) or {})
            direction = pan.get("portrait_direction") or (
                "right" if scene_index % 2 == 0 else "left")
            if direction not in ("left", "right"):
                direction = "right"
            sign = 1 if direction == "right" else -1
            travel = float(self._portrait_travel())
            speed_ref = float(pan.get("portrait_speed_px_s") or 36.0)
            speed_canvas = speed_ref * self.ss * self.scale
            return {"direction": direction, "axis": "x", "sign": sign,
                    "travel": travel, "travel_out": travel,
                    "zoom_r": 1.0, "SW": CW + int(travel), "SH": CH,
                    "win_w": CW, "win_h": CH,
                    "excess_x": int(travel), "excess_y": 0,
                    "excess": travel,
                    "is_ill": sc.get("type") == "illustration_full",
                    "standard_horizontal": False,
                    "standard_vertical": False,
                    "slide_mode": "pingpong",
                    "slide_speed_ref": speed_ref,
                    "slide_speed_canvas": speed_canvas,
                    "slide_ease": self.slide_ease,
                    "slide_leg_seconds": travel / max(speed_canvas, 1e-6)
                    + self.slide_ease}
        pan = dict(sc.get("pan", {}) or {})
        is_ill = sc.get("type") == "illustration_full"
        direction = pan.get("direction") or ("right" if scene_index % 2 == 0 else "left")
        zoom = pan.get("zoom", sc.get("zoom"))
        zoom_r = 1.0
        if zoom and len(zoom) == 2 and zoom[0] > 0 and zoom[1] / zoom[0] > 1.005:
            zoom_r = min(zoom[1] / zoom[0], 1.15)
        _bgfile = sc.get("background") or (self.langit_layer(sc) or {}).get("file")
        bw, bh = img_size(self.resolve(_bgfile)) if _bgfile else (BG_H_W, BG_H_H)
        s = max(CW * zoom_r / bw, CH * zoom_r / bh)
        SW, SH = even(bw * s), even(bh * s)
        win_w, win_h = even(CW * zoom_r), even(CH * zoom_r)
        excess_x, excess_y = max(0, SW - win_w), max(0, SH - win_h)
        axis = "y" if direction in ("up", "down") else "x"
        if axis == "x" and excess_x < 40 and excess_y > excess_x:
            axis = "y"; direction = "down" if direction == "right" else "up"
        if axis == "y" and excess_y < 40 and excess_x > excess_y:
            axis = "x"; direction = "right" if direction == "down" else "left"
        excess = excess_x if axis == "x" else excess_y
        _terrain = sc.get("terrain") or {}
        # Terrain standar satu lapis kini di "belakang" (di bawah
        # sprite), bukan "depan". Deteksi wajib membaca kedua layer;
        # bila hanya "depan", travel latar menyusut ke fraksi excess
        # dan crop terrain terkunci di gap transparan tengah aset
        # sehingga terrain praktis tidak terlihat (bug 2026-12-27).
        _tlayers = []
        if isinstance(_terrain, dict):
            for _lname in ("belakang", "depan"):
                _lay = _terrain.get(_lname)
                if isinstance(_lay, list):
                    _tlayers += [x for x in _lay if isinstance(x, dict)]
                elif isinstance(_lay, dict):
                    _tlayers.append(_lay)
        standard_horizontal = bool(
            axis == "x" and not is_ill
            and any(x.get("standard_horizontal") for x in _tlayers)
            and (bw, bh) == (BG_H_W, BG_H_H))
        standard_vertical = bool(
            axis == "y" and not is_ill
            and any(x.get("standard_terrain") for x in _tlayers)
            and (bw, bh) == (BG_V_W, BG_V_H))
        # Slide stabil (Arthur, 2026-12-25): travel = jarak SATU leg
        # penuh, kecepatan konstan config slide.speed_px_s @1080p
        # (override per scene slide_speed_px_s), progress-nya dari
        # slide_progress_expr — scene panjang balik arah (pingpong/
        # reuse) atau ganti alter/ilustrasi, tidak melambat/diam;
        # scene pendek berhenti di tengah leg dengan kecepatan sama,
        # mulai dari ujung supaya cluster terrain masuk frame.
        slide_mode = str(sc.get("slide_mode")
                         or self.slide_continuation).lower()
        if slide_mode not in SLIDE_MODES:
            slide_mode = "pingpong"
        speed_ref = float(sc.get("slide_speed_px_s")
                          or pan.get("speed_px_s")
                          or self.slide_speed)
        if "travel_px" in pan:
            travel = abs(float(pan["travel_px"])) * self.ss * zoom_r
        elif standard_horizontal or standard_vertical:
            # latar 3 frame travel penuh 3840px @FHD (vertikal
            # 2160px), terrain setengahnya lewat parallax 0,5.
            travel = excess
        else:
            # ilustrasi/aset non-standar: leg = fraksi kelebihan
            # seperti sebelumnya, kecepatan dibatasi supaya leg
            # tidak lebih cepat dari acuan 60 dtk (tidak osilasi
            # cepat saat pingpong di scene panjang).
            frac = float(pan.get("travel", BG_TRAVEL_FRAC))
            travel = frac * excess
            if not sc.get("slide_speed_px_s") and not pan.get("speed_px_s"):
                one_way_ref = travel / max(self.ss * self.scale * zoom_r, 1e-6)
                speed_ref = min(speed_ref, max(8.0, one_way_ref / 60.0))
        travel = min(travel, excess)
        if slide_mode == "single-slow" and not (
                sc.get("slide_speed_px_s") or pan.get("speed_px_s")):
            # satu leg penuh sepanjang scene: kecepatan tengah leg
            # konstan = travel/(durasi-ease)
            one_way_ref = travel / max(self.ss * self.scale * zoom_r, 1e-6)
            speed_ref = one_way_ref / max(dur - self.slide_ease, 1.0)
        if slide_mode == "legacy":
            # perilaku lama: travel menyusut agar rata-rata <= speed
            travel = min(travel, speed_ref * dur
                         * self.ss * self.scale * zoom_r)
        speed_canvas = speed_ref * self.ss * self.scale * zoom_r
        sign = 1 if direction in ("right", "down") else -1
        return {"direction": direction, "axis": axis, "sign": sign,
                "travel": travel, "travel_out": travel / zoom_r,
                "zoom_r": zoom_r, "SW": SW, "SH": SH,
                "win_w": win_w, "win_h": win_h,
                "excess_x": excess_x, "excess_y": excess_y,
                "excess": excess, "is_ill": is_ill,
                "standard_horizontal": standard_horizontal,
                "standard_vertical": standard_vertical,
                "slide_mode": slide_mode,
                "slide_speed_ref": speed_ref,
                "slide_speed_canvas": speed_canvas,
                "slide_ease": self.slide_ease,
                "slide_leg_seconds": (travel / speed_canvas + self.slide_ease
                                      if speed_canvas > 0 else dur)}

    def terrain1_derived_strip(self, lay):
        with _CACHE_CREATE_LOCK:
            return self._terrain1_derived_strip_unlocked(lay)

    def _terrain1_derived_strip_unlocked(self, lay):
        """Terrain1 turunan (Arthur 2026-12-22): crop strip atas/bawah
        dari terrain2, di-zoom, hanya sebagian kecil tepi frame.
        Aset asli tidak diedit; hasil cache PNG selebar CW*zoom dan
        setinggi <= strip_frac*CH, tepi dalam di-feather fade agar
        tidak kepotong melayang di tengah. Return (path, w, h)."""
        from PIL import Image, ImageFilter
        import numpy as np
        src = self.resolve(lay.get("derived_from") or lay["file"])
        edge = lay.get("edge", "bottom")
        zoom = float(lay.get("zoom", 1.6))
        strip_frac = min(0.18, max(0.06, float(lay.get("strip_frac", 0.14))))
        band_frac = min(0.35, max(0.10, float(lay.get("band_frac", 0.20))))
        tw = even(self.CW * max(1.15, zoom))
        cap_h = max(8, int(strip_frac * self.CH))
        key = self._cache_key(self._asset_stamp(src), edge, zoom,
                              strip_frac, band_frac, tw, cap_h)
        out = self.work / "cache" / f"terrain1turunan_{key}.png"
        if out.exists() and _png_ok(out):
            return out, *img_size(out)
        if out.exists():
            print(f"cache terrain1 PNG korup, regenerasi: {out}",
                  flush=True)
            out.unlink()
        im = Image.open(src).convert("RGBA")
        iw, ih = im.size
        band = max(8, int(ih * band_frac))
        im = im.crop((0, ih - band, iw, ih) if edge == "bottom"
                     else (0, 0, iw, band))
        th = max(2, int(im.height * tw / im.width))
        im = im.resize((tw, th), Image.LANCZOS)
        if th > cap_h:  # jaga strip kecil: ambil sisi tepi frame saja
            im = im.crop((0, th - cap_h, tw, th) if edge == "bottom"
                         else (0, 0, tw, cap_h))
            th = cap_h
        # feather tepi dalam: alpha fade ke 0 di sisi menghadap tengah
        a = np.array(im.getchannel("A")).astype("float32")
        fade = max(4, int(th * 0.55))
        ramp = np.ones(th, "float32")
        if edge == "bottom":      # dalam = atas strip
            ramp[:fade] = np.linspace(0.0, 1.0, fade) ** 1.5
        else:                     # dalam = bawah strip
            ramp[th - fade:] = np.linspace(1.0, 0.0, fade) ** 1.5
        a *= ramp[:, None]
        a *= float(lay.get("opacity", 0.96))
        im.putalpha(Image.fromarray(np.clip(a, 0, 255).astype("uint8")))
        _atomic_save_image(im, out)
        print(f"terrain1 turunan {src.name} edge={edge} zoom={zoom} "
              f"strip={tw}x{th} ({th/self.CH:.1%} tinggi frame)", flush=True)
        return out, tw, th

    def _terrain_follow_anchor(self, tpath, axis, frame_len, travel):
        with _CACHE_CREATE_LOCK:
            return self._terrain_follow_anchor_unlocked(
                tpath, axis, frame_len, travel)

    def _terrain_follow_anchor_unlocked(self, tpath, axis, frame_len,
                                        travel):
        """Anchor awal follow-background dari profil alpha terrain.

        Aset terrain standar punya cluster di kedua tepi file dan gap
        transparan tengah lebih lebar dari frame, jadi crop rect apa
        adanya (slide-appear) membuat terrain hilang di tengah leg.
        Follow memakai pola virtual kontinu [terrain][terrain mirror]
        pada sumbu slide: sambungan mirror membuat cluster tepi utuh,
        bukan potongan file melayang di frame. Anchor s0 dipilih yang
        memaksimalkan alpha terrain minimum yang terlihat selama fase
        e=0..1, lalu posisi crop virtual = s0 + travel*e persis fase
        latar. Jadi terrain bergerak saat latar bergerak, arah dan
        reversal sama, speed = travel terrain / travel latar (0,5).
        Return (s0, visible_min, visible_mean) fraksi alpha frame.
        """
        key = (str(tpath), axis, int(frame_len), round(float(travel), 1))
        cache = getattr(self, "_terrain_follow_cache", None)
        if cache is None:
            cache = self._terrain_follow_cache = {}
        if key in cache:
            return cache[key]
        import numpy as np
        try:
            im = _open_png_rgba(tpath)
            alpha = np.asarray(im.getchannel("A"),
                               dtype=np.float64) / 255.0
        except SystemExit:
            raise
        except Exception as e:
            raise SystemExit(
                f"PNG terrain cache korup/tidak terbaca: {tpath} ({e})")
        profile = alpha.sum(axis=0) if axis == "x" else alpha.sum(axis=1)
        length = len(profile)
        pattern = np.concatenate([profile, profile[::-1]])
        # prefix sum pola mirror untuk skor crop cepat
        prefix = np.concatenate([[0.0], np.cumsum(pattern)])
        frame_len = int(frame_len)
        travel = float(travel)
        max_s0 = max(0.0, 2.0 * length - frame_len - travel)
        # skor dinormalisasi ke luas frame canvas
        denom = max(1.0, float(self.CW * self.CH))
        best = None
        step = max(1.0, length / 512.0)
        candidates = np.arange(0.0, max_s0 + step, step)
        if len(candidates) == 0:
            candidates = np.array([0.0])
        phases = np.linspace(0.0, 1.0, 21)
        for s0 in candidates:
            starts = np.clip((s0 + travel * phases).astype(int),
                             0, 2 * length - frame_len)
            vals = (prefix[starts + frame_len] - prefix[starts]) / denom
            third = frame_len // 3
            center = (prefix[starts + 2 * third]
                      - prefix[starts + third]) / denom
            center_frac = float((center / np.maximum(vals, 1e-9)).mean())
            # Jangan maksimalkan alpha: anchor lama memilih cluster
            # paling dominan di tengah frame (pohon gelap menutupi
            # sprite). Target coverage terrain ~10% frame, minimum
            # tetap terlihat, massa alpha di sepertiga tengah dibatasi
            # supaya cluster tetap di tepi (aturan terrain Arthur).
            score = (2.0 * min(float(vals.min()), 0.06)
                     - 0.5 * abs(float(vals.mean()) - 0.10)
                     - 0.20 * max(0.0, center_frac - 0.25),
                     float(vals.min()), float(vals.mean()))
            if best is None or score > best[0]:
                best = (score, float(s0), float(vals.min()),
                        float(vals.mean()))
        result = (best[1], best[2], best[3])
        cache[key] = result
        return result

    def terrain_mirrored(self, plan):
        with _CACHE_CREATE_LOCK:
            return self._terrain_mirrored_unlocked(plan)

    def _terrain_mirrored_unlocked(self, plan):
        """Salinan mirror terrain merged pada sumbu slide (cache)."""
        src = Path(plan["path"])
        axis = plan["axis"]
        key = self._cache_key(self._asset_stamp(src), "terrain-mirror-v1",
                              axis)
        out = self.work / "cache" / f"terrain_mirror_{key}.png"
        if out.exists() and _png_ok(out):
            return out
        if out.exists():
            print(f"cache mirror PNG korup, regenerasi: {out}",
                  flush=True)
            out.unlink()
        from PIL import Image
        im = _open_png_rgba(src)
        im = im.transpose(Image.FLIP_LEFT_RIGHT if axis == "x"
                          else Image.FLIP_TOP_BOTTOM)
        _atomic_save_image(im, out)
        return out

    def terrain_plan(self, sc, dur, scene_index=0, layer=None):
        """Rencana geser terrain satu scene dengan CLAMP TEPI (Arthur
        2026-12-21). Return None bila scene tanpa terrain; selain itu dict
        berisi path merged, kelas terrain, tx/ty awal-akhir (canvas px,
        posisi crop-window di canvas merged), travel, dan legacy_* (geometri
        sebelum clamp, untuk audit + invalidasi checkpoint yang berubah).

        Aturan: tepi potong terrain selalu di luar frame.
        - hanging (alpha sentuh atas): crop ty >= rect_y, terrain tidak
          turun sampai potongan atasnya terlihat di dalam frame.
        - ground (alpha sentuh bawah): crop ty <= rect_y+rect_h-CH, terrain
          tidak naik sampai potongan bawahnya terlihat.
        - both: hanya geser di interval [rect_y, rect_y+rect_h-CH]
          tempat kedua tepi potong tetap di luar frame.
        Horizontal sama: tx di dalam [rect_x, rect_x+rect_w-CW]."""
        if layer is not None:
            ter = layer
        else:
            layers = self.terrain_layers(sc)
            if not layers:
                return None
            ter = layers[-1][1]  # default lapis depan (audit lama)
        CW, CH = self.CW, self.CH
        bg = self.bg_travel(sc, dur, scene_index)
        axis, sign = bg["axis"], bg["sign"]
        # KOMBINASI PERTAMA: terrain double di-pan parallax melintasi
        # kanvas mengikuti arah latar (belakang 0,9 / depan 1,8),
        # horizontal maupun vertikal sesuai dimensi terrain+arah latar.
        # Satu-satunya koreksi: clamp tepi potongan (di bawah).
        parallax = float(ter.get("parallax", 1.8))
        desired = (bg["travel_out"] * parallax if ter.get("standard_terrain")
                   else max(bg["travel_out"] * parallax, 5.0 * dur * self.ss))
        src = self.resolve(ter["file"])
        cls = self.terrain_class(src, ter.get("source_crop"))
        _crop = ter.get("source_crop")
        iw, ih = ((_crop[2]-_crop[0], _crop[3]-_crop[1])
                  if _crop else img_size(src))
        # skala: berbasis lebar/tinggi (terrain vertikal dipad
        # transparan di terrain_merged bila lebih sempit dari canvas)
        standard_v = bool(ter.get("standard_terrain") and axis == "y"
                          and ih > iw and bg.get("standard_vertical"))
        if standard_v:
            # Standar vertikal: aset 1984x2160 dipasang 1:1 terhadap
            # frame 1920x1080, margin kiri-kanan 32+32, tinggi tampil
            # 2 frame, travel 1080px, gap antar-objek >=1080px.
            tw = even(CW * iw / 1920.0)
        elif ter.get("standard_horizontal") and axis == "x" and iw >= ih:
            # Standar baru: aset 3840x1152 dipasang 1:1 terhadap frame
            # 1920x1080 (diskala hanya oleh supersample/output). Lebar
            # tampil = frame + travel terrain maks (1920), TIDAK
            # diperlebar lagi; seluruh lebar aset terpakai ujung ke
            # ujung, jarak antar-objek >=1920px (1 frame).
            tw = even(CW * iw / 1920.0)
            # = CW*3840/1920; tinggi tampil CH*1152/1080 (margin 36+36)
        else:
            tw_req = int(float(ter.get("scale", 1.5)) *
                         (CH * iw / ih if ih > iw else CW))
            tw_for_h = int(math.ceil(CH * iw / ih))
            if ter.get("split_side"):
                tw = even(tw_req)
            else:
                tw = even(max(tw_req, tw_for_h,
                              CW + abs(desired) + 16 if axis == "x" and iw >= ih else 0))
        tpath, tw_full, th_full, rect = self.terrain_merged(ter, tw)
        rx, ry, rw, rh = rect
        excess_x = max(0, rw - CW)
        excess_y = rh - CH
        anchor_y = float(ter.get("anchor_y", 0.5))
        # standar horizontal: margin vertikal simetris dari rect terrain
        # (1152-1080)/2=36, bukan dari canvas merged+shadow
        ty_anchor = (ry + max(0, rh - CH) / 2.0
                     if ter.get("standard_terrain")
                     else ry + anchor_y * max(0, th_full - CH))
        # interval ty yang diizinkan clamp tepi + validitas crop
        if ter.get("standard_terrain"):
            # Frame wajib tetap di dalam rect terrain asli pada kedua
            # sumbu, apa pun kelas alpha-nya: potongan atas/bawah
            # tidak boleh masuk frame (Arthur, 2026-12-25).
            lo_y, hi_y = float(ry), float(ry + excess_y)
        else:
            lo_y = max(0.0, float(ry) if cls["hanging"] else 0.0)
            hi_y = min(float(th_full - CH),
                       float(ry + excess_y) if cls["ground"] else float(th_full - CH))
        if hi_y < lo_y:      # terrain lebih pendek dari frame: kunci tengah
            lo_y = hi_y = max(0.0, (th_full - CH) / 2.0)
        if axis == "x":
            travel_x = min(desired, excess_x)
            # Range crop kontinu mengikuti fase slide global: p=0 di
            # tx_lo, p=1 di tx_hi. Travel < excess di-center (atau
            # anchor eksplisit), bukan reset ke ujung tiap scene.
            anchor_x = ter.get("anchor_x")
            if anchor_x is None:
                anchor_x = {"kiri": 0.0, "kanan": 1.0}.get(
                    ter.get("split_side"), 0.5)
            anchor_x = min(1.0, max(0.0, float(anchor_x)))
            tx_lo = rx + anchor_x * max(0.0, excess_x - travel_x)
            tx_hi = tx_lo + travel_x
            tx_start, tx_end = tx_lo, tx_hi
            travel_y = 0.0
            ty_start = ty_end = min(max(ty_anchor, lo_y), hi_y)
            ty_lo = ty_hi = ty_start
        else:
            travel_x = 0.0
            tx_lo = tx_hi = rx + excess_x / 2.0
            tx_start = tx_end = tx_lo
            # termasuk both: geser hanya di interval aman clamp
            travel_y = min(desired, max(0.0, hi_y - lo_y))
            ty_lo = lo_y + max(0.0, (hi_y - lo_y - travel_y) / 2.0)
            ty_hi = ty_lo + travel_y
            ty_start, ty_end = ty_lo, ty_hi
        # TERRAIN UTUH + tepi potongan tidak masuk frame (Arthur,
        # 2026-12-25): bagian atas terrain tidak pernah di-crop di
        # terrain_merged (objek gantung utuh demi efek bayangan);
        # crop-window slide wajib tetap di dalam rect terrain asli
        # pada kedua ujung slide, sehingga kaki/titik gantung dan
        # tepi potongan file selalu di luar frame. Pelanggaran =
        # ditolak, bukan dirender.
        if ter.get("standard_terrain"):
            for _tx in (tx_start, tx_end):
                if not (rx - 0.5 <= _tx <= rx + excess_x + 0.5):
                    raise SystemExit(
                        f"terrain {Path(ter['file']).name} tepi potongan "
                        f"samping masuk frame tx={_tx:.0f} di luar "
                        f"[{rx:.0f},{rx + excess_x:.0f}] (DITOLAK)")
            for _ty in (ty_start, ty_end):
                if not (ry - 0.5 <= _ty <= ry + excess_y + 0.5):
                    raise SystemExit(
                        f"terrain {Path(ter['file']).name} tepi potongan "
                        f"atas/bawah masuk frame ty={_ty:.0f} di luar "
                        f"[{ry:.0f},{ry + excess_y:.0f}] — objek gantung/"
                        f"kaki terrain tampil di frame (DITOLAK)")
        if ter.get("standard_terrain"):
            # Semua pixel terrain yang tampil on-frame + terrain lebih
            # lambat dari latar (Arthur, 2026-12-25). Crop-window di
            # kedua ujung fase wajib di dalam rect terrain asli; tepi
            # potongan atas/bawah/kiri/kanan hanya boleh tepat di
            # batas frame atau di luar frame, tidak melayang di dalam.
            if parallax >= 1.0:
                raise SystemExit(
                    f"terrain {Path(ter['file']).name} parallax={parallax} "
                    f">=1 — terrain harus lebih lambat dari latar (DITOLAK)")
            _travel_ter = travel_x if axis == "x" else travel_y
            _travel_bg = max(1.0, bg["travel_out"])
            if _travel_ter >= _travel_bg:
                raise SystemExit(
                    f"terrain {Path(ter['file']).name} travel "
                    f"{_travel_ter:.0f}px >= latar {_travel_bg:.0f}px — "
                    f"terrain harus lebih lambat dari latar (DITOLAK)")
            if not (rx - 0.5 <= tx_lo and tx_hi <= rx + excess_x + 0.5
                    and ry - 0.5 <= ty_lo and ty_hi <= ry + excess_y + 0.5):
                raise SystemExit(
                    f"terrain {Path(ter['file']).name} crop keluar rect "
                    f"terrain tx=[{tx_lo:.0f},{tx_hi:.0f}] "
                    f"ty=[{ty_lo:.0f},{ty_hi:.0f}] rect=({rx:.0f},{ry:.0f},"
                    f"{rw:.0f},{rh:.0f}) frame={CW}x{CH} (DITOLAK)")
        # geometri lama (sebelum clamp) untuk audit/invalidasi checkpoint:
        # tw lama selalu diperlebar sebesar travel yang diinginkan, juga
        # untuk pan vertikal (terrain ikut membesar), dan ty vertikal lama
        # bisa keluar interval aman sehingga tepi potong terlihat di frame.
        legacy_tw = even(max(tw_req if "tw_req" in locals() else tw, CW + abs(desired) + 16))
        legacy_rh = max(2, int(ih * legacy_tw / iw))
        legacy_th_full = legacy_rh + (th_full - rh)
        legacy_excess_x = max(0, legacy_tw - CW)
        legacy_travel = min(desired, legacy_excess_x)
        if axis == "x":
            legacy_tx = ((legacy_excess_x - sign * legacy_travel) / 2.0,
                         (legacy_excess_x + sign * legacy_travel) / 2.0)
            legacy_ty = (min(max(anchor_y * max(0, legacy_th_full - CH), 0.0),
                             max(0, legacy_th_full - CH)),) * 2
        else:
            legacy_tx = (legacy_excess_x / 2.0,) * 2
            ls = max(0.0, (legacy_th_full - CH - abs(legacy_travel)) / 2.0)
            legacy_ty = (ls, ls + sign * legacy_travel)
        animation = terrain_animation_mode(
            sc, getattr(self, "terrain_animation", "reference"))
        if animation not in TERRAIN_ANIMATIONS:
            raise SystemExit(
                f"terrain_animation tidak dikenal: {animation} "
                f"(pilih {TERRAIN_ANIMATIONS})")
        follow_offset = follow_visible_min = follow_visible_mean = None
        if animation == "follow-background":
            _frame_len = CW if axis == "x" else CH
            _travel = travel_x if axis == "x" else travel_y
            try:
                follow_offset, follow_visible_min, \
                    follow_visible_mean = self._terrain_follow_anchor(
                        tpath, axis, _frame_len, _travel)
            except SystemExit:
                # Cache lama setengah tertulis dari crash jobs paralel:
                # hapus cache terrain itu, regenerasi sekali, coba lagi.
                if not _png_ok(tpath):
                    print(f"cache terrain korup, regenerasi sekali: "
                          f"{tpath}", flush=True)
                    try:
                        Path(tpath).unlink()
                    except FileNotFoundError:
                        pass
                    self._terrain_follow_cache = {}
                    tpath, tw_full, th_full, rect = \
                        self.terrain_merged(ter, tw)
                    follow_offset, follow_visible_min, \
                        follow_visible_mean = \
                        self._terrain_follow_anchor(
                            tpath, axis, _frame_len, _travel)
                else:
                    raise
            _length = tw_full if axis == "x" else th_full
            if not (0.0 <= follow_offset
                    and follow_offset + _travel + _frame_len
                    <= 2.0 * _length + 0.5):
                raise SystemExit(
                    f"terrain {Path(ter['file']).name} follow-background "
                    f"anchor={follow_offset:.0f} keluar pola mirror "
                    f"panjang={2.0 * _length:.0f} (DITOLAK)")
        differs = (abs(tx_start - legacy_tx[0]) > 0.5 or
                   abs(tx_end - legacy_tx[1]) > 0.5 or
                   abs(ty_start - legacy_ty[0]) > 0.5 or
                   abs(ty_end - legacy_ty[1]) > 0.5)
        return {"ter": ter, "path": tpath, "tw_full": tw_full,
                "th_full": th_full, "rect": rect, "cls": cls,
                "axis": axis, "sign": sign, "parallax": parallax,
                "desired": desired, "tw": tw,
                "tx": (tx_start, tx_end), "ty": (ty_start, ty_end),
                "tx_range": (tx_lo, tx_hi), "ty_range": (ty_lo, ty_hi),
                "travel_x": travel_x, "travel_y": travel_y,
                "legacy_tx": legacy_tx, "legacy_ty": legacy_ty,
                "legacy_travel": legacy_travel, "legacy_tw": legacy_tw,
                "legacy_rect": (0, 0, legacy_tw, legacy_rh),
                "animation": animation,
                "follow_offset": follow_offset,
                "follow_visible_min": follow_visible_min,
                "follow_visible_mean": follow_visible_mean,
                "differs": differs, "bg": bg}

    def overlay_cached(self, ov):
        with _CACHE_CREATE_LOCK:
            return self._overlay_cached_unlocked(ov)

    def _overlay_cached_unlocked(self, ov):
        """Overlay alpha WebM dipakai dari sumber resolusi penuh.

        Cache setengah resolusi + CRF30 lama menghapus garis hujan tipis:
        frame final terlihat tanpa overlay walau opacity 0,9. Sumber
        1920x1080 langsung di-scale lanczos ke output di filter ambient
        supaya streak/alpha halus tetap terlihat di atas sprite.
        """
        return self.resolve(ov["file"])

    def _lighting_floor(self, grade, sprite=False):
        """Clamp grade ke lighting floor config (Arthur, 2026-12-25:
        lighting tidak terlalu gelap). brightness tidak boleh di
        bawah floor, saturasi tidak di bawah floor, scene gelap
        (brightness floor tercapai / weather malam) gamma minimal
        gamma_floor supaya detail bayangan tetap terbaca."""
        if not grade:
            return grade
        light = getattr(self, "lighting", {}) or {}
        floor_b = light.get("sprite_min_brightness" if sprite
                            else "min_brightness", -0.06)
        floor_s = light.get("saturation_floor", 0.72)
        gamma_floor = light.get("gamma_floor", 1.08)
        # Ceiling anti-silau (Arthur 2026-12-27): preset siang/
        # cahaya suci lama brightness 0,14-0,15 + gamma 1,15-1,18
        # menumpuk dengan sky/sun/glare. Batas lembut scene1 yang
        # disetujui Arthur: brightness 0,08, gamma 1,10.
        max_b = float(light.get("max_brightness", 0.08))
        max_g = float(light.get("max_gamma", 1.10))
        max_s = float(light.get("max_saturation", 1.15))
        dark = [False]
        def _clamp(m):
            key, val = m.group(1), float(m.group(2))
            if key == "brightness" and val < floor_b:
                dark[0] = True
                return f"brightness={floor_b:.3f}"
            if key == "brightness" and val < 0:
                dark[0] = True
            if key == "brightness" and val > max_b:
                return f"brightness={max_b:.3f}"
            if key == "saturation" and val < floor_s:
                return f"saturation={floor_s:.3f}"
            if key == "saturation" and val > max_s:
                return f"saturation={max_s:.3f}"
            if key == "gamma" and val > max_g:
                return f"gamma={max_g:.3f}"
            return m.group(0)
        grade = re.sub(r"(brightness|saturation|gamma)=(-?[0-9.]+)",
                       _clamp, grade)
        if dark[0] and not sprite:
            m = re.search(r"gamma=([0-9.]+)", grade)
            if m and float(m.group(1)) < gamma_floor:
                grade = grade.replace(m.group(0), f"gamma={gamma_floor:.3f}")
            elif not m:
                grade = grade.replace(
                    "eq=", f"eq=gamma={gamma_floor:.3f}:", 1)
        return grade

    def weather_grade(self, sc):
        """Grade eksplisit timeline (environment/sky preset), di-clamp
        lighting floor. Indoor tanpa grade eksplisit memakai lift
        generik config lighting."""
        if sc.get("type") == "illustration_full":
            return None, None
        grade = sc.get("grade")
        sprite_grade = sc.get("sprite_grade")
        if sc.get("indoor") and not grade:
            light = getattr(self, "lighting", {}) or {}
            return (f"eq=brightness={light.get('indoor_brightness', 0.03):.3f}"
                    f":gamma={light.get('indoor_gamma', 1.06):.3f}"
                    f":saturation=1.05",
                    self._lighting_floor(sprite_grade, sprite=True))
        return (self._lighting_floor(grade),
                self._lighting_floor(sprite_grade, sprite=True))

    def sky_base_png(self, meta):
        with _CACHE_CREATE_LOCK:
            return self._sky_base_png_unlocked(meta)

    def _sky_base_png_unlocked(self, meta):
        from PIL import Image
        import numpy as np
        top = tuple(meta.get("base_top") or (40, 50, 80))
        bot = tuple(meta.get("base_bottom") or (110, 125, 150))
        out = self.work / "cache" / f"skybase_{self._cache_key(top, bot, self.CW, self.CH)}.png"
        if out.exists() and _png_ok(out):
            return out
        if out.exists():
            out.unlink()
        t = np.linspace(0, 1, self.CH, dtype=np.float32)[:, None, None]
        arr = (np.array(top, np.float32)[None, None, :] * (1 - t) +
               np.array(bot, np.float32)[None, None, :] * t)
        arr = np.repeat(arr, self.CW, axis=1)
        _atomic_save_image(Image.fromarray(
            np.dstack([arr, np.full((self.CH, self.CW), 255, np.float32)])
            .astype(np.uint8), "RGBA"), out)
        return out

    def sky_fade_mask(self, fade_px):
        with _CACHE_CREATE_LOCK:
            return self._sky_fade_mask_unlocked(fade_px)

    def _sky_fade_mask_unlocked(self, fade_px):
        from PIL import Image
        import numpy as np
        fade = max(8, int(fade_px))
        out = self.work / "cache" / f"skyfade_{self._cache_key(fade, self.CW, self.CH)}.png"
        if out.exists() and _png_ok(out):
            return out
        if out.exists():
            out.unlink()
        y = np.arange(self.CH, dtype=np.float32)
        a = np.clip(y / fade, 0, 1)
        a = a * a * (3 - 2 * a) * 255
        _atomic_save_image(Image.fromarray(
            np.repeat(a[:, None], self.CW, axis=1).astype(np.uint8),
            "L"), out)
        return out

    def label_png(self):
        with _CACHE_CREATE_LOCK:
            return self._label_png_unlocked()

    def _label_png_unlocked(self):
        from PIL import Image, ImageDraw, ImageFont
        out = self.work / "cache" / f"label_{self._cache_key(self.label, self.W)}.png"
        if out.exists() and _png_ok(out):
            return out
        if out.exists():
            out.unlink()
        k = self.W / 1920.0                  # label skala ikut lebar output (320p)
        im = Image.new("RGBA", (self.W, max(28, int(96 * k))), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                                      max(11, int(34 * k)))
        except Exception:
            font = ImageFont.load_default()
        tw = d.textlength(self.label, font=font)
        d.rounded_rectangle([28 * k, 20 * k, 28 * k + tw + 44 * k, 76 * k],
                            radius=max(3, int(12 * k)), fill=(0, 0, 0, 150))
        d.text((50 * k, 30 * k), self.label, font=font, fill=(255, 215, 130, 255))
        _atomic_save_image(im, out)
        return out

    def scene_title_png(self, text):
        with _CACHE_CREATE_LOCK:
            return self._scene_title_png_unlocked(text)

    def _scene_title_png_unlocked(self, text):
        """Title label per scene (Arthur 2026-12-22: supaya mudah koreksi).
        Bar gelap + teks emas di bawah label global, skala ikut lebar output."""
        from PIL import Image, ImageDraw, ImageFont
        out = self.work / "cache" / f"scenetitle_{self._cache_key(text, self.W)}.png"
        if out.exists() and _png_ok(out):
            return out
        if out.exists():
            out.unlink()
        k = self.W / 1920.0
        im = Image.new("RGBA", (self.W, max(30, int(104 * k))), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                                      max(13, int(44 * k)))
        except Exception:
            font = ImageFont.load_default()
        tw = d.textlength(text, font=font)
        d.rounded_rectangle([28 * k, 16 * k, 28 * k + tw + 48 * k, 88 * k],
                            radius=max(3, int(12 * k)), fill=(0, 0, 0, 170))
        d.text((52 * k, 28 * k), text, font=font, fill=(255, 226, 150, 255))
        _atomic_save_image(im, out)
        return out

    def efek_cahaya_clip(self, efek):
        with _CACHE_CREATE_LOCK:
            return self._efek_cahaya_clip_unlocked(efek)

    def _efek_cahaya_clip_unlocked(self, efek):
        """Clip loop overlay cahaya ANIMASI (glow berdenyut / sinar
        berputar / flicker) 720x720 alpha webm, cache. Cahaya normalnya
        gerak (Arthur 2026-12-21): bukan sprite glow statis."""
        tipe = str(efek.get("tipe", "glow"))
        warna = tuple(int(x) for x in efek.get("warna", [255, 220, 150])[:3])
        periode = max(1.0, float(efek.get("periode", 4.0)))
        key = self._cache_key("efekcahaya", tipe, warna, round(periode, 2))
        out = self.work / "cache" / f"efekcahaya_{key}.webm"
        if out.exists() and probe_dur(out) > 0.5:
            return out
        if out.exists():
            out.unlink()
        import numpy as np
        S, fps = 720, FPS
        frames = int(round(periode * fps))
        yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
        cx = cy = S / 2
        d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / (S / 2)
        ang = np.arctan2(yy - cy, xx - cx)
        radial = np.exp(-(d ** 2) * 3.2) * np.clip(1 - d, 0, 1) ** 0.7
        rng = np.random.default_rng(42)
        flick = rng.uniform(0.72, 1.0, frames)
        flick = np.convolve(np.r_[flick[-3:], flick, flick[:3]],
                            np.ones(5) / 5, mode="valid")[:frames]
        raw = bytearray()
        for i in range(frames):
            ph = 2 * np.pi * i / frames
            if tipe == "sinar" or tipe == "suci":
                rays = (np.sin(ang * 12 + ph) * .5 + .5) ** 3
                a = radial * (.35 + .65 * rays) * (.8 + .2 * np.sin(ph * 2))
                if tipe == "suci":
                    a = np.maximum(a, radial * .55 * (.85 + .15 * np.sin(ph)))
            elif tipe == "flicker":
                a = radial * flick[i] * (1 + .08 * np.sin(ang * 3 + ph * 3))
            else:  # glow berdenyut + napas halus tidak simetris
                a = radial * (.78 + .22 * np.sin(ph)) \
                    * (1 + .07 * np.sin(ang * 2 - ph))
            rgb = np.array(warna, np.float32)[None, None, :] \
                * np.ones((S, S, 1), np.float32)
            frame = np.dstack([rgb, np.clip(a, 0, 1) * 255]).astype(np.uint8)
            frame[a < .004] = 0
            raw += frame.tobytes()
        tmp = out.with_name(f".{out.name}.{os.getpid()}."
                            f"{threading.get_ident()}."
                            f"{uuid.uuid4().hex}.tmp.webm")
        cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo",
               "-pix_fmt", "rgba", "-s", f"{S}x{S}", "-r", str(fps),
               "-i", "-", "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p",
               "-b:v", "0", "-crf", "28", "-an", str(tmp)]
        proc = subprocess.run(cmd, input=bytes(raw), capture_output=True)
        if proc.returncode != 0:
            try:
                tmp.unlink()
            except FileNotFoundError:
                pass
            raise SystemExit("efek_cahaya clip gagal: "
                             + proc.stderr.decode()[-1000:])
        os.replace(tmp, out)
        return out

    def scene_filter(self, sc, idx, inputs, filters, hb, ha, scene_index):
        """Tambah input+filter satu scene; kembalikan (label, durasi render)."""
        CW, CH = self.CW, self.CH
        dur = sc["end"] - sc["start"] + hb + ha
        is_ill = sc.get("type") == "illustration_full"
        pan = dict(sc.get("pan", {}) or {})
        bg = self.bg_travel(sc, dur, scene_index)
        direction, axis, sign = bg["direction"], bg["axis"], bg["sign"]
        SW, SH, win_w, win_h = bg["SW"], bg["SH"], bg["win_w"], bg["win_h"]
        excess_x, excess_y, excess = bg["excess_x"], bg["excess_y"], bg["excess"]
        travel, zoom_r = bg["travel"], bg["zoom_r"]
        # Progress slide kecepatan stabil + fase kontinu antar-scene
        # (Arthur, 2026-12-25): posisi akhir scene sebelumnya adalah
        # posisi awal scene ini pada sumbu yang sama. Terrain memakai
        # fase yang sama dengan travel parallax 0,5, jadi masuk/
        # bergerak kontinu dan selalu setengah kecepatan latar.
        _slide_mode = bg.get("slide_mode", "pingpong")
        _alt_path = None
        if _slide_mode == "alter":
            _alt_path = sc.get("background_alt")
        elif _slide_mode == "illustration":
            _alt_path = sc.get("illustration_alt") or sc.get("background_alt")
        if _slide_mode in ("alter", "illustration") and not _alt_path:
            print(f"scene {sc.get('id', idx)} slide_mode={_slide_mode} "
                  f"tanpa file alt — fallback pingpong", flush=True)
            _slide_mode = "pingpong"
        _phase = sc.get("_slide_phase") or {}
        _p_start = float(_phase.get("p_start", 0.0 if sign > 0 else 1.0))
        _p_end = float(_phase.get("p_end", _p_start))
        sign = int(_phase.get("direction", sign))
        direction = (("right" if sign > 0 else "left") if axis == "x"
                     else ("down" if sign > 0 else "up"))
        _scene_dur = max(0.01, sc["end"] - sc["start"])
        if pan.get("ease") == "legacy" or _slide_mode == "legacy":
            _dist_edge = (1.0 - _p_start) if sign > 0 else _p_start
            _dist = min(1.0, _dist_edge)
            _u = f"clip((t-{hb:.3f})/{_scene_dur:.4f},0,1)"
            slide_e = f"clip({_p_start:.6f}+{sign * _dist:.6f}*{smoother_expr(_u)},0,1)"
            _t_switch = hb + _scene_dur
        else:
            slide_e = slide_progress_expr(
                _scene_dur + ha, max(travel, 1.0),
                float(_phase.get("speed_canvas", bg["slide_speed_canvas"])),
                bg["slide_ease"],
                "reuse" if _slide_mode == "reuse" else "pingpong",
                self.slide_reuse_factor, t0=hb,
                start_frac=_p_start, start_direction=sign,
                ramp_in=bool(_phase.get("ramp_in", True)),
                ramp_out_end=bool(_phase.get("ramp_out_end", False)),
                leg_index0=int(_phase.get("leg_index", 0)),
                single_leg=bool(_phase.get("single_leg")),
                single_leg_seconds=(_scene_dur
                                    if _phase.get("single_leg")
                                    else None))
            _fle = _phase.get("first_leg_end")
            _t_switch = hb + float(_fle) if _fle is not None else None
        _visual = {"right": "left", "left": "right",
                   "down": "up", "up": "down"}[direction]
        print(f"scene {sc.get('id', idx)} slide {_slide_mode} "
              f"kecepatan={float(_phase.get('speed_ref', bg['slide_speed_ref'])):.0f}px/dtk@1080p "
              f"fase={_p_start:.3f}->{_p_end:.3f} crop-pan={direction} "
              f"isi-geser={_visual} "
              f"leg={bg['slide_leg_seconds']:.1f}dtk durasi={dur:.1f}dtk"
              + (f" alt={Path(_alt_path).name} di t={_t_switch:.1f}dtk"
                 if _alt_path and _t_switch is not None else ""),
              flush=True)
        if getattr(self, "portrait", False):
            # Portrait: latar utuh crop portrait slide kanan-kiri
            # + terrain satu lapis parallax 0,5 di bawah sprite.
            # Sky/langit landscape dilewati (crop latar sudah
            # memuat langit aset wide).
            travel_out = bg["travel_out"]
            _layers = {}
            _grade, _sprite_grade = self.weather_grade(sc)
            _pos = f"({(excess - travel) / 2.0:.1f}+{travel:.1f}*{slide_e})"
            _bgp = self.portrait_background(sc, scene_index)
            _bi = len([i for i in inputs if i == "-i"])
            inputs += ["-i", str(_bgp)]
            filters.append(
                f"[{_bi}:v]loop=loop=-1:size=1:start=0,fps={FPS},"
                f"{_grade or 'eq=brightness=0.00:saturation=1.05'},"
                # exact=1: crop subpixel, slide 0,6px/frame tidak
                # judder lompat integer (Arthur v4 smooth)
                f"crop=w={CW}:h={CH}:x='{_pos}':y=0:exact=1,"
                f"format=rgba[bg{idx}]")
            cur = f"bg{idx}"
            _terp = self.portrait_terrain(sc, scene_index)
            if _terp is not None:
                # terrain travel setengah latar searah, crop-window
                # mulai di tengah excess-nya supaya cluster tepi
                # masuk/keluar halus, tengah frame tetap bersih.
                _ttravel = travel * 0.5
                _tstart = (excess - _ttravel) / 2.0
                _tpos = f"({_tstart:.1f}+{_ttravel:.1f}*{slide_e})"
                _ti = len([i for i in inputs if i == "-i"])
                inputs += ["-i", str(_terp)]
                filters.append(
                    f"[{_ti}:v]loop=loop=-1:size=1:start=0,fps={FPS},"
                    f"crop=w={CW}:h={CH}:x='{_tpos}':y=0:exact=1,"
                    f"format=rgba"
                    + (f",{_grade}" if _grade else "")
                    + f"[ter{idx}_portrait]")
                filters.append(f"[{cur}][ter{idx}_portrait]overlay=0:0"
                               f"[ovt{idx}_portrait]")
                cur = f"ovt{idx}_portrait"
            print(f"scene {sc.get('id', idx)} portrait latar+terrain "
                  f"utuh slide horizontal travel={travel / self.ss:.0f}px "
                  f"terrain={travel * 0.5 / self.ss:.0f}px", flush=True)
        else:
            cur = None
            # --- urutan lapis baru: langit sprite belakang -> depan ->
            #     latar panjang -> terrain belakang -> sprite -> terrain
            #     depan -> overlay weather (Arthur 2026-12-21) ---
            _lang_layers = self.langit_layers(sc)
            _benda = self.benda_langit_list(sc)
            _efek = self.efek_cahaya_list(sc, _benda)
            if _lang_layers or _benda or _efek or not sc.get("background"):
                # alas gradasi weather di belakang sprite langit transparan
                _meta = _lang_layers[0][1] if _lang_layers else {}
                base_png = self.sky_base_png(_meta)
                bi = len([i for i in inputs if i == "-i"])
                inputs += ["-i", str(base_png)]
                filters.append(f"[{bi}:v]loop=loop=-1:size=1:start=0,fps={FPS},"
                               f"format=rgba[skybase{idx}]")
                cur = f"skybase{idx}"
            # --- efek cahaya ANIMASI (glow/sinar/flicker berdenyut) di
            #     belakang benda langit; cahaya bukan sprite statis ---
            for _ei, _ef in enumerate(_efek):
                _clip = self.efek_cahaya_clip(_ef)
                _esz = even(_ef["ukuran"] / self.fmt_w * CW)
                _ex = _ef["cx"] * CW - _esz / 2
                _ey = _ef["cy"] * CH - _esz / 2
                _ii = len([i for i in inputs if i == "-i"])
                inputs += ["-stream_loop", "-1", "-c:v", "libvpx-vp9",
                           "-i", str(_clip)]
                filters.append(
                    f"[{_ii}:v]fps={FPS},scale={_esz}:{_esz}:flags=bilinear,"
                    f"format=rgba,colorchannelmixer=aa={_ef['opacity']:.3f}"
                    f"[efek{idx}_{_ei}]")
                _nxt = f"skyov{idx}_efek{_ei}"
                filters.append(f"[{cur}][efek{idx}_{_ei}]overlay="
                               f"x={_ex:.0f}:y={_ey:.0f}[{_nxt}]")
                cur = _nxt
                print(f"scene {sc.get('id', idx)} efek_cahaya {_ef['tipe']} "
                      f"animasi periode={_ef['periode']:.1f}dtk "
                      f"ukuran={_ef['ukuran']:.0f}px", flush=True)
            # --- benda langit sprite padat DIAM (parallax 0): awan slide
            #     melewati depannya, bulan/matahari tidak ikut geser ---
            for _bi, _b in enumerate(_benda):
                _bw0, _bh0 = img_size(self.resolve(_b["file"]))
                _stem = Path(_b["file"]).stem
                # ukuran = diameter badan; badan disc = 80% kanvas sprite
                _disp_w = _b["ukuran"] if _stem == "stars_default_01" \
                    else _b["ukuran"] / 0.8
                _bw = even(_disp_w / self.fmt_w * CW)
                _bh = even(_bw * _bh0 / _bw0)
                _drift = abs(bg["travel_out"]) * _b["parallax"]
                _bx = _b["cx"] * CW - _bw / 2
                _by = _b["cy"] * CH - _bh / 2
                _ii = len([i for i in inputs if i == "-i"])
                inputs += ["-i", str(self.resolve(_b["file"]))]
                filters.append(
                    f"[{_ii}:v]scale={_bw}:{_bh}:flags=lanczos,"
                    f"loop=loop=-1:size=1:start=0,fps={FPS},format=rgba,"
                    + (f"{self._lighting_floor(sc['celestial_grade'])},"
                       if sc.get("celestial_grade")
                       else "eq=saturation=1.05:contrast=1.00,")
                    + f"colorchannelmixer=aa={_b['opacity']:.3f}"
                    f"[benda{idx}_{_bi}]")
                _nxt = f"skyov{idx}_benda{_bi}"
                filters.append(
                    f"[{cur}][benda{idx}_{_bi}]overlay="
                    f"x='({_bx:.1f}+{_drift:.1f}*{slide_e})':y={_by:.0f}:eval=frame"
                    f"[{_nxt}]")
                cur = _nxt
                print(f"scene {sc.get('id', idx)} benda_langit {_stem} "
                      f"diam parallax={_b['parallax']} "
                      f"ukuran={_b['ukuran']:.0f}px posisi=({_b['cx']:.2f},"
                      f"{_b['cy']:.2f})", flush=True)
            # --- awan sprite double lapis: gerak SLIDE horizontal saja ---
            for _lname, _lang in _lang_layers:
                lw, lh = img_size(self.resolve(_lang["file"]))
                # skala: tinggi sprite = 1,5x frame (awan atas, bawah
                # transparan), lebar ekstra = jarak slide horizontal
                lscale = max(CH * 1.5 / lh, CW / lw)
                LW, LH = even(lw * lscale), even(lh * lscale)
                lex = max(0, LW - CW)
                # arah slide dari dimensi: lebar = horizontal
                ltravel = min(lex, abs(bg["travel_out"]) * float(_lang["parallax"])
                              + 90 * self.ss * float(_lang["parallax"]))
                lstart = (lex - ltravel) / 2.0
                li = len([i for i in inputs if i == "-i"])
                inputs += ["-i", str(self.resolve(_lang["file"]))]
                filters.append(
                    f"[{li}:v]scale={LW}:{LH}:flags=lanczos,"
                    f"loop=loop=-1:size=1:start=0,fps={FPS},"
                    f"crop=w={CW}:h={CH}:x='({lstart:.1f}+{ltravel:.1f}*{slide_e})'"
                    f":y='{int(CH * 0.12)}',format=rgba,"  # awan dinaikkan sedikit
                    + (f"{self._lighting_floor(sc['sky_grade'])},"
                       if sc.get("sky_grade") else "")
                    + f"colorchannelmixer=aa={float(_lang.get('opacity', 1.0)):.3f}"
                    + f"[langit{idx}_{_lname}]")
                nxt = f"skyov{idx}_{_lname}"
                filters.append(f"[{cur}][langit{idx}_{_lname}]overlay=0:0[{nxt}]")
                cur = nxt
                print(f"scene {sc.get('id', idx)} awan-{_lname} gerak=slide "
                      f"{Path(_lang['file']).name} weather={_lang.get('weather')} "
                      f"parallax={_lang['parallax']} "
                      f"travel={ltravel / self.ss:.0f}px", flush=True)
            # --- latar: cover canvas (+headroom zoom), crop-window pan kontinu ---
            if sc.get("background"):
                bg_path = self.resolve(sc["background"])
                # Fase kontinu: p=0..1 memetakan range travel yang
                # di-center di dalam excess latar. Frame selalu di dalam
                # latar; posisi tidak reset di batas scene.
                start_pos = (excess - travel) / 2.0
                pos_expr = f"({start_pos:.1f}+{travel:.1f}*{slide_e})"
                cx_expr = pos_expr if axis == "x" else f"{excess_x / 2:.1f}"
                cy_expr = pos_expr if axis == "y" else f"{excess_y / 2:.1f}"
                bg_idx = len([i for i in inputs if i == "-i"])
                inputs += ["-i", str(bg_path)]
                _grade, _sprite_grade = self.weather_grade(sc)
                chain = (f"[{bg_idx}:v]scale={SW}:{SH}:flags=lanczos,"
                         # tanpa grade weather: jangan digelapkan lagi
                         # (lighting floor, Arthur 2026-12-25)
                         f"{_grade or 'eq=brightness=0.00:saturation=1.05'},"
                         f"loop=loop=-1:size=1:start=0,fps={FPS},"
                         f"crop=w={win_w}:h={win_h}:x='{cx_expr}':y='{cy_expr}'")
                if zoom_r > 1.005:
                    _fx = float(pan.get("focus_x", 0.5))
                    _fy = float(pan.get("focus_y", 0.5))
                    chain += (f",zoompan=z='1+{zoom_r - 1:.4f}*on/{max(1, int(dur * FPS))}'"
                              f":x='iw*{_fx:.3f}-(iw/zoom/2)':y='ih*{_fy:.3f}-(ih/zoom/2)':d=1:s={CW}x{CH}:fps={FPS}")
                chain += f",format=rgba[bg{idx}]"
                filters.append(chain)
                if cur and _lang_layers:
                    # sky-fade: bagian atas latar meluruh transparan agar
                    # sprite langit di belakangnya terlihat (awan 3D)
                    # sky_fade_px = px @1080p referensi -> skala ke canvas
                    _fade = float(_lang_layers[0][1].get("sky_fade_px", 700 if _benda else 380)) * CH / 1080.0
                    if _fade > 8:
                        mask = self.sky_fade_mask(_fade)
                        mi = len([i for i in inputs if i == "-i"])
                        inputs += ["-i", str(mask)]
                        filters.append(f"[{mi}:v]loop=loop=-1:size=1:start=0,"
                                       f"fps={FPS},format=gray[bgmask{idx}]")
                        filters.append(f"[bg{idx}][bgmask{idx}]alphamerge[bgf{idx}]")
                        filters.append(f"[{cur}][bgf{idx}]overlay=0:0[bgov{idx}]")
                        cur = f"bgov{idx}"
                    else:
                        filters.append(f"[{cur}][bg{idx}]overlay=0:0[bgov{idx}]")
                        cur = f"bgov{idx}"
                elif cur:  # latar di atas alas/langit
                    filters.append(f"[{cur}][bg{idx}]overlay=0:0[bgov{idx}]")
                    cur = f"bgov{idx}"
                else:
                    cur = f"bg{idx}"
            # --- kelanjutan alter/ilustrasi: leg pertama habis ->
            #     crossfade halus ke latar alter/ilustrasi tepat di ujung
            #     balik, slide lanjut berbalik arah kecepatan sama
            #     (terrain + sprite tetap di atasnya; ilustrasi full
            #     tanpa sprite tetap scene illustration tersendiri) ---
            if _alt_path and cur and _t_switch is not None and _t_switch < hb + _scene_dur - 0.5:
                _aw, _ah = img_size(self.resolve(_alt_path))
                _as = max(CW * zoom_r / _aw, CH * zoom_r / _ah)
                _aSW, _aSH = even(_aw * _as), even(_ah * _as)
                _aex = max(0, (_aSW - win_w) if axis == "x" else (_aSH - win_h))
                _atravel = min(travel, _aex) if _aex > 0 else travel
                _astart = (_aex - _atravel) / 2.0
                # Alt mengikuti trajectory pingpong yang sama persis
                # (crossfade tepat di ujung balik leg pertama): kamera
                # berbalik arah, scenery berganti, terrain/awan tetap
                # sinkron parallax — tidak ada lompatan posisi.
                _apos = f"({_astart:.1f}+{_atravel:.1f}*{slide_e})"
                _acx = _apos if axis == "x" else f"{max(0, _aSW - win_w) / 2:.1f}"
                _acy = _apos if axis == "y" else f"{max(0, _aSH - win_h) / 2:.1f}"
                _ai = len([i for i in inputs if i == "-i"])
                inputs += ["-i", str(self.resolve(_alt_path))]
                _agrade, _ = self.weather_grade(sc)
                filters.append(
                    f"[{_ai}:v]scale={_aSW}:{_aSH}:flags=lanczos,"
                    f"{_agrade or 'eq=brightness=0.00:saturation=1.05'},"
                    f"loop=loop=-1:size=1:start=0,fps={FPS},"
                    f"crop=w={win_w}:h={win_h}:x='{_acx}':y='{_acy}',"
                    f"format=rgba,fade=t=in:st={_t_switch:.3f}:d=1.5:alpha=1"
                    f"[bgalt{idx}]")
                filters.append(f"[{cur}][bgalt{idx}]overlay=0:0:"
                               f"enable='gte(t,{_t_switch:.3f})'[bgaltov{idx}]")
                cur = f"bgaltov{idx}"
            travel_out = bg["travel_out"]       # jarak geser latar dlm canvas px
            # --- terrain parallax + drop shadow + CLAMP TEPI (di atas latar,
            #     di bawah sprite): tepi potong terrain selalu di luar frame ---
            def _terrain_overlay(lname, lay, cur):
                nonlocal inputs, filters
                # offset_y_px: geser terrain vertikal di frame, px @1080p
                # referensi, positif = turun (Arthur 2026-12-22: Scene 4
                # tanah terlalu tinggi, terrain diturunkan).
                _off_y = float(lay.get("offset_y_px", 0) or 0) * CH / 1080.0
                if lay.get("derived_from"):
                    # terrain1 turunan: strip kecil tepi atas/bawah frame,
                    # slide paling lambat, tidak menutupi sprite tengah
                    spath, sw_, sh_ = self.terrain1_derived_strip(lay)
                    excess = max(0, sw_ - CW)
                    tpar = float(lay.get("parallax", 0.18))
                    ttravel = min(excess, abs(bg["travel_out"]) * tpar
                                  + 18 * self.ss * tpar)
                    x0 = -(excess - ttravel) / 2.0
                    x1 = x0 - ttravel
                    ypos = (CH - sh_ if lay.get("edge", "bottom") == "bottom"
                            else 0) + _off_y
                    ti = len([i for i in inputs if i == "-i"])
                    inputs += ["-i", str(spath)]
                    _tgrade, _ = self.weather_grade(sc)
                    filters.append(f"[{ti}:v]loop=loop=-1:size=1:start=0,"
                                   f"fps={FPS},format=rgba"
                                   + (f",{_tgrade}" if _tgrade else "")
                                   + f"[ter{idx}_{lname}]")
                    nxt = f"ovt{idx}_{lname}"
                    filters.append(f"[{cur}][ter{idx}_{lname}]overlay="
                                   f"x='({x0:.1f}+{x1-x0:.1f}*{slide_e})':y={ypos}"
                                   f":eval=frame[{nxt}]")
                    print(f"scene {sc.get('id', idx)} terrain1-turunan "
                          f"dari {Path(lay['derived_from']).name} "
                          f"edge={lay.get('edge','bottom')} "
                          f"strip_h={sh_/CH:.1%} frame parallax={tpar} "
                          f"travel={ttravel/self.ss:.0f}px (paling lambat)",
                          flush=True)
                    return nxt
                plan = self.terrain_plan(sc, dur, scene_index, layer=lay)
                if not plan:
                    return cur
                tx0, tx1 = plan.get("tx_range", plan["tx"])
                ty0, ty1 = plan.get("ty_range", plan["ty"])
                _off_x = float(lay.get("offset_x_px", 0) or 0) * CW / 1920.0
                _tgrade, _ = self.weather_grade(sc)
                nxt = f"ovt{idx}_{lname}"
                if plan.get("animation") == "follow-background":
                    # Follow-background: crop virtual pola [terrain][mirror]
                    # bergerak s0+travel*slide_e, e persis fase slide latar.
                    # Overlay normal+mirror bergeser berlawanan crop dengan
                    # speed terrain (setengah latar), arah/reversal sama.
                    # Sumbu tegak lurus tetap di ty/tx aman rect asli,
                    # jadi potongan atas/bawah/samping tidak masuk frame.
                    _travel = plan["travel_x"] if axis == "x" else plan["travel_y"]
                    _s0 = float(plan["follow_offset"] or 0.0)
                    _s_expr = (f"({_s0:.1f}+{_travel:.1f}*{slide_e})"
                               if abs(_travel) > 0.05 else f"{_s0:.1f}")
                    _length = plan["tw_full"] if axis == "x" else plan["th_full"]
                    _paths = [plan["path"], self.terrain_mirrored(plan)]
                    for _ci, _path in enumerate(_paths):
                        ti = len([i for i in inputs if i == "-i"])
                        inputs += ["-i", str(_path)]
                        _label = f"ter{idx}_{lname}f{_ci}"
                        filters.append(
                            f"[{ti}:v]loop=loop=-1:size=1:start=0,fps={FPS},"
                            f"format=rgba"
                            + (f",{_tgrade}" if _tgrade else "")
                            + f"[{_label}]")
                        _base = _ci * _length
                        if axis == "x":
                            _x_expr = f"({_base:.1f}-{_s_expr}+{_off_x:.1f})"
                            _y_expr = f"{-_off_y - ty0:.1f}"
                            # ty0 crop aman: overlay y=-ty0+offset frame
                            _y_expr = f"{_off_y - ty0:.1f}"
                        else:
                            _x_expr = f"{_off_x - tx0:.1f}"
                            _y_expr = f"({_base:.1f}-{_s_expr}+{_off_y:.1f})"
                        _next = nxt if _ci == len(_paths) - 1 else f"{nxt}f{_ci}"
                        filters.append(
                            f"[{cur}][{_label}]overlay=x='{_x_expr}':"
                            f"y='{_y_expr}':eval=frame[{_next}]")
                        cur = _next
                else:
                    # slide-appear: perilaku sample sebelumnya, crop rect
                    # aset apa adanya mengikuti fase kontinu.
                    tx_expr = (f"({tx0:.1f}+{tx1 - tx0:.1f}*{slide_e})"
                               if abs(tx1 - tx0) > 0.05 else f"{tx0:.1f}")
                    ty_expr = (f"({ty0:.1f}+{ty1 - ty0:.1f}*{slide_e})"
                               if abs(ty1 - ty0) > 0.05 else f"{ty0:.1f}")
                    ti = len([i for i in inputs if i == "-i"])
                    inputs += ["-i", str(plan["path"])]
                    filters.append(f"[{ti}:v]loop=loop=-1:size=1:start=0,fps={FPS},"
                                   f"crop=w={CW}:h={CH}:x='{tx_expr}':y='{ty_expr}'"
                                   + (f",format=rgba,{_tgrade}" if _tgrade else "")
                                   + f"[ter{idx}_{lname}]")
                    filters.append(f"[{cur}][ter{idx}_{lname}]"
                                   f"overlay={_off_x:.1f}:{_off_y:.1f}[{nxt}]")
                    cur = nxt
                print(f"scene {sc.get('id', idx)} pan {direction} "
                      f"travel={travel_out / self.ss:.0f}px terrain-{lname} "
                      f"{Path(plan['ter']['file']).name} kelas={plan['cls']['kind']} "
                      f"parallax={plan['parallax']} "
                      f"travel_x={plan['travel_x'] / self.ss:.0f}px "
                      f"travel_y={plan['travel_y'] / self.ss:.0f}px "
                      f"terrain_w={plan['tw'] / self.ss:.0f}px "
                      f"kecepatan-terrain={float(_phase.get('speed_ref', bg['slide_speed_ref'])) * ((plan['travel_x'] if axis == 'x' else plan['travel_y']) / max(1.0, bg['travel_out'])):.0f}px/dtk@1080p "
                      f"animasi-terrain={plan.get('animation')} "
                      f"follow-anchor={(plan.get('follow_offset') or 0) / self.ss:.0f}px "
                      f"follow-alpha-min={(plan.get('follow_visible_min') or 0):.3f}"
                      f"{' CLAMP' if plan['differs'] else ''}", flush=True)
                return nxt
            _layers = dict(self.terrain_layers(sc))
            for _ln in sorted(k for k in _layers if k.startswith("belakang")):
                # semua terrain existing = terrain2, di belakang sprite
                cur = _terrain_overlay(_ln, _layers[_ln], cur)
        # --- sprite di atas terrain, center dinamis glide ---
        # Animasi muncul slow (Arthur 2026-12-24): sprite BARU masuk
        # scene fade smootherstep + scale 0,88->1 + glide dari kanan/
        # bawah (medium/character 3,2 dtk, small 3,8, large/monster
        # 4,8). Sprite enter_effect smoke-dissolve fokus area sprite
        # muncul + hilang slow di akhir scene-nya. Sprite berlanjut
        # (identitas sama, alter boleh ganti) tampil penuh, hanya glide
        # center 1,35 dtk bila posisi berubah. Scene pertama: sprite
        # sudah hadir, tanpa animasi masuk.
        scene_dur = sc["end"] - sc["start"]
        # layer timeline: kecil di belakang, besar di depan (stabil).
        _chars = sorted(sc.get("characters", [])[:4],
                        key=lambda c: c.get("layer") or 0)
        _any_active = any(c.get("active") or c.get("highlight")
                          for c in _chars)
        _ident_count = {}
        for _c in _chars:
            _ident_count[sprite_identity(_c)] = \
                _ident_count.get(sprite_identity(_c), 0) + 1
        _switch_ids = {id(_c) for _c in _chars
                       if _ident_count[sprite_identity(_c)] > 1}
        # Jadwal muncul bertahap (Arthur, 2026-12-25): sprite baru
        # TIDAK semua mulai di frame pertama. Urutan = field "order"
        # bila ada, selain itu urutan array; jeda antar sprite =
        # config sprite_stagger_seconds (dikompres bila scene
        # pendek). Jadwal eksplisit enter_turn/enter_at menang.
        # Sprite berlanjut dari scene sebelumnya tidak muncul ulang
        # (kecuali jadwal eksplisit di scene ini).
        def _has_entrance(c):
            return bool(c.get("is_new")) or c.get("enter_offset") is not None
        _new_rank = {id(c): r for r, c in enumerate(sorted(
            (c for c in _chars if _has_entrance(c)
             and c.get("enter_offset") is None),
            key=lambda c: (c.get("order") if c.get("order") is not None
                           else _chars.index(c))))}
        _max_delay = max(0.0, scene_dur - 2.0)
        _stagger = self.sprite_stagger
        if _new_rank and max(_new_rank.values()) * _stagger > _max_delay:
            _stagger = _max_delay / max(_new_rank.values())
        for ci, char in enumerate(_chars):
            sp = self.feathered_sprite(char)
            sp_w, sp_h = img_size(sp)
            _, _sgrade = self.weather_grade(sc)
            grade = f",{_sgrade}" if _sgrade else ""
            if char.get("facing") == "left":
                grade += ",hflip"
            if char.get("active") or char.get("highlight"):
                grade += ",eq=brightness=0.06:saturation=1.08"
            elif _any_active:
                grade += ",eq=brightness=-0.04:saturation=0.92"
            _pos = char.get("position") or {}
            if getattr(self, "portrait", False) and char.get("cy") is not None:
                # diagonal portrait: cy slot layout (px @1920)
                _cy = float(char["cy"]) / float(self.fmt_h) * CH
            else:
                _cy = (float(_pos["y"]) * CH if _pos.get("y") is not None
                       else CH / 2.0)
            # Drift sprite mengikuti perpindahan BERSIH kamera
            # (progress akhir-awal x travel), dibatasi maks 96px
            # @1080p — travel leg penuh 3840px tidak lagi menyeret
            # sprite 614px menempel tepi frame (Arthur, 2026-12-25:
            # sprite wajib on-frame termasuk drift slide).
            _net = _p_end - _p_start
            _drift_cap = 96.0 * self.scale
            _drift = float(char.get(
                "drift_px",
                0.0 if getattr(self, "portrait", False)
                else -_net * abs(travel_out) / self.ss * 0.16))
            _drift = min(max(_drift, -_drift_cap), _drift_cap)
            cx1 = (char.get("cx", self.fmt_w / 2) + _drift / 2) / self.fmt_w * CW
            cx0 = (char.get("cx_prev", char.get("cx", self.fmt_w / 2))
                   - _drift / 2) / self.fmt_w * CW
            # ON-FRAME wajib (Arthur, 2026-12-25): center dibatasi
            # margin aman + lebar sprite aktual (klip asap lebih
            # lebar) untuk posisi akhir, posisi awal/drift, glide
            # masuk, dan glide keluar. Sprite lebih lebar dari area
            # aman = ditolak, bukan dibiarkan keluar frame.
            _eff_w = sp_w * (1.0 + (0.18 * sp_h / max(1, sp_w)
                                    if (char.get("vfx") or
                                        sprite_vfx_default(char)) == "smoke"
                                    else 0.0))
            _marg = ((PORTRAIT_MARGIN / PORTRAIT_FMT_W)
                     if getattr(self, "portrait", False)
                     else SPRITE_LAYOUT_MARGIN / 1920.0) * CW
            _lo, _hi = _marg + _eff_w / 2.0, CW - _marg - _eff_w / 2.0
            if _hi < _lo:
                raise SystemExit(
                    f"scene {sc.get('id', idx)} sprite "
                    f"{Path(char['file']).name} lebar tampil "
                    f"{_eff_w / self.ss:.0f}px > area aman "
                    f"{(CW - 2 * _marg) / self.ss:.0f}px — keluar frame "
                    f"(DITOLAK, kecilkan height_frac/pecah scene)")
            cx1 = min(max(cx1, _lo), _hi)
            cx0 = min(max(cx0, _lo), _hi)
            _marg_y = 16.0 / 1080.0 * CH
            if sp_h > CH - 2 * _marg_y:
                raise SystemExit(
                    f"scene {sc.get('id', idx)} sprite "
                    f"{Path(char['file']).name} tinggi tampil "
                    f"{sp_h / self.ss:.0f}px keluar frame vertikal "
                    f"(DITOLAK)")
            vfx = sprite_vfx_default(char)
            exit_vfx = char.get("exit_vfx") or sprite_exit_vfx(char)
            # Muncul bertahap: scene pertama pun stagger (tidak
            # tiba-tiba semua sudah ada); berlanjut tanpa jadwal =
            # tampil penuh. enter_t = detik lokal scene+handle.
            is_new = _has_entrance(char)
            anim = is_new and vfx != "none"
            if char.get("enter_offset") is not None:
                enter_delay = min(max(float(char["enter_offset"]), 0.0),
                                  max(0.0, scene_dur - 0.5))
            elif is_new:
                enter_delay = _new_rank.get(id(char), 0) * _stagger
            else:
                enter_delay = 0.0
            enter_t = hb + enter_delay
            if getattr(self, "portrait", False):
                # Portrait v4: glide tengah->posisi 1,2-1,8 dtk,
                # bukan animasi slow 3,2 dtk landscape.
                dur_e = portrait_enter_dur(char.get("size", "medium"))
            else:
                dur_e = self.sprite_anim_dur.get(
                    char.get("size", "medium"), 3.2)
            dur_e = min(dur_e, max(0.8, scene_dur * 0.6))
            if id(char) in _switch_ids:
                # Ganti wujud tokoh sama: crossfade pendek saja,
                # jangan dua wujud visible bersamaan berdetik-detik.
                dur_e = min(dur_e, 0.35)
            # Hilang: jadwal eksplisit exit_turn/exit_at (semua vfx),
            # atau smoke tidak berlanjut seperti sebelumnya.
            dur_x = dur_e
            if char.get("exit_offset") is not None:
                exit_start = hb + min(max(float(char["exit_offset"]), 0.0),
                                      scene_dur)
                exit_anim = exit_vfx != "none" and exit_start < hb + scene_dur - 0.1
                dur_x = min(dur_x, max(0.5, hb + scene_dur - exit_start))
            else:
                exit_anim = (exit_vfx == "smoke" and anim
                             and not char.get("continues_next", True)
                             and scene_dur > 2 * dur_e + 1.0)
                exit_start = hb + scene_dur - dur_x
            # Glide masuk/keluar dari arah tengah frame, di-clamp
            # supaya posisi awal glide (skala 0,88) tetap on-frame
            # dengan margin aman (Arthur, 2026-12-25).
            dx_from = 52 * CW / 854.0     # glide template 52px @854
            if cx1 > CW / 2.0:
                dx_from = -dx_from
            _start_lo = _marg + _eff_w * 0.88 / 2.0
            _start_hi = CW - _marg - _eff_w * 0.88 / 2.0
            dx_from = min(max(cx1 + dx_from, _start_lo), _start_hi) - cx1
            dy_from = 10 * CH / 480.0
            # bawah sprite saat glide tidak boleh lewat margin bawah
            dy_from = min(dy_from, max(0.0, CH - _marg_y
                                       - (_cy + sp_h / 2.0)))
            def _cx_expr(t0, dur, reverse=False):
                if getattr(self, "portrait", False):
                    # v4: keluar dari tengah frame -> posisi akhir
                    return portrait_glide_exprs(
                        cx1, _cy, CW, CH, t0, dur, reverse)[0]
                u = f"clip((t-{t0:.3f})/{dur:.3f},0,1)"
                _se = smoother_expr(u)
                if reverse:
                    return f"({cx1:.0f}+{dx_from:.0f}*{_se})"
                return f"({cx1 + dx_from:.0f}-{dx_from:.0f}*{_se})"
            def _y_expr(t0, dur, base_h, reverse=False):
                if getattr(self, "portrait", False):
                    _cy_e = portrait_glide_exprs(
                        cx1, _cy, CW, CH, t0, dur, reverse)[1]
                    return f"({_cy_e}-h/2)"
                u = f"clip((t-{t0:.3f})/{dur:.3f},0,1)"
                _se = smoother_expr(u)
                if reverse:
                    return f"({_cy:.0f}-h/2+{dy_from:.0f}*{_se})"
                return f"({_cy:.0f}-h/2+{dy_from:.0f}*(1-{_se}))"
            if anim and (vfx == "smoke" or exit_vfx == "smoke"):
                pattern, clip_w, clip_h, _n = self.smoke_sprite_clip(
                    char, dur_e)
                clip_w, clip_h = even(clip_w), even(clip_h)
                # muncul: klip smoke-dissolve + glide masuk
                if vfx != "smoke":
                    # enter fade, exit smoke: tahan tampil sejak enter
                    si = len([i for i in inputs if i == "-i"])
                    inputs += ["-i", str(sp)]
                    filters.append(
                        f"[{si}:v]loop=loop=-1:size=1:start=0,fps={FPS},"
                        f"format=rgba{grade},"
                        f"fade=t=in:st={enter_t:.3f}:d={dur_e:.3f}:alpha=1"
                        f"[sp{idx}_{ci}pre]")
                    nxt = f"ovs{idx}_{ci}pre"
                    filters.append(
                        f"[{cur}][sp{idx}_{ci}pre]overlay="
                        f"x='{cx1:.0f}-w/2':y='{_cy:.0f}-h/2':eval=frame:"
                        f"enable='between(t,{enter_t:.3f},"
                        f"{exit_start if exit_anim else hb + scene_dur + ha:.3f})'"
                        f"[{nxt}]")
                    cur = nxt
                ii = len([i for i in inputs if i == "-i"])
                inputs += ["-framerate", str(FPS), "-i", str(pattern)]
                filters.append(
                    f"[{ii}:v]fps={FPS},scale={clip_w}:{clip_h}:flags=bilinear,"
                    f"format=rgba{grade},setpts=PTS-STARTPTS+{enter_t:.3f}/TB"
                    f"[sp{idx}_{ci}in]")
                nxt = f"ovs{idx}_{ci}in"
                filters.append(
                    f"[{cur}][sp{idx}_{ci}in]overlay="
                    f"x='{_cx_expr(enter_t, dur_e)}-w/2':"
                    f"y='{_y_expr(enter_t, dur_e, clip_h)}':eval=frame:"
                    f"enable='between(t,{enter_t:.3f},"
                    f"{enter_t + dur_e if vfx == 'smoke' else enter_t:.3f})':"
                    f"eof_action=pass[{nxt}]")
                cur = nxt
                # tahan tampil penuh di antara muncul dan hilang
                hold_end = exit_start if exit_anim else hb + scene_dur + ha
                hold_start = (enter_t + dur_e if vfx == "smoke"
                              else enter_t + dur_e)
                si = len([i for i in inputs if i == "-i"])
                inputs += ["-i", str(sp)]
                _hold_fade = (f",fade=t=out:st={exit_start:.3f}"
                              f":d={dur_x:.3f}:alpha=1"
                              if exit_anim and exit_vfx != "smoke" else "")
                filters.append(f"[{si}:v]loop=loop=-1:size=1:start=0,"
                               f"fps={FPS},format=rgba{grade}{_hold_fade}"
                               f"[sp{idx}_{ci}]")
                nxt = f"ovs{idx}_{ci}"
                filters.append(
                    f"[{cur}][sp{idx}_{ci}]overlay=x='{cx1:.0f}-w/2':"
                    f"y='{_cy:.0f}-h/2':eval=frame:"
                    f"enable='between(t,{hold_start:.3f},{hold_end:.3f})'"
                    f"[{nxt}]")
                cur = nxt
                if exit_anim and exit_vfx == "smoke":
                    # hilang slow: klip smoke sama di-reverse + glide keluar
                    ii = len([i for i in inputs if i == "-i"])
                    inputs += ["-framerate", str(FPS), "-i", str(pattern)]
                    filters.append(
                        f"[{ii}:v]fps={FPS},reverse,"
                        f"scale={clip_w}:{clip_h}:flags=bilinear,"
                        f"format=rgba{grade},"
                        f"setpts=PTS-STARTPTS+{exit_start:.3f}/TB"
                        f"[sp{idx}_{ci}out]")
                    nxt = f"ovs{idx}_{ci}out"
                    filters.append(
                        f"[{cur}][sp{idx}_{ci}out]overlay="
                        f"x='{_cx_expr(exit_start, dur_x, reverse=True)}-w/2':"
                        f"y='{_y_expr(exit_start, dur_x, clip_h, reverse=True)}':"
                        f"eval=frame:enable='between(t,{exit_start:.3f},"
                        f"{exit_start + dur_x:.3f})':eof_action=pass[{nxt}]")
                    cur = nxt
                print(f"scene {sc.get('id', idx)} sprite "
                      f"{Path(char['file']).name} smoke-dissolve muncul "
                      f"t={enter_delay:.1f}dtk {dur_e:.1f}dtk" +
                      (f" hilang {dur_x:.1f}dtk" if exit_anim else ""),
                      flush=True)
                continue
            si = len([i for i in inputs if i == "-i"])
            inputs += ["-i", str(sp)]
            if anim:
                # fade alpha slow + scale 0,88->1 smootherstep eval
                # frame + glide posisi smootherstep. Alpha pakai fade
                # linear (geq per-pixel smootherstep terukur 0,05x di
                # 480p, terlalu berat untuk MacBook Air); scale/glide
                # smootherstep yang memberi rasa slow-nya.
                u = f"clip((t-{enter_t:.3f})/{dur_e:.3f},0,1)"
                _se = smoother_expr(u)
                _fade_out = (f",fade=t=out:st={exit_start:.3f}"
                             f":d={dur_x:.3f}:alpha=1" if exit_anim else "")
                if getattr(self, "portrait", False):
                    # v4 smooth: scale 0,92->1 lanczos ukuran genap
                    # (tidak shimmer pembulatan), geser subpixel
                    # pad/crop exact, overlay di floor(posisi).
                    # Fade durasi = durasi glide persis (sinkron).
                    _cx_e, _cy_e = portrait_glide_exprs(
                        cx1, _cy, CW, CH, enter_t, dur_e)
                    if exit_anim:  # keluar glide balik ke tengah
                        _cx_o, _cy_o = portrait_glide_exprs(
                            cx1, _cy, CW, CH, exit_start, dur_x,
                            reverse=True)
                        _cx_e = (f"if(lt(t,{exit_start:.3f}),"
                                 f"{_cx_e},{_cx_o})")
                        _cy_e = (f"if(lt(t,{exit_start:.3f}),"
                                 f"{_cy_e},{_cy_o})")
                    filters.append(
                        f"[{si}:v]loop=loop=-1:size=1:start=0,"
                        f"fps={FPS},format=rgba{grade},"
                        f"fade=t=in:st={enter_t:.3f}:d={dur_e:.3f}"
                        f":alpha=1{_fade_out},"
                        f"scale=w='max(2,trunc(iw*(0.92+0.08*{_se})"
                        f"/2)*2)':h='max(2,trunc(ih*(0.92+0.08*"
                        f"{_se})/2)*2)':eval=frame:flags=lanczos,"
                        f"{subpixel_shift_chain(_cx_e, _cy_e)}"
                        f"[sp{idx}_{ci}]")
                    cx = _cx_e
                    y = f"floor({_cy_e}-h/2)"
                    _ov_x = f"floor({cx}-w/2)"
                else:
                    filters.append(
                        f"[{si}:v]loop=loop=-1:size=1:start=0,fps={FPS},"
                        f"format=rgba{grade},"
                        f"fade=t=in:st={enter_t:.3f}:d={dur_e:.3f}:alpha=1"
                        f"{_fade_out},"
                        f"scale=w='max(2,iw*(0.88+0.12*{_se}))':"
                        f"h='max(2,ih*(0.88+0.12*{_se}))':eval=frame"
                        f"[sp{idx}_{ci}]")
                    cx = _cx_expr(enter_t, dur_e)
                    y = _y_expr(enter_t, dur_e, sp_h)
                    _ov_x = f"{cx}-w/2"
                print(f"scene {sc.get('id', idx)} sprite "
                      f"{Path(char['file']).name} muncul bertahap "
                      f"t={enter_delay:.1f}dtk {dur_e:.1f}dtk fade+glide"
                      + (f" hilang t={exit_start - hb:.1f}dtk"
                         if exit_anim else ""), flush=True)
            else:
                # berlanjut / scene pertama / vfx none: tampil penuh.
                # Legacy internal timeline: enter/exit eksplisit tetap
                # fade 1 dtk seperti sebelumnya.
                fade = ""
                if exit_anim:
                    fade += (f",fade=t=out:st={exit_start:.3f}"
                             f":d={dur_x:.3f}:alpha=1")
                if "enter" in char or "exit" in char:
                    enter = hb + max(0.0, char.get("enter", sc["start"])
                                     - sc["start"])
                    exit_ = hb + min(scene_dur,
                                     char.get("exit", sc["end"]) - sc["start"])
                    if char.get("fade_in", True) and enter > 0.05:
                        fade += (f",fade=t=in:st={max(0.0, enter - 0.5):.2f}"
                                 f":d=1:alpha=1")
                    if char.get("fade_out", True) and exit_ < dur - 0.05:
                        fade += (f",fade=t=out:st={max(0.0, exit_ - 0.5):.2f}"
                                 f":d=1:alpha=1")
                if getattr(self, "portrait", False):
                    # berlanjut portrait: glide posisi float +
                    # subpixel, tidak lompat integer (v4 smooth)
                    if abs(cx0 - cx1) < 1:
                        cx = f"{cx1:.2f}"
                    else:
                        u = f"clip((t-{hb - 0.675:.3f})/1.35,0,1)"
                        cx = (f"({cx0:.2f}+({cx1 - cx0:.2f})*"
                              f"{smoother_expr(u)})")
                    _cy_e = f"{_cy:.2f}"
                    filters.append(
                        f"[{si}:v]loop=loop=-1:size=1:start=0,"
                        f"fps={FPS},format=rgba{grade}{fade},"
                        f"{subpixel_shift_chain(cx, _cy_e)}"
                        f"[sp{idx}_{ci}]")
                    y = f"floor({_cy_e}-h/2)"
                    _ov_x = f"floor({cx}-w/2)"
                else:
                    filters.append(f"[{si}:v]loop=loop=-1:size=1:start=0,"
                                   f"fps={FPS},format=rgba{grade}{fade}"
                                   f"[sp{idx}_{ci}]")
                    if abs(cx0 - cx1) < 1:
                        cx = f"{cx1:.0f}"
                    else:
                        u = f"clip((t-{hb - 0.675:.3f})/1.35,0,1)"
                        cx = f"({cx0:.0f}+({cx1 - cx0:.0f})*{smoother_expr(u)})"
                    y = f"{_cy:.0f}-h/2"
                    _ov_x = f"{cx}-w/2"
            nxt = f"ovs{idx}_{ci}"
            filters.append(f"[{cur}][sp{idx}_{ci}]overlay=x='{_ov_x}':"
                           f"y='{y}':eval=frame[{nxt}]")
            cur = nxt
        for _ln in sorted(k for k in _layers if k.startswith("depan")):
            # foreground di depan sprite (double terrain, boleh split)
            cur = _terrain_overlay(_ln, _layers[_ln], cur)
        # --- downscale canvas -> output, overlay ambient, vignette ---
        filters.append(f"[{cur}]scale={self.W}:{self.H}:flags=lanczos[base{idx}]")
        cur = f"base{idx}"
        overlays = list(sc.get("overlays", []))
        for oi, ov in enumerate(overlays):
            if isinstance(ov, str):
                ov = {"file": ov}
            op = float(ov.get("opacity", 0.22))
            # Overlay partikel tipis (hujan/salju/debu) alpha sumbernya
            # rendah; tanpa gain garisnya hilang di encode final CRF33
            # walau sudah di atas sprite. alpha_gain per overlay di
            # timeline menaikkan alpha saja, aset tidak diubah.
            alpha_gain = float(ov.get("alpha_gain", 1.0))
            off = float(ov.get("offset", (sc["start"] % 12.0)))
            src = self.overlay_cached(ov)
            oi_idx = len([i for i in inputs if i == "-i"])
            if src.suffix.lower() == ".webm":
                inputs += ["-ss", f"{off:.2f}", "-stream_loop", "-1",
                           "-c:v", "libvpx-vp9", "-i", str(src)]
                filters.append(f"[{oi_idx}:v]fps={FPS},scale={self.W}:{self.H}:flags=lanczos,"
                               f"format=rgba,colorchannelmixer=aa={min(1.0, op * alpha_gain):.3f}[amb{idx}_{oi}]")
            else:   # mp4 luma lama: screen blend luma saja
                inputs += ["-ss", f"{off:.2f}", "-stream_loop", "-1", "-i", str(src)]
                filters.append(f"[{oi_idx}:v]fps={FPS},scale={self.W}:{self.H}:flags=bilinear,"
                               f"format=gray,format=yuv420p[amb{idx}_{oi}]")
                nxt = f"ova{idx}_{oi}"
                filters.append(f"[{cur}][amb{idx}_{oi}]blend=c0_mode=screen:"
                               f"c0_opacity={op:.3f}:c1_mode=normal:c1_opacity=1:"
                               f"c2_mode=normal:c2_opacity=1[{nxt}]")
                cur = nxt
                continue
            nxt = f"ova{idx}_{oi}"
            _enable = ""
            if ov.get("start_at") is not None or ov.get("end_at") is not None:
                _a = hb + float(ov.get("start_at") or 0.0)
                _b = hb + float(ov.get("end_at") or scene_dur)
                _enable = f":enable='between(t,{_a:.3f},{_b:.3f})'"
            if ov.get("blend") == "screen":
                filters.append(
                    f"[{cur}][amb{idx}_{oi}]blend=all_mode=screen:"
                    # alpha sudah diskala op*alpha_gain di atas;
                    # all_opacity=op lama mengalikan opacity dua kali
                    f"all_opacity=1.000{_enable}[{nxt}]")
            else:
                filters.append(
                    f"[{cur}][amb{idx}_{oi}]overlay=0:0{_enable}[{nxt}]")
            cur = nxt
        # vignette lebih ringan dari PI/4.2 lama (lighting floor:
        # tepi frame jangan terlalu gelap), diatur config lighting.
        filters.append(f"[{cur}]vignette={self.lighting['vignette']},"
                       f"trim=duration={dur:.3f},"
                       f"setpts=PTS-STARTPTS,format=yuv420p[sc{idx}]")
        return f"sc{idx}", dur

    def _valid_subsegs(self, subdir, seg_dur, env):
        """Subsegmen kontigu valid dari awal; potong (hapus) ekor rusak.

        Valid: durasi cocok ukuran subseg/legacy (+-0,6dtk), atau
        subsegmen terakhir yang menutup seg_dur. File parsial hasil
        proses terbunuh (durasi pendek / probe 0) dibuang beserta
        sesudahnya, resume mulai dari offset valid terakhir.
        """
        sizes = [env["subseg"]] + list(env["legacy"])
        valid, offset = [], 0.0
        i = 0
        while True:
            f = subdir / f"sub{i:03d}.mp4"
            if not f.exists():
                break
            d = probe_dur(f)
            remain = seg_dur - offset
            ok = d > 0.4 and (
                any(abs(d - sz) < 0.6 for sz in sizes)
                or (d <= max(sizes) + 0.6 and abs(d - remain) < 0.6))
            if not ok:
                print(f"subsegmen {f.name} tidak valid dur={d:.2f} "
                      f"(offset {offset:.2f}/{seg_dur:.2f}), dibuang "
                      f"untuk resume", flush=True)
                for g in sorted(subdir.glob("sub*.mp4")):
                    if int(g.stem[3:]) >= i:
                        g.unlink()
                break
            valid.append(f); offset += d; i += 1
            if offset >= seg_dur - 0.05:
                break
        return valid, offset

    def _render_segment_subseg(self, gi, inputs, filters, cur,
                               seg_dur, out, script, h, env):
        sub = env["subseg"]
        subdir = out.parent / f"seg{gi:03d}.sub"
        subdir.mkdir(parents=True, exist_ok=True)
        hashf = subdir / "hash.json"
        stored = {}
        if hashf.exists():
            try:
                stored = json.loads(hashf.read_text())
            except Exception:
                stored = {}
        if stored.get("hash") != h:
            for g in subdir.glob("sub*.mp4"):
                g.unlink()
            hashf.write_text(json.dumps(
                {"hash": h, "seg_dur": seg_dur, "env": env}))
        valid, offset = self._valid_subsegs(subdir, seg_dur, env)
        if valid:
            print(f"segmen {gi + 1}/{len(self.seg_groups)} resume "
                  f"subsegmen: {len(valid)} valid, offset "
                  f"{offset:.2f}/{seg_dur:.2f}dtk", flush=True)
        if offset < seg_dur - 0.05:
            # trim sesudah rantai xfade: ekspresi waktu scene tetap
            # persis jalur lama; prefix ter-filter ulang saat resume
            # tapi tidak di-encode ulang, checkpoint tetap dipakai.
            f2 = list(filters) + [
                f"[{cur}]trim=start={offset:.3f},"
                f"setpts=PTS-STARTPTS[vsubout]"]
            script.write_text(";\n".join(f2))
            remain = seg_dur - offset
            _cb = None
            if getattr(self, "progress", None) is not None:
                def _cb(frac, _gi=gi, _off=offset, _rem=remain):
                    self.progress.update(
                        _gi, (_off + frac * _rem) / seg_dur,
                        f"segmen {_gi + 1}/{len(self.seg_groups)} "
                        f"subsegmen render")
            run(["ffmpeg", "-y", "-v", "error",
                 *filter_threads(), *inputs,
                 fc_opt(), str(script), "-map", "[vsubout]",
                 "-t", f"{remain:.3f}", "-an", "-c:v", "libx264",
                 "-preset", self.seg_preset, "-crf", self.seg_crf,
                 "-pix_fmt", "yuv420p", "-r", str(FPS),
                 "-g", str(max(1, round(sub * FPS))),
                 "-keyint_min", str(max(1, round(sub * FPS))),
                 "-sc_threshold", "0",
                 "-force_key_frames", f"expr:gte(t,n_forced*{sub})",
                 "-f", "segment", "-segment_time", str(sub),
                 "-segment_start_number", str(len(valid)),
                 "-reset_timestamps", "1",
                 str(subdir / "sub%03d.mp4")],
                f"segmen {gi + 1}/{len(self.seg_groups)} subsegmen",
                total_s=remain, progress_cb=_cb)
            valid, offset = self._valid_subsegs(subdir, seg_dur, env)
        if abs(offset - seg_dur) > 0.6 or not valid:
            raise SystemExit(
                f"subsegmen segmen {gi + 1} total {offset:.2f}dtk "
                f"!= seg_dur {seg_dur:.2f}dtk, tidak digabung")
        lst = subdir / "concat.txt"
        lst.write_text("".join(f"file '{f.resolve()}'\n" for f in valid))
        tmp = out.with_suffix(".tmp.mp4")
        run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
             "-i", str(lst), "-c", "copy", str(tmp)],
            f"gabung subsegmen segmen {gi + 1}")
        d = probe_dur(tmp)
        if abs(d - seg_dur) > 0.6:
            tmp.unlink(missing_ok=True)
            raise SystemExit(
                f"gabungan subsegmen segmen {gi + 1} durasi {d:.2f} "
                f"!= {seg_dur:.2f}")
        tmp.replace(out)
        # PRESERVE: checkpoint subsegmen valid dipertahankan (tidak
        # dihapus), minimal env["preserve"] terakhir; di sini semua
        # dipertahankan demi resume/audit.
        print(f"segmen {gi + 1}/{len(self.seg_groups)} subsegmen "
              f"{len(valid)}x~{sub:g}dtk digabung dur={d:.2f}dtk, "
              f"checkpoint dipertahankan di {subdir.name} "
              f"(preserve={env['preserve']})", flush=True)

    def render_segment(self, gi, group, scene_offset):
        first = group[0] is self.scenes[0]
        last = group[-1] is self.scenes[-1]
        bounds = []          # transisi per sisi di tiap batas dalam segmen
        seg_dur = sum(s["end"] - s["start"] for s in group)
        if not first:
            seg_dur += self.trans_side(group[0])
        if not last:
            seg_dur += self.trans_side(self.scenes[scene_offset + len(group)])
        out = self.work / "segments" / f"seg{gi:03d}.mp4"
        meta = out.with_suffix(".json")
        stamps = []
        # Sidik jari isi aset: verifikasi checkpoint tidak hanya
        # size+mtime (detik), tapi juga isi 8KB awal/akhir file.
        # Aset di-ekspor ulang dengan ukuran sama dalam sedetik yang
        # sama TIDAK boleh memakai checkpoint basi.
        fingerprints = {}

        def _stamp_asset(path):
            ap = self.resolve(path)
            stamps.append(self._asset_stamp(ap))
            fingerprints[str(ap)] = content_fingerprint(ap)
        for sc in group:
            for p in [sc.get("background"), sc.get("background_alt"),
                      sc.get("illustration_alt")] + \
                    [lay["file"] for _n, lay in self.langit_layers(sc)] + \
                    [b["file"] for b in self.benda_langit_list(sc)] + \
                    [lay["file"] for _n, lay in self.terrain_layers(sc)]:
                if p:
                    _stamp_asset(p)
            for c in sc.get("characters", []):
                _stamp_asset(c["file"])
            for ov in sc.get("overlays", []):
                if isinstance(ov, dict) and ov.get("file"):
                    _stamp_asset(ov["file"])
        # Signature clamp terrain: hanya scene yang geometri terrain-nya
        # BERUBAH oleh clamp tepi (2026-12-21) yang menginvalidasi
        # checkpoint lama; scene yang geometrinya sama persis tetap skip.
        clamp_sig = []
        for i, sc in enumerate(group):
            # Portrait: terrain satu lapis crop portrait slide
            # horizontal di scene_filter, geometri clamp terrain
            # landscape tidak berlaku (auditnya menolak frame
            # portrait) — jangan panggil terrain_plan.
            if sc.get("terrain") and not getattr(self, "portrait", False):
                hb = self.trans_side(sc) if not (first and i == 0) else 0.0
                if i < len(group) - 1:
                    ha = self.trans_side(group[i + 1])
                elif not last:
                    ha = self.trans_side(self.scenes[scene_offset + len(group)])
                else:
                    ha = 0.0
                plan = self.terrain_plan(
                    sc, sc["end"] - sc["start"] + hb + ha, scene_offset + i)
                if plan and plan["differs"]:
                    clamp_sig.append([sc.get("id"), "terrain-clamp-v3",
                                      [round(v, 1) for v in plan["tx"]],
                                      [round(v, 1) for v in plan["ty"]],
                                      plan["tw"]])
        payload = [VERSION, self.mode, self.W, self.H, self.ss, group, stamps,
                   hashlib.sha256(json.dumps(
                       self.cfg, sort_keys=True, default=str).encode()
                   ).hexdigest(),
                   self.seg_crf, self.seg_preset, self.fps,
                   self.transition_type, self.transition_duration,
                   self.sprite_anim_dur,
                   self.slide_speed, self.slide_continuation,
                   self.terrain_animation,
                   self.slide_ease, self.slide_reuse_factor,
                   self.sprite_stagger, self.lighting]
        if clamp_sig:      # segmen tak terdampak: hash lama tetap berlaku
            payload.append(clamp_sig)
        if getattr(self, "portrait", False):
            # slide portrait horizontal v3 + sprite masuk dari
            # tengah smooth v4: checkpoint lama tidak terpakai.
            payload.append(["portrait-enter-center-v4",
                            self._portrait_travel(),
                            PORTRAIT_ENTER_DUR])
        _lenv = lotm_env()
        if any(_lenv.values()):
            payload.append({"lotm_env": _lenv})
        h = hashlib.sha256(json.dumps(
            payload, sort_keys=True, default=str).encode()).hexdigest()
        if out.exists() and meta.exists():
            try:
                m = json.loads(meta.read_text())
                fresh = checkpoint_fresh(m, fingerprints)
                if (m["hash"] == h and fresh
                        and abs(probe_dur(out) - seg_dur) < 0.6):
                    print(f"segmen {gi + 1}/{len(self.seg_groups)} checkpoint skip", flush=True)
                    _pr = getattr(self, "progress", None)
                    if _pr is not None:
                        _pr.update(gi, 1.0,
                                   f"segmen {gi + 1}/{len(self.seg_groups)} checkpoint")
                    return out, seg_dur
                if m.get("hash") == h and not fresh:
                    print(f"segmen {gi + 1}/{len(self.seg_groups)} checkpoint "
                          "BASI (isi aset berubah) -> render ulang", flush=True)
            except Exception:
                pass
        inputs, filters, labels = [], [], []
        for i, sc in enumerate(group):
            hb = self.trans_side(sc) if not (first and i == 0) else 0.0
            if i < len(group) - 1:
                ha = self.trans_side(group[i + 1])
            elif not last:
                ha = self.trans_side(self.scenes[scene_offset + len(group)])
            else:
                ha = 0.0
            label, d = self.scene_filter(sc, i, inputs, filters, hb, ha,
                                         scene_offset + i)
            labels.append((label, d, hb))
        cur, acc = labels[0][0], labels[0][1]
        for i, (label, d, hb) in enumerate(labels[1:], 1):
            nxt = f"xf{i}"
            xf = 2 * hb
            filters.append(f"[{cur}][{label}]xfade=transition=fade:"
                           f"duration={xf:.3f}:offset={acc - xf:.3f}[{nxt}]")
            acc = acc + d - xf
            cur = nxt
        # Transisi scene/context: crossfade biasa di rantai xfade di
        # atas. Tidak ada overlay asap/fog-wipe yang menyapu frame.
        script = self.work / f"filter_seg{gi:03d}.txt"
        t0 = time.time()
        if _lenv["subseg"]:
            with Phase("render segmen"):
                self._render_segment_subseg(
                    gi, inputs, filters, cur, seg_dur, out, script, h,
                    _lenv)
        else:
            script.write_text(";\n".join(filters))
            with Phase("render segmen"):
                run(["ffmpeg", "-y", "-v", "error", *filter_threads(),
                     *inputs, fc_opt(), str(script), "-map", f"[{cur}]",
                     "-t", f"{seg_dur:.3f}", "-an", "-c:v", "libx264",
                     "-preset", self.seg_preset, "-crf", self.seg_crf,
                     "-pix_fmt", "yuv420p", "-r", str(FPS), str(out)],
                    f"segmen {gi + 1}/{len(self.seg_groups)}",
                    total_s=seg_dur,
                    progress_cb=(lambda frac, _gi=gi: self.progress.update(
                        _gi, frac,
                        f"segmen {_gi + 1}/{len(self.seg_groups)} render"))
                    if getattr(self, "progress", None) is not None
                    else None)
        _atomic_write_text(meta, json.dumps(
            {"hash": h, "duration": seg_dur, "content": fingerprints}))
        _pr = getattr(self, "progress", None)
        if _pr is not None:
            _pr.update(gi, 1.0,
                       f"segmen {gi + 1}/{len(self.seg_groups)} selesai")
        print(f"segmen {gi + 1}/{len(self.seg_groups)} selesai {seg_dur:.1f}dtk video "
              f"dalam {time.time() - t0:.0f}dtk", flush=True)
        return out, seg_dur
