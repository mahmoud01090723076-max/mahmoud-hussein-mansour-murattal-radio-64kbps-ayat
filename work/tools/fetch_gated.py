#!/usr/bin/env python3
"""Gated master fetcher, reusable across builds.

    python3 fetch_gated.py --manifest parts.json --out /path/to/parts [--tolerance 2.0]

parts.json: a list of objects with at least {"refno": "...", "duration_s": N}; "part" is used
for reporting if present. The manifest is the only build-specific input.

Why the gate exists: the misrquran HLS endpoint returns truncated masters with ffmpeg exit
status 0. A truncated master decodes cleanly, every row cut from it measures correctly, and the
table agrees with itself, so nothing downstream can see it. The only instrument that catches it
is an external number: the catalogue duration.

Two checks, both at fetch time, before any work is done from the file:
 1. decoded duration within --tolerance seconds of the manifest's duration_s;
 2. the known truncation fingerprint - a byte size near 22,544,384 or a decoded duration near
    1409.0 s - rejected on sight. That size and duration appeared twice on two different parts
    with exit status 0, so it is a fixed transfer cap, not a glitch.

Every rejection is appended to <out>/master_rejections.json with the fields the other build
uses, so one script can read both builds' logs:
  part, refno, bytes, sha1_12, decoded_s, catalogue_s, why, at
A part that passes three attempts hard-fails rather than being used short.

Stream format of every master: mp3, 48000 Hz, 2 channels, 128 kbps.
"""
import argparse, hashlib, json, os, subprocess, sys, time

API = 'https://api.misrquran.gov.eg/api/MediaService/GetVideoHlsUrl?videoRefno='
TRUNC_S = 1409.0
TRUNC_BYTES = 22544384

def sha12(p):
    h = hashlib.sha1()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()[:12]

def decoded_s(p):
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', p, '-ac', '1', '-ar', '16000', '-f', 's16le', '-'],
                       capture_output=True)
    if r.returncode != 0:
        raise RuntimeError('decode failed: ' + p)
    return len(r.stdout) / 2 / 16000.0

def log(out, rec):
    p = os.path.join(out, 'master_rejections.json')
    d = json.load(open(p)) if os.path.exists(p) else []
    d.append(rec)
    json.dump(d, open(p, 'w'), ensure_ascii=False, indent=1)
    print('REJECTED %s: %s' % (rec['refno'], rec['why']), flush=True)

def reject(out, ref, p, why, dur_cat, part=None):
    log(out, {'part': part, 'refno': ref, 'bytes': os.path.getsize(p), 'sha1_12': sha12(p),
              'decoded_s': round(decoded_s(p), 3), 'catalogue_s': dur_cat, 'why': why,
              'at': time.strftime('%Y-%m-%dT%H:%M:%S')})

def fetch(ref):
    for attempt in range(3):
        r = subprocess.run(['curl', '-s', '--max-time', '40', API + ref], capture_output=True)
        try:
            return json.loads(r.stdout)['response']['video_url']
        except Exception:
            time.sleep(3)
    raise RuntimeError('no url for ' + ref)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--manifest', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--tolerance', type=float, default=2.0)
    a = ap.parse_args()
    man = json.load(open(a.manifest))
    if isinstance(man, dict):
        man = man.get('parts') or list(man.values())
    os.makedirs(a.out, exist_ok=True)
    ok = bad = 0
    for e in man:
        ref = str(e['refno']); dur_cat = e['duration_s']; part = e.get('part')
        p = os.path.join(a.out, ref + '.mp3')
        for attempt in range(3):
            if os.path.exists(p):
                d = decoded_s(p)
                if abs(d - dur_cat) <= a.tolerance and abs(d - TRUNC_S) > 2.0:
                    print('ok %s %.3f / %s' % (ref, d, dur_cat), flush=True)
                    ok += 1
                    break
                reject(a.out, ref, p, 'decoded %.3f s against catalogue %s s' % (d, dur_cat), dur_cat, part)
                os.remove(p)
            url = fetch(ref)
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', url, '-c', 'copy', '-f', 'mp3', p], check=True)
            sz = os.path.getsize(p)
            if abs(sz - TRUNC_BYTES) < 100000:
                reject(a.out, ref, p, 'byte size %d matches the truncation cap' % sz, dur_cat, part)
                os.remove(p)
        else:
            print('FAILED %s after three attempts' % ref, flush=True)
            bad += 1
    print('%d verified, %d failed' % (ok, bad))
    return 1 if bad else 0

if __name__ == '__main__':
    sys.exit(main())
