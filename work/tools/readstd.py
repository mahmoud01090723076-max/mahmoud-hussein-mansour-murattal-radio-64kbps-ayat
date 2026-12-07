"""readstd.py SURAH [--budget SECONDS]

The fleet-standard whole-file read. Instrument, recorded on every output file:

  faster-whisper 1.2.1, model small, int8, CPU, language ar, beam 1, word_timestamps on,
  vad_filter off passed explicitly, no_speech_threshold and log_prob_threshold at their defaults,
  unpadded, one whole-file read per delivered file.

Resumable: a file already read into work/mainread_std/<ED>/ is never read again, so the runner can
be called repeatedly with a time budget. Output per file is the word list [{"w","s","e"}, ...],
the same shape as work/mainread/<ED>/.
"""
import json, os, sys, time

ROOT = os.environ.get('SPANROOT', '/tmp/w13')
ED = os.environ.get('ED', '128')
OUT = os.path.join(ROOT, 'work', 'mainread_std', ED)
INSTRUMENT = ("faster-whisper 1.2.1, model small, int8, CPU, language ar, beam 1, word_timestamps on, condition_on_previous_text off passed explicitly, vad_filter off passed explicitly, no_speech_threshold and log_prob_threshold at their defaults, unpadded, one whole-file read per delivered file")


def main():
    surah = sys.argv[1].zfill(3)
    budget = float(os.environ.get('READ_BUDGET', '100'))
    os.makedirs(OUT, exist_ok=True)
    src = os.path.join(ROOT, 'main441', ED)
    names = sorted(f[:-4] for f in os.listdir(src) if f.startswith(surah) and f.endswith('.mp3'))
    todo = [n for n in names if not os.path.exists(os.path.join(OUT, n + '.json'))]
    print('surah %s: %d files, %d already read, %d to go' % (surah, len(names), len(names) - len(todo), len(todo)), flush=True)
    if not todo:
        return
    from faster_whisper import WhisperModel
    m = WhisperModel('small', device='cpu', compute_type='int8', cpu_threads=1)
    t0 = time.time()
    done = 0
    for n in todo:
        if time.time() - t0 > budget:
            break
        segs, _ = m.transcribe(os.path.join(src, n + '.mp3'), language='ar', beam_size=1,
                               condition_on_previous_text=False, word_timestamps=True, vad_filter=False)
        words = [{'w': w.word, 's': round(w.start, 2), 'e': round(w.end, 2)}
                 for s in segs for w in (s.words or [])]
        json.dump({'file': n, 'instrument': INSTRUMENT, 'words': words},
                  open(os.path.join(OUT, n + '.json'), 'w'), ensure_ascii=False)
        done += 1
    left = len([n for n in names if not os.path.exists(os.path.join(OUT, n + '.json'))])
    print('%s read %d this call in %.1f s, %d left' % (surah, done, time.time() - t0, left), flush=True)


if __name__ == '__main__':
    main()
