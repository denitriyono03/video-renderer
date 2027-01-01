"""Schema story-2 generik (pengganti assert Group 3 yang stale)."""
import copy, json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.repository.timeline_schema import (validate_timeline,
                                          RENDERER_VERSION)
root = Path(__file__).resolve().parent.parent
_tlp = Path(os.environ.get('LOTM_TIMELINE') or root / 'timeline.json')
if not _tlp.is_file():
    print('SKIP test_story2: timeline project tidak ada (code-only); '
          'pakai ./test.sh --project <folder group>')
    sys.exit(0)
tl = json.loads(_tlp.read_text())
validate_timeline(tl)
assert tl['renderer_version'] == RENDERER_VERSION
scenes = sum(len(p['scenes']) for p in tl['parts'].values())
contexts = sum(len(p.get('contexts') or []) for p in tl['parts'].values())
bad = copy.deepcopy(tl)
bad['parts']['part1']['scenes'][1]['weatherr'] = 'x'
try:
    validate_timeline(bad)
    raise AssertionError('field salah ketik tidak ditolak')
except BaseException as e:
    assert 'weatherr' in str(e)
print(f'OK test_story2: {scenes} scene, {contexts} context, renderer {RENDERER_VERSION}')
