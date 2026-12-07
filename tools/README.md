# Instrument notes

Two properties of the tools that this build measured, written down so they are not re-learned the hard way. Both are about the difference between what an instrument reports and what the audio does.

## The first token is clamped, not jittered

faster-whisper ('small') pins the first token of a segment to the segment start. Six files re-read with `vad_filter=False` passed explicitly reported their first word starting at 0.00 s, while the audio in those same files has 0.62 to 0.88 s of leading silence before the first speech sample, measured on the envelope.

So the first token's time carries no information about where speech starts, and later tokens jitter by about 0.25 s. They identify which silence a token sits in, never where inside it.

**No boundary in any span table may come from a read's token times.** Every `start_s`, `dur_s` and `end_s` in `work/spans_*.json` comes from the envelope or from the cross-correlation.

## The cutter cuts the master at plan positions, not at word times

The cutter takes `[start, end]` in master seconds from a plan file and cuts the master there, with a 30 ms fade in and a 50 ms fade out inside each file. The transcript's role is to name which pause a boundary belongs in; it does not place the cut.

Measured consequence: across the 340 seams of surahs 018-020, the cut falls at a median of 50% of the measured pause, and 336 of the 340 fall within 35-65% of it. A cut placed from a word time could not land on the midpoint of a pause that consistently.

Four seams fall outside that band - 019028 (16%), 019043 (28%), 018018 (34%), 018086 (70%) - because the pause carries a breath or the quiet run is asymmetric. All four were checked on the envelope and both sides are clean: the previous file's last 100 ms and the next file's first 100 ms are silence (rms 0.0005 to 0.0051), and the reads end and begin on the reference's own words.

## The master duration gate

A master that decodes cleanly can still be a truncated transfer: `ffmpeg -c copy` returns 0, the file decodes, and every row cut from it measures correctly and agrees with itself. The only instrument that sees it is the catalogue duration. Check the decoded duration of every master against the catalogue at fetch time and refuse the master if it differs by more than 2 s; do not treat a byte size as the check, since truncated transfers were observed at 1399.0 s and at 1409.0 s on different parts.

## Slice tooling

The runner, the fetch gate, the table writer and the surplus screen that every slice of the Mansour build uses are in `work/tools/`, with their own README. Do not patch them in a slice: a bug is a message to main.
