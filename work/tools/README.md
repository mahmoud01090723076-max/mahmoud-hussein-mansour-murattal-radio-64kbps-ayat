

## The tree's reader: readfile.py, and no slice writes its own

tailwin.py, surplus.py and grade_wf.py all consume `work/mainread/<ED>/<file>.json` and nothing in the tree produced it, so each slice was writing its own producer. That is the wrong shape for a reason that is invisible at the time: two readers with the same instrument string and different decode paths produce numbers that then get subtracted from each other, and nobody can tell.

`work/tools/readfile.py` is now the producer. It writes `{"file","instrument","words":[{"w","s","e"}],"dur_s","sha1_12","source","pinned","read_at"}` to `work/mainread/<ED>/`, reads the delivered files from the repo's main branch at HEAD (or `--local DIR`), records the sha1 of the bytes it read, is resumable and honours `READ_BUDGET`. Measured here at 8 files in 22.7 s, about 2.8 s per delivered file. Rows a slice already produced stay valid because the format and the instrument are the same; from here every slice runs this one.

## Grading with a stale copy of the tools mislabels rows

S3 graded 017 with tools copied from f7b23e1, which is before the dagger-alef fix at 9583516. Its `norm()` deleted U+0670 as a diacritic, so a dagger-alef word compared one letter short. It opened no rows, because the lev<=1 class absorbs the difference, but it mislabelled them: 5 of 20 "imla'i ending (111)" on the last edge and 5 of "recogniser spelling, one letter" on the first edge are that artefact and not the reader. The tree's copies convert U+0670 to alef before stripping marks, so the fix is to re-grade the stored token lists with the tree's tools, which costs no read. Report both numbers, never one, when a class count could be the normaliser rather than the reader.

## Master rejections: one file for the build, with a resolved field

`work/master_rejections.json` is one array for the build, not one per part and not one per slice: the key is part plus refno plus attempt time, since a part is the same part whoever downloads it, and the catalogue is build-wide, so a part with no entry is visibly absent. Each entry carries part, refno, file, bytes, sha1_12, decoded_s, catalogue_s, why, mode, at, and then `resolved`: either the clearing attempt's decoded_s and at, or false while it stands. A record of a part's state, not a list of bad luck. Slices deliver entries to append, never a file to overwrite.
