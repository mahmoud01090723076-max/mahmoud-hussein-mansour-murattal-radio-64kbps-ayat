#!/usr/bin/env python3
"""readfile.py SURAH [SURAH...] - the tree's whole-file reader, and the only one a slice should use.

Emits work/mainread/<ED>/<file>.json in the documented shape:

  {"file", "instrument", "words": [{"w","s","e"}, ...], "dur_s", "sha1_12",
   "source", "pinned", "read_at"}

Instrument, fixed and never edited by a slice:

  faster-whisper 1.2.1, model small, int8, CPU, language ar, beam 1, word_timestamps on,
  vad_filter off passed explicitly, no_speech_threshold and log_prob_threshold at their defaults,
  unpadded, one whole-file read per delivered file.

WHY A TREE READER AND NOT A SLICE'S OWN. tailwin.py, surplus.py and grade_wf.py all consume
work/mainread/<ED>/<file>.json and none of them produces it. When every slice writes its own
producer, the instrument string stops describing one instrument and cross-slice comparison stops
meaning anything, without anyone noticing: two readers with the same string and different decode
paths produce numbers that get subtracted from each other.

SOURCE. By default the delivered files in the repo's main branch at HEAD, fetched from
raw.githubusercontent and cached, so the bytes are the delivered bytes and the read records their
sha1_12. --local DIR reads mp3s from a directory instead (a slice's own download) and still records
the sha, so a row always names the bytes it was read from.

RESUMABLE. A file already present is never read again. READ_BUDGET seconds stops the run cleanly and
the next call continues; that is what makes a surah a sequence of bounded calls rather than one long
one.

    ED=128 SPANROOT=/path/to/clone python3 readfile.py 017
    ED=128 python3 readfile.py 018 019 --local /path/to/mp3s
"""
import hashlib, json, os, sys, time, urllib.request

ROOT = os.environ.get('SPANROOT', '/tmp/w13')
ED = os.environ.get('ED', '128')
REPO = os.environ.get('REPO', 'mahmoud01090723076-max/mahmoud-hussein-mansour-murattal-radio-%skbps-ayat' % ED)
OUT = os.path.join(ROOT, 'work', os.environ.get('READOUT', 'mainread'), ED)
CACHE = os.path.join(ROOT, 'work', 'mainread', '_src', ED)
RAW = 'https://raw.githubusercontent.com/%s/main/%%s.mp3' % REPO
INSTRUMENT = ("faster-whisper 1.2.1, model small, int8, CPU, language ar, beam 1, word_timestamps on, condition_on_previous_text off passed explicitly, vad_filter off passed explicitly, no_speech_threshold and log_prob_threshold at their defaults, unpadded, one whole-file read per delivered file")


def sha12(p):
    h = hashlib.sha1()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()[:12]


def get(name, local=None):
    if local:
        p = os.path.join(local, name + '.mp3')
        if not os.path.exists(p):
            raise SystemExit('no such file: ' + p)
        return p
    p = os.path.join(CACHE, name + '.mp3')
    if os.path.exists(p):
        return p
    os.makedirs(CACHE, exist_ok=True)
    url = RAW % name
    with urllib.request.urlopen(url, timeout=120) as r, open(p, 'wb') as f:
        f.write(r.read())
    return p


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    local = None
    for i, a in enumerate(sys.argv):
        if a == '--local':
            local = sys.argv[i + 1]
            args = [x for x in args if x != local]
    if not args:
        raise SystemExit(__doc__)
    budget = float(os.environ.get('READ_BUDGET', '100'))
    os.makedirs(OUT, exist_ok=True)
    todo = []
    for surah in args:
        surah = surah.zfill(3)
        if local:
            names = sorted(f[:-4] for f in os.listdir(local) if f.startswith(surah) and f.endswith('.mp3'))
        else:
            names = [surah + '%03d' % a for a in range(0, 300)]
        only = os.environ.get('READFILE_ONLY')
        if only:
            names = [n for n in names if n in set(x.strip() for x in only.split(','))]
        todo += [n for n in names if not os.path.exists(os.path.join(OUT, n + '.json'))]
    print('%d to read' % len(todo), flush=True)
    if not todo:
        return
    from faster_whisper import WhisperModel
    m = WhisperModel('small', device='cpu', compute_type='int8')
    t0 = time.time()
    done = 0
    for n in todo:
        if time.time() - t0 > budget:
            break
        try:
            p = get(n, local)
        except Exception as e:                     # a file absent from the repo is not a read failure
            print('%s skipped: %s' % (n, e), flush=True)
            continue
        segs, info = m.transcribe(p, language='ar', beam_size=1, condition_on_previous_text=False,
                                  word_timestamps=True, vad_filter=False)
        words = [{'w': w.word, 's': round(w.start, 2), 'e': round(w.end, 2)}
                 for s in segs for w in (s.words or [])]
        json.dump({'file': n, 'instrument': INSTRUMENT, 'words': words,
                   'dur_s': round(info.duration, 3), 'sha1_12': sha12(p),
                   'source': ('local:' + local) if local else RAW % n,
                   'pinned': 'raw.githubusercontent main HEAD as fetched at read time',
                   'read_at': time.strftime('%Y-%m-%dT%H:%M:%S')},
                  open(os.path.join(OUT, n + '.json'), 'w'), ensure_ascii=False)
        done += 1
    print('read %d in %.1f s, %d left' % (done, time.time() - t0,
          len([n for n in todo if not os.path.exists(os.path.join(OUT, n + '.json'))])), flush=True)


if __name__ == '__main__':
    main()
