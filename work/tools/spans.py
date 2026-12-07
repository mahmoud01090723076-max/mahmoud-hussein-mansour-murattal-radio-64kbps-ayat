import numpy as np, subprocess, json, os, sys, hashlib
from scipy.signal import fftconvolve

SR = 16000
ROOT = os.environ.get('SPANROOT', '/tmp/w13')
BOUND = [('018', '000', '049', '11356967'), ('018', '050', '110', '11356964'),
         ('019', '000', '055', '11356964'), ('019', '056', '098', '11356968'),
         ('020', '000', '098', '11356968'), ('020', '099', '135', '11356965')]

def load16k(p):
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', p, '-ac', '1', '-ar', '16000',
                        '-f', 'f32le', '-'], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(p + ': ' + r.stderr.decode()[:300])
    return np.frombuffer(r.stdout, dtype=np.float32).astype(np.float64)

_mc = {}
def master(ref):
    if ref not in _mc:
        _mc[ref] = load16k(os.path.join(ROOT, 'parts', ref + '.mp3'))
    return _mc[ref]

def ccarr(x, y, start, nlags):
    nx = len(x)
    seg = y[start:start + nlags + nx - 1]
    if len(seg) < nlags + nx - 1:
        return None
    num = fftconvolve(seg[::-1], x, mode='valid')[:nlags][::-1]
    c = np.concatenate(([0.0], np.cumsum(seg * seg)))
    den = np.sqrt(np.maximum(c[nx:nx + nlags] - c[:nlags], 0.0))
    ex = np.sqrt(float(np.dot(x, x)))
    return num / np.maximum(ex * den, 1e-12)

def peak(cc, start):
    k = int(np.argmax(cc)); ccb = float(cc[k])
    lo = max(0, k - int(0.15 * SR)); hi = min(len(cc), k + int(0.15 * SR) + 1)
    rest = np.concatenate((cc[:lo], cc[hi:]))
    p2 = float(np.max(rest)) if len(rest) else 0.0
    return {'start_s': (start + k) / SR, 'cc': round(ccb, 4), 'second_peak': round(p2, 4),
            'peak_ratio': round(ccb / p2, 3) if p2 > 0 else None}

def measure(x, y, cursor):
    """Sequential: the file must start between 0.4 s before the previous file's measured end
    and 8 s after it; widen to 90 s and 300 s only if the peak is weak or at the window edge."""
    nx = len(x)
    last = None
    for back, fwd in ((0.4, 8.0), (2.0, 90.0), (5.0, 300.0)):
        start = max(0, int((cursor - back) * SR))
        nlags = int((back + fwd) * SR) + 1
        nlags = min(nlags, len(y) - start - nx + 1)
        if nlags < 10:
            continue
        cc = ccarr(x, y, start, nlags)
        if cc is None:
            continue
        r = peak(cc, start)
        k = int(np.argmax(cc))
        r['edge'] = bool(k <= 2 or k >= nlags - 3)
        r['search_s'] = [start / SR, (start + nlags) / SR]
        r['search'] = 'sequential'
        r['window_clamped_at_part_end'] = bool(nlags < int((back + fwd) * SR) + 1)
        last = r
        if r['cc'] >= 0.97 and not r['edge']:
            return r
    if last is None:
        raise RuntimeError('no window fits for %d samples at cursor %.3f' % (nx, cursor))
    return last

def measure_full(x, y):
    """Whole-master search in 250 s chunks, for the first file of a part."""
    nx = len(x)
    step = int(250 * SR)
    best = None
    for start in range(0, max(1, len(y) - nx), step):
        nlags = min(step, len(y) - start - nx)
        if nlags <= 1:
            continue
        cc = ccarr(x, y, start, nlags)
        if cc is None:
            continue
        k = int(np.argmax(cc))
        if best is None or cc[k] > best[0]:
            best = (float(cc[k]), start, cc)
    if best is None:
        return None
    ccb, start, cc = best
    r = peak(cc, start)
    r['edge'] = False
    r['search'] = 'full-master chunked'
    r['search_s'] = [start / SR, (start + len(cc)) / SR]
    return r

def sha12(p):
    h = hashlib.sha1()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()[:12]

def emit(m, outdir, ref, ed):
    with open(os.path.join(outdir, 'part_%s_%s.jsonl' % (ref, ed)), 'a') as f:
        f.write(json.dumps(m, ensure_ascii=False) + '\n')

def run(surah, ed, outdir):
    os.makedirs(outdir, exist_ok=True)
    for s, a, b, ref in BOUND:
        if s != surah:
            continue
        names = [s + str(i).zfill(3) for i in range(int(a), int(b) + 1)]
        y = master(ref)
        res = {}
        cursor = None
        for n in names:
            if n == s + '000':
                continue
            p = os.path.join(ROOT, 'main441', ed, n + '.mp3')
            x = load16k(p)
            m = measure_full(x, y) if cursor is None else measure(x, y, cursor)
            m['dur_s'] = round(len(x) / SR, 3)
            m['start_s'] = round(m['start_s'], 3)
            m['end_s'] = round(m['start_s'] + len(x) / SR, 3)
            m['sha1_12'] = sha12(p); m['part'] = ref; m['file'] = n
            res[n] = m
            cursor = m['end_s']
            emit(m, outdir, ref, ed)
            print(n, m['start_s'], m['dur_s'], m['cc'], m['peak_ratio'], m['search'], flush=True)
        for n in names:
            if n != s + '000':
                continue
            nxt = s + '001'
            anchor = res[nxt]['start_s']
            p = os.path.join(ROOT, 'main441', ed, n + '.mp3')
            x = load16k(p)
            start = max(0, int((anchor - 45.0) * SR))
            nlags = int(anchor * SR) - start + 1
            cc = ccarr(x, y, start, nlags)
            k = int(np.argmax(cc)); ccb = float(cc[k])
            lo = max(0, k - int(0.15 * SR)); hi = min(len(cc), k + int(0.15 * SR) + 1)
            rest = np.concatenate((cc[:lo], cc[hi:]))
            p2 = float(np.max(rest)) if len(rest) else 0.0
            m = {'start_s': round((start + k) / SR, 3), 'cc': round(ccb, 4),
                 'second_peak': round(p2, 4), 'peak_ratio': round(ccb / p2, 3) if p2 > 0 else None,
                 'edge': bool(k <= 2 or k >= nlags - 3), 'search': 'anchored on next file (basmala)',
                 'search_s': [round(start / SR, 3), round((start + nlags) / SR, 3)],
                 'anchor_next_file': nxt, 'anchor_next_start_s': anchor,
                 'dur_s': round(len(x) / SR, 3), 'sha1_12': sha12(p), 'part': ref, 'file': n}
            m['end_s'] = round(m['start_s'] + len(x) / SR, 3)
            emit(m, outdir, ref, ed)
            print(n, m['start_s'], m['dur_s'], m['cc'], m['peak_ratio'], 'basmala', flush=True)

if __name__ == '__main__':
    for surah in sys.argv[1].split(','):
        for ed in sys.argv[2].split(','):
            run(surah, ed, os.path.join(ROOT, 'work', 'spans'))
