"""rule122.py SURAHS [--reads mainread|mainread_std]

Rule 122, the last-word penalty, with its guard.

A last word heard as a distortion of the ayah's own last word (the same word underneath, edit
distance 2 to 5) is a class, not a fault, because the last word is heard with no following context
and comes out wrong on a correctly cut file. It is only a class when BOTH guards hold:

  (a) the file has tail silence after its last speech, and
  (b) the file carries no surplus tokens past the ayah's last word.

A distorted last word followed by voiced audio is a candidate, not a class. A "surplus" token that
is itself a distortion of the ayah's last word is not surplus: the screen failed to match it.
"""
import json, os, re, sys
from collections import Counter

ROOT = os.environ.get('SPANROOT', '/tmp/w13')
DIAC = re.compile(r'[\u0610-\u061A\u064B-\u065F\u0653-\u0655\u0670\u06D6-\u06ED\u0640]')
def _muskil():
    """rule 113 openings, read from work/tools/muqattaat.json so the list is one list in one file.
    The file names the reference and its sha256 and the method that produced it."""
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'muqattaat.json')
    d = json.load(open(p, encoding='utf-8'))
    return set(d['openings'])


MUSKIL = _muskil()
BISM = ['بسم', 'الله', 'الرحمن', 'الرحيم']


def norm_nodag(w):
    """the basmala comparison drops the dagger alef entirely. The reference writes الرحمن with a
    superscript alef, so the converting fold reads الرحمان and the four-token test stops matching,
    which makes every surah-opening file look one edge wrong."""
    return norm(w.replace('\u0670', ''))
FINAL = set('اهيءو')


def norm(w):
    if not w:
        return ''
    w = w.replace('\u0671', 'ا').replace('ٱ', 'ا').replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا')
    w = w.replace('\u0670', 'ا')      # dagger alef is a LETTER: mktext --dagger-alif converts it, it is not stripped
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


def lcs(a, b):
    prev = [0] * (len(b) + 1)
    for ca in a:
        cur = [0]
        for j, cb in enumerate(b, 1):
            cur.append(prev[j - 1] + 1 if ca == cb else max(prev[j], cur[j - 1]))
        prev = cur
    return prev[-1]


def same_word(h, e):
    """the same word underneath: close in edit distance and sharing most of its letters"""
    if not h or not e:
        return False
    d = lev(h, e)
    if d < 2 or d > 5:
        return False
    return lcs(h, e) >= max(2, int(0.6 * max(len(h), len(e))))


def imlai(a, b):
    if not a or not b:
        return False
    if a.rstrip(''.join(FINAL)) == b.rstrip(''.join(FINAL)) and a.rstrip(''.join(FINAL)):
        return True
    for s, l in ((a, b), (b, a)):
        if len(l) == len(s) + 1 and l[:-1] == s and l[-1] in FINAL:
            return True
    return False


def base_class(heard, exp, first=False):
    h, e = norm(heard), norm(exp)
    if h == e:
        return 'exact'
    if imlai(h, e):
        return "imla'i (111)"
    if first and e and e in h:
        return 'fusion (112)'
    if lev(h, e) == 1:
        return 'one letter'
    if h and (h in e or e in h):
        return 'fragment'
    return None


def load_ref():
    ref = {}
    for line in open(os.path.join(ROOT, 'work', 'tools', 'quran-uthmani.txt'), encoding='utf-8'):
        p = line.rstrip('\n').split('|')
        if len(p) >= 3:
            ref['%03d%03d' % (int(p[0]), int(p[1]))] = p[2]
    return ref


def expected(name, ref):
    if name.endswith('000'):
        return list(BISM)
    t = ref.get(name, '')
    if not t:
        return None
    toks = [x for x in t.split() if norm(x)]
    if name.endswith('001') and [norm_nodag(x) for x in toks[:4]] == [norm_nodag(x) for x in BISM]:
        toks = toks[4:]
    return toks


def tokens(name, reads):
    p = os.path.join(ROOT, 'work', reads, '128', name + '.json')
    if not os.path.exists(p):
        return None
    d = json.load(open(p, encoding='utf-8'))
    ws = d['words'] if isinstance(d, dict) else d
    return [x['w'].strip() for x in ws if norm(x.get('w') or '')]


def main():
    reads = 'mainread_std' if '--reads' in sys.argv and sys.argv[sys.argv.index('--reads') + 1] == 'mainread_std' else 'mainread'
    ref = load_ref()
    tail, surplus = {}, {}
    for s in sys.argv[1].split(','):
        for f, v in json.load(open(os.path.join(ROOT, 'work', 'tailcheck_%s.json' % s), encoding='utf-8')).items():
            tail[f] = v
        sp = os.path.join(ROOT, 'work', 'surplus_%s%s.json' % (s, '' if reads == 'mainread' else '_std'))
        if os.path.exists(sp):
            for f, v in json.load(open(sp, encoding='utf-8'))['per_file'].items():
                surplus[f] = v
    out = {}
    T = Counter()
    for s3 in sys.argv[1].split(','):
        d = json.load(open(os.path.join(ROOT, 'work', 'spans_%s.json' % s3), encoding='utf-8'))
        rows = []
        for r in d['files']:
            n = r['file']
            exp = expected(n, ref)
            tk = tokens(n, reads)
            rec = {'file': n, 'tokens': tk}
            if exp is None or tk is None or n in MUSKIL:
                rec['status'] = 'no read' if tk is None else ('excluded (113)' if n in MUSKIL else 'no reference')
                rows.append(rec)
                continue
            fc = base_class(tk[0], exp[0], first=True)
            lc = base_class(tk[-1], exp[-1])
            rec.update({'first_heard': tk[0], 'last_heard': tk[-1], 'first_expected': exp[0],
                        'last_expected': exp[-1], 'first_cls': fc or 'UNEXPLAINED',
                        'last_cls': lc or 'UNEXPLAINED'})
            if lc is None:
                h, e = norm(tk[-1]), norm(exp[-1])
                sp = surplus.get(n) or {}
                sp_toks = [x for x in (sp.get('surplus_tokens') or []) if norm(x)]
                # a "surplus" token that is itself a distortion of the last word is not surplus
                genuine = [x for x in sp_toks if not same_word(norm(x), e) and norm(x) not in e and e not in norm(x)]
                t = tail.get(n) or {}
                guard_a = (t.get('tail_silence_s') or 0) > 0.0
                guard_b = not genuine
                if same_word(h, e) and guard_a and guard_b:
                    rec['last_cls'] = '122 last-word distortion (guarded)'
                elif same_word(h, e):
                    rec['last_cls'] = '122 shape, guard fails: candidate'
                    rec['guard'] = {'tail_silence_s': t.get('tail_silence_s'), 'surplus': genuine}
                else:
                    rec['last_cls'] = 'UNEXPLAINED'
            rows.append(rec)
        graded = [r for r in rows if 'last_cls' in r]
        c = Counter(r['last_cls'] for r in graded)
        cf = Counter(r['first_cls'] for r in graded)
        ok_l = sum(1 for r in graded if r['last_cls'] not in ('UNEXPLAINED',) and not r['last_cls'].startswith('122 shape'))
        ok_f = sum(1 for r in graded if r['first_cls'] != 'UNEXPLAINED')
        out[s3] = {'graded': len(graded), 'last_classes': dict(c), 'first_classes': dict(cf),
                   'candidates': [r['file'] for r in graded if r['last_cls'].startswith('122 shape')],
                   'unexplained': [r['file'] for r in graded if r['last_cls'] == 'UNEXPLAINED'],
                   'files': rows}
        T['graded'] += len(graded); T['ok_l'] += ok_l; T['ok_f'] += ok_f
        T['cand'] += sum(1 for r in graded if r['last_cls'].startswith('122 shape'))
        T['unexp'] += sum(1 for r in graded if r['last_cls'] == 'UNEXPLAINED')
        print(s3, 'graded', len(graded), 'last', dict(c))
        print('   candidates under the guard', [r['file'] for r in graded if r['last_cls'].startswith('122 shape')])
        print('   still unexplained', [r['file'] for r in graded if r['last_cls'] == 'UNEXPLAINED'])
    g = T['graded']
    print('TOTAL graded %d: first clean %d (%.1f%%), last clean %d (%.1f%%), rule-122 candidates %d, unexplained %d (%.2f%%)'
          % (g, T['ok_f'], 100.0 * T['ok_f'] / g, T['ok_l'], 100.0 * T['ok_l'] / g, T['cand'], T['unexp'],
             100.0 * T['unexp'] / g))
    json.dump({'reads': reads, 'by_surah': out, 'total': dict(T)},
              open(os.path.join(ROOT, 'work', 'rule122_%s.json' % reads), 'w'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
