#!/usr/bin/env python3
"""Validasi standar aset sprite+terrain+langit sprite (STANDAR-ASET.md, Arthur 2026-12-21).

Aset tidak lolos ditolak sebelum render dengan nama file + alasan.
Dipakai ./check.sh, preflight renderer, dan manual:
  python3 -m app.service.validate_assets [file.png ...]  (default: semua
  assets/characters + assets/terrain)
Exit 1 bila ada yang gagal.
"""
import re
import sys
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SMOKE_NAMES = set()  # nama terrain asap lama, generik kosong



# Penamaan standar latar/terrain (Arthur, 2026-12-24):
#   latar   <code>_<condition>_<horizontal|vertical>.png
#           mis. room01_default_horizontal.png,
#                room01_burning_horizontal.png
#   terrain <code>_<horizontal|vertical>_<sequence>.png
#           mis. room01_horizontal_01.png (sequence = alternatif)
# code = nama lokasi Inggris singkat + nomor, huruf kecil, tanpa spasi;
# latar dan terrain satu lokasi memakai code yang sama persis.
BACKGROUND_NAME_RE = re.compile(
    r"^([a-z][a-z0-9]*\d+)_(interior|exterior)_(\d{2})\.png$")
TERRAIN_NAME_RE = re.compile(
    r"^([a-z][a-z0-9]*\d+)_(horizontal|vertical)_(\d{2})\.png$")


def background_name_parts(filename):
    """(code, condition, orientation) nama latar standar, atau None."""
    m = BACKGROUND_NAME_RE.fullmatch(Path(str(filename)).name)
    return m.groups() if m else None


def terrain_name_parts(filename):
    """(code, orientation, sequence) nama terrain standar, atau None."""
    m = TERRAIN_NAME_RE.fullmatch(Path(str(filename)).name)
    return m.groups() if m else None


def _white_patch(im):
    """Pulau putih opaque besar berbentuk patch tertutup (loop lengan
    yang seharusnya transparan tapi terisi putih). Downscale 4x,
    komponen near-white tidak menyentuh tepi, area >3% kanvas dan
    fill bbox >0,55. Return (area_frac, fill) terburuk atau None."""
    import numpy as np
    small = im.resize((im.width // 4, im.height // 4))
    a = np.array(small)
    mask = (a[:, :, 0] > 235) & (a[:, :, 1] > 235) & (a[:, :, 2] > 235) \
        & (a[:, :, 3] > 200)
    h, w = mask.shape
    seen = np.zeros_like(mask)
    worst = None
    for y in range(h):
        for x in range(w):
            if not mask[y, x] or seen[y, x]:
                continue
            q, seen[y, x], pts = deque([(y, x)]), True, []
            touches = False
            while q:
                cy, cx = q.popleft(); pts.append((cy, cx))
                if cy in (0, h - 1) or cx in (0, w - 1):
                    touches = True
                for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    ny, nx = cy + dy, cx + dx
                    if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] \
                            and not seen[ny, nx]:
                        seen[ny, nx] = True; q.append((ny, nx))
            if touches or len(pts) < 0.03 * h * w:
                continue
            ys = [p[0] for p in pts]; xs = [p[1] for p in pts]
            fill = len(pts) / ((max(ys) - min(ys) + 1) * (max(xs) - min(xs) + 1))
            if fill > 0.55 and (worst is None or len(pts) > worst[0]):
                worst = (len(pts) / (h * w), fill)
    return worst


def validate_sprite(path):
    from PIL import Image
    import numpy as np
    fails = []
    im = Image.open(path)
    if im.size != (1120, 2240):
        fails.append(f"dimensi {im.size} != 1120x2240")
    if im.mode != "RGBA":
        fails.append(f"mode {im.mode} != RGBA")
        return fails
    a = np.array(im.getchannel("A"))
    ys, xs = np.where(a > 10)
    if len(ys) == 0:
        return ["alpha kosong semua"]
    margins = {"atas": int(ys.min()), "kiri": int(xs.min()),
               "kanan": int(a.shape[1] - 1 - xs.max())}
    for k, v in margins.items():
        # Audit visual 2026-12-24: sprite utuh margin 10-29px ditolak
        # ambang 40px; margin >=10px cukup bukti tidak kepotong sisi/atas.
        if v < 10:
            fails.append(f"margin {k} {v}px < 10px (kepotong?)")
    if (a[-1] > 10).mean() > 0.01:
        fails.append("alpha baris terbawah tidak kosong (fade bawah gagal)")
    patch = _white_patch(im)
    if patch:
        fails.append(f"pulau putih opaque tertutup area {patch[0]:.1%} "
                     f"fill {patch[1]:.2f} (loop lengan harus transparan)")
    return fails


def terrain_kind(path):
    from PIL import Image
    import numpy as np
    a = np.array(Image.open(path).convert("RGBA").getchannel("A"))
    top = float((a[0] > 10).mean()); bot = float((a[-1] > 10).mean())
    hanging, ground = top > 0.02, bot > 0.02
    return ("both" if hanging and ground else "hanging" if hanging
            else "ground" if ground else "free"), top, bot



def validate_background(path):
    """Latar standar <code>_<condition>_<horizontal|vertical>.png:
    horizontal 5760x1080 (3 frame), vertikal 1920x3240 (3 frame)."""
    from PIL import Image
    fails = []
    parts = background_name_parts(path.name)
    if not parts:
        fails.append("nama latar tidak standar "
                     "<code>_<condition>_<horizontal|vertical>.png")
        return fails
    im = Image.open(path)
    exp = (1920, 3240) if im.height > im.width else (5760, 1080)
    if im.size != exp:
        fails.append(f"dimensi {im.size} != {exp[0]}x{exp[1]} latar {parts[1]}")
    return fails


def validate_terrain(path):
    """Terrain double kombinasi pertama: file asli apa adanya
    (horizontal 5760x1620 / vertikal 2880x3240 RGBA), nama
    terrain1_<lokasi>.png (depan) / terrain2_<lokasi>.png (belakang)
    atau nama lama terrain-<lokasi>_depan/_belakang.png. Tanpa
    standar sudut/strip-tengah/coverage/lantai; gambar terrain
    tidak diedit untuk meloloskan validator."""
    from PIL import Image
    import numpy as np
    fails = []
    if path.name in SMOKE_NAMES:
        fails.append("terrain asap/kabut lama dilarang (asap via overlay)")
    im = Image.open(path)
    # terrain split kiri/kanan (Arthur 2026-12-22): separuh file
    # horizontal 5760x1620 = 2880x1620, suffix _kiri/_kanan
    _split = path.stem.endswith(("_kiri", "_kanan"))
    _new_h = bool(terrain_name_parts(path.name)) or "terrain_new" in path.name
    _new_v = _new_h and im.height > im.width
    if _new_h:
        # Standar dinamis (Arthur 2026-12-23): horizontal
        # 3840x1152 (2 frame, latar 5760=3 frame, gap >=1920);
        # vertikal 1984x2160 (lebar frame+margin 32+32, tinggi
        # 2 frame, latar 1920x3240=3 frame, gap >=1080).
        _exp = (1984, 2160) if _new_v else (3840, 1152)
        if im.size != _exp:
            fails.append(f"dimensi {im.size} != {_exp[0]}x{_exp[1]} terrain standar")
    elif im.size not in ((5760, 1620), (2880, 3240)) and not (
            _split and im.size == (2880, 1620)):
        fails.append(f"dimensi {im.size} != 5760x1620 horizontal / "
                     f"2880x3240 vertikal / 2880x1620 split kiri-kanan")
    if im.mode != "RGBA":
        fails.append(f"mode {im.mode} != RGBA")
        return fails
    a = np.array(im.getchannel("A")).astype(float) / 255
    semi = float(((a > 0.04) & (a < 0.96)).mean())
    if semi > 0.08:
        fails.append(f"semi-alpha {semi:.3f} > 0.08 (potongan tidak rapi/"
                     f"feather-asap lembut?)")
    if float((a <= 0.04).mean()) < 0.25:
        fails.append("transparan <25% (bukan terrain foreground)")
    if _new_v and im.mode == "RGBA":
        # Cek pita 16 baris tepi, bukan baris terakhir saja (audit
        # 2026-12-24: objek menyentuh tepi tapi kolom/baris terakhir
        # bisa kosong/tipis, mis. kolom 3838/3840). Syarat: ada objek
        # (>0) di pita tepi, bukan coverage >=25% di satu garis.
        if float((a[:16] > 0.04).mean(1).max()) <= 0:
            fails.append("pita tepi atas transparan semua (objek harus terpotong tepi atas)")
        if float((a[-16:] > 0.04).mean(1).max()) <= 0:
            fails.append("pita tepi bawah transparan semua (objek harus terpotong tepi bawah)")
        _rows = (a > 0.04).any(1); _idx = np.where(_rows)[0]; _gap = 0
        if len(_idx):
            _run = 0
            for _v in _rows[_idx[0]:_idx[-1] + 1]:
                _run = 0 if _v else _run + 1; _gap = max(_gap, _run)
        if _gap < 1080:
            fails.append(f"jarak antar-objek vertikal {_gap}px < 1080px (1 frame)")
    elif _new_h and im.mode == "RGBA":
        # Objek harus menyentuh tepi kanan-kiri (terpotong tepi), tapi
        # cek pita 16 kolom tepi, bukan kolom terakhir saja, dan syarat
        # >0 bukan coverage >=25% (audit visual 2026-12-24: terrain
        # beberapa terrain objek tepi tipis di kolom
        # terakhir tapi objek ada di kolom 3838/3840; tidak ada cacat
        # terlihat, jadi validator yang dilonggarkan, bukan aset diedit).
        if float((a[:, :16] > 0.04).mean(0).max()) <= 0:
            fails.append("pita tepi kiri transparan semua (objek harus terpotong tepi kiri)")
        if float((a[:, -16:] > 0.04).mean(0).max()) <= 0:
            fails.append("pita tepi kanan transparan semua (objek harus terpotong tepi kanan)")
        # jarak antar-objek minimum 1 frame (1920px): celah kolom
        # transparan terpanjang di antara objek kiri dan kanan
        _cols = (a > 0.04).any(0)
        _idx = np.where(_cols)[0]
        _gap = 0
        if len(_idx):
            _run = 0
            for _v in _cols[_idx[0]:_idx[-1] + 1]:
                _run = 0 if _v else _run + 1
                _gap = max(_gap, _run)
        if _gap < 1920:
            fails.append(f"jarak antar-objek {_gap}px < 1920px (1 frame)")
    rgb = np.array(im).astype(int)
    fringe = float((((np.minimum(rgb[..., 0], rgb[..., 2])
                       - rgb[..., 1]) > 60) & (a > 0.5)).mean())
    if fringe > 0.001:
        fails.append(f"fringe magenta {fringe:.4f} > 0,001 (potongan kotor)")
    return fails


def _is_celestial(path):
    """Celestial sprite di folder sky: bukan layer sky_*."""
    return "sky" in path.parts and not path.name.startswith("sky_")


def validate_benda_langit(path):
    """Celestial sprite padat terpisah: badan saja tanpa glow statis
    (glow = light_effects animasi timeline). Sprite lebar (bintang)
    5760x1620, badan bulat 1400x1400."""
    from PIL import Image
    import numpy as np
    fails = []
    im = Image.open(path)
    if im.width > im.height * 2:
        if im.size != (5760, 1620):
            fails.append(f"dimensi {im.size} != 5760x1620")
    elif im.size != (1400, 1400):
        fails.append(f"dimensi {im.size} != 1400x1400")
    if im.mode != "RGBA":
        fails.append(f"mode {im.mode} != RGBA")
        return fails
    a = np.array(im.getchannel("A")).astype(float) / 255
    if float((a <= 0.04).mean()) < 0.30:
        fails.append("transparan <30% (glow statis besar? harus badan saja)")
    h, w = a.shape
    corners = np.concatenate([a[:h//8, :w//8].ravel(), a[:h//8, -w//8:].ravel(),
                              a[-h//8:, :w//8].ravel(), a[-h//8:, -w//8:].ravel()])
    if float(corners.mean()) > 0.01:
        fails.append(f"alpha sudut {corners.mean():.3f} > 0,01 "
                     f"(glow statis; cahaya via light_effects animasi)")
    rgb = np.array(im).astype(int)
    fringe = float((((np.minimum(rgb[..., 0], rgb[..., 2])
                       - rgb[..., 1]) > 60) & (a > 0.5)).mean())
    # badan kemerahan alami boleh punya selisih R/B besar
    red_body = float((rgb[..., 0] > rgb[..., 2] + 40).mean()) > 0.05
    if fringe > 0.001 and not red_body:
        fails.append(f"fringe magenta {fringe:.4f} > 0,001 (potongan kotor)")
    return fails


def validate_langit(path):
    """Langit sprite awan double lapis (Arthur 2026-12-21):
    5760x1620 RGBA, AWAN SAJA (bulan/matahari/bintang/glow terpisah),
    tengah-bawah transparan, potongan feather halus bersih, bukan
    gambar langit penuh. Gerak awan slide saja tanpa morph."""
    from PIL import Image
    import numpy as np
    fails = []
    im = Image.open(path)
    if im.size != (5760, 1620):
        fails.append(f"dimensi {im.size} != 5760x1620")
    if im.mode != "RGBA":
        fails.append(f"mode {im.mode} != RGBA")
        return fails
    a = np.array(im.getchannel("A")).astype(float) / 255
    if float((a <= 0.04).mean()) < 0.35:
        fails.append("transparan <35% (gambar langit penuh? harus sprite)")
    if float((a[int(a.shape[0]*0.8):] <= 0.04).mean()) < 0.70:
        fails.append("bawah 20% tidak transparan (tengah/bawah harus terbuka)")
    if not (0.02 < float(a.mean()) < 0.45):
        fails.append(f"alpha mean {a.mean():.3f} di luar 0,02-0,45")
    # awan memang semi-transparan (belakang maks alpha 0,92);
    # yang ditolak hanya feather berkabut menyeluruh
    semi = float(((a > 0.04) & (a < 0.96)).mean())
    semi_max = 0.70 if path.name.endswith("-back_01.png") else 0.25
    if semi > semi_max:
        fails.append(f"semi-alpha {semi:.3f} > {semi_max} (feather terlalu berkabut)")
    rgb = np.array(im).astype(int)
    fringe = float((((np.minimum(rgb[..., 0], rgb[..., 2])
                       - rgb[..., 1]) > 60) & (a > 0.5)).mean())
    if fringe > 0.001:
        fails.append(f"fringe magenta {fringe:.4f} > 0,001 (potongan kotor)")
    return fails


def validate_sprite_monster(path):
    """sprite_monster (monster bergerak): RGBA transparan,
    sisi/atas utuh (margin >=10px), bukan standar karakter 1120x2240."""
    from PIL import Image
    import numpy as np
    fails = []
    im = Image.open(path)
    if im.mode != "RGBA":
        return [f"mode {im.mode} != RGBA"]
    a = np.array(im.getchannel("A"))
    ys, xs = np.where(a > 10)
    if len(ys) == 0:
        return ["alpha kosong semua"]
    margins = {"atas": int(ys.min()), "kiri": int(xs.min()),
               "kanan": int(a.shape[1] - 1 - xs.max())}
    for k, val in margins.items():
        if val < 10:  # longgarkan dari 40px (audit visual 2026-12-24)
            fails.append(f"margin {k} {val}px < 10px (kepotong?)")
    return fails


def validate_illustration(path):
    """Ilustrasi full-frame wide untuk slide, RGB/RGBA."""
    from PIL import Image
    fails = []
    im = Image.open(path)
    if im.width < 1920 or im.height < 1080:
        fails.append(f"dimensi {im.size} < 1920x1080 ilustrasi")
    if im.width < im.height:
        fails.append(f"ilustrasi {im.size} bukan wide")
    return fails


def _validate_one(p):
    """Alasan gagal validasi untuk satu aset (kosong = lolos)."""
    if _is_celestial(p):
        return validate_benda_langit(p)
    if "sky" in p.parts or p.name.startswith("langit"):
        return validate_langit(p)
    if "illustrations" in p.parts:
        return validate_illustration(p)
    if "sprite_monster" in p.parts:
        return validate_sprite_monster(p)
    if "backgrounds" in p.parts or background_name_parts(p.name):
        return validate_background(p)
    if "terrain" in p.parts or "terrain" in p.name or \
            terrain_name_parts(p.name):
        return validate_terrain(p)
    return validate_sprite(p)


# Validasi aset BACA png besar (background 5760x1080 = puluhan MB
# yang di-decode penuh). Cache per (path, size, mtime_ns) supaya
# render lanjutan (resume) tidak mengulang decode yang sama.
_VALIDATE_CACHE = {}


def validate_paths(paths, use_cache=True):
    """Return list (path, [alasan]) yang gagal."""
    bad = []
    for p in paths:
        p = Path(p)
        key = None
        if use_cache:
            try:
                st = p.stat()
                key = (str(p), st.st_size, st.st_mtime_ns)
            except OSError:
                key = None
        if key is not None and key in _VALIDATE_CACHE:
            fails = _VALIDATE_CACHE[key]
        else:
            try:
                fails = _validate_one(p)
            except Exception as e:
                fails = [f"tidak bisa dibaca: {e}"]
            if key is not None:
                _VALIDATE_CACHE[key] = fails
        if fails:
            bad.append((p, fails))
    return bad


def main():
    args = sys.argv[1:]
    root = ROOT
    if "--project" in args:
        i = args.index("--project")
        root = Path(args[i + 1]).expanduser().resolve()
        args = args[:i] + args[i + 2:]
    # default: sprite + terrain double high-res (terrain1_/terrain2_
    # atau nama lama _belakang/_depan) + langit/benda langit
    paths = [Path(a) for a in args] or \
        sorted((root / "assets/characters").glob("*.png")) + \
        sorted((root / "assets/terrain").glob("terrain[12]_*.png")) + \
        sorted((root / "assets/terrain").glob("*_belakang.png")) + \
        sorted((root / "assets/terrain").glob("*_depan.png")) + \
        sorted((root / "assets/terrain").glob("*_horizontal_*.png")) + \
        sorted((root / "assets/terrain").glob("*_vertical_*.png")) + \
        sorted((root / "assets/terrain_new").glob("*.png")) + \
        sorted((root / "assets/terrain_v2").glob("*.png")) + \
        sorted((root / "assets/backgrounds").glob(
            "*_default_horizontal.png")) + \
        sorted((root / "assets/backgrounds").glob(
            "*_default_vertical.png")) + \
        sorted((root / "assets/sky").glob("*.png"))
    bad = validate_paths(paths)
    for p, fails in bad:
        for f in fails:
            print(f"DITOLAK {p.name}: {f}")
    kinds = {}
    for p in paths:
        if p.name.startswith("terrain"):
            kinds[p.name] = terrain_kind(p)[0]
    print(f"validasi aset: {len(paths) - len(bad)}/{len(paths)} lolos"
          + (f", {len(bad)} ditolak" if bad else ""))
    if kinds:
        print("tipe terrain:", kinds)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
