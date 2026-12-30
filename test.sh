#!/bin/sh
# Unit/regression test renderer (cepat, <5 detik).
#   ./test.sh                      # unit test
#   LOTM_INTEGRATION=1 ./test.sh   # + loudness loop, durasi narasi, terrain
set -eu
cd "$(dirname "$0")"
python3 -m unittest scripts.test_regression -v
python3 -m unittest scripts.test_enhance -v
python3 scripts/test_story2.py
python3 scripts/test_render_context.py
python3 scripts/test_speaker_subtitle.py
