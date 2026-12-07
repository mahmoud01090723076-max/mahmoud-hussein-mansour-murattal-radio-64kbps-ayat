"""certify.py SURAHS: certify both edges of every file from its own whole-file read (128k),
plus the two cut signals: early (transcript stops before the file does) and late (surplus tokens
past the ayah's last word). No audio decode; reads and durations come from the tables."""
import json, re, difflib, sys, os
from collections import Counter

DIAC = re.compile(r'[\u0610-\u061A\u064B-\u065F\u0653-\u0655\u0670\u06D6-\u06ED\u0640]')

def norm(w):
    if not w: return ''
    w = w.replace('\u0671', 'ا').replace('ٱ', 'ا').replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا')
    w = w.replace('\u0670', 'ا')      # dagger alef is a LETTER: mktext --dagger-alif converts it, it is not stripped
    w = DIAC.sub('', w); w = re.sub(r'[^\u0621-\u064A]', '', w)
    return w.replace('ى', 'ي').replace('ة', 'ه')

def loose(w):
    w = norm(w); w = re.sub(r'[ىي]', 'ي', w); w = re.sub(r'[هة]', 'ه', w)
    w = re.sub(r'[أإآٱا]', 'ا', w); w = re.sub(r'[ؤئء]', 'ء', w)
    return re.sub(r'(.)\1+', r'\1', w)

def sim(a, b):
    a, b = norm(a), norm(b)
    if not a or not b: return 0.0
    return 1.0 if a == b else difflib.SequenceMatcher(None, a, b).ratio()

FIN = re.compile(r'^.+[اهيءو]$')

def cls(heard, exp):
    if not heard: return 'no token'
    if norm(heard) == norm(exp): return 'exact'
    if loose(heard) == loose(exp): return 'orthographic'
    if FIN.match(norm(heard)) and FIN.match(norm(exp)) and norm(heard)[:-1] == norm(exp)[:-1]:
        return 'final-vowel'
    if len(norm(heard)) >= 2 and norm(heard) in norm(exp): return 'fragment-of-word'
    if sim(heard, exp) >= 0.75: return 'recogniser-spelling'
    return 'MISMATCH'

PASS = {'exact', 'orthographic', 'final-vowel', 'fragment-of-word', 'recogniser-spelling'}
BISM = ['بسم', 'الله', 'الرحمن', 'الرحيم']


def norm_nodag(w):
    """the basmala comparison drops the dagger alef entirely. The reference writes الرحمن with a
    superscript alef, so the converting fold reads الرحمان and the four-token test stops matching,
    which makes every surah-opening file look one edge wrong."""
    return norm(w.replace('\u0670', ''))
ref = {}
for s in range(17, 22):
    for a in json.load(open('/tmp/w13/ref/ref_%d.json' % s))['data']['ayahs']:
        ref['%03d%03d' % (s, a['numberInSurah'])] = a['text']

def expected(name):
    t = ref.get(name, '')
    if not t: return None
    toks = [x for x in t.split() if norm(x)]
    if name.endswith('001') and [norm_nodag(x) for x in toks[:4]] == [norm_nodag(x) for x in BISM]:
        toks = toks[4:]
    return toks

def read(name, ed='128'):
    p = '/tmp/w13/work/mainread/%s/%s.json' % (ed, name)
    if not os.path.exists(p): return None
    out = []
    for x in json.load(open(p)):
        w = x['w'].strip()
        if not norm(w): continue
        if re.fullmatch(r'[0-9.,%:،؛-]+', w): continue
        out.append((w, x.get('s'), x.get('e')))
    return out

def surplus(heard, exp):
    """heard tokens aligned to expected; returns tokens heard AFTER the expected last word"""
    h = [norm(w) for w, _, _ in heard]; e = [norm(w) for w in exp]
    sm = difflib.SequenceMatcher(None, h, e, autojunk=False)
    last_e = -1; last_h = -1
    for blk in sm.get_matching_blocks():
        if blk.size and blk.b + blk.size - 1 > last_e and blk.b < len(e):
            last_e = blk.b + blk.size - 1; last_h = blk.a + blk.size - 1
    if last_e < len(e) - 1:
        return None
    return [heard[i][0] for i in range(last_h + 1, len(heard))]

out = {}
for s3 in sys.argv[1].split(','):
    d = json.load(open('/tmp/w13/work/spans_%s.json' % s3, encoding='utf-8'))
    rows = []
    for r in d['files']:
        name = r['file']; exp = expected(name); hd = read(name)
        rec = {'file': name, 'dur_s': r['dur_s'], 'gap_to_last_speech_s': r.get('gap_to_last_speech_s')}
        if exp is None or hd is None:
            rec['status'] = 'no read' if hd is None else 'no reference'; rows.append(rec); continue
        f_cls = cls(hd[0][0], exp[0]) if hd else 'no token'
        l_cls = cls(hd[-1][0], exp[-1]) if hd else 'no token'
        sp = surplus(hd, exp)
        rec.update({'first': hd[0][0] if hd else None, 'first_exp': exp[0], 'first_cls': f_cls,
                    'last': hd[-1][0] if hd else None, 'last_exp': exp[-1], 'last_cls': l_cls,
                    'n_heard': len(hd), 'n_expected': len(exp),
                    'last_speech_end_s': round(max(x[2] for x in hd if x[2] is not None), 2) if hd else None,
                    'surplus': sp, 'reached_last_word': sp is not None})
        if rec['last_speech_end_s'] is not None:
            rec['silence_after_speech_s'] = round(r['dur_s'] - rec['last_speech_end_s'], 2)
        rows.append(rec)
    ok_f = sum(1 for r in rows if r.get('first_cls') in PASS)
    ok_l = sum(1 for r in rows if r.get('last_cls') in PASS)
    both = sum(1 for r in rows if r.get('first_cls') in PASS and r.get('last_cls') in PASS)
    late = [(r['file'], r['surplus']) for r in rows if r.get('surplus')]
    early = [(r['file'], r.get('silence_after_speech_s')) for r in rows
             if r.get('silence_after_speech_s') is not None and r['silence_after_speech_s'] > 0.6]
    notreached = [r['file'] for r in rows if r.get('reached_last_word') is False]
    out[s3] = {'rows': len(rows), 'first_ok': ok_f, 'last_ok': ok_l, 'both_ok': both,
               'first_classes': dict(Counter(r.get('first_cls') for r in rows)),
               'last_classes': dict(Counter(r.get('last_cls') for r in rows)),
               'surplus_files': late, 'early_end_files': early,
               'never_reached_last_word': notreached, 'files': rows}
    print(s3, 'rows', len(rows), 'first ok', ok_f, 'last ok', ok_l, 'both ok', both)
    print('  last classes', dict(Counter(r.get('last_cls') for r in rows)))
    print('  first classes', dict(Counter(r.get('first_cls') for r in rows)))
    print('  surplus past the last word:', len(late), late[:15])
    print('  transcript stops >0.6 s before the file ends:', len(early), early[:15])
    print('  never reached the last word:', len(notreached), notreached[:15])
json.dump(out, open('/tmp/w13/work/certified_%s.json' % sys.argv[1].replace(',', '_'), 'w'),
          ensure_ascii=False, indent=1)
