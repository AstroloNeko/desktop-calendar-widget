"""Offline checks for completed check/bench runs. No desktop access."""
import json
from pathlib import Path
from statistics import median
import sys

from PIL import Image


def verify(folder):
    rows = [json.loads(line) for line in (folder / 'events.jsonl').read_text().splitlines()]
    assert rows[-1]['event'] == 'done'
    mode = rows[0]['data']['mode']
    def events(name):
        return [r['data'] for r in rows if r['event'] == name]

    if mode == 'check':
        captures = {d['label']: d for d in events('capture')}
        for kind in ('global', 'compact'):
            def sample(suffix):
                label = kind + '-' + suffix
                state = captures[label]
                assert state['hr'] == 0 and state['backdrop'] == (1 if suffix == 'solid' else 3)
                scale = state['dpi'] / 96
                with Image.open(folder / (label + '.png')) as image:
                    return [image.getpixel((round(x*scale)-10, round(65*scale)-10))[:3]
                            for x in (40, 110, 165)]
            solid, glass, reverse = map(sample, ['solid', 'frosted', 'reverse'])
            print(kind, solid, glass, reverse)
            assert solid[0] == solid[2]
            assert glass[0][0]+8 < glass[1][0] < glass[2][0]-8
            assert reverse[0][0]-8 > reverse[1][0] > reverse[2][0]+8
            sample('dark')
        assert any(d['foregroundBefore'] == d['foreground'] and d['below'] == d['host']
                   and d['calls'] and all(c['ok'] for c in d['calls']) for d in events('desktop'))
        return

    assert mode == 'bench'
    assert len(events('idle')) == len(events('move')) == 4
    for idle, move in zip(events('idle'), events('move')):
        label = idle['label']
        a = idle['samples']
        x, y = a[0], a[-1]
        assert label == move['label'] and len(a) == 13 and len(move['steps']) == 24
        assert all(t['pids'] == x['pids'] for t in a)
        assert move['backdrop'] == (1 if label.endswith('solid') else 3)
        cpu = [(y[k]-x[k])*100/(y['t']-x['t']) for k in ('cpu','gpu_process_cpu')]
        memory = [median(t[k] for t in a)/2**20 for k in ('private','working')]
        steps = move['steps']
        print(label, *(round(v, 3) for v in [*cpu, *memory, median(steps), sorted(steps)[-2]]), move['end'])
    assert len({d['label'] for d in events('idle')}) == 4


for arg in sys.argv[1:]:
    verify(Path(arg))
