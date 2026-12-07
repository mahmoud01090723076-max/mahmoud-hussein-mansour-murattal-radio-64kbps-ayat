#!/usr/bin/env python3
"""sample_reread.py - does a lane's setting actually decide its verdicts? Sample, do not re-read all.

    python3 sample_reread.py --rows work/edge_reads_003_004.json --surah 003 [--passes 8] [--max 20]
    python3 sample_reread.py --rows work/graded_wf_017.json --surah 017 --local /path/to/mp3s

WHY A SAMPLE. A lane that ran its own producer may have run with condition_on_previous_text at the
library default, which is the parameter that decides whether a read repeats a passage. The question
is not whether the setting differed but whether it decided anything. That is answered by re-reading
a sample that spans the verdict classes - a few passes, every failure, and every row carrying a
surplus - and comparing verdicts, not token counts. If the verdicts do not move, the lane's numbers
stand with the setting recorded as unknown, because the setting demonstrably decided nothing. If
they move, the lane re-reads in full.

The re-read goes through the tree's producer (readfile.py) into work/<READOUT>/<ED>/, never through a
private transcription, so the sample and the fleet read the same way.
"""
import argparse, json, os, re, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import readfmt

ROOT = os.environ.get('SPANROOT', os.getcwd())
ED = os.environ.get('ED', '128')
DIAC = re.compile(r'[\u0610-\u061A\u064B-\u065F\u0653-\u0655\u0670\u06D6-\u06ED\u0640]')
FINAL = set('اهيءو')


def norm(w):
    if not w:
        return ''
    w = w.replace('\u0671', 'ا').replace('ٱ', 'ا').replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا')
    w = w.replace('\u0670', 'ا')
    w = DIAC.sub('', w)
    w = re.sub(r'[^\u0621-\u064A]', '', w)
    return w.replace('ى', 'ي').replace('ة', 'ه')


def lev(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def imlai(a, b):
    if not a or not b:
        return False
    ra, rb = a.rstrip(''.join(FINAL)), b.rstrip(''.join(FINAL))
    if ra and ra == rb:
        return True
    for s, l in ((a, b), (b, a)):
        if len(l) == len(s) + 1 and l[:-1] == s and l[-1] in FINAL:
            return True
    return False


def ok(heard, exp):
    h, e = norm(heard), norm(exp)
    if not h or not e:
        return False
    if h == e or imlai(h, e) or lev(h, e) <= 2:
        return True
    return h in e or e in h


def ref_map():
    ref = {}
    for line in open(os.path.join(ROOT, 'work', 'tools', 'quran-uthmani.txt'), encoding='utf-8'):
        p = line.strip().split('|')
        if len(p) == 3:
            ref[(int(p[0]), int(p[1]))] = p[2]
    return ref


def pick(rows, surah, passes, cap):
    """Every failure and every surplus row, then evenly spaced passes up to --passes."""
    fails, surplus, passed = [], [], []
    for r in rows:
        name = str(r.get('file') or '')
        if not name.startswith(surah):
            continue
        verdict = str(r.get('verdict') or '')
        if 'FAIL' in verdict.upper():
            fails.append(name)
        elif (r.get('surplus_count') or 0) > 0:
            surplus.append(name)
        else:
            passed.append(name)
    step = max(1, len(passed) // max(1, passes))
    sample = fails + surplus + passed[::step][:passes]
    seen, out = set(), []
    for s in sample:
        if s not in seen:
            seen.add(s)
            out.append(s)
    return out[:cap] if cap else out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--rows', required=True)
    ap.add_argument('--surah', required=True)
    ap.add_argument('--passes', type=int, default=8)
    ap.add_argument('--max', type=int, default=24)
    ap.add_argument('--local')
    a = ap.parse_args()

    d = json.load(open(a.rows, encoding='utf-8'))
    rows = d.get('rows') if isinstance(d, dict) else d
    rows = rows or []
    sample = pick(rows, a.surah.zfill(3), a.passes, a.max)
    if not sample:
        print('no rows for surah %s in %s' % (a.surah, a.rows))
        return 2
    print('sample: %d files (%d fails, %d surplus, rest passes)'
          % (len(sample), sum(1 for s in sample if any(str(r.get('file')) == s and 'FAIL' in str(r.get('verdict', '')).upper() for r in rows)),
             sum(1 for s in sample if any(str(r.get('file')) == s and (r.get('surplus_count') or 0) > 0 for r in rows))))

    env = dict(os.environ, READOUT='mainread_sample', ED=ED, SPANROOT=ROOT,
               READFILE_ONLY=','.join(sample))
    cmd = [sys.executable, os.path.join(ROOT, 'work', 'tools', 'readfile.py'), a.surah.zfill(3)]
    if a.local:
        cmd += ['--local', a.local]
    subprocess.run(cmd, env=env, check=True)

    ref = ref_map()
    out = []
    moved = 0
    for name in sample:
        p = os.path.join(ROOT, 'work', 'mainread_sample', ED, name + '.json')
        if not os.path.exists(p):
            out.append({'file': name, 'status': 'not read'})
            continue
        words = readfmt.load_words(p, norm)
        s, ay = int(name[:3]), int(name[3:])
        refw = [x for x in (ref.get((s, ay)) or '').split() if norm(x)]
        if not refw or not words:
            out.append({'file': name, 'status': 'no reference or no words'})
            continue
        # a surah-opening file: the reference carries the basmala before ayah 1 of every surah but 1
        # and 9, while the delivered file usually has the basmala in its own 000 file. The four-token
        # test uses a dagger-dropping fold, because the reference writes al-Rahman with a superscript alef
        BASM = ['بسم', 'الله', 'الرحمن', 'الرحيم']
        heard = words
        if ay == 1 and s not in (1, 9):
            head = [norm(w.replace('\u0670', '')) for w in words[:4]]
            if head == BASM:
                heard = words[4:] or words
            rhead = [norm(w.replace('\u0670', '')) for w in refw[:4]]
            if rhead == BASM:
                refw = refw[4:] or refw
        first_ok, last_ok = ok(heard[0], refw[0]), ok(heard[-1], refw[-1])
        # rule 113: muqatta'at is heard as letter names, so the opening ayah of a surah that begins
        # with it is excluded from an edge count rather than scored as a mismatch
        if name in MUSKIL:
            out.append({'file': name, 'status': 'excluded: muqatta\'at (rule 113)'})
            continue
        old = next((r for r in rows if str(r.get('file')) == name), {})
        old_first = old.get('first_class') or old.get('shape_first')
        old_last = old.get('last_class') or old.get('shape_last')
        rec = {'file': name, 'old_verdict': old.get('verdict'),
               'old_first': old_first, 'old_last': old_last,
               'new_first_ok': first_ok, 'new_last_ok': last_ok,
               'new_first_heard': heard[0].strip(), 'new_last_heard': heard[-1].strip(),
               'basmala_stripped': heard is not words,
               'ref_first': refw[0], 'ref_last': refw[-1]}
        rec['moved'] = bool(old.get('verdict')) and (
            ('FAIL' in str(old.get('verdict')).upper()) == (first_ok and last_ok))
        moved += 1 if rec['moved'] else 0
        out.append(rec)
    json.dump({'rows': a.rows, 'surah': a.surah, 'edition': ED, 'sample_size': len(sample),
               'moved': moved, 'rows_detail': out},
              open(os.path.join(ROOT, 'work', 'sample_reread_%s.json' % a.surah.zfill(3)), 'w',
                   encoding='utf-8'), ensure_ascii=False, indent=1)
    print('verdicts moved: %d of %d' % (moved, len([r for r in out if 'status' not in r])))
    print('wrote work/sample_reread_%s.json' % a.surah.zfill(3))
    return 0 if moved == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
