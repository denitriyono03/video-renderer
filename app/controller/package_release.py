#!/usr/bin/env python3
"""Paket distribusi code story-video-render (Arthur 2026-12-31).

Folder distribusi `story-video-render/` berisi zip code saja:
    story_video_render_v0_01.zip
    story_video_render_v0_02.zip   <- update berikutnya, dst
Setiap update code naik minor version 1. Zip lama TIDAK ditimpa.

    python3 -m app.controller.package_release            # paket versi VERSION
    python3 -m app.controller.package_release --bump     # naikkan minor, paket
    python3 -m app.controller.package_release --out DIR  # folder distribusi lain

Zip berisi code saja (app/, tests/, render/check/test, README, config
contoh, VERSION) di dalam folder story-video-render/; tanpa asset
group, tanpa timeline group, tanpa output/work.
"""
import argparse
import hashlib
import re
import zipfile
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[2]
INCLUDE_FILES = ["render.sh", "check.sh", "test.sh", "README.md",
                 "config.json", "assets.example.json", "VERSION",
                 "CLAUDE-CONTEXT.md", "ARCHITECTURE.md"]
INCLUDE_DIRS = ["app", "tests"]
EXCLUDE_PARTS = {"__pycache__"}
EXCLUDE_SUFFIXES = {".pyc", ".pyo"}


def parse_version(text):
    m = re.fullmatch(r"(\d+)\.(\d+)", str(text).strip())
    if not m:
        raise SystemExit(f"VERSION tidak valid: {text!r} (format 0.01)")
    return int(m.group(1)), int(m.group(2))


def format_version(major, minor):
    return f"{major}.{minor:02d}"


def zip_name(version):
    major, minor = parse_version(version)
    return f"story_video_render_v{major}_{minor:02d}.zip"


def bump_version(version):
    major, minor = parse_version(version)
    return format_version(major, minor + 1)


def read_version(code_root=CODE_ROOT):
    return (Path(code_root) / "VERSION").read_text().strip()


def collect_files(code_root=CODE_ROOT):
    code_root = Path(code_root)
    files = []
    for name in INCLUDE_FILES:
        p = code_root / name
        if p.is_file():
            files.append(p)
    for name in INCLUDE_DIRS:
        for p in sorted((code_root / name).rglob("*")):
            if (p.is_file() and not EXCLUDE_PARTS & set(p.parts)
                    and p.suffix not in EXCLUDE_SUFFIXES):
                files.append(p)
    return files


def build_zip(code_root=CODE_ROOT, out_dir=None, version=None):
    code_root = Path(code_root)
    version = version or read_version(code_root)
    out_dir = Path(out_dir) if out_dir else code_root.parent / "story-video-render"
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / zip_name(version)
    if dest.exists():
        raise SystemExit(
            f"{dest} sudah ada; zip versi lama tidak ditimpa. "
            "Naikkan versi dulu: package_release.py --bump")
    tmp = dest.with_suffix(".zip.tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for p in collect_files(code_root):
            arc = Path("story-video-render") / p.relative_to(code_root)
            info = zipfile.ZipInfo(str(arc))
            info.external_attr = (0o755 if p.suffix == ".sh" else 0o644) << 16
            z.writestr(info, p.read_bytes())
    tmp.replace(dest)
    md5 = hashlib.md5(dest.read_bytes()).hexdigest()
    (out_dir / (dest.name + ".md5")).write_text(f"{md5}  {dest.name}\n")
    return dest, md5


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bump", action="store_true",
                    help="naikkan minor version 1 lalu paket versi baru")
    ap.add_argument("--out", default=None,
                    help="folder distribusi (default ../story-video-render)")
    ap.add_argument("--code-root", default=str(CODE_ROOT))
    a = ap.parse_args()
    code_root = Path(a.code_root)
    version = read_version(code_root)
    if a.bump:
        version = bump_version(version)
        (code_root / "VERSION").write_text(version + "\n")
        print(f"VERSION naik -> {version}")
    dest, md5 = build_zip(code_root, a.out, version)
    with zipfile.ZipFile(dest) as z:
        names = z.namelist()
    print(f"paket: {dest}")
    print(f"isi: {len(names)} file, ukuran {dest.stat().st_size} byte")
    print(f"md5: {md5}")
    for n in names:
        print(f"  {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
