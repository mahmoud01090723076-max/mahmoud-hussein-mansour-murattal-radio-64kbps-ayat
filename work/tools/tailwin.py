"""tailwin.py SURAH FILE [FILE...]

Rule 115 applied: a tail window, not a re-read of the whole file. For each file, the last 6 s are
read with 1 s of context and the last heard token is compared with the ayah's last word under the
adopted classes. If the window finds the ayah's last word, the row was a read collapse and is
cleared; if it does not, the row stays open as a cut candidate for the ear.
"""
import json, os, re, subprocess, sys

ROOT = os.environ.get('SPANROOT', '/tmp/w13')
ED = os.environ.get('ED', '128')
SR = 16000
DIAC = re.compile(r'[\u0610-\u061A\u064B-\u065F\u0653-\u0655\u0670\u06D6-\u06ED\u0640]')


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


FINAL = set('اهيءو')


def imlai(a, b):
    if not a or not b:
        return False
    if a.rstrip(''.join(FINAL)) == b.rstrip(''.join(FINAL)) and a.rstrip(''.join(FINAL)):
        return True
    for s, l in ((a, b), (b, a)):
        if len(l) == len(s) + 1 and l[:-1] == s and l[-1] in FINAL:
            return True
    return False


def ok(heard, exp):
    h, e = norm(heard), norm(exp)
    if h == e:
        return 'exact'
    if imlai(h, e):
        return "imla'i (111)"
    if lev(h, e) <= 2:
        return 'recogniser spelling'
    if h and (h in e or e in h):
        return 'fragment of the word'
    return None


def main():
    surah = sys.argv[1].zfill(3)
    names = sys.argv[2:]
    ref = {}
    for line in open(os.path.join(ROOT, 'work', 'tools', 'quran-uthmani.txt'), encoding='utf-8'):
        p = line.rstrip('\n').split('|')
        if len(p) >= 3:
            ref['%03d%03d' % (int(p[0]), int(p[1]))] = p[2]
    from faster_whisper import WhisperModel
    m = WhisperModel('small', device='cpu', compute_type='int8', cpu_threads=1)
    res = {}
    for n in names:
        src = os.path.join(ROOT, 'main441', ED, n + '.mp3')
        wav = os.path.join(ROOT, 'work', '_tw_%s.wav' % n)
        dur = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                                    '-of', 'csv=p=0', src], capture_output=True, text=True).stdout.strip())
        a = max(0.0, dur - 6.0)
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(a), '-i', src, '-ac', '1', '-ar', str(SR), wav], check=True)
        segs, _ = m.transcribe(wav, language='ar', beam_size=5, condition_on_previous_text=False,
                               word_timestamps=True, vad_filter=False)
        toks = [w.word.strip() for s in segs for w in (s.words or []) if norm(w.word)]
        exp = ref.get(n, '').split()
        exp = [x for x in exp if norm(x)]
        last_exp = exp[-1] if exp else ''
        verdict = ok(toks[-1], last_exp) if toks else None
        res[n] = {'tokens': toks, 'last_expected': last_exp, 'verdict': verdict or 'STILL OPEN',
                  'window': [round(a, 2), round(dur, 2)]}
        print(n, 'window %.1f-%.1f' % (a, dur), 'heard tail', toks[-3:], 'exp last', last_exp,
              '->', verdict or 'STILL OPEN', flush=True)
    out = os.path.join(ROOT, 'work', 'tailwin_%s.json' % surah)
    old = json.load(open(out, encoding='utf-8')) if os.path.exists(out) else {}
    old.update(res)
    json.dump(old, open(out, 'w'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
