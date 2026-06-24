import os, json

cycles_dir = 'output/cycles'
for f in sorted(os.listdir(cycles_dir)):
    with open(os.path.join(cycles_dir, f)) as fp:
        d = json.load(fp)
    if 'Anthropic' in d.get('question', ''):
        sig = d.get('phase1', {}).get('signal', {})
        print('question:', d.get('question'))
        print('action:', sig.get('action'))
        print('estimated_probability:', sig.get('estimated_probability'))
        print('market_probability:', sig.get('market_probability'))
        print('confidence:', sig.get('confidence'))
        print('edge:', sig.get('edge'))
        print('reasoning:', sig.get('reasoning', '')[:500])
        print('bull:', d.get('phase1', {}).get('bull_argument', '')[:300])
        print('bear:', d.get('phase1', {}).get('bear_argument', '')[:300])
