# Slice tooling

Every slice runs these and nothing else. Do not modify a file in this directory: if a tool is wrong, report it to main and it gets fixed once, for everyone.

| file | what it does |
|---|---|
| `fetch_gated.py` | download a part master and refuse it unless it decodes to its catalogue duration |
| `spans2.py` | resumable per-file runner: fetch, gate, correlate, checkpoint |
| `write_surah.py` | assemble one surah's table from the checkpoints |
| `surplus.py` | the surplus-token screen, run after the reads |
| `spans.py` | correlation primitives imported by the two above |
| `quran-uthmani.txt` | the reference text, `surah\|ayah\|text`, one ayah per line |

Paths come from the tree, not from a fixed sandbox: `SPANROOT` (default `/tmp/w13`) is the root holding `parts/`, `work/`, `main441/`; `MANIFEST` overrides `work/parts_manifest.json`. Needs `numpy`, `scipy`, `ffmpeg`, and `faster-whisper` for the reads.

## The fetch gate

A part master must decode to within 2 s of its catalogue duration before any row is cut from it:

    python3 work/tools/fetch_gated.py --manifest work/parts_manifest.json --out parts/

On a mismatch it re-downloads, three times, then refuses the part and records it in `work/master_rejections.json`. A truncated transfer decodes cleanly and `ffmpeg -c copy` exits 0 on it, so neither the exit status nor the byte size is evidence of a whole part. A byte-size check or a list of known-bad durations passes a truncated master: six parts were refused in one night at sizes from 3.6 MB to 22.4 MB and cut points from 224 s to 1399 s. The cut lands where the transfer stopped, not at a fixed limit.

A truncated transfer is a prefix of the real recording, so rows measured before the cut point were measured against genuine audio. The damage is a part that ends early and silently, which shows as missing files at its tail: look at the part's tail, not at its rows.

## The per-file runner

    SPANROOT=$PWD python3 work/tools/spans2.py 006

One surah per call, lowest first. It writes a checkpoint line per file to `work/spans2/part_<refno>_<edition>.jsonl`, so an interrupted run resumes where it stopped and never re-measures a file it already has. Cross-correlation against the part master, 16 kHz mono, sequential search window opening 0.4 s before the previous file's measured end.

## The table

    SPANROOT=$PWD python3 work/tools/write_surah.py 006

Writes `work/spans_006.json`: one row per delivered file, both editions' `cc` measured separately, the `editions_gate` block, the seams with their measured regions, the `part_end_tails` block, and the `surah_join` block. Read the method line it writes; it states what the cross-correlation proves (the delivered file is the same stretch of the same master, start and end located to one sample) and what it does not (that the words are right, or that the boundary took the right pause).

`part_end_tails` covers every part end inside the surah, not only one that falls on its last file: the closing phrase is deleted by the build after the last ayah of every part, so the master's tail after that file is voiced audio and in no delivered file. Measured here, 4.0 to 4.6 s.

`surah_join` states the sample delta at both ends where both sides are measured. It is the cheapest proof of no gap and no overlap between surahs, so state it per surah.

## The surplus screen

    SPANROOT=$PWD python3 work/tools/surplus.py 006 128 --write

Reads the whole-file transcript in `work/mainread/128/<file>.json` and the reference text, then adds to each row:

- `surplus_count` / `surplus_tokens`: words heard after the ayah's last word. A file cut late carries them; a clean file has none.
- `reached_last_word`: false means the read never got to the ayah's last word, which with `silence_after_speech_s` is the early-cut signature.
- `last_speech_end_s`, `silence_after_speech_s`.

This screen flags candidates, it does not pass or fail a file. A garbled or truncated last token is what a correctly cut file also produces, because the last word is heard with no following context; that is why the last token is never graded by itself. A candidate is settled on the envelope: is there speech in the file after the ayah's last word, or silence to the last sample.

The reads must exist first: one whole-file read per delivered file, 128 kbps only, output `work/mainread/128/<file>.json` as a list of `{"w", "s", "e"}`.

## The reference file, and its hash

The reference for Mansour is `work/tools/quran-uthmani.txt`: 1,370,878 bytes, 6,264 lines (6,236 ayahs plus the basmalas), 77,881 words, 9,414 of them carrying a dagger alef, 9,838 occurrences.

    sha256   bf4f57b968d03f4131c070b1e285da9be0e0a108a21c910e872801ca273312c8

Check that hash at clone time, before a single row is graded. It is not `tools/text_tokens.json` and not any copy of it: three workers in the other build graded against a contaminated reference inherited from a working tree, and every rate they computed is void. A reference file is an instrument, and an instrument without a hash is a rumour.

The dagger alef U+0670 is a LETTER, not a mark. `mktext.py --dagger-alif` converts it to a plain alef, and so does every normaliser in this directory (they convert before stripping marks). A normaliser that strips it compares the heard word against a word the reference does not spell, and manufactures mismatches of its own: in the other build that bug alone accounted for two thirds of a block's failures.

Which screen output predates the fix, so nobody quotes it as a measurement:

- `work/surplus_018.json`, `surplus_019.json`, `surplus_020.json` and `work/certified_018_019_020.json`: computed with the old normaliser that stripped the dagger alef, and with the pre-standard read (`work/mainread/`). Superseded.
- `work/surplus_018_std.json`, `surplus_019_std.json`, `surplus_020_std.json` and `work/rule122_mainread_std.json`: computed with the fix, on the fleet-standard read (`work/mainread_std/`). These are the numbers to quote.

## Re-validating a master that was already downloaded

Yes: run the gate over the part again and it re-validates the file on disk before it downloads anything. If the file fails, the rejection is recorded with `mode: on-disk`, the file is removed, and the fetch proceeds through the three paths. So a slice that staged masters before the reconnect fix does not need to invent anything: point `fetch_gated.py` at the same `--out` directory and the existing files are checked, refused if short, and replaced.

    python3 work/tools/fetch_gated.py --manifest work/parts_manifest.json --out parts/

A master that passes is left alone; a master that fails leaves a row in `master_rejections.json` naming the part, the refno, the file, the byte size, the decoded duration, the catalogue duration and the mode that produced it.

## Two instrument properties, both paid for tonight

**A traceback reading as "the master is gone" is exactly the wrong signal to give eleven workers.** A partially written part file makes the decode raise, and before this fix the run died with a traceback instead of counting the attempt as failed. `fetch_gated.py` now returns a decode failure as a failed attempt with the reason in the rejection record, and moves to the next download path. If a fetch dies with a traceback anyway, re-run it; do not conclude the master is unavailable and do not hand-roll a fetcher.

**The basmala strip has its own fold.** The reference writes الرحمن with a superscript alef, so the converting fold reads الرحمان and a four-token comparison against بسم الله الرحمن الرحيم stops matching, which makes every surah-opening file grade one edge wrong (010001 looks like it opens on ألف instead of بسم). The comparison therefore uses `norm_nodag()`, which drops the dagger alef entirely instead of converting it, and only that comparison uses it. Same family as the dagger-alef bug one level down: a comparison that is right about the rule and wrong about the bytes.

**شكرا لكم in a tail is a silence hallucination, not audio.** Whisper Arabic invents the phrase in silence. It appeared once in 346 certified files (018110), where the real speech ends at 12.7 s, the file runs to 30.672 s, and the phrase sits at 30.00-30.64 s with the ayah's last word missing from the read altogether. Record it as a silence hallucination; check any instance against where the real speech ends before treating it as a surplus word.

## A tell that is not a fault: a long token inside the ayah

A token longer than 3 s with both edges correct and both neighbours correct is a recogniser artefact, not a cut fault: it happens when two words are fused into one token, and the audio is continuous. Record it and do not open it. In 001-002's 225 rows, 42 carry such a token, the longest 002097 وهدى at 10.44 s and 002022 ماء at 10.72 s, and every one of them sits inside the ayah, none at an edge. The rule opens a row only when the long token is AT an edge, because there it can hide a missing or duplicated word.

## شكرا لكم at a tail: silence proves a hallucination, real audio does not prove a cut

The phrase is a Whisper artefact, and silence under it does prove a hallucination. The reverse does not hold: **real audio under the phrase does not prove a cut.** Two conditions decide a tail surplus, not one, and neither of them is the phrase's position.

1. **A tail-window read from the start of the suspect audio decides whose words they are.** If the window renders the ayah's own last word, the surplus is the reader, not the reciter. On 004090 the phrase occupies 58.90-60.09 s at peak -24.2 dB with 105 of 193 frames voiced, and that audio is the ayah's own last word سبيلا drawn out, which the whole-file pass split into سبيل plus شكرا لكم; a window from 57.0 s renders كم عليهم سبيل and one from 59.0 s renders بيلة, both the end of سبيلا, neither belonging to the next ayah.
2. **The envelope decides whether anything is there at all.** On 004091 the surplus opened on ستجدون, which is 004092's first word - a textbook late cut by shape - but the envelope put the words at 49.240-49.340 with zero duration, 0 of 27 frames voiced, peak -70.8 dB, and a window from 49.0 returned nothing. 4:91 and 4:92 simply both open on ستجدون. A one-condition rule cannot tell that coincidence from a fault.

So **no surplus at a tail authorises a re-cut on its own.** The envelope decides whether anything is there and the tail-window read decides whose words they are. Neither of those is re-cut authority either: the only authority is a word missing from a file that turns up at the head of the next one, allowing that head to be a recognised split or fusion of its own reference word, and Main approves those himself.

Worked clearance, 018110: شكرا at 30.00 s and لكم at 30.64 s with the file running to 30.672 s, real speech ending at 12.7 s on واحد, and the ayah's last word أحدا absent from the whole-file read. That is the silence case, so it is a hallucination, and the row is cleared because a window over 12.4 s to the end recovered the entire missing half and ended on أحد at 28.78-29.56 s with speech to 30.01 s in the envelope. A row whose window does not recover the ayah's last word goes to the seam test, not to a class.

## Head-edge failures: two shapes, each confirmed twice

Neither shape is a cut, and neither should be opened as one.
- two words fused into a single token: 003111 ليضركم for لن يضروكم, and 003117 مسلما for مثل ما;
- one word whose ending the reader re-rendered: 004002 واتل for واتوا, and 004074 فالنقات for فليقاتل.

Both shapes leave the last edge exact. They are the reader.

## A pass on these rows is not evidence of a clean cut

In the 003-004 pass, 7 of 294 rows are not distinguishable from the next ayah by the edge test, and 3 of those only through a next-ayah edge word of three letters or fewer: 003098 (قل), 003144 (وما), 004092 (ومن). The full list is 003001, 003098, 003144, 003145, 004011, 004037, 004092. Subtract them before quoting any coverage number taken from that table.

## A tail surplus is settled by a second reader, not by argument

004090 is the clean instance: a whole-file read with both edges exact, 36 of 36, no surplus, last token سبيلا, and one 7.06 s token at the tail - the drawn-out سبيلا - matching the envelope of 58.90-60.09 s at -24.2 dB voiced. So the شكرا لكم there is one reader's split of the tail, and a second reader on the same audio did not produce it. When a tail looks wrong, the cheapest answer is another reader on the same audio, and the window is what says whose words they are.

## The reference behind a table is part of the table

The 003-004 edge table was graded on `tools/text_tokens.json`, sha256 8a864b98 (built with --dagger-alif), while the certified sample and the 001-002 reads were graded on `quran-uthmani.txt`, sha256 bf4f57b9. Both fold the dagger alef correctly, so both are valid instruments, but a row graded on one is not comparable by count with a row graded on the other: re-score its stored token list instead.

## The tree's reader: readfile.py, and no slice writes its own

tailwin.py, surplus.py and grade_wf.py all consume `work/mainread/<ED>/<file>.json` and nothing in the tree produced it, so each slice was writing its own producer. That is the wrong shape for a reason that is invisible at the time: two readers with the same instrument string and different decode paths produce numbers that then get subtracted from each other, and nobody can tell.

`work/tools/readfile.py` is now the producer. It writes `{"file","instrument","words":[{"w","s","e"}],"dur_s","sha1_12","source","pinned","read_at"}` to `work/mainread/<ED>/`, reads the delivered files from the repo's main branch at HEAD (or `--local DIR`), records the sha1 of the bytes it read, is resumable and honours `READ_BUDGET`. Measured here at 8 files in 22.7 s, about 2.8 s per delivered file. Rows a slice already produced stay valid because the format and the instrument are the same; from here every slice runs this one.

## Grading with a stale copy of the tools mislabels rows

S3 graded 017 with tools copied from f7b23e1, which is before the dagger-alef fix at 9583516. Its `norm()` deleted U+0670 as a diacritic, so a dagger-alef word compared one letter short. It opened no rows, because the lev<=1 class absorbs the difference, but it mislabelled them: 5 of 20 "imla'i ending (111)" on the last edge and 5 of "recogniser spelling, one letter" on the first edge are that artefact and not the reader. The tree's copies convert U+0670 to alef before stripping marks, so the fix is to re-grade the stored token lists with the tree's tools, which costs no read. Report both numbers, never one, when a class count could be the normaliser rather than the reader.

## Master rejections: one file for the build, with a resolved field

`work/master_rejections.json` is one array for the build, not one per part and not one per slice: the key is part plus refno plus attempt time, since a part is the same part whoever downloads it, and the catalogue is build-wide, so a part with no entry is visibly absent. Each entry carries part, refno, file, bytes, sha1_12, decoded_s, catalogue_s, why, mode, at, and then `resolved`: either the clearing attempt's decoded_s and at, or false while it stands. A record of a part's state, not a list of bad luck. Slices deliver entries to append, never a file to overwrite.

## Changes that are shown not to have altered what they did not intend to alter

Two claims of this species belong together here, because both are the same shape: a change is safe when it is shown not to have changed what it did not set out to change, not when it looks safe.

**A cutter change.** `work/inertness_p68.json` on branch `p61-meta` (pushed, verified with `ls-remote`, not yet on main) carries the proof for part 68: master 11483208, catalogue 1688.0 s, decoded 1688.413 s, gated before either run, 286 blocks read once into a cache, then the part cut twice in `--dry` from that same cache with the old cutter at `8cf1ef0:tools/cut_part.py` and the committed one. Both produced 269 span rows; the diff over file name, start_s, end_s and plan_span is zero; the tables differ only in the three keys the new code adds at the top, `clearance_source`, `clearances_applied` and `coverage_cleared`, all empty with no flags. The method - same cache, two cutters, `--dry`, row-field diff - is what any future change to the cutter has to reproduce before it lands.

### Appending to a document: read it into a variable first

A one-line append written as `open(p,'w').write(open(p).read() + text)` truncates the file when the write handle is opened, before the read in the same expression runs. The read returns nothing, the write succeeds, and the file is left holding only the new section. This cost the README here 40 kB of content twice in one night, silently, because nothing about the call fails.

Read into a variable, then open for write:

    s = open(p, encoding='utf-8').read()
    open(p, 'w', encoding='utf-8').write(s.rstrip('\n') + '\n' + new_section)

And when a document is the deliverable, check its size against the previous commit before pushing it: `git diff --stat HEAD~1 -- README.md` showing 1 insertion and 3,000 deletions is the mistake announcing itself.

## Rule 155: a synonym substitution is its own class

S5's row in 035043: the read's last token is تبديلة where 35:43 ends تحويلا. Both words mean change. This is not a phonetic garble, it is a semantic substitution - the recogniser heard enough of the shape to land on a word that means the same thing in the same place.

It is its own class, distinct from a garble, because a garble announces itself and a synonym does not: it produces a row that looks like a word, sits in a plausible position, carries the right meaning, and is not the ayah. Every screen we have will pass it. The resolution is a window and only a window: the window decides whether the file carries the right word and the read substituted, or the file carries a word the ayah does not have. A synonym mismatch is never closed by a rung of the ladder, never closed by a count, and never re-cut on a lane's judgement.

Two consequences belong in the same place. The ladder is sound against it - a synonym fails the skeleton rung because the skeleton differs, so the ladder flags it rather than hiding it, and rule 155 is not a hole in rule 154. And the class is invisible to every duration and count screen, so the only way it is ever found is a human or a window reading the differing token and noticing that the meaning fits. The count of synonym mismatches across the corpus is therefore a number we do not have and cannot get cheaply, and this record says so rather than implying the reads have covered it.

## A lane without push credentials is a working arrangement, not a gap

S5 cannot push: its credentials are blocked, so its slice arrives as local commits and files that are applied here, with a local hash per surah. That is how this lane delivers, and the record says so, so that a later reader does not find a slice apparently missing from main and conclude it was never done.

## One list, one file: the sampler's exclusions

`muqattaat.json` holds the 29 openings that rule 113 excludes, and `grade_wf.py`, `rule122.py` and `sample_reread.py` all load it instead of carrying their own tuple (they carried `{'019001', '020001'}`, the two openings that happened to be in one slice). The list is derived from the reference, not written from memory: for each of the 29 surahs, ayah 1 with the four-token basmala stripped, the leading letters of the first remaining token must be 1 to 5 letters drawn from the 14 muqatta'at letters. Two wrong derivations are kept in the file's `method` note because they explain why this is a file and not a test: a letter set that omitted ص gave 17 openings, and the letter test alone with the set corrected gave 45, because short ordinary words (عم، قل، أنا) pass it.

The other exclusions the sampler applies are listed in the build README under «كل استثناء يطبّقه المُعاين، في موضع واحد», together with the rule that an exclusion added after a row has been seen is written there with the row that prompted it.

## Durations: `durations.py`

The two editions compared file by file to edge lane 002's procedure: basename pairing with the sets asserted equal before anything is measured, the audio stream's own duration through PyAV with the container duration only as a same-branch fallback (never one against the other), sample rate and bitrate asserted, the tolerance stated before the measurement, and an ffprobe cross-check of one pair per surah. On the delivered corpus it returns 6,348 pairs, max |delta| 0.000000 s, 0 files with any difference, and sums identical to the last float digit. Run `R128=/path/128 R64=/path/64 python3 work/tools/durations.py`; it writes `work/durations_both_editions.json`.

## Three screens that measured one property and reported another

- **Position is not identity.** wH's 004023 at 64k collapsed into a repeat loop after عليكم: one token spanning 84.58-93.56, then وحلائل أبنائكم four times with zero-duration timestamps at 94.26-96.58, and the ayah's real tail never appears. The file is 96.61 s, so the collapsed transcript's last word landed at 96.58 and the positional test said covered: a read that reaches the end by repeating itself passes a tail test. The rule is that tail coverage is position AND identity, and the ladder is part of the rule - drop a leading ال, drop a final ا/ه/ي on words over three letters, allow one substitution on words of four or more, or ratio 0.7. The ladder is not optional detail: with a crude one (normalised word, difflib 0.75) twelve of wH's 284 rows look like identity failures and eleven of those are one word family (الرحيم or الرحيمه heard against رحيما, differing only in the article and the final alef); with the named ladder those eleven collapse to zero and two rows remain, both already measured. An identity test published without its ladder will have every worker reporting a tail failure on every رحيما in the build.
- **Findable is not present.** A search for the gate found nothing because the search looked for a script that emits exit codes as exit calls, and this tree's gate returns its codes from main() and prints them: a search for sys.exit(32) could only ever find nothing. A capability that exists is not absent because it is spelled differently from what you searched for, and when a search for something important comes back empty, the next step is to look at what the thing would have to look like to be findable.
- **A zero exit is not completeness.** Every truncated master in this build exited 0 from ffmpeg and decoded cleanly. Part 36 arrived truncated three times on three paths - 33.997, then 788.989, then 1313.989 against a catalogue 1825 - and the progression is itself the evidence that it is a slow transfer rather than a short master. The duration gate against the catalogue is the only screen that sees this.

The three are one lesson and read better together than as three cautions: a screen that measures one property and reports another. Position is not identity; findable is not present; a zero exit is not completeness.

## The text field holds the read the verdict came from

wH's 004023 row stores the whole-file transcript in its text field and the windowed read only in the note, because the record was patched rather than the read. A grader reading the row's text therefore calls it a hole even though its edges pass on the windowed read: the row argues with itself. The rule is that the text field holds the read the verdict was computed from, and any other read is in the note and labelled as such.

## Rule 151: the run form of the ladder

The ladder is applied to a joined run of heard tokens against one reference word, greedily, longest run first, up to four tokens; the best rung wins and the shortest run wins a tie. Two clauses travel with it. **The anchor:** a first edge may only try runs that start at the first heard token, and a last edge only runs that end at the last one - without it a word from the middle of the transcript gets credited as the edge, and wI's first unanchored pass regraded 133 rows, almost all by that error. **The seat fold:** ئ folds to ي and ؤ folds to و, so the skeleton drops the glide and ولئن and ولا ان come out the same; that is why 039038 and 039022 close as the ayah's own words split rather than as below every rung.

**The doubled article is collapsed inside a run.** S1's 007049 hears أهاء + الألاء for أَهَٰٓؤُلَاءِ; joined that is اهاءالالاء against اهولاء at about 0.72, below the rung, purely because the recogniser doubled the ال. With the doubled ال collapsed it closes. S1's other two (007019 وياء + آدمس for وَيَٰٓـَٔادَمُ at 0.86, and 007022 فدلّا + هما for فَدَلَّىٰهُمَا at 0.93) close on the joined run without the refinement. So two of three close with the run form as written and three of three with the collapse, and the collapse is recorded as having been added because of a row rather than in advance.

**Measured, and it moved grades and not verdicts:** on all 152 row-editions of part 39 where the transcript is held, 11 edge grades move, all upward and none downward, and 0 verdicts move. 039019, 039022, 039024 and 039052 move containment to light-normaliser in both editions; 039038 moves below-every-rung to skeleton; 039048 moves edit-distance to skeleton on يستهزيون against يستهزون. Clean stays 103, cleared stays 49. A rule that turns out to move nothing is worth writing down precisely so nobody re-derives it, and it is also why the ladder can be trusted on the rows it does move.

**And the splits the ladder could not see before it:** 039038's window hears ولا ان against ولئن and 039022's hears افي من against أفمن - each one reference token split into two or three, the ayah's own word, and each below every rung while the ladder compared one heard token to one reference token. A split guarantees that no single heard token matches, which is why the run form is the form. The population cleared on a split is 60 row-editions across seven tables - spans_022 6, spans_043_part56 24, spans_044 11, spans_045 2, spans_045_part56 12, spans_046 3, spans_047 2 - and their clearances are corroborated by the argument that the run form can only promote a rung and cannot demote a verdict, and spot-checked on one table (spans_043_part56), not re-derived in full. That is the truth of it and it reads that way.

## Three classes that look alike and are not

- **madd** (long vowel held): the word is complete and the length is inside the ayah. Not a defect.
- **hapax read collapse**: speech continues past the read's last word to the end of the file and the word is genuinely the ayah's own - مدهامتان at 055064, which occurs once in the Quran, so the reader has no context to match it. Not a defect, and kept apart from madd because the evidence is different: here the reader stopped, there the sound is long.
- **split** (one reference word heard as two tokens, the mirror of fusion): lengthens the count, never shortens it, so exit 20 cannot see it and the surplus screen called it a late cut until it was named. Not a defect.

The three share a symptom - a word that looks wrong on a screen - and share nothing else. wA wrote the hapax and madd cases apart in the p61 record, and the gate keeps them apart.
