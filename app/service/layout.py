"""Layout sprite landscape/portrait dan matematika slide.

Lapisan v0.10 (mirip MVC): kode dipindah apa adanya,
perilaku dan output tidak diubah. Peta folder: ARCHITECTURE.md.
"""
import argparse, hashlib, json, math, os, re, shutil, subprocess, sys, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from ..model import state
from ..repository.timeline import sprite_identity, sprite_vfx_default


def sprite_centers(sprites, fmt_w=1920):
    """Center dinamis; 3 sprite dengan monster large: manusia kiri, monster pepet kanan."""
    n = len(sprites)
    if not n:
        return []
    names = [s.get("file", "") if isinstance(s, dict) else str(s) for s in sprites]
    if n == 3 and any("_large_" in name for name in names):
        return [fmt_w * c / 1920 for c in (340, 700, 1320)]
    return [fmt_w * (2 * k + 1) / (2 * n) for k in range(n)]
# --- Layout sprite dinamis anti keluar frame (Arthur, 2026-12-25) ---
# Center TIDAK lagi dibagi rata: lebar tampil tiap sprite dihitung dari
# bbox alpha asetnya (sprite lebar tertentu
# dulu keluar frame di scene 3-4 karakter). Kapasitas frame dinamis:
# small=0,5 medium=1,0 large=1,6 unit, maks 4,2 unit dan maks 4 sprite
# (4 medium boleh; 1 large + 2 medium boleh; 1 large + 3 medium ditolak,
# scene dipecah). Berdempetan/overlap bahu boleh, lebih rapat lagi bila
# temenan (pasangan dikenal / "close": true di entri atau scene
# "sprite_close": true), mis. pasangan tokoh dikejar monster.
SPRITE_LAYOUT_MARGIN = 48.0       # px @1920 dari tepi frame
SPRITE_CAPACITY = {"small": 0.5, "medium": 1.0, "large": 1.6}
SPRITE_CAPACITY_MAX = 4.2
_SPRITE_ASPECT_CACHE = {}


def sprite_capacity_error(chars):
    """Pesan bila kombinasi size melebihi kapasitas frame, else None."""
    if len(chars) > 4:
        return f"{len(chars)} sprite > maks 4"
    # unit diskala tinggi tampil aktual: large setengah badan
    # (height_frac 0,58, large setengah badan) ~1 unit, bukan 1,6.
    _ref_h = {"small": 486.0, "medium": 700.0, "large": 994.0}
    units = sum(SPRITE_CAPACITY.get(c.get("size", "medium"), 1.0)
                * float(c.get("height") or _ref_h.get(c.get("size", "medium"), 700.0))
                / _ref_h.get(c.get("size", "medium"), 700.0)
                for c in chars)
    if units > SPRITE_CAPACITY_MAX + 1e-9:
        sizes = "+".join(c.get("size", "medium") for c in chars)
        return (f"kapasitas sprite {sizes} = {units:.1f} unit > maks "
                f"{SPRITE_CAPACITY_MAX} (pecah scene / kurangi medium "
                f"bila ada large)")
    return None


def sprite_aspect(char):
    """Rasio lebar/tinggi tampil sprite sesudah crop bbox alpha yang
    sama dengan feathered_sprite (margin samping 24, atas 60, bawah 8)."""
    path = state.ROOT / char["file"]
    key = str(path)
    if key not in _SPRITE_ASPECT_CACHE:
        try:
            from PIL import Image
            with Image.open(path) as im:
                im = im.convert("RGBA")
                bb = im.getchannel("A").getbbox() or (0, 0, im.width, im.height)
                w = min(im.width, bb[2] + 24) - max(0, bb[0] - 24)
                h = min(im.height, bb[3] + 8) - max(0, bb[1] - 60)
            _SPRITE_ASPECT_CACHE[key] = max(0.05, w / max(1, h))
        except Exception:
            _SPRITE_ASPECT_CACHE[key] = 0.55
    return _SPRITE_ASPECT_CACHE[key]


def _sprite_close(a, b, scene_close=False, close_pairs=None):
    if scene_close or a.get("close") or b.get("close"):
        return True
    pair = frozenset((sprite_identity(a), sprite_identity(b)))
    return pair in {frozenset(x) for x in (close_pairs or [])}


def layout_sprites(chars, fmt_w=1920, scene_close=False, scene_vfx=None,
                   close_pairs=None):
    """Tata sprite dalam frame: cx + height (+width) tiap entri diisi.

    Urutan timeline = urutan kiri->kanan. Lebar total + gap dimuatkan ke
    lebar aman (frame - 2*margin): gap positif dikecilkan dulu sampai
    overlap bahu yang diizinkan (temenan lebih rapat), sesudah itu semua
    tinggi diskala turun proporsional (rasio large:medium tetap, large
    tetap mendominasi). Bila longgar, gap dilebarkan secukupnya dan
    kelompok di-center. Smoke-dissolve dihitung lebar klipnya (pad asap)
    supaya asapnya pun tidak keluar frame."""
    n = len(chars)
    if not n:
        return chars
    margin = SPRITE_LAYOUT_MARGIN * fmt_w / 1920.0
    safe = fmt_w - 2 * margin
    for c in chars:
        c["vfx"] = sprite_vfx_default(c, scene_vfx)
        extra = 0.18 if c["vfx"] == "smoke" else 0.0  # pad klip asap / tinggi
        c["_layout_aspect"] = sprite_aspect(c) + extra
        c["width"] = c["_layout_aspect"] * c["height"]

    def gaps(mode):
        out = []
        for a, b in zip(chars, chars[1:]):
            close = _sprite_close(a, b, scene_close, close_pairs)
            large = "large" in (a.get("size"), b.get("size"))
            if mode == "desired":
                frac = -0.18 if close else (-0.06 if large else None)
                out.append(frac * min(a["width"], b["width"])
                           if frac is not None else 24.0 * fmt_w / 1920.0)
            else:  # minimum: overlap bahu maks yang masih enak dilihat
                frac = -0.30 if close else (-0.20 if large else -0.12)
                out.append(frac * min(a["width"], b["width"]))
        return out

    gap = gaps("desired")
    total = sum(c["width"] for c in chars) + sum(gap)
    if total > safe:
        gap = gaps("minimum")
        total = sum(c["width"] for c in chars) + sum(gap)
    scale = 1.0
    if total > safe:
        scale = safe / total
        for c in chars:
            c["height"] = max(80, int(round(c["height"] * scale)))
            c["width"] = c["_layout_aspect"] * c["height"]
        gap = [g * scale for g in gap]
        total = sum(c["width"] for c in chars) + sum(gap)
    elif n > 1:
        # longgar: lebarkan gap sampai batas wajar, sisanya margin center
        cap = {2: 380.0, 3: 240.0, 4: 150.0}.get(n, 150.0) * fmt_w / 1920.0
        extra = min(safe - total, sum(max(0.0, cap - g) for g in gap))
        if extra > 0:
            per = extra / len(gap)
            gap = [min(cap, g + per) for g in gap]
            total = sum(c["width"] for c in chars) + sum(gap)
    x = (fmt_w - total) / 2.0
    for i, c in enumerate(chars):
        c["cx"] = x + c["width"] / 2.0
        # position.x timeline (0..1) menang atas layout otomatis,
        # tetap di-clamp on-frame dengan margin aman.
        pos = c.get("position") or {}
        if pos.get("x") is not None:
            c["cx"] = clamp_sprite_cx(float(pos["x"]) * fmt_w,
                                      c["width"], fmt_w)
        c["layout_scale"] = round(scale, 4)
        x += c["width"] + (gap[i] if i < len(gap) else 0.0)
    return chars


def clamp_sprite_cx(cx, width, fmt_w=1920):
    """Center dibatasi supaya sprite selebar width utuh di dalam frame."""
    margin = SPRITE_LAYOUT_MARGIN * fmt_w / 1920.0
    lo = margin + width / 2.0
    hi = fmt_w - margin - width / 2.0
    if hi < lo:
        return fmt_w / 2.0
    return min(max(cx, lo), hi)


# --- Portrait Shorts 9:16 (Arthur, 2026-12-31) ---
# Frame referensi 1080x1920. Sprite diagonal vertikal supaya efek
# berhadapan tetap terasa di layar HP: 1 center agak atas, 2 satu
# atas-kiri satu bawah-kanan, 3-4 diagonal bertingkat zigzag.
# Tinggi medium portrait lebih kecil dari landscape (frame sempit),
# bawah sprite terakhir berhenti di ~0,82 tinggi frame supaya
# subtitle aman di bawahnya. Top/sides tidak kepotong (margin).
PORTRAIT_FMT_W, PORTRAIT_FMT_H = 1080, 1920
PORTRAIT_MARGIN = 36.0
# Slot unit posisi (kelompok = satu unit, Arthur 2026-12-31):
# 1 unit tengah, 2 unit diagonal atas-kiri/bawah-kanan, 3 unit
# pisah kanan-kiri atas + bawah tengah, 4 unit grid kuadran
# kanan-kiri atas dan bawah.
_PORTRAIT_UNIT_SLOTS = {
    1: [(0.50, 0.42)],
    2: [(0.30, 0.27), (0.70, 0.63)],
    3: [(0.28, 0.25), (0.72, 0.25), (0.50, 0.65)],
    4: [(0.28, 0.25), (0.72, 0.25), (0.28, 0.63), (0.72, 0.63)],
}
_PORTRAIT_H = {  # tinggi tampil px @1920 sprite tunggal per jumlah
    1: {"small": 560, "medium": 860, "large": 980},
    2: {"small": 500, "medium": 740, "large": 860},
    3: {"small": 460, "medium": 620, "large": 720},
    4: {"small": 440, "medium": 600, "large": 700},
}
# Anggota cluster berdempetan: offset cx/cy relatif anchor kelompok
_PORTRAIT_CLUSTER_OFFSETS = {
    2: [(-0.16, 0.02), (0.16, -0.02)],
    3: [(-0.23, 0.025), (0.0, -0.025), (0.23, 0.025)],
    4: [(-0.30, 0.03), (-0.10, -0.03), (0.10, -0.03), (0.30, 0.03)],
}
_PORTRAIT_CLUSTER_H = {2: 640, 3: 580, 4: 540}


def _portrait_groups(chars, portrait_layout=None):
    """Kelompok sprite portrait dari timeline.

    portrait_layout.groups = [[identitas/indeks,...],...] menang;
    selain itu field "cluster" per sprite mengelompokkan nama
    sama (mis. "kiri-atas", "kanan-bawah", "tengah"); tanpa
    keduanya tiap sprite unit sendiri. Sprite yang tidak disebut
    di groups jadi unit sendiri sesudah kelompok. Maks 4 tampil
    dijaga schema/validator."""
    layout = portrait_layout or {}
    groups_spec = layout.get("groups") if isinstance(layout, dict) else None
    if groups_spec:
        by_ident = {sprite_identity(c): c for c in chars}
        used, groups = set(), []
        for spec in groups_spec:
            group = []
            for ref in spec or []:
                c = (chars[int(ref)] if isinstance(ref, int)
                     and 0 <= int(ref) < len(chars)
                     else by_ident.get(str(ref)))
                if c is not None and id(c) not in used:
                    group.append(c)
                    used.add(id(c))
            if group:
                groups.append(group)
        groups += [[c] for c in chars if id(c) not in used]
        return groups
    if any(c.get("cluster") for c in chars):
        groups, seen = [], {}
        for c in chars:
            name = c.get("cluster")
            if name and name in seen:
                seen[name].append(c)
            elif name:
                seen[name] = [c]
                groups.append(seen[name])
            else:
                groups.append([c])
        return groups
    return [[c] for c in chars]


def layout_sprites_portrait(chars, fmt_w=PORTRAIT_FMT_W,
                            fmt_h=PORTRAIT_FMT_H, scene_vfx=None,
                            portrait_layout=None):
    """Layout portrait Arthur (2026-12-31): cx+cy+height+width.

    1 sprite tengah; 2 diagonal atas-bawah berhadapan; 3-4 pisah
    kanan-kiri atas dan bawah (grid). Konfigurasi berdempetan:
    kelompok/cluster = satu unit posisi (mis. 2-3 kiri-atas +
    sisanya kanan-bawah); 4 berdempetan semua = satu unit di
    tengah seperti 1 sprite. position.x/y timeline menang atas
    slot otomatis, tetap di-clamp on-frame dengan margin."""
    n = len(chars)
    if not n:
        return chars
    groups = _portrait_groups(chars, portrait_layout)
    slots = _PORTRAIT_UNIT_SLOTS.get(len(groups),
                                     _PORTRAIT_UNIT_SLOTS[4])
    # 2 kelompok yang salah satunya cluster: anchor digeser ke
    # tengah supaya anggota berdempetan tidak keluar frame.
    if len(groups) == 2 and any(len(g) > 1 for g in groups):
        slots = [(0.46, 0.29), (0.68, 0.64)]
    margin = PORTRAIT_MARGIN * fmt_w / PORTRAIT_FMT_W
    safe_w = fmt_w - 2 * margin
    for gi, group in enumerate(groups):
        ax, ay = slots[min(gi, len(slots) - 1)]
        if len(groups) == 1 and len(group) > 1:
            ay = 0.42  # cluster semua = 1 unit tengah
        offsets = _PORTRAIT_CLUSTER_OFFSETS.get(len(group),
                                                [(0.0, 0.0)] * len(group))
        for mi, c in enumerate(group):
            c["vfx"] = sprite_vfx_default(c, scene_vfx)
            extra = 0.18 if c["vfx"] == "smoke" else 0.0
            c["_layout_aspect"] = sprite_aspect(c) + extra
            if len(group) > 1:
                base_h = _PORTRAIT_CLUSTER_H.get(len(group), 480)
                base_h += {"small": -80, "medium": 0,
                           "large": 80}.get(c.get("size", "medium"), 0)
            else:
                heights = _PORTRAIT_H.get(n, _PORTRAIT_H[4])
                base_h = heights.get(c.get("size", "medium"),
                                     heights["medium"])
            c["height"] = int(base_h)
            c["width"] = c["_layout_aspect"] * c["height"]
            if c["width"] > safe_w:
                scale = safe_w / c["width"]
                c["height"] = max(80, int(round(c["height"] * scale)))
                c["width"] = c["_layout_aspect"] * c["height"]
            dx, dy = offsets[mi] if len(group) > 1 else (0.0, 0.0)
            fx, fy = ax + dx, ay + dy
            pos = c.get("position") or {}
            if pos.get("x") is not None:
                fx = float(pos["x"])
            if pos.get("y") is not None:
                fy = float(pos["y"])
            lo = margin + c["width"] / 2.0
            hi = fmt_w - margin - c["width"] / 2.0
            c["cx"] = fmt_w / 2.0 if hi < lo else min(
                max(fx * fmt_w, lo), hi)
            lo_y = margin + c["height"] / 2.0
            hi_y = fmt_h - margin - c["height"] / 2.0
            c["cy"] = fmt_h / 2.0 if hi_y < lo_y else min(
                max(fy * fmt_h, lo_y), hi_y)
            c["layout_scale"] = 1.0
            c["portrait_group"] = gi
    return chars


# Penamaan standar latar/terrain (Arthur, 2026-12-24):
#   latar   <code>_<condition>_<horizontal|vertical>.png
#           mis. room01_default_horizontal.png,
#                room01_burning_horizontal.png
#   terrain <code>_<horizontal|vertical>_<sequence>.png
#           mis. room01_horizontal_01.png (sequence = alternatif)
# code = nama lokasi Inggris singkat + nomor, huruf kecil, tanpa spasi;
# latar dan terrain satu lokasi memakai code yang sama persis.

def smoother_expr(u):
    return f"({u}*{u}*{u}*({u}*({u}*6-15)+10))"


# --- Portrait v4 (Arthur, 2026-12-31): sprite muncul dari TENGAH
# frame lalu glide ke posisi akhir, animasi lebih smooth. Penyebab
# judder v3: travel glide lama cuma ~52px selama 3,2 dtk (langkah
# <0,3px/frame, posisi integer overlay/crop melompat tiap beberapa
# frame), scale eval membulat tak beraturan, fade linear tak sinkron
# easing posisi. Perbaikan: travel besar tengah->akhir selama
# 1,2-1,8 dtk (langkah kontinu tiap frame), ekspresi posisi presisi
# float + geser subpixel crop exact=1, scale lanczos ukuran
# genap, crop latar/terrain exact=1, easing smootherstep (turunan
# nol di awal+akhir, tanpa hentakan) untuk posisi+scale, fade
# durasi sama persis dengan glide.
PORTRAIT_ENTER_DUR = {"small": 1.2, "medium": 1.5, "large": 1.8}


def portrait_enter_dur(size):
    """Durasi glide masuk portrait per ukuran sprite (1,2-1,8 dtk)."""
    return PORTRAIT_ENTER_DUR.get(size, 1.5)


def portrait_glide_exprs(cx1, cy1, cw, ch, t0, dur, reverse=False):
    """Ekspresi center sprite portrait: tengah frame -> (cx1, cy1).

    Posisi akhir yang memang di tengah (jarak <8px canvas) tetap
    konstan (cukup fade+scale halus di tempat). Presisi float
    2 desimal supaya langkah antar frame tidak terkuantisasi
    integer sebelum geser subpixel diterapkan."""
    cx0, cy0 = cw / 2.0, ch / 2.0
    if abs(cx1 - cx0) < 8 and abs(cy1 - cy0) < 8:
        return f"{cx1:.2f}", f"{cy1:.2f}"
    u = f"clip((t-{t0:.3f})/{dur:.3f},0,1)"
    e = smoother_expr(u)
    if reverse:  # keluar: posisi akhir -> kembali ke tengah
        return (f"({cx1:.2f}+({cx0 - cx1:.2f})*{e})",
                f"({cy1:.2f}+({cy0 - cy1:.2f})*{e})")
    return (f"({cx0:.2f}+({cx1 - cx0:.2f})*{e})",
            f"({cy0:.2f}+({cy1 - cy0:.2f})*{e})")


def subpixel_shift_chain(cx_expr, cy_expr):
    """Filter crop exact=1 offset negatif: geser isi subpixel.

    Overlay ffmpeg hanya menerima posisi integer; bagian pecahan
    posisi diterapkan dengan menggeser isi di dalam frame sprite
    (crop exact=1 interpolasi subpixel, offset -pecahan),
    overlay-nya sendiri di floor(posisi). Hasil: gerak kontinu
    <1px, tidak melompat integer. Tanpa pad: pad sesudah scale
    eval gagal (ukuran frame berubah tanpa reinit filtergraph).
    cx_expr/cy_expr = ekspresi center (boleh mengandung t)."""
    fx = f"(({cx_expr})-iw/2-floor(({cx_expr})-iw/2))"
    fy = f"(({cy_expr})-ih/2-floor(({cy_expr})-ih/2))"
    return f"crop=w=iw:h=ih:x='-{fx}':y='-{fy}':exact=1"


def ease_expr(kind, dur):
    """Ekspresi easing e(t) 0..1 selama dur detik (t lokal scene+handle)."""
    u = f"clip(t/{dur:.4f},0,1)"
    if kind == "linear":
        return f"({u})"
    return smoother_expr(u)          # default: smootherstep


def even(x):
    return max(2, int(round(x / 2.0)) * 2)


# ---------- slide kecepatan stabil + kelanjutan (Arthur, 2026-12-25) ----------
# "kecepatan slide harus sama atau stabil, jika slide habis duluan dari
# narasi, bisa pakai ilustrasi atau reuse latar yang sama dengan sliding
# animasi yang berubah, atau buat alter latar"
# Profil: kecepatan KONSTAN config slide.speed_px_s (default 64 px/dtk
# @1080p latar, terrain setengah lewat parallax 0,5) terlepas durasi
# scene — scene panjang tidak lagi melambat proporsional dan scene
# pendek tidak ngebut. Ramp smootherstep hanya di awal, di ujung balik,
# dan di akhir scene (config slide.ease_seconds, default 1,2 dtk)
# supaya balik arah halus tidak patah; di luar ramp kecepatan persis
# konstan. Satu leg = travel penuh satu arah (latar standar 3840px
# @1080p -> leg 61,2 dtk @64px/dtk). Bila leg habis sebelum narasi
# selesai, mode kelanjutan (config slide.continuation, bisa dioverride
# per scene field "slide_mode" / "slide": {"mode": ...}):
#   "pingpong"     balik arah halus, kecepatan sama (default aman)
#   "reuse"        latar sama, animasi berubah: tiap leg berikutnya
#                  berbalik arah + kecepatan x slide.reuse_speed_factor
#                  (default 0,75) per leg
#   "alter"        crossfade ke latar alter scene "background_alt"
#                  (file di assets/backgrounds/) sesudah leg pertama,
#                  lalu slide lanjut dari ujung awal arah sama
#   "illustration" sama, tapi file scene "illustration_alt"
#                  (assets/illustrations/) sebagai backdrop
#   "legacy"       perilaku lama smootherstep satu leg sepanjang scene
#   "single-slow"  satu leg saja direntangkan sepanjang scene (tanpa
#                  balik arah; kecepatan konstan di tengah leg =
#                  travel/(durasi-ease), lebih lambat di scene panjang
#                  — pilihan per scene di timeline, mis. Grey Fog
#                  vertikal)
# alter/illustration tanpa file alt -> fallback pingpong (tidak diam,
# tidak lompat). Semua lapis (latar/terrain/awan) memakai progress
# yang sama sehingga parallax tetap sinkron saat balik arah.


# Animasi terrain (Arthur, 2026-12-25 11:42): opsi JSON
# config slide.terrain_animation, override per scene timeline
# "terrain_animation" (atau "slide": {"terrain_animation": ...}).
#   "reference" (default, contoh Arthur balamforest30): crop rect
#       terrain aset apa adanya mengikuti fase/arah/easing/reversal
#       slide latar, speed parallax 0,5 (64 -> 32 px/dtk @1080p).
#       Cluster terrain di tepi aset masuk/keluar frame natural,
#       gap transparan tengah tetap ada; TANPA anchor mirror yang
#       membuat cluster selalu tampil dominan.
# Rumus leg Arthur (2026-12-25 13:03): latar 3 frame travel 2 frame
# (3840px @1080p), terrain 2 frame travel 1 frame (1920px), durasi
# leg SAMA, jadi speed terrain setengah latar. Contoh leg 10 dtk:
# latar 384px/dtk, terrain 192px/dtk @1080p. Produksi stabil:
# latar 64px/dtk, terrain 32px/dtk, leg penuh 60 dtk (+ease).
# Istilah direction timeline = arah crop/kamera pan: "right" crop
# bergerak ke kanan sehingga ISI latar+terrain terlihat geser ke
# kiri; "left" crop ke kiri sehingga isi terlihat geser ke kanan.
# Yang wajib sama adalah arah visual isi latar dan terrain.
#   "slide-appear": alias geometri crop rect yang sama (sample lama).
#   "follow-background": DEPRECATED (Arthur 2026-12-28, terrain
#       berantakan). Pola mirror [terrain][mirror] + anchor coverage
#       memaksa cluster tepi melintasi tengah frame dan menduplikasi
#       objek secara mirror (mis. patung Delaire castle kiri+kanan
#       di tengah scene). Nilai lama dinormalisasi ke "reference".



def _slide_legs(dur, one_way, speed, ease, mode, reuse_factor=0.75,
                start_frac=0.0, start_direction=1, ramp_in=True,
                ramp_out_end=True, leg_index0=0, single_leg=False,
                single_leg_seconds=None):
    """Leg-leg slide kontinu: [(t_start, t_end, base_frac, dir, v,
    dist_frac, tp, ramp_in, ramp_out)].

    start_frac/start_direction adalah fase kamera di awal scene.
    Fase ini diteruskan antar-scene (Arthur, 2026-12-25) supaya
    terrain tidak reset ke ujung berlawanan dan tiba-tiba muncul
    setiap ganti scene. Ramp hanya di awal rangkaian, di ujung
    balik leg, atau bila mode/kecepatan berubah; batas scene biasa
    dilewati dengan kecepatan konstan."""
    legs, t = [], 0.0
    base = min(1.0, max(0.0, float(start_frac)))
    direction = 1 if start_direction >= 0 else -1
    k = int(leg_index0)
    one_way = max(1.0, float(one_way)); speed = max(0.1, float(speed))
    ease = max(0.05, float(ease)); dur = max(0.0, float(dur))
    leg_ramp_in = bool(ramp_in)
    while t < dur - 1e-6 and len(legs) < 40:
        v = speed * (reuse_factor ** k if mode == "reuse" else 1.0)
        dist_edge = (1.0 - base) if direction > 0 else base
        if single_leg:
            tp = min(dur - t, float(single_leg_seconds or (dur - t)))
            ramp_out = bool(ramp_out_end)
            # Kecepatan disesuaikan agar tepat sampai ujung di akhir
            # scene, tanpa balik arah dan tanpa berhenti di tengah.
            denom = max(0.1, tp - (int(leg_ramp_in) + int(ramp_out)) * ease / 2.0)
            v = dist_edge * one_way / denom if dist_edge > 1e-9 else 0.0
            dist = dist_edge
        else:
            # Leg penuh berakhir di ujung dengan ramp keluar; leg
            # parsial di akhir scene hanya ramp keluar bila diminta.
            tp_full = (dist_edge * one_way / v
                       + (int(leg_ramp_in) + 1) * ease / 2.0)
            if t + tp_full <= dur + 1e-6:
                tp, dist, ramp_out = tp_full, dist_edge, True
            else:
                tp, ramp_out = dur - t, bool(ramp_out_end)
                if tp < ease and leg_ramp_in and not ramp_out:
                    x = tp / ease
                    dist = (v / one_way * ease
                            * (x ** 6 - 3 * x ** 5 + 2.5 * x ** 4))
                elif tp < ease and ramp_out and not leg_ramp_in:
                    x = tp / ease
                    dist = (v / one_way * ease
                            * (0.5 - (x ** 6 - 3 * x ** 5 + 2.5 * x ** 4)))
                elif tp < 2 * ease and leg_ramp_in and ramp_out:
                    dist = v * tp / (2.0 * one_way)
                else:
                    dist = (v * (tp - (int(leg_ramp_in) + int(ramp_out))
                                 * ease / 2.0) / one_way)
                dist = min(dist_edge, max(0.0, dist))
        legs.append((t, t + tp, base, direction, v, dist, tp,
                     leg_ramp_in, ramp_out))
        base = min(1.0, max(0.0, base + direction * dist))
        t += tp
        if single_leg:
            if t < dur - 1e-6:      # handle sesudah scene: diam di ujung
                legs.append((t, dur, base, 0, 0.0, 0.0, dur - t,
                             False, False))
            break
        if dist >= dist_edge - 1e-9 and t < dur - 1e-6:
            direction = -direction
            k += 1
            leg_ramp_in = True
    return legs


def _ramp_integral_expr(u, ease):
    """Integral smootherstep ramp 0..u (u<=ease): ease*(x^6-3x^5+2,5x^4)."""
    x = f"({u}/{ease:.4f})"
    return f"({ease:.4f}*({x}^6-3*{x}^5+2.5*{x}^4))"


def _slide_leg_distance_expr(u, leg, one_way, ease):
    _ts, _te, _base, _direction, v, dist_frac, tp, ramp_in, ramp_out = leg
    if v <= 0 or dist_frac <= 0:
        return "0"
    if tp < 2 * ease and ramp_in and ramp_out:
        return (f"({dist_frac:.6f}*"
                f"{smoother_expr(f'clip({u}/{tp:.4f},0,1)')})")
    if ramp_in and ramp_out:
        return (f"if(lt({u},{ease:.3f}),"
                f"{v / one_way:.8f}*{_ramp_integral_expr(u, ease)},"
                f"if(gt({u},{tp - ease:.3f}),"
                f"{dist_frac:.6f}-{v / one_way:.8f}*"
                f"{_ramp_integral_expr(f'({tp:.3f}-{u})', ease)},"
                f"{v / one_way:.8f}*({u}-{ease / 2:.3f})))")
    if ramp_in:
        return (f"if(lt({u},{ease:.3f}),"
                f"{v / one_way:.8f}*{_ramp_integral_expr(u, ease)},"
                f"{v / one_way:.8f}*({u}-{ease / 2:.3f}))")
    if ramp_out:
        return (f"if(gt({u},{tp - ease:.3f}),"
                f"{dist_frac:.6f}-{v / one_way:.8f}*"
                f"{_ramp_integral_expr(f'({tp:.3f}-{u})', ease)},"
                f"{v / one_way:.8f}*{u})")
    return f"({v / one_way:.8f}*{u})"


def slide_progress_expr(dur, one_way, speed, ease=1.2, mode="pingpong",
                        reuse_factor=0.75, t0=0.0, start_frac=0.0,
                        start_direction=1, ramp_in=True,
                        ramp_out_end=True, leg_index0=0,
                        single_leg=False, single_leg_seconds=None):
    """Ekspresi ffmpeg fase slide 0..1 pada waktu lokal t.

    t0 = awal visual scene (sesudah handle transisi). Nilai sebelum
    t0 adalah ekstrapolasi handle dari fase yang sama, jadi posisi
    di titik cut sama dengan akhir scene sebelumnya."""
    if mode == "legacy" or dur <= 0:
        u = f"clip((t-{t0:.3f})/{max(dur, 0.01):.4f},0,1)"
        return smoother_expr(u)
    legs = _slide_legs(dur, one_way, speed, ease, mode, reuse_factor,
                       start_frac, start_direction, ramp_in,
                       ramp_out_end, leg_index0, single_leg,
                       single_leg_seconds)
    if not legs:
        return f"{start_frac:.6f}"
    last = legs[-1]
    expr = f"{last[2] + last[3] * last[5]:.6f}"
    for leg in reversed(legs):
        ts, te, base, direction = leg[0], leg[1], leg[2], leg[3]
        u = f"(t-{t0 + ts:.3f})"
        d = _slide_leg_distance_expr(u, leg, one_way, ease)
        leg_expr = f"({base:.6f}+{direction}*{d})"
        expr = f"if(lt(t,{t0 + te:.3f}),{leg_expr},{expr})"
    return f"clip({expr},0,1)"


def _slide_leg_distance_value(u, leg, one_way, ease):
    _ts, _te, _base, _direction, v, dist_frac, tp, ramp_in, ramp_out = leg
    if v <= 0 or dist_frac <= 0:
        return 0.0
    u = min(max(u, 0.0), tp)
    def ramp_int(x):
        x = min(max(x / ease, 0.0), 1.0)
        return ease * (x ** 6 - 3 * x ** 5 + 2.5 * x ** 4)
    if tp < 2 * ease and ramp_in and ramp_out:
        x = u / tp if tp else 1.0
        return dist_frac * x * x * x * (x * (x * 6 - 15) + 10)
    if ramp_in and ramp_out:
        if u < ease:
            return v / one_way * ramp_int(u)
        if u > tp - ease:
            return dist_frac - v / one_way * ramp_int(tp - u)
        return v / one_way * (u - ease / 2)
    if ramp_in:
        if u < ease:
            return v / one_way * ramp_int(u)
        return v / one_way * (u - ease / 2)
    if ramp_out:
        if u > tp - ease:
            return dist_frac - v / one_way * ramp_int(tp - u)
        return v / one_way * u
    return v / one_way * u


def slide_progress_value(t, dur, one_way, speed, ease=1.2,
                         mode="pingpong", reuse_factor=0.75,
                         start_frac=0.0, start_direction=1,
                         ramp_in=True, ramp_out_end=True,
                         leg_index0=0, single_leg=False,
                         single_leg_seconds=None):
    """Mirror numerik slide_progress_expr untuk test/audit kecepatan."""
    if mode == "legacy":
        u = min(1.0, max(0.0, t / max(dur, 0.01)))
        return u * u * u * (u * (u * 6 - 15) + 10)
    legs = _slide_legs(dur, one_way, speed, ease, mode, reuse_factor,
                       start_frac, start_direction, ramp_in,
                       ramp_out_end, leg_index0, single_leg,
                       single_leg_seconds)
    for leg in legs:
        ts, te, base, direction = leg[0], leg[1], leg[2], leg[3]
        if t <= te or te == legs[-1][1]:
            d = _slide_leg_distance_value(t - ts, leg, one_way, ease)
            return min(1.0, max(0.0, base + direction * d))
    return legs[-1][2] if legs else start_frac
