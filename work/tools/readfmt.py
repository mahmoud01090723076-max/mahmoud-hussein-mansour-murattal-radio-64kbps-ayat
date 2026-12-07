#!/usr/bin/env python3
"""readfmt.py - one loader for every shape of read file in the tree, and a named error when none fits.

Three shapes exist, and a tool that understands only one of them tracebacks on the others. A
traceback is worse than a refusal here, because it gets worked around silently and the lane quietly
changes instrument:

  A. bare list of word objects      [{"w": "...", "s": 0.0, "e": 1.0}, ...]
     emitted by the slices' own producers into work/mainread/<ED>/
  B. object with a words key        {"file": ..., "instrument": ..., "words": [ ... ]}
     emitted by work/tools/readstd.py and work/tools/readfile.py
  C. bare list of strings           ["...", "...", ...]
     emitted by nothing now, but present in older hand-made files

load_words(path) returns the list of word strings, dropping tokens whose normalised form is empty.
Anything else raises ReadFormatError naming the path and the shape it found, so a caller fails with
a sentence instead of an AttributeError.
"""
import json


class ReadFormatError(SystemExit):
    pass


def shape_of(obj):
    if isinstance(obj, dict):
        if isinstance(obj.get('words'), list):
            return 'B: object with words'
        return 'dict without a words key (keys: %s)' % ', '.join(sorted(obj)[:6])
    if isinstance(obj, list):
        if not obj:
            return 'C: empty list'
        if isinstance(obj[0], dict):
            return 'A: list of word objects'
        if isinstance(obj[0], str):
            return 'C: list of strings'
        return 'list of %s' % type(obj[0]).__name__
    return type(obj).__name__


def load_words(path, norm=None):
    obj = json.load(open(path, encoding='utf-8'))
    shape = shape_of(obj)
    if shape.startswith('A'):
        ws = [x.get('w') or '' for x in obj]
    elif shape.startswith('B'):
        ws = [x.get('w') or '' if isinstance(x, dict) else str(x) for x in obj['words']]
    elif shape.startswith('C'):
        ws = [x for x in obj if isinstance(x, str)]
    else:
        raise ReadFormatError('%s: cannot read a word list from %s - expected a list of word '
                              'objects, an object with a words key, or a list of strings'
                              % (path, shape))
    ws = [w.strip() for w in ws]
    if norm is None:
        return [w for w in ws if w]
    return [w for w in ws if norm(w)]
