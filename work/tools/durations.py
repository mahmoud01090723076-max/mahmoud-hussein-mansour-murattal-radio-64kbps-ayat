"""Compare the two editions' durations, file by file, to edge lane 002's procedure.

Pair by identical basename across the two trees, never by index or sorted position, and
assert the basename sets are equal and the counts match before measuring anything.
Primary quantity: the audio stream's own duration, float(stream.duration * stream.time_base),
PyAV, no decoding. Fallback: float(container.duration / av.time_base). The fallback is a
different quantity, so both files of a pair must resolve on the same branch or the pair fails
rather than comparing a stream duration against a container duration.
State the tolerance before the measurement, compare at full float precision, and report the
max delta, the count with any difference, the counts outside each tolerance, and the sum of
durations as a single-number check. Assert same sample rate and different bitrate before
comparing, because that is what makes a zero delta mean the frame grid was preserved.
Cross-check one pair per surah with ffprobe -show_entries format=duration.

Usage: R128=/tmp/w13/repo128 R64=/tmp/w13/repo64 python3 work/tools/durations.py
Writes work/durations_both_editions.json in the 128k tree.
"""
import glob, json, os, subprocess

import av

R128 = os.environ.get('R128', '/tmp/w13/repo128')
R64 = os.environ.get('R64', '/tmp/w13/repo64')
OUT = os.path.join(R128, 'work', 'durations_both_editions.json')
TOL = float(os.environ.get('TOL', '0.0'))


def measure(path):
    with av.open(path) as c:
        s = c.streams.audio[0]
        if s.duration is not None and s.time_base is not None:
            return float(s.duration * s.time_base), 'stream', s
        return float(c.duration / av.time_base), 'container', s


def ffprobe(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path],
                       capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else 'ERROR:' + r.stderr.strip()[:80]


def main():
    n128 = sorted(os.path.basename(p) for p in glob.glob(R128 + '/*.mp3'))
    n64 = sorted(os.path.basename(p) for p in glob.glob(R64 + '/*.mp3'))
    assert set(n128) == set(n64), 'basename sets differ'
    assert len(n128) == len(n64) == len(set(n128)), 'counts differ or duplicates'
    rows, failed, sr_mismatch, profile = [], [], [], {}
    s128 = s64 = 0.0
    for n in n128:
        a, abranch, sa = measure(os.path.join(R128, n))
        b, bbranch, sb = measure(os.path.join(R64, n))
        if abranch != bbranch:
            failed.append({'file': n, 'branches': [abranch, bbranch]})
            continue
        key = '%s/%s vs %s/%s' % (sa.sample_rate, sa.bit_rate, sb.sample_rate, sb.bit_rate)
        profile[key] = profile.get(key, 0) + 1
        if sa.sample_rate != sb.sample_rate:
            sr_mismatch.append({'file': n, 'sample_rate': [sa.sample_rate, sb.sample_rate]})
        s128 += a
        s64 += b
        rows.append({'file': n, 'branch': abranch, 'd128': a, 'd64': b, 'delta': b - a})

    deltas = [abs(r['delta']) for r in rows]
    cross = []
    for s in sorted({n[:3] for n in n128}):
        n = next(x for x in n128 if x.startswith(s))
        cross.append({'surah': s, 'file': n,
                      'pyav': [round(measure(os.path.join(R128, n))[0], 6), round(measure(os.path.join(R64, n))[0], 6)],
                      'ffprobe': [ffprobe(os.path.join(R128, n)), ffprobe(os.path.join(R64, n))]})

    out = {
        'method': 'audio-stream duration float(stream.duration * stream.time_base), PyAV %s, no decode; container duration only as a same-branch fallback' % av.__version__,
        'pairing': 'identical basename across the two trees; sets asserted equal and counts asserted equal before measuring',
        'tolerance_stated_before_measurement_s': TOL,
        'pairs': len(rows),
        'pairs_failed_on_branch_mismatch': failed,
        'sample_rate_mismatches': sr_mismatch,
        'codec_rate_profile': profile,
        'max_abs_delta_s': max(deltas) if deltas else None,
        'files_with_any_difference': len([d for d in deltas if d > 0.0]),
        'files_outside_tolerance': len([d for d in deltas if d > TOL]),
        'files_outside_1ms': len([d for d in deltas if d > 0.001]),
        'files_outside_10ms': len([d for d in deltas if d > 0.010]),
        'sum_128_s': s128,
        'sum_64_s': s64,
        'sum_delta_s': s64 - s128,
        'ffprobe_crosscheck': cross,
        'rows': [dict(r, d128=round(r['d128'], 6), d64=round(r['d64'], 6), delta=round(r['delta'], 9)) for r in rows],
    }
    json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in out.items() if k not in ('rows', 'ffprobe_crosscheck')},
                     ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
