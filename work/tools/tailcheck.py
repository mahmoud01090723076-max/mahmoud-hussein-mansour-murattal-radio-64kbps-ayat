"""tailcheck.py SURAHS

The envelope side of the cut question, for the rows the transcript flagged. For every file:
  tail_silence_s   how long the audio is quiet before the file's last sample
  last_speech_end  envelope end of the last voiced run
  voiced_at_end    true when the file's last 100 ms carries speech-level energy
  tail_rms, tail_peak
A file cut LATE keeps speech to its last sample. A file whose audio stops and then runs quiet to
the last sample did not have audio cut off it; if its read also stopped before the ayah's last
word, the read is what failed, not the cut.
"""
import json, os, sys, subprocess
import numpy as np

ROOT = os.environ.get('SPANROOT', '/tmp/w13')
SR = 16000
ED = os.environ.get('ED', '128')


def load(p):
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', p, '-ac', '1', '-ar', str(SR), '-f', 'f32le', '-'],
                       capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(p + ': ' + r.stderr.decode()[:200])
    return np.frombuffer(r.stdout, dtype=np.float32).astype(np.float64)


def measure(y):
    hop = int(0.02 * SR)
    win = int(0.05 * SR)
    n = max(1, (len(y) - win) // hop)
    e = np.array([np.sqrt(np.mean(y[i * hop:i * hop + win] ** 2)) for i in range(n)])
    voiced = e > 0.02
    last = None
    for i in range(len(voiced) - 1, -1, -1):
        if voiced[i]:
            last = (i * hop + win) / SR
            break
    tail = y[-int(0.10 * SR):]
    return {'dur_s': round(len(y) / SR, 3),
            'last_speech_end_s': round(last, 3) if last is not None else None,
            'tail_silence_s': round(len(y) / SR - last, 3) if last is not None else round(len(y) / SR, 3),
            'voiced_at_end': bool(len(tail) and np.sqrt(np.mean(tail ** 2)) > 0.02),
            'tail_rms': round(float(np.sqrt(np.mean(tail ** 2))), 5) if len(tail) else 0.0,
            'tail_peak': round(float(np.max(np.abs(tail))), 4) if len(tail) else 0.0}


out = {}
for s3 in sys.argv[1].split(','):
    d = json.load(open(os.path.join(ROOT, 'work', 'spans_%s.json' % s3), encoding='utf-8'))
    for r in d['files']:
        p = os.path.join(ROOT, 'main441', ED, r['file'] + '.mp3')
        m = measure(load(p))
        m['dur_s_table'] = r.get('dur_s')
        out[r['file']] = m
    json.dump(out, open(os.path.join(ROOT, 'work', 'tailcheck_%s.json' % s3), 'w'), ensure_ascii=False, indent=1)
    sil = sorted(v['tail_silence_s'] for v in out.values())
    print(s3, 'files', len(out), 'tail silence s: min %.2f median %.2f max %.2f' % (sil[0], sil[len(sil) // 2], sil[-1]),
          'voiced at the last sample:', sum(1 for v in out.values() if v['voiced_at_end']))
