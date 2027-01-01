#!/bin/sh
# Render production video cerita — timeline.json (cerita) +
# config.json (rendering generik saja)
# di MacBook Air (spek rendah). Part dijalankan TERPISAH, jangan
# bersamaan:
#
#   ./render.sh part1
#   ./render.sh part2        # sesudah part1 selesai
#
# Hierarki Group > Part > Context > Scene (Arthur, 2026-12-25):
# 1 Group punya beberapa Part, 1 Part punya beberapa Context,
# 1 Context = satu adegan utuh berisi beberapa Scene di dalam tepat
# satu Part. Nomor Context mulai lagi tiap Part, jadi perintah
# Context selalu menyebut Part.
#
#   ./render.sh context part1 1          # satu Context Part 1
#   ./render.sh context part1 1-3        # rentang Context Part 1
#   ./render.sh context part1 1,2,3      # daftar Context Part 1
#   ./render.sh context part2 2          # satu Context Part 2 (dari timeline.json)
#   ./render.sh scene part1 3            # satu Scene saja
# Code terpisah dari project group (Arthur 2026-12-31):
#   ./render.sh --project ../group-02 part1 --language id --render-mode all
# Folder group hanya asset + timeline.json (+ config override bila
# perlu); code cukup download zip story_video_render terbaru.
# Tanpa --project = folder code ini sendiri (project lama menyatu).
# Bahasa dinamis dari timeline (minimal 1, boleh >2):
#   --language <kode> --render-mode narrator|subtitle|video|merge|all|merge-all
# Mode all: video bisu + full mix/subtitle per bahasa timeline
# + video gabungan bahasa terpilih (YouTube multi-track).
# Contoh: ./render.sh scene part1 1 --language id --render-mode merge --width 854 --ss 1.0 --jobs 1
# Portrait Shorts 9:16: ./render.sh --project ../group-02 scene part1 1 --aspect portrait --width 540 --ss 1.0 --jobs 1
#   (timeline-portrait.json dipakai bila ada; produksi tanpa --width = 1080x1920)
#   ./render.sh scene part1 3-5          # rentang Scene
#   ./render.sh list-scenes part1        # daftar Scene + Context-nya
#   ./render.sh list-contexts            # daftar Context semua Part
#   ./render.sh list-contexts part1      # daftar Context Part 1 saja
#
# Argumen tambahan tetap diteruskan, mis. resolusi rendah dulu:
#   ./render.sh scene part1 3 --width 854 --ss 1.0
#
# SEMUA setting render (resolusi, fps, supersample, jobs, CRF/preset,
# audio akhir, subtitle, transisi crossfade biasa, durasi animasi sprite,
# folder output/work) diatur dari config.json di folder ini — BUKAN
# timeline.json (timeline hanya isi scene), tanpa edit code.
# Resolusi rendah dulu baru FHD: ubah "resolution" di config.json
# jadi 854x480, render, kembalikan 1920x1080, render lagi. Output
# namanya ikut resolusi: output/production-part1-854x480.mp4 lalu
# output/production-part1-1920x1080.mp4, subtitle .ass/.srt terpisah
# sejajar. Segmen checkpoint di work/production-part1/ — render
# terputus cukup jalankan perintah yang sama lagi (resume, segmen
# selesai di-skip; ganti resolusi/config gambar tidak memakai
# checkpoint lama karena hash parameter beda).
# Argumen tambahan diteruskan ke renderer dan MENANG atas config,
# mis. ./render.sh part1 --jobs 1 bila Mac terasa berat.
set -eu
CODE_DIR=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
cd "$CODE_DIR"
PROJECT="$CODE_DIR"
# --project boleh di depan atau di belakang argumen part.
_prev=""
for _a in "$@"; do
  if [ "$_prev" = "--project" ]; then PROJECT="$_a"; fi
  _prev="$_a"
done
case "$PROJECT" in /*) ;; *) PROJECT="$PWD/$PROJECT" ;; esac
if [ "${1:-}" = "--project" ]; then shift 2; fi
PART="${1:-}"
EXTRA=""
case "$PART" in
  part[1-9]|part[1-9][0-9]) shift ;;
  scene)
    # ./render.sh scene part1 3 [argumen renderer...]
    shift
    PART="${1:-}"; SCENE="${2:-}"
    case "$PART" in part[1-9]|part[1-9][0-9]) ;; *) echo "pakai: ./render.sh scene part1 3" >&2; exit 2 ;; esac
    [ -n "$SCENE" ] || { echo "pakai: ./render.sh scene part1 3" >&2; exit 2; }
    shift 2
    EXTRA="--scenes $SCENE"
    ;;
  context)
    # ./render.sh context part1 1 | part1 1-3 | part2 1,2,3 [opsi...]
    shift
    PART="${1:-}"; CTX="${2:-}"
    case "$PART" in part[1-9]|part[1-9][0-9]) ;; *) echo "pakai: ./render.sh context part1 1 (daftar: ./render.sh list-contexts)" >&2; exit 2 ;; esac
    [ -n "$CTX" ] || { echo "pakai: ./render.sh context $PART 1 (daftar: ./render.sh list-contexts $PART)" >&2; exit 2; }
    shift 2
    EXTRA="--context $PART:$CTX"
    ;;
  donation)
    # ./render.sh donation --project ../group-02 [--donation-image assets/donation/x.png]
    # Potongan thanks terpisah saja, tanpa render video utama.
    shift
    exec python3 -m app.controller.cli production part1 --project "$PROJECT" --donation-only "$@"
    ;;
  list-scenes)
    shift; PART="${1:-part1}"
    exec python3 -m app.controller.cli production "$PART" --project "$PROJECT" --list-scenes
    ;;
  qc)
    shift
    exec python3 -m app.controller.qc check --project "$PROJECT" "$@"
    ;;
  contact)
    shift
    exec python3 -m app.controller.qc contact --project "$PROJECT" "$@"
    ;;
  manifest)
    shift
    exec python3 -m app.controller.qc manifest --project "$PROJECT" "$@"
    ;;
  list-contexts)
    shift; PART="${1:-part1}"
    case "$PART" in part[1-9]|part[1-9][0-9]) ;; *) echo "pakai: ./render.sh list-contexts [partN]" >&2; exit 2 ;; esac
    if [ $# -gt 0 ]; then
      exec python3 -m app.controller.cli production "$PART" --project "$PROJECT" --list-contexts
    else
      exec python3 -m app.controller.cli production part1 --project "$PROJECT" --list-contexts --list-all-contexts
    fi
    ;;
  *) echo "pakai: ./render.sh part1 | part2 | donation | context part1 1 | context part1 1-3 | context part2 1,2,3 | scene part1 3 | list-scenes part1 | list-contexts [partN]" >&2; exit 2 ;;
esac
command -v python3 >/dev/null || { echo "python3 tidak ada" >&2; exit 1; }
command -v ffmpeg  >/dev/null || { echo "ffmpeg tidak ada" >&2; exit 1; }
[ -f "$PROJECT/timeline.json" ] || { echo "timeline.json tidak ada di project: $PROJECT" >&2; exit 1; }
CFG_FILE="$PROJECT/config.json"
[ -f "$CFG_FILE" ] || CFG_FILE="$CODE_DIR/config.json"
CFG_INFO=$(CFG_FILE="$CFG_FILE" python3 -c '
import json, os
try:
    c = json.load(open(os.environ["CFG_FILE"]))
    r = c.get("resolution", {})
    e = c.get("encode", {})
    print("%sx%s fps=%s ss=%s jobs=%s segCRF=%s/%s finalCRF=%s/%s" % (
        r.get("width", 1920), r.get("height", 1080), c.get("fps", 30),
        c.get("supersample", 1.25), c.get("jobs", 2),
        e.get("segment_crf", 18), e.get("segment_preset", "veryfast"),
        e.get("final_crf", 33), e.get("final_preset", "fast")))
except Exception:
    print("config.json tidak terbaca, default code")
' 2>/dev/null || echo "default code")
echo "== production $PART dari config.json: $CFG_INFO =="
echo "Argumen tambahan (--width/--ss/--jobs) menang atas config di atas."
echo "Rendah dulu: ./render.sh context part2 2 --width 854 --ss 1.0 --jobs 1"
echo "FHD final: config resolution 1920x1080, ./render.sh part1 lalu terpisah part2."
echo "Jangan jalankan part lain bersamaan. Terputus? Jalankan perintah sama lagi, checkpoint resume (segmen selesai di-skip)."
# EXTRA = --scenes/--context hasil parsing di atas (tanpa spasi di nilai)
# shellcheck disable=SC2086
exec python3 -m app.controller.cli production "$PART" --project "$PROJECT" $EXTRA "$@"
