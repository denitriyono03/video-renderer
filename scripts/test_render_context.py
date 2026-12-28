import json
from pathlib import Path
root=Path(__file__).resolve().parent.parent
tl=json.load(open(root/'timeline.json')); cfg=json.load(open(root/'config.json'))
assert 'contexts' not in cfg and 'group' not in cfg
for part in tl['parts'].values():
    seen=[]
    for c in part['contexts']: seen += list(range(c['scenes'][0],c['scenes'][1]+1))
    assert seen==list(range(1,len(part['scenes'])+1))
    turns=[]
    for s in part['scenes']: turns += list(range(s['turns'][0],s['turns'][1]+1))
    assert turns==list(range(1,turns[-1]+1))
print('OK test_render_context: Context di timeline, config generik, scene/turn tepat sekali')
