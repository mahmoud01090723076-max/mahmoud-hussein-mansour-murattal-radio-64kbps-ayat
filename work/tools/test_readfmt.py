#!/usr/bin/env python3
"""test_readfmt.py - feed every shape in the tree through the loader, and one shape that fits none.

Run after touching readfmt.py or any producer: python3 test_readfmt.py
"""
import json, os, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import readfmt

WORDS = [' بسم', ' الله', ' الرحمن', ' الرحيم']


def write(obj):
    f = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
    json.dump(obj, f, ensure_ascii=False)
    f.close()
    return f.name


def main():
    cases = [
        ('A list of word objects (slices)', [{'w': w, 's': i, 'e': i + 1} for i, w in enumerate(WORDS)]),
        ('B object with words (readstd, readfile)', {'file': '018000', 'instrument': 'x',
         'words': [{'w': w, 's': i, 'e': i + 1} for i, w in enumerate(WORDS)]}),
        ('C list of strings', list(WORDS)),
    ]
    bad = 0
    for label, obj in cases:
        p = write(obj)
        try:
            got = readfmt.load_words(p)
            ok = [g.strip() for g in got] == [w.strip() for w in WORDS]
            print('%-42s %s' % (label, 'ok' if ok else 'WRONG WORDS'))
            bad += 0 if ok else 1
        except SystemExit as e:
            print('%-42s REFUSED: %s' % (label, e))
            bad += 1
        finally:
            os.unlink(p)
    p = write({'file': '018000', 'nonsense': True})
    try:
        readfmt.load_words(p)
        print('%-42s NO ERROR - it should have refused' % 'dict with no words key')
        bad += 1
    except SystemExit as e:
        print('%-42s refused by name' % 'dict with no words key')
    finally:
        os.unlink(p)
    print('RESULT: %s' % ('FAIL' if bad else 'ok'))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
