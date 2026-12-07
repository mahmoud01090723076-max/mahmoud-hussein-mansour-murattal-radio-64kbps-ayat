"""Seam continuity: a cut inside continuous sound, which no other screen sees.

Every other screen in this build reads one side of a seam or the text either side of it. A cut can
land inside a continuous sound with the position right, the identity right and the word complete as
letters - 011109 is the case: the owner heard it and said the ayah is not complete, because the cut
falls inside the madd of منقوص. The tell is not silence on one side; it is continuity across the join:
voiced frames at the tail of file N and voiced frames at the head of file N+1, with the level running
through the boundary. A cut in a pause has quiet at both ends.

This gate reports. It never re-cuts and never clears: the owner's ear decides.

QUIET_RMS is the threshold and it is stated here, not inferred: a 100 ms frame whose RMS is below
QUIET_RMS is quiet. The same 100 ms frames the envelope and tail work uses are taken across the
boundary rather than inside the file.

Usage: python3 work/tools/seamcont.py 018 019 020 [--dir /tmp/w13/repo128] [--json out.json]
"""
import glob
import json
import os
import subprocess
import sys

QUIET_RMS = 0.02          # stated, not inferred: below this a 100 ms frame is quiet
FRAME_S = 0.1
EDGE_S = 0.5              # how far back from the boundary a voiced run is followed


def frames(path, which):
    """100 ms RMS frames of the last or first EDGE_S of a file, decoded to 16 kHz mono s16le."""
    n = int(16000 * EDGE_S)
    cmd = ['ffmpeg', '-v', 'error']
    if which == 'tail':
        cmd += ['-sseof', '-%s' % EDGE_S]
    cmd += ['-i', path, '-t', '%s' % EDGE_S, '-f', 's16le', '-ac', '1', '-ar', '16000', '-']
    raw = subprocess.run(cmd, capture_output=True).stdout
    step = int(16000 * FRAME_S) * 2
    out = []
    for i in range(0, len(raw) - step + 1, step):
        chunk = raw[i:i + step]
        s = 0
        for j in range(0, len(chunk) - 1, 2):
            v = int.from_bytes(chunk[j:j + 2], 'little', signed=True) / 32768.0
            s += v * v
        out.append((s / (len(chunk) / 2)) ** 0.5)
    return out


def voiced_run(fr, from_end):
    """length in seconds of the continuous voiced run starting at the boundary side."""
    seq = list(reversed(fr)) if from_end else list(fr)
    run = 0
    for v in seq:
        if v >= QUIET_RMS:
            run += FRAME_S
        else:
            break
    return round(run, 2)


def seams_for(surah, d):
    names = sorted(os.path.basename(p)[:-4] for p in glob.glob(os.path.join(d, '%s*.mp3' % surah)))
    names = [n for n in names if not n.endswith('000')]
    return [(a, b) for a, b in zip(names, names[1:])]


def main():
    surahs = [a for a in sys.argv[1:] if not a.startswith('--')]
    d = '/tmp/w13/repo128'
    if '--dir' in sys.argv:
        d = sys.argv[sys.argv.index('--dir') + 1]
    out = {'quiet_rms': QUIET_RMS, 'frame_s': FRAME_S, 'edge_s': EDGE_S,
           'note': 'a flagged seam is a pair for the owner or for a windowed read, never a re-cut decision',
           'surahs': {}}
    for s in surahs:
        flagged, checked = [], 0
        for a, b in seams_for(s, d):
            pa, pb = os.path.join(d, a + '.mp3'), os.path.join(d, b + '.mp3')
            if not (os.path.exists(pa) and os.path.exists(pb)):
                continue
            ta, hb = frames(pa, 'tail'), frames(pb, 'head')
            checked += 1
            run_a, run_b = voiced_run(ta, True), voiced_run(hb, False)
            if run_a >= FRAME_S and run_b >= FRAME_S:
                flagged.append({'seam': '%s|%s' % (a, b), 'tail_voiced_s': run_a, 'head_voiced_s': run_b,
                                'tail_last_rms': round(ta[-1], 4) if ta else None,
                                'head_first_rms': round(hb[0], 4) if hb else None,
                                'shape': 'continuous sound across the join'})
        out['surahs'][s] = {'checked': checked, 'flagged': len(flagged), 'seams': flagged}
        print('%s: %d seam(s) checked, %d flagged' % (s, checked, len(flagged)))
        for f in flagged:
            print('   %s tail voiced %.2f s (last frame rms %s), head voiced %.2f s (first frame rms %s)'
                  % (f['seam'], f['tail_voiced_s'], f['tail_last_rms'], f['head_voiced_s'], f['head_first_rms']))
    if '--json' in sys.argv:
        json.dump(out, open(sys.argv[sys.argv.index('--json') + 1], 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
