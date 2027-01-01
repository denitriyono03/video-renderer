#!/bin/sh
# Unit/regression test renderer + check dinamis project.
#   ./test.sh                           # unit test code saja
#   ./test.sh --project ../group-02     # unit + asset timeline group
#   LOTM_INTEGRATION=1 ./test.sh        # + loudness loop, durasi, terrain
set -eu
cd "$(dirname "$0")"
PROJECT=""
_prev=""
for _a in "$@"; do
  if [ "$_prev" = "--project" ]; then PROJECT="$_a"; fi
  _prev="$_a"
done
if [ -n "$PROJECT" ]; then
  LOTM_TIMELINE="$(cd "$PROJECT" && pwd)/timeline.json"
  export LOTM_TIMELINE
fi
python3 -m unittest scripts.test_regression -v
python3 -m unittest scripts.test_enhance -v
python3 scripts/test_story2.py
python3 scripts/test_render_context.py
python3 scripts/test_speaker_subtitle.py
python3 -m unittest scripts.test_fix_port -v
python3 -m unittest scripts.test_all_3lang -v
python3 -m unittest scripts.test_story_layout -v
python3 -m unittest scripts.test_donation -v
python3 -m unittest scripts.test_bgm -v
python3 -m unittest scripts.test_asset_map -v
python3 -m unittest scripts.test_portrait -v
if [ -n "$PROJECT" ]; then
  python3 scripts/check_project.py --project "$PROJECT"
fi
