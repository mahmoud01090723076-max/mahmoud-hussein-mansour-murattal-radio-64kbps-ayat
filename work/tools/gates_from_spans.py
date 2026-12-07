#!/usr/bin/env python3
"""gates_from_spans.py - build work/master_gates.json, the record of parts that passed the gate.

The rejections file records every part that failed the duration gate. Nothing recorded the parts
that passed it, so a part with no rejection entry read identically to a part nobody ever checked:
we could audit the failures and not the passes. This closes that, from evidence already in the tree.

Evidence used, in this order:
 1. every work/spans_*.json 'masters' block, which records refno, bytes, decoded duration and sha1
    for each part a slice actually staged and gated;
 2. work/master_rejections.json entries whose 'resolved' carries a clearing duration.

Output fields: part, refno, decoded_s, catalogue_s, delta_s, sha1_12, bytes, mode, at, source.
catalogue_s comes from work/parts_manifest.json by part number, never from the prose in a span table,
so the delta is computed against one catalogue rather than against three.

    python3 gates_from_spans.py            # merge and write
    python3 gates_from_spans.py --check    # report only, exit non-zero on a delta over 2.0 s
"""
import glob, json, os, re, sys

ROOT = os.environ.get('SPANROOT', os.getcwd())
OUT = os.path.join(ROOT, 'work', 'master_gates.json')
TOL = 2.0

NUM = re.compile(r'part\s+(\d+)')
# three phrasings are in the tree: "decoded 1792.549 s", "1747.885 s decoded at 16 kHz", and the
# bare "part 48, 1781.544 s" of the 042/043 table
DEC = [re.compile(r'decoded\s+([0-9]+(?:\.[0-9]+)?)\s*s'),
       re.compile(r'([0-9]+(?:\.[0-9]+)?)\s*s\s+decoded'),
       re.compile(r'part\s+\d+\s*,\s*([0-9]+(?:\.[0-9]+)?)\s*s')]
CAT = re.compile(r'catalogue\s+([0-9]+(?:\.[0-9]+)?)')
DEL = re.compile(r'delta\s+([0-9]+(?:\.[0-9]+)?)')
SHA = re.compile(r'sha1\s+([0-9a-f]{8,40})')
BYT = re.compile(r'(\d+)\s+bytes')


def parse(refno, s):
    m = NUM.search(s)
    d = next((r.search(s) for r in DEC if r.search(s)), None)
    if not m or not d:
        return None
    sha = SHA.search(s)
    byt = BYT.search(s)
    return {'part': int(m.group(1)), 'refno': refno, 'decoded_s': float(d.group(1)),
            'sha1_12': sha.group(1)[:12] if sha else None,
            'bytes': int(byt.group(1)) if byt else None}


def main():
    man = json.load(open(os.path.join(ROOT, 'work', 'parts_manifest.json'), encoding='utf-8'))
    parts = man.get('parts', man)
    cat = {p['part']: p['duration_s'] for p in parts}
    cat_ref = {p['refno']: p['part'] for p in parts}

    gates = {}
    if os.path.exists(OUT):
        for g in json.load(open(OUT, encoding='utf-8')):
            gates[(g['part'], g['refno'])] = g

    for f in sorted(glob.glob(os.path.join(ROOT, 'work', 'spans_*.json'))):
        try:
            d = json.load(open(f, encoding='utf-8'))
        except Exception:
            continue
        for refno, s in (d.get('masters') or {}).items():
            g = parse(refno, s if isinstance(s, str) else json.dumps(s))
            if not g:
                continue
            g.setdefault('mode', 'gated')
            g.setdefault('at', None)
            g.setdefault('source', os.path.basename(f))
            k = (g['part'], g['refno'])
            if k not in gates:
                gates[k] = g

    rej_p = os.path.join(ROOT, 'work', 'master_rejections.json')
    if os.path.exists(rej_p):
        for e in json.load(open(rej_p, encoding='utf-8')):
            res = e.get('resolved')
            d = res.get('decoded_s') if isinstance(res, dict) else None
            if not d:
                continue
            k = (e.get('part'), e.get('refno'))
            prev = gates.get(k)
            if prev and prev.get('sha1_12'):
                # a gate already measured this part from a span table: keep its bytes and sha, and
                # only fill what it lacks. A cleared entry must never clobber a measurement, or the
                # record loses the sha1 that lets the master be re-checked without a re-read.
                prev.setdefault('at', (res or {}).get('at'))
                prev['mode'] = 'gated+cleared'
                continue
            gates[k] = {'part': e.get('part'), 'refno': e.get('refno'), 'decoded_s': d,
                        'sha1_12': None, 'bytes': None, 'mode': 'cleared',
                        'at': (res or {}).get('at'), 'source': 'master_rejections.json'}

    out = []
    for k, g in gates.items():
        c = cat.get(g['part'])
        g['catalogue_s'] = c
        g['delta_s'] = round(g['decoded_s'] - c, 3) if c is not None else None
        out.append(g)
    out.sort(key=lambda g: (g['part'] or 0, g['refno']))
    over = [g for g in out if g['delta_s'] is not None and abs(g['delta_s']) > TOL]

    print('gates recorded: %d parts of %d in the catalogue' % (len(out), len(parts)))
    print('largest |delta|: %.3f s' % max((abs(g['delta_s']) for g in out if g['delta_s'] is not None), default=0))
    if over:
        print('OVER TOLERANCE: ' + ', '.join('part %s %.3f s' % (g['part'], g['delta_s']) for g in over))
    if '--check' in sys.argv:
        return 1 if over else 0
    json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('wrote', OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())
