#!/bin/sh
# Cek project sebelum render: schema timeline story-2, config
# rendering generik, asset manifest+hash, QC lint, validator aset.
#   ./check.sh                 # cek lengkap
#   ./check.sh --audio-deep    # + clipping/silence semua narasi
set -eu
cd "$(dirname "$0")"
fail=0
ok()   { echo "OK   $1"; }
bad()  { echo "GAGAL $1" >&2; fail=1; }

command -v python3 >/dev/null 2>&1 && ok "python3 $(python3 --version 2>&1)" \
  || bad "python3 tidak ada (install Python 3)"
if python3 -c "import PIL, numpy" 2>/dev/null; then
  ok "Pillow + numpy $(python3 -c 'import PIL,numpy;print(PIL.__version__,numpy.__version__)')"
else
  bad "Pillow/numpy belum ada: python3 -m pip install Pillow numpy"
fi
command -v ffmpeg  >/dev/null 2>&1 && ok "ffmpeg $(ffmpeg -version 2>/dev/null | head -1)" \
  || bad "ffmpeg tidak ada"
command -v ffprobe >/dev/null 2>&1 && ok "ffprobe" || bad "ffprobe tidak ada"
if command -v ffmpeg >/dev/null 2>&1 && \
   ffmpeg -hide_banner -decoders 2>/dev/null | grep -q "libvpx-vp9"; then
  ok "ffmpeg decoder libvpx-vp9 (overlay WebM alpha)"
else
  bad "ffmpeg tanpa decoder libvpx-vp9 — overlay WebM tidak bisa dibaca"
fi

python3 - <<'PY' || fail=1
import json, sys
from pathlib import Path
root = Path.cwd()
sys.path.insert(0, str(root / "scripts"))
tl = json.loads((root / "timeline.json").read_text())
from timeline_schema import RENDERER_VERSION, validate_timeline
validate_timeline(tl)
from render_v5 import normalize_contexts, validate_render_config
cfg = json.loads((root / "config.json").read_text())
validate_render_config(cfg)
contexts = normalize_contexts(tl)
scenes = sum(len(p["scenes"]) for p in tl["parts"].values())
print(f"OK   timeline schema {tl['schema']} renderer {RENDERER_VERSION}: "
      f"{len(tl['parts'])} part, {len(contexts)} context, {scenes} scene")
for c in contexts:
    print(f"OK   context {c['part']}:{c['id']} {c['label']} "
          f"[scene {c['scenes'][0]}-{c['scenes'][-1]}] "
          f"(./render.sh context {c['part']} {c['id']})")
res = cfg.get("resolution", {})
slide = cfg.get("slide", {})
print(f"OK   config.json rendering generik {res.get('width',1920)}x"
      f"{res.get('height',1080)} jobs={cfg.get('jobs',2)} "
      f"ss={cfg.get('supersample',1.25)} slide={slide.get('speed_px_s',64)}"
      f"px/dtk terrain={slide.get('terrain_animation','reference')} "
      f"transisi={(cfg.get('transition') or {}).get('type','crossfade')} "
      f"language={cfg.get('language','en')} render_mode={cfg.get('render_mode','merge')}")
PY

if python3 -m unittest scripts.test_regression >/dev/null 2>&1; then
  ok "unit/regression test renderer lolos (./test.sh untuk detail)"
else
  bad "unit/regression test gagal — jalankan ./test.sh"
fi

if python3 scripts/qc.py check "$@"; then
  ok "QC schema+manifest+lint lolos"
else
  bad "QC gagal (lihat GAGAL di atas; manifest: ./render.sh manifest)"
fi

if python3 - <<'PY'
import json, sys
from pathlib import Path
root = Path.cwd()
sys.path.insert(0, str(root / "scripts"))
from timeline_schema import asset_refs
from validate_assets import validate_paths
tl = json.loads((root / "timeline.json").read_text())
paths = [root / r["path"] for r in asset_refs(tl, root)
         if r["path"].endswith(".png") and (root / r["path"]).is_file()]
bad = validate_paths(paths)
for p, fails in bad:
    for f in fails:
        print(f"DITOLAK {p}: {f}")
print(f"validasi aset dirujuk: {len(paths)-len(bad)}/{len(paths)} lolos")
sys.exit(1 if bad else 0)
PY
then
  ok "validator aset lolos"
else
  bad "validator aset gagal"
fi

if [ "$fail" -ne 0 ]; then
  echo "check.sh: ADA YANG GAGAL — jangan render dulu." >&2
  exit 1
fi
echo "check.sh: semua lolos. QC contact: ./render.sh contact"
echo "Render: ./render.sh part1 lalu terpisah ./render.sh part2"
