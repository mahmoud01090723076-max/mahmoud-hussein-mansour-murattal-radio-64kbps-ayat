import json, os, sys, subprocess, time, hashlib
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from spans import load16k, ccarr, peak, SR, ROOT

_MAN = os.environ.get('MANIFEST') or next((x for x in (os.path.join(ROOT, 'work', 'parts_manifest.json'),
                                                         '/downloads/parts_manifest_mansour-35019437.json')
                                            if os.path.exists(x)), '')
CAT = {p['part']: p for p in json.load(open(_MAN))['parts']}
AYAT = {}
_TXT = next((x for x in (os.path.join(ROOT, 'work', 'tools', 'quran-uthmani.txt'),
                         '/tmp/mansour/quran-uthmani.txt') if os.path.exists(x)), '')
for line in open(_TXT):
    s = line.split('|')
    if len(s) < 2:
        continue
    AYAT.setdefault(int(s[0]), []).append(int(s[1]))
NAYAT = {k: max(v) for k, v in AYAT.items()}

SPANS2 = os.path.join(ROOT, 'work', 'spans2')
REJ = os.path.join(ROOT, 'work', 'master_rejections.json')
TRUNC_S = 1409.0
TRUNC_BYTES = 22544384

def sha12(p):
    h = hashlib.sha1()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()[:12]

def log_rejection(pno, ref, p, why):
    st = os.stat(p)
    rec = {'part': pno, 'refno': ref, 'bytes': st.st_size, 'sha1_12': sha12(p),
           'decoded_s': round(len(load16k(p)) / SR, 3), 'catalogue_s': CAT[pno]['duration_s'],
           'why': why, 'at': time.strftime('%Y-%m-%dT%H:%M:%S')}
    d = json.load(open(REJ)) if os.path.exists(REJ) else []
    d.append(rec)
    json.dump(d, open(REJ, 'w'), ensure_ascii=False, indent=1)
    print('REJECTED part %d (%s): %s' % (pno, ref, why), flush=True)
os.makedirs(SPANS2, exist_ok=True)
_mc = {}

def part_ref(pno):
    return CAT[pno]['refno']

def get_master(pno):
    ref = part_ref(pno)
    if ref in _mc:
        return _mc[ref]
    p = os.path.join(ROOT, 'parts', ref + '.mp3')
    for attempt in range(3):
        if os.path.exists(p):
            y = load16k(p)
            if abs(len(y) / SR - CAT[pno]['duration_s']) <= 2.0:
                _mc[ref] = y
                return y
            log_rejection(pno, ref, p, 'decoded %.3f s against catalogue %d s' % (len(y) / SR, CAT[pno]['duration_s']))
            os.remove(p)
        url = None
        for attempt in range(3):
            r = subprocess.run(['curl', '-s', '--max-time', '40',
                                'https://api.misrquran.gov.eg/api/MediaService/GetVideoHlsUrl?videoRefno=' + ref],
                               capture_output=True)
            try:
                url = json.loads(r.stdout)['response']['video_url']
                break
            except Exception:
                time.sleep(3)
        if not url:
            raise RuntimeError('no url for ' + ref)
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', url, '-c', 'copy', '-f', 'mp3', p], check=True)
        sz = os.path.getsize(p)
        print('downloaded part %d (%s) %d bytes' % (pno, ref, sz), flush=True)
        if abs(sz - TRUNC_BYTES) < 100000:
            log_rejection(pno, ref, p, 'byte size %d matches the truncation cap (%d)' % (sz, TRUNC_BYTES))
    raise RuntimeError('master %s failed duration check three times' % ref)

def files_of(surah):
    n = NAYAT[surah]
    out = []
    if surah not in (1, 9):
        out.append('%03d000' % surah)
    out += ['%03d%03d' % (surah, a) for a in range(1, n + 1)]
    return out

def parts_of(surah):
    res = []
    for pno in sorted(CAT):
        p = CAT[pno]
        s1, a1 = [int(x) for x in p['first_ayah'].split(':')]
        s2, a2 = [int(x) for x in p['last_ayah'].split(':')]
        if s1 <= surah <= s2:
            lo = a1 if s1 == surah else 1
            hi = a2 if s2 == surah else NAYAT[surah]
            res.append((pno, lo, hi))
    return res

def measure_file(x, y, cursor):
    """cursor None -> first file of a part: the part master opens with its own basmala, so the
    first ayah file starts within the first minute; search [0, 60 s] and widen to the whole
    master only if the peak is weak or on the window edge."""
    nx = len(x)
    if cursor is None:
        start = 0
        nlags = min(int(60 * SR), len(y) - nx)
        cc = ccarr(x, y, start, nlags)
        r = peak(cc, start)
        k = int(np.argmax(cc))
        if r['cc'] < 0.97 or k >= nlags - 3:
            best = None
            for st in range(0, max(1, len(y) - nx), int(250 * SR)):
                nl = min(int(250 * SR), len(y) - st - nx)
                if nl <= 1:
                    continue
                c2 = ccarr(x, y, st, nl)
                j = int(np.argmax(c2))
                if best is None or c2[j] > best[0]:
                    best = (float(c2[j]), st, c2)
            if best:
                r = peak(best[2], best[1])
                r['search'] = 'part opening window failed, full master in 250 s chunks'
                r['edge'] = False
            else:
                r['search'] = 'part opening window'
                r['edge'] = True
        else:
            r['search'] = 'part opening window [0, 60 s]'
            r['edge'] = False
        r['search_s'] = [0.0, round(nlags / SR, 1)]
        return r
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
        r['search'] = 'sequential'
        r['search_s'] = [round(start / SR, 3), round((start + nlags) / SR, 3)]
        last = r
        if r['cc'] >= 0.97 and not r['edge']:
            return r
    if last is None:
        raise RuntimeError('no window fits')
    return last

def path_of(ed, name):
    return os.path.join(ROOT, 'repo' + ed, name + '.mp3')

def load_done(ref, ed):
    p = os.path.join(SPANS2, 'part_%s_%s.jsonl' % (ref, ed))
    d = {}
    if os.path.exists(p):
        for l in open(p):
            r = json.loads(l)
            d[r['file']] = r
    return d

def emit(m, ref, ed):
    with open(os.path.join(SPANS2, 'part_%s_%s.jsonl' % (ref, ed)), 'a') as f:
        f.write(json.dumps(m, ensure_ascii=False) + '\n')

def run_edition(surah, ed):
    rows = {}
    for pno, lo, hi in parts_of(surah):
        ref = part_ref(pno)
        names = ['%03d%03d' % (surah, a) for a in range(lo, hi + 1)]
        if lo == 1 and surah not in (1, 9):
            names = ['%03d000' % surah] + names
        done = load_done(ref, ed)
        if all(n in done for n in names):
            rows.update({n: done[n] for n in names})
            continue
        y = get_master(pno)
        cursor = None
        for n in [x for x in names if not x.endswith('000')]:
            if n in done:
                rows[n] = done[n]
                cursor = done[n]['end_s']
                continue
            x = load16k(path_of(ed, n))
            m = measure_file(x, y, cursor)
            m['dur_s'] = round(len(x) / SR, 3)
            m['start_s'] = round(m['start_s'], 3)
            m['end_s'] = round(m['start_s'] + len(x) / SR, 3)
            m['part'] = ref
            m['file'] = n
            rows[n] = m
            emit(m, ref, ed)
            cursor = m['end_s']
        bm = '%03d000' % surah
        if bm in names:
            if bm in done:
                rows[bm] = done[bm]
            else:
                nxt = '%03d001' % surah
                anchor = rows[nxt]['start_s']
                x = load16k(path_of(ed, bm))
                start = max(0, int((anchor - 45.0) * SR))
                nlags = int(anchor * SR) - start + 1
                cc = ccarr(x, y, start, nlags)
                k = int(np.argmax(cc))
                r = peak(cc, start)
                r['edge'] = bool(k <= 2 or k >= nlags - 3)
                r['search'] = 'anchored on next file (basmala)'
                r['search_s'] = [round(start / SR, 3), round((start + nlags) / SR, 3)]
                r['dur_s'] = round(len(x) / SR, 3)
                r['start_s'] = round(r['start_s'], 3)
                r['end_s'] = round(r['start_s'] + len(x) / SR, 3)
                r['part'] = ref
                r['file'] = bm
                rows[bm] = r
                emit(r, ref, ed)
    return rows

def build(surah, push=False):
    r128 = run_edition(surah, '128')
    r64 = run_edition(surah, '64')
    names = sorted(r128)
    rows = []
    for n in names:
        a, b = r128[n], r64[n]
        rows.append({'file': n, 'master': a['part'], 'start_s': a['start_s'], 'dur_s': a['dur_s'],
                     'end_s': a['end_s'], 'cc_128k': a['cc'], 'cc_64k': b['cc'],
                     'editions_identical': bool(round(a['start_s'] * SR) == round(b['start_s'] * SR)
                                                and round(a['dur_s'] * SR) == round(b['dur_s'] * SR)),
                     'peak_ratio_128k': a['peak_ratio'], 'search_128k': a['search']})
    prev = None
    for r in rows:
        if prev is not None and prev['master'] == r['master']:
            ov = int(round(prev['end_s'] * SR)) - int(round(r['start_s'] * SR))
            r['overlap_samples'] = ov
            r['overlap_ms'] = round(ov * 1000.0 / SR, 2)
        else:
            r['overlap_samples'] = None
            r['overlap_ms'] = None
        prev = r
    out = {'surah': '%03d' % surah, 'rows': rows,
           'parts': [{'part': pno, 'refno': part_ref(pno),
                      'catalogue_s': CAT[pno]['duration_s'],
                      'decoded_s': round(len(get_master(pno)) / SR, 3),
                      'delta_s': round(abs(len(get_master(pno)) / SR - CAT[pno]['duration_s']), 3),
                      'first_ayah': CAT[pno]['first_ayah'], 'last_ayah': CAT[pno]['last_ayah']}
                     for pno, lo, hi in parts_of(surah)]}
    json.dump(out, open(os.path.join(ROOT, 'work', 'raw_%03d.json' % surah), 'w'), ensure_ascii=False)
    ccs = [r['cc_128k'] for r in rows] + [r['cc_64k'] for r in rows]
    print('%03d files %d  cc min %.4f (128k %.4f, 64k %.4f)  identical %d/%d  peak_ratio min %.2f  edges %d'
          % (surah, len(rows), min(ccs), min(r['cc_128k'] for r in rows), min(r['cc_64k'] for r in rows),
             sum(1 for r in rows if r['editions_identical']), len(rows),
             min(r['peak_ratio_128k'] or 0 for r in rows), sum(1 for r in rows if r['search_128k'] != 'sequential')))
    for r in rows:
        if r['cc_128k'] < 0.99 or r['cc_64k'] < 0.99 or (r['peak_ratio_128k'] or 0) < 3:
            print('   weak', r['file'], r['start_s'], r['cc_128k'], r['cc_64k'], r['peak_ratio_128k'], r['search_128k'])
    for r in rows:
        if r['overlap_ms'] is not None and abs(r['overlap_ms']) > 5:
            print('   seam', r['file'], r['overlap_ms'], 'ms')
    return out

if __name__ == '__main__':
    for s in sys.argv[1].split(','):
        t = time.time()
        build(int(s))
        print('  %.0fs' % (time.time() - t), flush=True)
