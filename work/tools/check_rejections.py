#!/usr/bin/env python3
"""check_rejections.py - is the master-rejection record checkable against the catalogue?

    python3 check_rejections.py [--manifest PATH] [--rejections PATH]

The catalogue is work/parts_manifest.json (59 parts, each with part, refno, duration_s). The record
is work/master_rejections.json, one array for the build, keyed by part plus refno plus attempt time.

What this prints, and why each line matters:
  - parts in the catalogue and entries in the record, so a part with no entry is visibly a part that
    came down right first time rather than a part nobody looked at;
  - entries whose refno is not in the catalogue, which are either a typo or a part from another build;
  - entries still unresolved, which are parts that failed and were never refetched;
  - entries resolved, with the clearing duration and how far it sits from the catalogue.

Exit status is non-zero when an entry is unresolved or its refno is unknown, so a slice can run this
before handing a table over and a committer can run it before accepting one.
"""
import json, os, sys

ROOT = os.environ.get('SPANROOT', os.getcwd())


def load(path, default):
    if not os.path.exists(path):
        return default
    return json.load(open(path, encoding='utf-8'))


def main():
    man_p = os.path.join(ROOT, 'work', 'parts_manifest.json')
    rej_p = os.path.join(ROOT, 'work', 'master_rejections.json')
    man = load(man_p, {})
    parts = man.get('parts', man if isinstance(man, list) else [])
    by_ref = {p.get('refno'): p for p in parts}
    by_part = {p.get('part'): p for p in parts}
    rej = load(rej_p, [])
    bad = 0
    print('catalogue: %d parts from %s' % (len(parts), man_p))
    print('record:    %d entries from %s' % (len(rej), rej_p))
    seen_parts = set()
    for e in sorted(rej, key=lambda x: x.get('part') or 0):
        part, ref = e.get('part'), e.get('refno')
        seen_parts.add(part)
        p = by_ref.get(ref) or by_part.get(part)
        if not p:
            print('  UNKNOWN part %s refno %s: not in the catalogue' % (part, ref))
            bad += 1
            continue
        cat = e.get('catalogue_s', p.get('duration_s'))
        res = e.get('resolved')
        if not res:
            print('  UNRESOLVED part %s: decoded %s s against catalogue %s s - still standing'
                  % (part, e.get('decoded_s'), cat))
            bad += 1
        else:
            d = res.get('decoded_s') if isinstance(res, dict) else None
            delta = ('%.3f s from the catalogue' % (d - cat)) if d else 'clearing duration not recorded'
            print('  resolved part %s: failed at %s s, cleared (%s)' % (part, e.get('decoded_s'), delta))
    checked = set((man.get('verification') or {}).get('masters_checked_by_span_table_and_duration', {}).get('parts') or [])
    missing = sorted(p.get('part') for p in parts if p.get('part') not in seen_parts)
    gated = [m for m in missing if m in checked]
    never = [m for m in missing if m not in checked]
    print('parts with no entry: %d' % len(missing))
    print('  duration-checked per the manifest, came down right: %d %s' % (len(gated), gated))
    print('  never checked by this build (no entry and not in the manifest verification): %d %s'
          % (len(never), never))
    gates_p = os.path.join(ROOT, 'work', 'master_gates.json')
    gates = load(gates_p, [])
    gated = {g.get('part') for g in gates}
    neither = sorted(p.get('part') for p in parts
                     if p.get('part') not in seen_parts and p.get('part') not in gated)
    print('gates recorded (master_gates.json): %d parts' % len(gated))
    if gates:
        worst = max((abs(g['delta_s']) for g in gates if g.get('delta_s') is not None), default=0)
        print('  largest |decoded - catalogue| across recorded gates: %.3f s' % worst)
    print('parts with neither a gate nor a rejection recorded: %d %s' % (len(neither), neither))
    print('RESULT: %s' % ('FAIL - %d problem(s)' % bad if bad else 'ok'))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
