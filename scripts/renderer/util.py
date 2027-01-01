"""Utilitas file, gambar, dan probe ffmpeg.

Bagian restruktur v0.07: kode dipindah apa adanya dari render_v5.py
agar tiap lapisan mudah dibaca; perilaku dan output tidak diubah.
"""
import argparse, hashlib, json, math, os, re, shutil, subprocess, sys, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


_FC_OPT = None
def fc_opt():
    """Opsi file filtergraph yang benar-benar didukung ffmpeg lokal.

    Deteksi capability, BUKAN parse string versi: build git/Homebrew
    bisa punya string versi yang tidak cocok pola "ffmpeg version N."
    sehingga tebakan lama jatuh ke -filter_complex_script, padahal
    ffmpeg baru sudah menghapus opsi itu ("Unrecognized option
    'filter_complex_script'", Mac Arthur 2026-12-28, Group 1 P1-S004).
    Probe: jalankan opsi lama menunjuk file yang tidak ada. Kalau
    stderr bilang opsi tidak dikenal -> pakai -/filter_complex.
    Kalau errornya soal file/output -> opsi lama dikenal, pakai itu
    (ffmpeg lama tetap jalan). Probe gagal total (ffmpeg tidak ada/
    timeout) -> -/filter_complex. Override manual: env LOTM_FC_OPT
    = "-/filter_complex" atau "-filter_complex_script".
    Hasil di-cache; probe hanya sekali per proses."""
    global _FC_OPT
    if _FC_OPT is None:
        override = os.environ.get("LOTM_FC_OPT", "").strip()
        if override in ("-/filter_complex", "-filter_complex_script"):
            _FC_OPT = override
            return _FC_OPT
        _FC_OPT = "-/filter_complex"
        try:
            p = subprocess.run(
                ["ffmpeg", "-hide_banner", "-nostdin",
                 "-filter_complex_script",
                 "lotm-fc-probe-nonexistent.txt"],
                capture_output=True, text=True, timeout=15)
            err = (p.stderr or "").lower()
            if ("unrecognized option" not in err
                    and "option not found" not in err):
                _FC_OPT = "-filter_complex_script"
        except Exception:
            pass
    return _FC_OPT
FPS = 30
# Cache aset turunan dibuat dari worker segmen paralel (--jobs 2).
# Bug Mac Arthur 2026-12-25: dua worker membuat/membaca cache
# terrain+shadow yang sama, pembaca membuka PNG setengah tertulis
# (chunk nol) lalu crash. Pembuatan cache diserialkan dengan lock
# global dan file ditulis ke temp unik lalu atomic rename; pembaca
# hanya melihat file final yang lengkap.
_CACHE_CREATE_LOCK = threading.RLock()
_PNG_OK_CACHE = set()

def _atomic_save_image(im, out):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.name}.{os.getpid()}."
                        f"{threading.get_ident()}.{uuid.uuid4().hex}.tmp.png")
    try:
        im.save(tmp)
        os.replace(tmp, out)
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass
    _PNG_OK_CACHE.add((str(out), out.stat().st_size,
                       int(out.stat().st_mtime)))
    return out

def _png_ok(path):
    path = Path(path)
    try:
        st = path.stat()
    except OSError:
        return False
    key = (str(path), st.st_size, int(st.st_mtime))
    if key in _PNG_OK_CACHE:
        return True
    try:
        from PIL import Image
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:
            im.load()
            ok = im.width > 0 and im.height > 0
    except Exception:
        return False
    if ok:
        _PNG_OK_CACHE.add(key)
    return ok

def _open_png_rgba(path):
    """Buka PNG dengan error yang menyebut path file."""
    from PIL import Image
    try:
        with Image.open(path) as im:
            return im.convert("RGBA")
    except Exception as e:
        raise SystemExit(f"PNG korup/tidak terbaca: {path} ({e})")

def _atomic_write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}."
                         f"{threading.get_ident()}.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(text)
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass
