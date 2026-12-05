"""Summarize raw PERF-002 interaction and process-tree JSONL samples."""
import argparse
from collections import defaultdict
import json
from math import ceil
from pathlib import Path
from statistics import median


def quantiles(samples):
    ordered = sorted(samples)
    if not ordered:
        return {'n': 0}
    return dict(n=len(ordered), p50=median(ordered), p95=ordered[ceil(.95*len(ordered))-1])


def summary(path):
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    interactions = defaultdict(list)
    capture_gaps = defaultdict(list)
    rejected = defaultdict(int)
    for row in rows:
        if row['phase']=='interaction_invalid' and not row.get('warmup'):
            rejected[row['case']] += 1
        elif row['phase']=='interaction' and not row['warmup']:
            if row['stable'] and row['stable_change_ms'] is not None:
                interactions[row['case']].append(row['stable_change_ms'])
                times = [point[0] for point in row['trace']]
                capture_gaps[row['case']].extend(b-a for a,b in zip(times,times[1:]))
            else:
                rejected[row['case']] += 1
    cases = {case: dict(**quantiles(interactions[case]), rejected=rejected[case])
             for case in interactions.keys() | rejected.keys()}
    for case,gaps in capture_gaps.items():
        if gaps:
            cases[case]['capture_gap_p50_ms'] = median(gaps)

    phases = {}
    for phase in ('cycle_hidden','cycle_visible','residency'):
        selected = [row for row in rows if row['phase']==phase]
        if not selected:
            continue
        private = [sum(item['private_bytes'] for item in row['processes']) / 2**20 for row in selected]
        working = [sum(item['working_set'] for item in row['processes']) / 2**20 for row in selected]
        identity = [{item['pid'] for item in row['processes']} for row in selected]
        result = dict(n=len(private), private_start_mib=private[0], private_end_mib=private[-1],
                      private_min_mib=min(private),
                      private_peak_mib=max(private), private_median_mib=median(private),
                      working_set_start_mib=working[0], working_set_end_mib=working[-1],
                      working_set_peak_mib=max(working),
                      stable_pid_set=all(pids==identity[0] for pids in identity))
        if len(private) >= 6:
            block = max(3, len(private)//6)
            result['private_initial_block_mib'] = median(private[:block])
            result['private_final_block_mib'] = median(private[-block:])
        elapsed = (selected[-1]['elapsed_ms']-selected[0]['elapsed_ms']) / 1000
        if result['stable_pid_set'] and elapsed > 0:
            def cpu(row):
                return sum(item['cpu_seconds'] for item in row['processes'])
            result['percent_one_core'] = (cpu(selected[-1])-cpu(selected[0])) / elapsed * 100
        phases[phase] = result
    return dict(interaction_ms=cases, resource=phases)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('samples', type=Path, nargs='+')
    args = parser.parse_args()
    print(json.dumps({str(path):summary(path) for path in args.samples}, indent=2))
