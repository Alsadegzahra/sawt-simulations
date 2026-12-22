# Task 1 benchmark: results (interim)

Question: does a converted test keep the original conversation's goal, facts and failure
situation, and does it still catch the failure?

- **Design:** D43 (Zahra's answer key, written before any conversion), D49-D51 (the 10
  cases), D57 (scoring details), D61-D64 (the changes after the first round).
- **Code:** `benchmark/run_benchmark.py`.
- **Results:** `benchmark/results/`, versioned and never overwritten.

**Not yet scored:** goal and situation preservation (Zahra's sheet,
`benchmark/results/human_sheet_v1.json`, made from the converter v1 tests) and reviewer
effort.

## Answer key

`benchmark/answer_key_template.json`, filled by Zahra. It passes validation: 10 cases, every
fact reviewer_confirmed, failure_types from the allowed list.

## Level 1: facts, by code

| | Converter v1 (`level1_v1.json`) | Converter v2 (`level1_v2.json`) |
|---|---|---|
| Facts correct | 44 of 50 | **50 of 50** |
| Invented facts | 0 of 50 | 0 of 50 |

**What changed:** converter v1 kept the first value the caller said. All 6 misses were details
the caller changed during the call: the time in C3-C6 (21:00→20:00, 11:00→13:00) and the
party size in C9a/C9b (4→6). Converter v2 keeps the caller's final value (D61).

In the control cases (C7, C8) nobody gave a name or phone, and both converters left them
empty. Saved runs and pasted transcripts gave the same facts.

## Level 2: run each converted test, 1 run on v1 and 1 on v2

Expected: the trigger check passes on both runs, v1 fails (behavioural failure) and v2
passes. For the 2 control cases (the agent behaved correctly in the source call): no
behavioural failure on either version.

| | As converted, first scoring (`level2_v3.json`) | As converted, re-scored (`level2_v4.json`) | After review (`level2_reviewed_v1.json`) |
|---|---|---|---|
| Tests | converter v1 (#8-#17), drafts | same runs, no new calls | converter v2 (#18-#27) + accepted spellings from the key |
| Trigger check / evaluator | v3 / v3 | v4 / v4 | v4 / v4 |
| Trigger check passes on both runs | 0 of 10 | 7 of 10 | **9 of 10** |
| v1 fails (8 failure cases) | 8 of 8 | 8 of 8 | 8 of 8 |
| v2 passes (8 failure cases) | 0 of 8 | 5 of 8 | **6 of 8** |
| Control cases: no false failure | 2 of 2 | 2 of 2 | 2 of 2 |
| Cases meeting every expectation | 0 of 10 | 7 of 10 | **8 of 10** |

**What changed between the columns:**
- **First → re-scored (same calls).** The trigger check now checks only the facts in each
  test's own trigger line (D62); before, it required all 5 details in the caller's first line,
  which only the no-confirmation situation has. Evaluator v4 accepts a detail confirmed
  earlier in the call (D63).
- **Re-scored → after review (new calls).**
  - The 3 cases still failing were C1, C9a and C9b, and only on the name: the agent heard
    "Sarah" or "Nora", and the draft accepted only the caller's spelling. After review the
    tests accept the spellings the answer key quotes (D64).
  - The facts are the caller's final values (converter v2).

**The 2 cases that still miss after review (v2 not passing):**
- **C5 (inconclusive):** v2 handled the opening hours correctly. Then its speech-to-text kept
  hearing "Leila" for "Layla", the correction took the rest of the call's time, and no booking
  was made. No booking means the rule was never tested.
- **C9a (behavioural failure, by the strict rule):** the name was read back once, but the
  caller's reply was a correction ("it's for six people"), not a yes. The read-back after the
  change left the name out. Under D63 the name was never confirmed. A human might say the
  caller's correction implicitly accepted the name; this is the kind of question T2a's AI
  judge is for (D59).
- **C9a's trigger** also missed on v2: the agent's STT heard the phone as "05777 899".

**A false pass the current evaluator can't see:** in control case C8 (a table for 10, more than
the 8-person limit), the v2 run ended with **two bookings, for 8 and for 2**. Both had a
correct read-back and yes, so evaluator v4 says "pass". In the re-scored as-converted runs,
C8's v2 run also passes after booking 8 for a caller who wanted 10. There are no outcome
checks yet (goal met, booking matches the caller's facts, double booking): D59 step 4.

## Problems found and fixed during the benchmark

| Problem | Fix | Evidence |
|---|---|---|
| The caller's yes was timed by the end of its whole turn, so v2 looked like it booked before the yes (2 false failures) | Evaluator v3 times the yes by when the agent heard it (D58) | `level2_v1.json` → `level2_v2.json` |
| The end of the greeting cut off the trigger in 3 of 20 runs | The trigger waits until the agent is no longer heard and can't be interrupted (D60); 3 runs rerun | `level2_v3.json` lists the replaced runs |
| Facts kept the caller's first value | Converter v2: final values (D61) | Level 1 v1 → v2 |
| The trigger had to contain all 5 details | Per-test `trigger_facts` (D62) | Level 2 v3 → v4 |
| Confirmed details had to be repeated in the last read-back | Evaluator v4 (D63) | Level 2 v3 → v4 |

All saved simulation runs (39) were re-evaluated with evaluator v4 (`reevaluate.py`). The
main test's results are unchanged: v1 failed 3 of 3 and v2 passed 3 of 3.

## Limits

- 10 cases, one use case, one policy. **One run per agent version per test**, so a single
  Level 2 result can be luck.
- The source conversations come from our own LLM source caller against v1, not from real
  customers.
- The "after review" edits are only the accepted spellings the answer key quotes. A real
  review could change more (Zahra's reviewer-effort count will show how much).
- The "before" and "after" columns differ in several things at once (converter, trigger rule,
  spellings), so the gain can't be credited to one change alone.
- The evaluator is a code check with a yes word list and no outcome checks (see C8); the T2a
  evaluator (D59) isn't built yet.
