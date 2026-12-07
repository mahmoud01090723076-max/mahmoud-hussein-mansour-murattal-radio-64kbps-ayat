#!/usr/bin/env python3
"""Gated master fetcher, reusable across builds.

    python3 fetch_gated.py --manifest parts.json --out /path/to/parts [--tolerance 2.0]

parts.json: a list of objects with at least {"refno": "...", "duration_s": N}; "part" is used
for reporting if present. The manifest is the only build-specific input.

WHY THE GATE EXISTS. The misrquran HLS endpoint returns truncated masters with ffmpeg exit status
0. A truncated master decodes cleanly, every row cut from it measures correctly, and the table
agrees with itself, so nothing downstream can see it. The only instrument that catches it is an
external number: the catalogue duration. Three incidents on this build, six parts on one night, and
the last one (part 20, refno 11356966) came down as 22,144,557 bytes decoding to 704.5 s against a
catalogue 1793 s.

THE GATE, in this order, on every download:
 1. decode the file and compare its duration with the manifest's duration_s;
 2. refuse anything more than --tolerance seconds short OR long, and say so with the file, the
    catalogue duration and the decoded duration;
 3. only then let the part into the tree.

A byte-size check and a known-bad-duration list are NOT the gate. They pass a truncated master:
the six parts of 7 December were cut at sizes from 3,584,685 to 22,384,557 bytes and at points from
224.0 to 1399.0 s, so the cut lands where the transfer stopped, not at a fixed limit. The byte-size
and duration fingerprints below are kept only as extra reasons to look, never as the reason to
accept.

RETRIES TAKE A DIFFERENT PATH. A retry that repeats the failing mechanism is a second sample of the
same failure, not a retry. Attempt 1 downloads plainly; attempt 2 downloads with the reconnect
flags; attempt 3 re-requests the HLS URL and downloads with the reconnect flags. Part 20 came down
at 1792.56 s of 1793 only under attempt 2's flags, after the plain path had failed twice.

Every rejection is appended to <out>/master_rejections.json with the fields the other build uses,
so one script can read both builds' logs:
  part, refno, file, bytes, sha1_12, decoded_s, catalogue_s, why, mode, at
A part that fails every attempt hard-fails rather than being used short.

Stream format of every master: mp3, 48000 Hz, 2 channels, 128 kbps.
"""
import argparse, hashlib, json, os, subprocess, sys, time

API = 'https://api.misrquran.gov.eg/api/MediaService/GetVideoHlsUrl?videoRefno='
TRUNC_S = 1409.0
TRUNC_BYTES = 22544384
MODES = ('plain', 'reconnect', 'reconnect+fresh-url')
RECONNECT = ['-reconnect', '1', '-reconnect_streamed', '1', '-reconnect_delay_max', '5']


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
    print('REJECTED part %s refno %s: %s' % (rec.get('part'), rec['refno'], rec['why']), flush=True)


def reject(out, ref, p, why, dur_cat, part, mode):
    log(out, {'part': part, 'refno': ref, 'file': os.path.basename(p), 'bytes': os.path.getsize(p),
              'sha1_12': sha12(p), 'decoded_s': round(decoded_s(p), 3), 'catalogue_s': dur_cat,
              'why': why, 'mode': mode, 'at': time.strftime('%Y-%m-%dT%H:%M:%S')})


def fetch(ref):
    for attempt in range(3):
        r = subprocess.run(['curl', '-s', '--max-time', '40', API + ref], capture_output=True)
        try:
            return json.loads(r.stdout)['response']['video_url']
        except Exception:
            time.sleep(3)
    raise RuntimeError('no url for ' + ref)


def download(url, p, mode):
    cmd = ['ffmpeg', '-v', 'error', '-y']
    if mode != 'plain':
        cmd += RECONNECT
    cmd += ['-i', url, '-c', 'copy', '-f', 'mp3', p]
    subprocess.run(cmd, check=True)


def gate(p, dur_cat, tol):
    """returns (ok, why) - the duration against the catalogue is the only gate.
    A decode failure is a FAILED ATTEMPT, not a crash: a partially written part file makes ffmpeg
    fail, and a traceback reads to a worker as 'the master is gone'. S2 hit this twice on part 24
    and the part completed on the third path."""
    try:
        d = decoded_s(p)
    except Exception as e:
        return False, 'decode failed: %s' % str(e)[:200]
    if d < dur_cat - tol:
        return False, 'short: decoded %.3f s against catalogue %s s' % (d, dur_cat)
    if d > dur_cat + tol:
        return False, 'long: decoded %.3f s against catalogue %s s' % (d, dur_cat)
    return True, 'decoded %.3f s against catalogue %s s' % (d, dur_cat)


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
        got = False
        for mode in MODES:
            if os.path.exists(p):
                good, why = gate(p, dur_cat, a.tolerance)
                if good:
                    print('ok part %s refno %s %s (already on disk)' % (part, ref, why), flush=True)
                    got = True
                    break
                reject(a.out, ref, p, why + ' (already on disk)', dur_cat, part, 'on-disk')
                os.remove(p)
            url = fetch(ref)
            download(url, p, mode)
            good, why = gate(p, dur_cat, a.tolerance)
            if good:
                sz = os.path.getsize(p)
                note = ''
                if abs(sz - TRUNC_BYTES) < 100000 or abs(decoded_s(p) - TRUNC_S) < 2.0:
                    note = ' (NOTE: size or duration matches the old truncation fingerprint - passed on duration, watch it)'
                print('ok part %s refno %s %s [%s]%s' % (part, ref, why, mode, note), flush=True)
                got = True
                break
            reject(a.out, ref, p, why + ' [%s]' % mode, dur_cat, part, mode)
            os.remove(p)
        if not got:
            print('FAILED part %s refno %s after three paths, not used' % (part, ref), flush=True)
            bad += 1
        else:
            ok += 1
    print('%d verified, %d failed' % (ok, bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
