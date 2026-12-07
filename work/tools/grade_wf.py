"""grade_wf.py SURAHS

Re-grade the stored edges against the grading standard adopted from the Minshawi build
(README rules 110-115, verbatim):

  111  imla'i last word: the same word with a different orthographic ending (final alef/ha/ya,
       or one form longer by a final long vowel) is not a cut fault.
  112  opening-word fusion: two reference words taken as one token - the ayah's first word sits
       inside the heard first token - is not a lost word.
  113  muqatta'at is heard as letter names: 019001 and 020001 are excluded from the edge count.
  114  recogniser punctuation inside a token is not a word difference: compare with the mark
       stripped (norm() already removes everything that is not an Arabic letter).
  115  a short count defaults to the read, not to the audio: a deficit is a read matter until a
       windowed read also fails.
  110  keep the token list, not only the count: every row's tokens are in the output.

Usage: python3 work/tools/grade_wf.py 018,019,020
"""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import readfmt
from collections import Counter

ROOT = os.environ.get('SPANROOT', '/tmp/w13')
DIAC = re.compile(r'[\u0610-\u061A\u064B-\u065F\u0653-\u0655\u0670\u06D6-\u06ED\u0640]')

def _muskil():
    """rule 113 openings, read from work/tools/muqattaat.json so the list is one list in one file.
    The file names the reference and its sha256 and the method that produced it."""
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'muqattaat.json')
    d = json.load(open(p, encoding='utf-8'))
    return set(d['openings'])


MUSKIL = _muskil()          # rule 113, the list is work/tools/muqattaat.json

BISM = ['بسم', 'الله', 'الرحمن', 'الرحيم']


def norm_nodag(w):
    """the basmala comparison drops the dagger alef entirely. The reference writes الرحمن with a
    superscript alef, so the converting fold reads الرحمان and the four-token test stops matching,
    which makes every surah-opening file look one edge wrong."""
    return norm(w.replace('\u0670', ''))


def norm(w):
    if not w:
        return ''
    w = w.replace('\u0671', 'ا').replace('ٱ', 'ا').replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا')
    w = w.replace('\u0670', 'ا')      # dagger alef is a LETTER: mktext --dagger-alif converts it, it is not stripped
    w = DIAC.sub('', w)
    w = re.sub(r'[^\u0621-\u064A]', '', w)      # rule 114: marks and punctuation stripped
    return w.replace('ى', 'ي').replace('ة', 'ه')


def lev(a, b):
    if a == b:
        return 0
    if abs(len(a) - len(b)) > 2:
        return 3
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


FINAL = set('اهيءو')


def imlai(a, b):
    """rule 111: same word, different orthographic ending"""
    if not a or not b:
        return False
    if a.rstrip(''.join(FINAL)) == b.rstrip(''.join(FINAL)) and a.rstrip(''.join(FINAL)):
        return True
    for short, long_ in ((a, b), (b, a)):
        if len(long_) == len(short) + 1 and long_[:-1] == short and long_[-1] in FINAL:
            return True
        if len(long_) == len(short) + 2 and long_[:-2] == short and long_[-2:] in ('ها', 'يا'):
            return True
    return False


ORDER = ['exact', "imla'i ending (111)", 'opening-word fusion (112)', 'recogniser spelling, one letter',
         'recogniser spelling, two letters', 'fragment of the word', 'UNEXPLAINED']


def _rank(c):
    return ORDER.index(c.split(' [')[0]) if c.split(' [')[0] in ORDER else len(ORDER)


def cls_edge(heard, exp, first=False):
    """The edge comparison is tried under both folds and the better result wins, exactly as rule 151
    takes the best rung on a joined run. norm() turns the dagger alef U+0670 into a plain alef, which
    is right when the dagger stands for a long a (العالمين) and wrong when it is silent (ذَٰلِكُم read
    ذلك): after the fold the reference is ذالكم at five letters against a heard ذلك at three, and a
    word nobody disputes fails. norm_nodag() drops the dagger instead. A word that passes under either
    fold passes, so the tool never has to decide per word whether the alef is long or silent, which is
    a judgement it cannot make."""
    if not heard:
        return 'no token'
    best, best_fold = None, None
    for fold in (norm, norm_nodag):
        c = _cls_edge_one(fold(heard), fold(exp), first)
        if best is None or _rank(c) < _rank(best):
            best, best_fold = c, fold.__name__
    if best_fold == 'norm_nodag' and _rank(best) < len(ORDER) - 1:
        return best + ' [dagger fold]'
    return best


def _cls_edge_one(h, e, first=False):
    if h == e:
        return 'exact'
    if imlai(h, e):
        return 'imla\'i ending (111)'
    if first and e and e in h:                     # rule 112: opening-word fusion
        return 'opening-word fusion (112)'
    if lev(h, e) == 1:
        return 'recogniser spelling, one letter'
    if lev(h, e) == 2 and min(len(h), len(e)) >= 4:
        return 'recogniser spelling, two letters'
    if h and e and (h in e or e in h):
        return 'fragment of the word'
    return 'UNEXPLAINED'


PASS_PREFIX = ('exact', "imla'i", 'opening-word', 'recogniser', 'fragment')


def load_ref(path=None):
    path = path or os.path.join(ROOT, 'work', 'tools', 'quran-uthmani.txt')
    ref = {}
    for line in open(path, encoding='utf-8'):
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


def read_tokens(name, ed='128', reads='mainread'):
    """readfmt.load_words understands every shape in the tree: the slices' bare list of word
    objects, the object with a words key that readstd.py and readfile.py emit, and a bare list of
    strings. It raises ReadFormatError with the path and the shape it found rather than an
    AttributeError, because a traceback on the fleet's own reader is what makes a lane change
    instrument without saying so."""
    p = os.path.join(ROOT, 'work', reads, ed, name + '.json')
    if not os.path.exists(p):
        return None
    return readfmt.load_words(p, norm)


def main():
    ref = load_ref()
    out = {}
    T = Counter()
    for s3 in sys.argv[1].split(','):
        d = json.load(open(os.path.join(ROOT, 'work', 'spans_%s.json' % s3), encoding='utf-8'))
        rows = []
        for r in d['files']:
            name = r['file']
            exp = expected(name, ref)
            toks = read_tokens(name)
            rec = {'file': name, 'tokens': toks, 'expected': exp}
            if exp is None or toks is None:
                rec['status'] = 'no read' if toks is None else 'no reference'
                rows.append(rec)
                continue
            if name in MUSKIL:
                rec['status'] = 'muqatta\'at, excluded (113)'
                rows.append(rec)
                continue
            rec['first_cls'] = cls_edge(toks[0], exp[0], first=True)
            rec['last_cls'] = cls_edge(toks[-1], exp[-1])
            rec['first_heard'] = toks[0]
            rec['last_heard'] = toks[-1]
            rec['first_expected'] = exp[0]
            rec['last_expected'] = exp[-1]
            rows.append(rec)
        graded = [r for r in rows if 'first_cls' in r]
        f_ok = sum(1 for r in graded if r['first_cls'].startswith(PASS_PREFIX))
        l_ok = sum(1 for r in graded if r['last_cls'].startswith(PASS_PREFIX))
        both = sum(1 for r in graded if r['first_cls'].startswith(PASS_PREFIX)
                   and r['last_cls'].startswith(PASS_PREFIX))
        out[s3] = {'rows': len(rows), 'graded': len(graded), 'first_ok': f_ok, 'last_ok': l_ok,
                   'both_ok': both,
                   'first_classes': dict(Counter(r['first_cls'] for r in graded)),
                   'last_classes': dict(Counter(r['last_cls'] for r in graded)),
                   'unexplained_last': [r['file'] for r in graded if r['last_cls'] == 'UNEXPLAINED'],
                   'unexplained_first': [r['file'] for r in graded if r['first_cls'] == 'UNEXPLAINED'],
                   'files': rows}
        T['graded'] += len(graded); T['first_ok'] += f_ok; T['last_ok'] += l_ok; T['both'] += both
        print(s3, 'graded', len(graded), 'first ok', f_ok, 'last ok', l_ok, 'both', both)
        print('   last', dict(Counter(r['last_cls'] for r in graded)))
        print('   first', dict(Counter(r['first_cls'] for r in graded)))
        print('   unexplained last', [r['file'] for r in graded if r['last_cls'] == 'UNEXPLAINED'])
    g = T['graded']
    print('TOTAL graded %d  first %d (%.1f%%)  last %d (%.1f%%)  both %d (%.1f%%)' % (
        g, T['first_ok'], 100.0 * T['first_ok'] / g, T['last_ok'], 100.0 * T['last_ok'] / g,
        T['both'], 100.0 * T['both'] / g))
    print('UNEXPLAINED last: %d of %d = %.2f%%' % (g - T['last_ok'], g, 100.0 * (g - T['last_ok']) / g))
    json.dump({'by_surah': out, 'total': dict(T)},
              open(os.path.join(ROOT, 'work', 'graded_wf_%s.json' % sys.argv[1].replace(',', '_')), 'w'),
              ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
