"""Offline evidence reader. Optical responses and DWM attributes are separate."""
from pathlib import Path
from statistics import median
import json
import sys


def records(name):
    return [json.loads(line) for line in (folder/name).read_text(encoding='utf8').splitlines()]


for directory in sys.argv[1:]:
    folder = Path(directory)
    data = records('client.jsonl')
    shell = records('shell.jsonl')
    print(folder.name, data[-1]['event'], 'quit:', shell[-1]['event'] == 'quit')
    for row in data:
        if row['event'] == 'state':
            label = row['label']
            if label.endswith('-red'):
                from PIL import Image, ImageChops, ImageStat
                blue = label[:-3]+'blue.png'
                if (folder/blue).exists() and (folder/(label+'.png')).exists():
                    with Image.open(folder/(label+'.png')) as a, Image.open(folder/blue) as b:
                        print(label[:-4], 'RGB MAD', ImageStat.Stat(ImageChops.difference(a,b)).mean)
        if row['event'] == 'optical':
            print(row['label'], row['focus'], row['backdrop'], 'mean R-B', round(row['rgb'][0]-row['rgb'][2],3))
        if row['event'] == 'opacity':
            print(row)
        if row['event'] == 'counters':
            phases = {r['event']:r for r in data if r.get('label') == row['label']}
            for phase, end in [('idle','motion'), ('motion','rest')]:
                # Drop boundary samples with a mixed one-second counter interval.
                samples = [s for s in row['rows'] if phases[phase]['t']+1100 < s['t'] < phases[end]['t']]
                print(row['label'],phase,len(samples),'lost focus:',phases['rest']['focusLost'])
                if len(samples)<2:
                    continue
                for key in ['app3d','dwm3d','private','count']:
                    values = [s[key] for s in samples if s[key] is not None]
                    print(key,len(values),median(values) if values else 'unavailable')
                for key in ['appCPU','dwmCPU']:
                    print(key, (samples[-1][key]-samples[0][key])*100000/(samples[-1]['t']-samples[0]['t']))
    inactive = [r for r in shell if r.get('reason','').startswith('inactive-')]
    if inactive:
        print('desktop neighbour',sum(r['native']['below']==r['native']['host'] and
                                     not r['focused'] for r in inactive), '/',len(inactive))
