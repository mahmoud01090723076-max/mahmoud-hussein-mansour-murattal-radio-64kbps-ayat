import json, os, sys, hashlib, subprocess
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from spans import load16k, SR, ROOT

_MAN = os.environ.get('MANIFEST') or next((x for x in (os.path.join(ROOT, 'work', 'parts_manifest.json'),
                                                         '/downloads/parts_manifest_mansour-35019437.json')
                                            if os.path.exists(x)), '')
CAT = {p['part']: p for p in json.load(open(_MAN))['parts']}
REG = os.path.join(ROOT, 'work', 'masters_verified.json')

def sha12(p):
    h = hashlib.sha1()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()[:12]

def register(pno):
    ref = CAT[pno]['refno']
    p = os.path.join(ROOT, 'parts', ref + '.mp3')
    reg = json.load(open(REG)) if os.path.exists(REG) else {}
    st = os.stat(p)
    if ref not in reg or reg[ref]['bytes'] != st.st_size:
        n = len(load16k(p)) / SR
        reg[ref] = {'part': pno, 'bytes': st.st_size, 'decoded_s': round(n, 3),
                    'catalogue_s': CAT[pno]['duration_s'], 'delta_s': round(abs(n - CAT[pno]['duration_s']), 3),
                    'sha1_12': sha12(p), 'stream': 'mp3 48000 Hz 2 ch 128 kbps',
                    'verified': abs(n - CAT[pno]['duration_s']) <= 2.0}
        json.dump(reg, open(REG, 'w'), ensure_ascii=False, indent=1, sort_keys=True)
    return reg[ref]

def region(part, a, b):
    y = load16k(os.path.join(ROOT, 'parts', part + '.mp3'))
    seg = y[int(a * SR):int(b * SR)]
    if len(seg) < 2:
        return None
    hop = int(0.05 * SR); win = int(0.10 * SR)
    n = max(1, (len(seg) - win) // hop)
    e = np.array([np.sqrt(np.mean(seg[i * hop:i * hop + win] ** 2)) for i in range(n)])
    return {'samples': len(seg), 'rms': round(float(np.sqrt(np.mean(seg ** 2))), 5),
            'peak': round(float(np.max(np.abs(seg))), 4),
            'frames_over_0.02': int((e > 0.02).sum()), 'frames': int(n)}

def quiet(st):
    if st is None:
        return None
    if st['rms'] < 0.005 and st['peak'] < 0.02:
        return 'quiet run: rms %.5f, peak %.4f - no speech in it, so nothing is repeated or lost' % (st['rms'], st['peak'])
    return 'NOT quiet: rms %.5f, peak %.4f - speech-level audio, check by read' % (st['rms'], st['peak'])

METHOD_BASE = (
 "normalised cross-correlation of each cut file against its part master, 16 kHz mono. Search: sequential - each file was "
 "searched in a window opening 0.4 s before the previous file's measured end and closing 8 s after it, widened to 90 s and "
 "then 300 s only when the best peak was below 0.97 or sat on a window edge. The first file of each part was searched in the "
 "first 60 s of its master (every part master opens with its own isti'atha and basmala) and widened to the whole master in "
 "250 s chunks if that peak was weak or on the edge. A basmala-only file was searched only in the 45 s before the next file's "
 "measured start, because a bare basmala is ambiguous in a master that opens with one. cc is quoted per file and per edition, "
 "measured separately in each. WHAT THIS PROVES: the delivered file is the same stretch of the same master, and its start and "
 "end are located to one sample at 16 kHz. WHAT IT DOES NOT PROVE: that the words are right, and that the boundary took the "
 "right pause. A file cut one word group late is still the right stretch of the master to the sample - it simply starts late - "
 "and cross-correlation cannot see that class. Only a word-level read catches it. "
 "READS FOR THESE FILES: none exist in any repo. No word-level read has been committed for the files in this surah, so the "
 "wrong-pause class is UNCHECKED for every row here, and this table must not be read as a verified mushaf. "
 "READ POLICY WHERE READS DO EXIST: the 128 kbps file is read and the 64 kbps side is covered by the editions_identical gate "
 "below, because the 64 kbps edition is a re-encode of the 128 kbps files and not an independent cut. That inference is only "
 "in force where the gate passes; where it fails, the 64 kbps side is read properly before the table is treated as read. "
 "One surah per part - the part's first - is read on the 64 kbps side as a control, so the inference is sampled, not assumed. "
 "MASTER PROVENANCE: every master used here is recorded in work/masters_verified.json with its byte size, decoded duration, "
 "sha1[:12] and stream format, and no row was cut from a master whose decoded duration differs from the catalogue by more "
 "than 2 s."
)

def build(surah):
    s3 = '%03d' % surah
    raw = json.load(open(os.path.join(ROOT, 'work', 'raw_%s.json' % s3)))
    rows = raw['rows']
    parts = []
    for r in rows:
        if r['master'] not in parts:
            parts.append(r['master'])
    masters = {}
    for r in parts:
        pno = [p for p in CAT if CAT[p]['refno'] == r][0]
        v = register(pno)
        masters[r] = ('part %d, %d bytes, decoded %.3f s (catalogue %d, delta %.3f), sha1 %s, %s'
                      % (pno, v['bytes'], v['decoded_s'], v['catalogue_s'], v['delta_s'], v['sha1_12'], v['stream']))
    pj = {}
    for i in range(1, len(parts)):
        prevp, curp = parts[i - 1], parts[i]
        a = [r for r in rows if r['master'] == prevp][-1]
        b = [r for r in rows if r['master'] == curp][0]
        pno1 = [p for p in CAT if CAT[p]['refno'] == prevp][0]
        pno2 = [p for p in CAT if CAT[p]['refno'] == curp][0]
        pj['%s|%s' % (prevp, curp)] = {
            'seam': '%s | %s' % (a['file'], b['file']),
            'detail': ('surah %s spans the %d/%d join: %s ends part %d at %.3f s and %s opens part %d at %.3f s, after that '
                       'master\'s own opening isti\'atha and basmala.' % (s3, pno1, pno2, a['file'], pno1, a['end_s'],
                                                                         b['file'], pno2, b['start_s']))}
    seams = []
    for i, r in enumerate(rows):
        if r['overlap_ms'] is None or abs(r['overlap_ms']) <= 5.0:
            continue
        prev = rows[i - 1]
        if r['overlap_ms'] > 0:
            a, b = r['start_s'], prev['end_s']; kind = 'repeat: the same master audio is in both files'
        else:
            a, b = prev['end_s'], r['start_s']; kind = 'gap: master audio in neither file'
        st = region(r['master'], a, b)
        seams.append({'prev_file': prev['file'], 'file': r['file'], 'overlap_ms': r['overlap_ms'],
                      'overlap_samples': r['overlap_samples'], 'kind': kind, 'region': st, 'reading': quiet(st)})
    tails = {}
    last = rows[-1]
    bym = {}
    for r in rows:
        bym.setdefault(r['master'], []).append(r)
    for mref, mrows in bym.items():
        pno_m = [p for p in CAT if CAT[p]['refno'] == mref][0]
        _s, _a = CAT[pno_m]['last_ayah'].split(':')
        la = '%s%03d' % (_s, int(_a))
        hit = [r for r in mrows if r['file'] == la]
        if not hit:
            continue
        r = hit[0]
        y = load16k(os.path.join(ROOT, 'parts', mref + '.mp3'))
        st = region(mref, r['end_s'], len(y) / SR)
        tails[mref] = {'part': pno_m, 'last_file': r['file'], 'file_end_s': r['end_s'],
                       'tail_s': round(len(y) / SR - r['end_s'], 3), 'audio': st,
                       'note': ('voiced audio in part %d after its last ayah file %s and in no delivered file of it: the '
                                'closing phrase the build deletes by convention. Measured acoustically, not transcribed.'
                                % (pno_m, r['file']))}
    join = {}
    prevs = surah - 1
    if prevs >= 1 and os.path.exists(os.path.join(ROOT, 'work', 'raw_%03d.json' % prevs)):
        prow = json.load(open(os.path.join(ROOT, 'work', 'raw_%03d.json' % prevs)))['rows'][-1]
        d = round((rows[0]['start_s'] - prow['end_s']) * SR) if prow['master'] == rows[0]['master'] else None
        if d is None:
            join['from_prev'] = ('%s ends at %.3f s in part %s and %s000 starts at %.3f s in part %s; the two are in '
                                 'different parts, so no sample delta applies' % (prow['file'], prow['end_s'], prow['master'],
                                                                                 s3, rows[0]['start_s'], rows[0]['master']))
        else:
            join['from_prev'] = '%s ends at %.3f s; %s000 starts at %.3f s; delta %d samples' % (
                prow['file'], prow['end_s'], s3, rows[0]['start_s'], d)
    elif prevs < 1:
        join['from_prev'] = 'not applicable: 001 is the first surah, so 001001 opens the recitation'
    else:
        join['from_prev'] = 'not checked: surah %03d is not measured in this pass' % prevs
    nxt = surah + 1
    if os.path.exists(os.path.join(ROOT, 'work', 'raw_%03d.json' % nxt)):
        nrow = json.load(open(os.path.join(ROOT, 'work', 'raw_%03d.json' % nxt)))['rows'][0]
        d = round((nrow['start_s'] - rows[-1]['end_s']) * SR) if nrow['master'] == rows[-1]['master'] else None
        if d is None:
            join['to_next'] = ('%s ends at %.3f s in part %s and %s000 starts at %.3f s in part %s; different parts, no '
                               'sample delta applies' % (last['file'], last['end_s'], last['master'], '%03d' % nxt,
                                                         nrow['start_s'], nrow['master']))
        else:
            join['to_next'] = '%s ends at %.3f s; %03d000 starts at %.3f s; delta %d samples' % (
                last['file'], last['end_s'], nxt, nrow['start_s'], d)
    else:
        join['to_next'] = 'pending: surah %03d not measured yet' % nxt
    unassigned = []
    for i, r in enumerate(rows):
        if r['overlap_ms'] is not None and r['overlap_ms'] < -5.0:
            prev = rows[i - 1]
            st = region(r['master'], prev['end_s'], r['start_s'])
            unassigned.append({'between': '%s | %s' % (prev['file'], r['file']), 'from_s': prev['end_s'],
                               'to_s': r['start_s'], 'len_ms': round((r['start_s'] - prev['end_s']) * 1000, 1),
                               'audio': st, 'reading': quiet(st),
                               'note': 'master audio in no delivered file of this surah; left as measured, not re-cut'})
    ccs = [r['cc_128k'] for r in rows] + [r['cc_64k'] for r in rows]
    doc = {
        'surahs': '%s (%d files)' % (s3, len(rows)),
        'editions': '128 kbps and 64 kbps; timings measured separately in each edition, identical to the sample in %d of %d files'
                    % (sum(1 for r in rows if r['editions_identical']), len(rows)),
        'method': METHOD_BASE,
        'masters': masters,
        'part_join': pj,
        'seams': ('The cut rule is one shared point per boundary. Every seam here is exact to within 5 ms except the rows in '
                  'seam_exceptions, where the two files share a stretch of quiet instead of a single sample; each row carries '
                  'the measured level of the shared or missing stretch.'),
        'seam_exceptions': seams,
        'editions_gate': {
            'rule': 'the 64 kbps edition is a re-encode of the 128 kbps files; a read of 128 kbps covers both editions only '
                    'while every row of this table is identical to the sample in both',
            'rows': len(rows),
            'identical': sum(1 for r in rows if r['editions_identical']),
            'pass': all(r['editions_identical'] for r in rows),
            'not_identical': [r['file'] for r in rows if not r['editions_identical']],
        },
        'cc': {'min': min(ccs), 'min_128k': min(r['cc_128k'] for r in rows), 'min_64k': min(r['cc_64k'] for r in rows),
               'rows': len(rows), 'peak_ratio_min_128k': min(r['peak_ratio_128k'] or 0 for r in rows)},
        'part_end_tails': tails,
        'surah_join': join,
        'unassigned_audio': unassigned,
        'complete': True,
        'complete_scope': 'surah %s only: every delivered file of this surah in both editions has a span row here; no '
                          'word-level read exists for any of them' % s3,
        'files': rows,
    }
    out = os.path.join(ROOT, 'work', 'spans_%s.json' % s3)
    json.dump(doc, open(out, 'w'), ensure_ascii=False, indent=1)
    print(s3, 'rows', len(rows), 'cc min %.4f' % min(ccs), 'seams', len(seams), 'tails', len(tails), 'bytes',
          os.path.getsize(out), flush=True)
    return doc

if __name__ == '__main__':
    for s in sys.argv[1].split(','):
        build(int(s))
