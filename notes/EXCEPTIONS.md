# Exceptions and measured findings

Numbers here were measured on the live trees at the shas named. They are records, not to-do items.

## Loudness, left as broadcast (owner's decision, 2026-12-06)

Tree: 128k `8c0f8b70a383737a022eb5c77f3b4d71c110256f`, 64k `b35297e8b4396becba1b5e7cef02623662ad57a0`.

- The build is even at part level: 59 parts inside a 0.8 dB band, median of surah medians -19.50 LUFS in both editions, editions agree within 0.4 dB on every surah.
- Surah 083 (37 files), 093 (12 files) and 094 (9 files) sit about 7 dB below the rest of the build.
- Surah 001 sits about 3 dB below part 1; surah 085 about 1.5 dB.
- Cause is the broadcast source level, not the cut: whole audio, correct boundaries, no re-cut applies.
- The owner chose to keep the source levels. No gain has been applied and none should be. Do not "fix" these files.

Caveat on the measurement: integrated loudness only; true peak was not re-measured on the changed files.

## Cut placement: the envelope, never the aligner

The reason every boundary in this build is the midpoint of a measured quiet run rather than an aligner's word time, in one example from this build:

At the join between 001006 and 001007 in surah 001, the aligner placed 001007's first word at 33.93 s, 0.7 s after 001006's last word ended. The measured envelope of the master had a quiet run at 34.02-35.30 s, so the aligner's onset was more than half a second early and sat inside speech. The cut was placed at 34.660 s, the midpoint of that run, and the whole-file reads confirm it: 001006 ends on المستقيم and 001007 opens on صراط.

Any later change that moves a boundary onto an aligner's word time is a regression.
