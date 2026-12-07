"""surplus.py SURAH [ED=128] [--write]

The surplus-token screen. A file cut LATE carries words after the ayah's last word; a file cut
EARLY has a transcript that stops before the file does. Nothing else in this tree looks for
either, so every slice runs this after its reads.

Input : work/mainread/<ED>/<file>.json   (whole-file read of the file's own audio, word list)
        work/tools/quran-uthmani.txt     (s|a|text, the reference text)
        work/spans_<surah>.json          (for dur_s per row)
Output: work/surplus_<surah>.json        (per file: surplus tokens, reached_last_word, silence)
        with --write, the same fields merged into each row of work/spans_<surah>.json, and no
        other field of that table touched.

Row fields added:
  surplus_count            heard tokens after the ayah's last word (0 is clean)
  surplus_tokens           those tokens, verbatim, for the record
  reached_last_word        false means the read never got to the ayah's last word: an EARLY-cut
                           candidate, to be settled on the envelope, not by this screen
  last_speech_end_s        end time of the read's last word
  silence_after_speech_s   dur_s minus that: a large value with reached_last_word false is the
                           early-cut signature

Usage:
  SPANROOT=/path/to/tree python3 work/tools/surplus.py 006
  SPANROOT=/path/to/tree python3 work/tools/surplus.py 006 128 --write
"""
import json, os, re, sys, difflib

ROOT = os.environ.get('SPANROOT', '/tmp/w13')
SRC = os.environ.get('READSRC', 'mainread')   # mainread (old sample) or mainread_std (fleet standard)
DIAC = re.compile(r'[\u0610-\u061A\u064B-\u065F\u0653-\u0655\u0670\u06D6-\u06ED\u0640]')
FIELDS = ('surplus_count', 'surplus_tokens', 'reached_last_word',
          'last_speech_end_s', 'silence_after_speech_s')


def norm(w):
    if not w:
        return ''
    w = w.replace('\u0671', 'ا').replace('ٱ', 'ا').replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا')
    w = w.replace('\u0670', 'ا')      # dagger alef is a LETTER: mktext --dagger-alif converts it, it is not stripped
    w = DIAC.sub('', w)
    w = re.sub(r'[^\u0621-\u064A]', '', w)
    return w.replace('ى', 'ي').replace('ة', 'ه')


BISM = ['بسم', 'الله', 'الرحمن', 'الرحيم']


def norm_nodag(w):
    """the basmala comparison drops the dagger alef entirely. The reference writes الرحمن with a
    superscript alef, so the converting fold reads الرحمان and the four-token test stops matching,
    which makes every surah-opening file look one edge wrong."""
    return norm(w.replace('\u0670', ''))


def load_ref(path=None):
    path = path or os.path.join(ROOT, 'work', 'tools', 'quran-uthmani.txt')
    ref = {}
    for line in open(path, encoding='utf-8'):
        parts = line.rstrip('\n').split('|')
        if len(parts) < 3:
            continue
        ref['%03d%03d' % (int(parts[0]), int(parts[1]))] = parts[2]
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


def read_words(name, ed):
    p = os.path.join(ROOT, 'work', SRC, ed, name + '.json')
    if not os.path.exists(p):
        return None
    out = []
    d = json.load(open(p, encoding='utf-8'))
    ws = d['words'] if isinstance(d, dict) else d
    for x in ws:
        w = (x.get('w') or '').strip()
        if not norm(w):
            continue
        if re.fullmatch(r'[0-9.,%:،؛-]+', w):
            continue
        out.append((w, x.get('s'), x.get('e')))
    return out


def sim(a, b):
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    return 1.0 if a == b else difflib.SequenceMatcher(None, a, b).ratio()


def surplus(heard, exp):
    """Locate the ayah's last word among the read's final tokens; return the words heard after it.

    Returns None when the read never reached the last word (an early-cut candidate). The match is
    allowed to be a garbled or truncated rendition, because a correctly cut file's last word is
    heard with no following context and the recogniser writes it imperfectly.
    """
    e = norm(exp[-1])
    best_i, best = -1, 0.0
    for i in range(max(0, len(heard) - 6), len(heard)):
        sc = sim(heard[i][0], e)
        if sc > best:
            best, best_i = sc, i
    if best < 0.75:
        return None
    return [heard[i][0] for i in range(best_i + 1, len(heard))]


def main():
    surah = sys.argv[1].zfill(3)
    ed = '128'
    write = '--write' in sys.argv
    for a in sys.argv[2:]:
        if re.fullmatch(r'\d+', a):
            ed = a
    ref = load_ref()
    tpath = os.path.join(ROOT, 'work', 'spans_%s.json' % surah)
    table = json.load(open(tpath, encoding='utf-8')) if os.path.exists(tpath) else None
    rows = table['files'] if table else []
    dur = {r['file']: r.get('dur_s') for r in rows}
    rdir = os.path.join(ROOT, 'work', SRC, ed)
    names = sorted(f[:-5] for f in os.listdir(rdir)
                   if f.startswith(surah) and f.endswith('.json')) if os.path.isdir(rdir) else []
    out = {}
    for n in names:
        exp = expected(n, ref)
        hd = read_words(n, ed)
        if exp is None or hd is None:
            continue
        sp = surplus(hd, exp)
        rec = {'surplus_count': None if sp is None else len(sp),
               'surplus_tokens': sp,
               'reached_last_word': sp is not None,
               'n_heard': len(hd), 'n_expected': len(exp)}
        if hd:
            rec['last_speech_end_s'] = round(max(x[2] for x in hd if x[2] is not None), 2)
            if dur.get(n):
                rec['silence_after_speech_s'] = round(dur[n] - rec['last_speech_end_s'], 2)
        out[n] = rec
    def classify(name, toks):
        """S2's rule: a surplus is a late cut only if it opens on the NEXT ayah's first word.
        A surplus that repeats this ayah's own tail is the reader repeating, inside the file."""
        concat = ''.join(norm(t) for t in toks)
        s_, a_ = int(name[:3]), int(name[3:])
        nxt = ref.get('%03d%03d' % (s_, a_ + 1), '')
        nxt_toks = [norm(x) for x in nxt.split() if norm(x)]
        own = [norm(x) for x in ref.get(name, '').split() if norm(x)]
        own_tail = ''.join(own[-4:])
        # split: one reference word heard as two tokens, the mirror of fusion. It makes the heard count
        # long and shows up here as a surplus, and it is not a cut fault - the words are this ayah's own.
        # Consulted BEFORE the late-cut test, because a split can open on a string that also looks like
        # the next ayah's first word.
        for w in own:
            if len(w) >= 3 and concat and concat == w:
                return 'split (one reference word heard as two tokens; not a cut fault)'
        if nxt_toks and concat and (concat.startswith(nxt_toks[0]) or nxt_toks[0].startswith(concat)):
            return 'opens on the next ayah (late-cut candidate)'
        if concat and own_tail and (concat in own_tail or own_tail.endswith(concat)):
            return "repeat of this ayah's own tail (not a cut fault)"
        return 'unclassified'
    late = {k: {'tokens': v['surplus_tokens'], 'class': classify(k, v['surplus_tokens'])}
            for k, v in out.items() if v['surplus_tokens']}
    early = {k: v.get('silence_after_speech_s') for k, v in out.items() if not v['reached_last_word']}
    res = {'surah': surah, 'edition': ed, 'files': len(out), 'late_cut_candidates': late,
           'never_reached_last_word': early, 'per_file': out,
           'rule': ("surplus_count > 0 means the read heard words after the ayah's last word: the "
                    "signature of a file cut late. reached_last_word false means the read stopped "
                    "before the ayah's last word: an early-cut candidate, settled on the envelope.")}
    suf = '' if SRC == 'mainread' else '_std'
    json.dump(res, open(os.path.join(ROOT, 'work', 'surplus_%s%s.json' % (surah, suf)), 'w'),
              ensure_ascii=False, indent=1)
    if write and table:
        for r in rows:
            rec = out.get(r['file'])
            if not rec:
                continue
            for k in FIELDS:
                if k in rec:
                    r[k] = rec[k]
        json.dump(table, open(tpath, 'w'), ensure_ascii=False, indent=1)
    print(surah, 'files', len(out), 'late-cut candidates', len(late), 'early-cut candidates', len(early))
    for k, v in list(late.items())[:20]:
        print('  SURPLUS', k, v['class'], v['tokens'])
    for k, v in list(early.items())[:20]:
        print('  EARLY', k, 'silence after speech', v)


if __name__ == '__main__':
    main()
