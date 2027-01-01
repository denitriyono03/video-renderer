"""Probe media, checkpoint, profiling, dan menjalankan ffmpeg.

Bagian restruktur v0.07: kode dipindah apa adanya dari render_v5.py
agar tiap lapisan mudah dibaca; perilaku dan output tidak diubah.
"""
import argparse, hashlib, json, math, os, re, shutil, subprocess, sys, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from .state import TRANSITION_DURATION


TRANS_SIDE = TRANSITION_DURATION / 2  # handle crossfade per sisi


_PROBE_CACHE = {}
_PROBE_LOCK = threading.Lock()


def probe_dur(p):
    """Durasi media via ffprobe, di-cache per (path, size, mtime_ns).

    Cache pakai sidik jari file supaya file yang ditulis ulang
    (segmen, mix) TIDAK memakai durasi lama; aset statis (musik, SFX)
    tidak di-probe ulang berkali-kali dalam satu render."""
    path = Path(p)
    try:
        st = path.stat()
        key = (str(path), st.st_size, st.st_mtime_ns)
    except OSError:
        key = (str(path), -1, -1)
    with _PROBE_LOCK:
        hit = _PROBE_CACHE.get(key)
    if hit is not None:
        return hit
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    try:
        dur = float(r.stdout.strip())
    except Exception:
        dur = 0.0
    with _PROBE_LOCK:
        _PROBE_CACHE[key] = dur
    return dur


def uniform_flac_batch(jobs, sample_rate=48000, chunk_size=32):
    """Normalisasi banyak turn narasi ke FLAC uniform mono
    frame_size 4096 dalam SATU proses ffmpeg (banyak output),
    bukan satu proses per turn. Part 1283 turn: ~1283 proses
    ffmpeg -> ~20 proses.

    PENTING: opsi encoder ditulis PER-OUTPUT (tepat sebelum nama
    file). Opsi global hanya berlaku ke output PERTAMA; output
    kedua kembali ke blocksize asal (16384) lalu concat demuxer
    membuang frame -> narator hilang di scene akhir (bug
    max_blocksize). Bentuk per-output ini menghasilkan berkas
    BYTE-IDENTIK dengan jalur konversi satu-file.

    jobs: [(src, outp)]. Output ditulis ke file sementara lalu
    atomic rename, jadi file setengah tertulis tidak pernah dipakai
    sebagai cache. Kalau satu batch gagal, fallback per-file supaya
    file bermasalah ketahuan persis.
    """
    todo = [(src, outp) for src, outp in jobs if not Path(outp).exists()]
    if not todo:
        return
    chunks = [todo[i:i + chunk_size] for i in range(0, len(todo), chunk_size)]
    for chunk in chunks:
        cmd = ["ffmpeg", "-y", "-v", "error"]
        for src, _o in chunk:
            cmd += ["-i", str(src)]
        tmps = []
        for i, (_src, outp) in enumerate(chunk):
            outp = Path(outp)
            outp.parent.mkdir(parents=True, exist_ok=True)
            tmp = outp.with_name(
                f".{outp.stem}.{os.getpid()}.{i}.tmp.flac")
            tmps.append((tmp, outp))
            cmd += ["-map", f"{i}:a",
                    "-ar", str(sample_rate), "-ac", "1",
                    "-c:a", "flac", "-frame_size", "4096",
                    str(tmp)]
        try:
            run(cmd, f"audio: normalisasi FLAC narasi ({len(chunk)} turn)")
            for tmp, outp in tmps:
                os.replace(tmp, outp)
        except SystemExit:
            # fallback: satu file satu proses supaya file rusaknya
            # terisolasi (pesan error menyebut file)
            for tmp, outp in tmps:
                try:
                    tmp.unlink()
                except FileNotFoundError:
                    pass
            for src, outp in chunk:
                outp = Path(outp)
                if outp.exists():
                    outp.unlink()
                outp.parent.mkdir(parents=True, exist_ok=True)
                run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
                     "-ar", str(sample_rate), "-ac", "1",
                     "-c:a", "flac", "-frame_size", "4096",
                     str(outp)], f"audio: normalisasi FLAC {src}")


def checkpoint_fresh(meta, fingerprints):
    """True bila checkpoint boleh dipakai.

    Hash sudah memuat size+mtime aset, tapi keduanya hanya presisi
    detik: aset di-ekspor ulang dengan ukuran SAMA dalam sedetik yang
    sama tidak mengubah hash. Sidik jari isi (8KB awal/akhir)
    menutup celah itu. Checkpoint lama (tanpa sidik jari isi) tetap
    dipakai — backward compatible, tidak render ulang yang valid.
    """
    if not isinstance(meta, dict):
        return False
    prev = meta.get("content") or {}
    if not prev:
        return True
    if not all(k in prev for k in fingerprints):
        return True
    return all(prev[k] == v for k, v in fingerprints.items())


def content_fingerprint(path, span=8192):
    """Sidik jari isi file murah: ukuran + 8KB awal + 8KB akhir.

    Dipakai sebagai verifikasi tambahan checkpoint: file dengan
    ukuran dan mtime SAMA tapi isi berbeda (aset di-ekspor ulang
    dalam sedetik yang sama) tidak boleh memakai checkpoint basi.
    Kosong ("") bila file tidak bisa dibaca."""
    try:
        p = Path(path)
        size = p.stat().st_size
        h = hashlib.sha256()
        h.update(str(size).encode())
        with p.open("rb") as fh:
            head = fh.read(span)
            h.update(head)
            if size > span:
                fh.seek(-min(span, size), os.SEEK_END)
                h.update(fh.read(span))
        return h.hexdigest()[:32]
    except Exception:
        return ""


def lotm_env():
    """Env checkpoint segmen/subsegmen (Arthur 2026-12-30).

    LOTM_SEG_TARGET: target grouping segmen (detik), scene utuh.
    LOTM_SUBSEG: ukuran subsegmen checkpoint di dalam segmen (detik).
    LOTM_SUBSEG_LEGACY: ukuran subsegmen lama (koma) yang tetap
      diterima valid saat resume, mis. "15,10".
    LOTM_SEG_PRESERVE: jumlah subsegmen yang dipertahankan; tafsir
      aman = checkpoint subsegmen valid TIDAK dihapus sesudah segmen
      selesai (preserve semua, minimal N terakhir), supaya resume /
      audit tidak kehilangan checkpoint. Tidak pernah menghapus.
    """
    def _f(name, default=0.0):
        try:
            v = float(os.environ.get(name, "") or default)
            return v if v > 0 else default
        except Exception:
            return default
    legacy = []
    for part in str(os.environ.get("LOTM_SUBSEG_LEGACY", "")).split(","):
        try:
            v = float(part.strip())
            if v > 0:
                legacy.append(v)
        except Exception:
            pass
    try:
        preserve = int(float(os.environ.get("LOTM_SEG_PRESERVE", "") or 0))
    except Exception:
        preserve = 0
    return {"seg_target": _f("LOTM_SEG_TARGET"),
            "subseg": _f("LOTM_SUBSEG"),
            "legacy": legacy,
            "preserve": max(0, preserve)}


def img_size(p):
    from PIL import Image
    with Image.open(p) as im:
        return im.size


# ---------- profiling fase render ----------
# K Enhancement-1: "profiling dulu". Tanpa angka durasi per fase,
# optimasi.speed hanya tebakan. Profiler ini mengukur waktu tiap
# fase (segmen, FLAC narasi, concat, mix, loudnorm, encode final)
# tanpa mengubah hasil render sama sekali.
_PHASES = {}
_PHASE_LOCK = threading.Lock()


class Phase:
    """Konteks pengukur waktu fase.

    Pakai:  with Phase("audio: mix"): ... """
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        self.t0 = time.time()
        return self

    def __exit__(self, *exc):
        dt = time.time() - self.t0
        with _PHASE_LOCK:
            e = _PHASES.setdefault(self.name, {"total": 0.0, "n": 0})
            e["total"] += dt
            e["n"] += 1
        return False


def profile_report():
    """Ringkasan durasi per fase (detik), terbesar dulu."""
    with _PHASE_LOCK:
        items = [(k, v["total"], v["n"]) for k, v in _PHASES.items()]
    items.sort(key=lambda x: -x[1])
    return items


def print_profile():
    """Cetak ringkasan profiling ke stderr.

    Aktif: env LOTM_PROFILE=1 (default: senyap supaya output
    render tidak berubah untuk skrip lain)."""
    if os.environ.get("LOTM_PROFILE", "").strip().lower() not in (
            "1", "true", "yes"):
        return
    items = profile_report()
    if not items:
        return
    total = sum(t for _n, t, _c in items)
    print("\n== profiling (detik) ==", file=sys.stderr)
    for name, t, n in items:
        pct = (t / total * 100) if total else 0.0
        print(f"  {name:<34} {t:8.1f} dtk  {pct:5.1f}%  x{n}", file=sys.stderr)
    print(f"  {'TOTAL':<34} {total:8.1f} dtk", file=sys.stderr)


def filter_threads():
    """Jumlah thread filter graph.

    Hardcode "4" sebelumnya memboroskan CPU di mesin 8-10 core
    (MacBook Air M-series). Jumlah thread TIDAK mengubah hasil
    visual/audio (pembagian kerja per frame, bukan per filter),
    jadi aman dituning. Override: env LOTM_FILTER_THREADS.
    0 = pakai default ffmpeg (jumlah core)."""
    env = os.environ.get("LOTM_FILTER_THREADS", "").strip()
    if env:
        try:
            n = int(env)
            if n > 0:
                return ["-filter_complex_threads", str(n)]
        except ValueError:
            pass
    return []


def run(cmd, label="", total_s=0.0, base_pct=0.0, span_pct=0.0,
        progress_cb=None):
    if total_s and cmd[0] == "ffmpeg":
        cmd = [cmd[0], "-progress", "pipe:1", "-nostats"] + cmd[1:]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace")
    # stderr WAJIB didrain bersamaan di thread terpisah. Membaca
    # stdout sampai EOF dulu baru stderr = DEADLOCK bila ffmpeg
    # menulis peringatan > buffer pipe (~64KB): ffmpeg berhenti
    # menulis stderr, python berhenti menunggu stdout, proses
    # terlihat stuck selamanya di persen yang sama. Kejadian nyata
    # 2026-12-27: concat narasi 190 turn FLAC menulis 94KB
    # peringatan "blocksize > 4096/decode_frame() failed" dan
    # render Arthur stuck ~1 jam di 81% tahap audio.
    err_chunks = []
    def _drain_stderr():
        for chunk in iter(lambda: proc.stderr.read(8192), ""):
            err_chunks.append(chunk)
    err_thread = threading.Thread(target=_drain_stderr, daemon=True)
    err_thread.start()
    last = -1.0
    out_lines = []
    if total_s:
        for line in proc.stdout:
            out_lines.append(line)
            m = re.match(r"out_time_ms=(\d+)", line.strip())
            if m:
                frac = min(1.0, int(m.group(1)) / 1e6 / total_s)
                if progress_cb is not None:
                    progress_cb(frac)
                pct = base_pct + span_pct * frac
                if span_pct and pct - last >= 0.1:
                    last = pct
                    print(f"{pct:.1f}% {label}", flush=True)
    else:
        out_lines = proc.stdout.readlines()
    proc.wait()
    err_thread.join()
    err = "".join(err_chunks)
    # Tutup pipe Popen: kalau tidak, setiap run() meninggalkan file
    # descriptor terbuka (ResourceWarning) — render panjang membuka
    # ratusan proses ffmpeg.
    try:
        proc.stdout.close()
    except Exception:
        pass
    try:
        proc.stderr.close()
    except Exception:
        pass
    if proc.returncode != 0:
        print("".join(out_lines)[-2000:], file=sys.stderr)
        print(err[-4000:], file=sys.stderr)
        raise SystemExit(f"GAGAL ({proc.returncode}): {label or cmd[:3]}")
    return "".join(out_lines), err


class RenderProgress:
    """Progress granular render: bobot tiap segmen = durasi video
    segmen; persen total naik bertahap mengikuti frame ffmpeg tiap
    segmen (jobs paralel digabung per segmen, tanpa dobel).
    Segmen checkpoint-skip langsung dihitung selesai. Span segmen
    0..80%, tahap audio/subtitle 80..85%, final encode 85..100%."""

    def __init__(self, weights, span_pct=80.0):
        self.weights = [max(0.0, float(w)) for w in weights]
        self.total = sum(self.weights) or 1.0
        self.span = float(span_pct)
        self.fracs = [0.0] * len(self.weights)
        self.lock = threading.Lock()
        self.last_printed = -1.0
        self.started = time.time()

    def pct(self):
        done = sum(w * f for w, f in zip(self.weights, self.fracs))
        return self.span * done / self.total

    def update(self, gi, frac, label=""):
        with self.lock:
            if 0 <= gi < len(self.fracs):
                self.fracs[gi] = max(self.fracs[gi],
                                     min(1.0, max(0.0, float(frac))))
            pct = self.pct()
            if pct - self.last_printed >= 0.1 or frac >= 1.0:
                self.last_printed = pct
                elapsed = time.time() - self.started
                eta = ""
                if pct > 1.0 and elapsed > 2:
                    remain = elapsed * (100.0 - pct) / pct
                    eta = (f" ETA~{int(remain // 60)}:"
                           f"{int(remain % 60):02d}")
                print(f"{pct:.1f}% {label}{eta}".rstrip(), flush=True)
            return pct
