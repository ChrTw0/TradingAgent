import os, json

cycles_dir = 'output/cycles'
cycles = []
for f in os.listdir(cycles_dir):
    with open(os.path.join(cycles_dir, f)) as fp:
        d = json.load(fp)
    sig = d.get('phase1', {}).get('signal', {})
    cycles.append({
        'ts': d.get('timestamp', '')[:16],
        'question': d.get('question', '?')[:55],
        'action': sig.get('action', '?'),
        'edge': sig.get('edge', 0),
        'confidence': sig.get('confidence', 0),
        'abort': (d.get('abort_reason') or 'none')[:50],
    })
cycles.sort(key=lambda x: x['ts'])
print(f"{'TS':<16} {'Edge':>6} {'Conf':>5} {'Action':<5} {'Abort':<50} Question")
print('-' * 140)
for c in cycles:
    print(f"{c['ts']:<16} {c['edge']:>6.3f} {c['confidence']:>5.2f} {c['action']:<5} {c['abort']:<50} {c['question']}")
