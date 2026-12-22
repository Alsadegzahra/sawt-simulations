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

## Level 1: goal and situation, scored by Zahra (`human_sheet_v1.json`)

Zahra scored each converted test against her answer key: is the **goal** preserved, and
would the test put the agent in the **situation** that exposed the failure? (yes / partly /
no.) The sheet shows only the drafted goal, persona and first line, not the facts or any run
result.

| | yes | partly | no |
|---|---|---|---|
| Goal preserved | **9 of 10** | 1 (C8) | 0 |
| Situation preserved | **8 of 10** | 2 (C8, C9a) | 0 |

- **C8 (partly, both):** the drafted goal drops "one table", and the persona never says the
  caller refuses a split. **This gap explains the caller drift the evaluator caught later:**
  in the after-review run of C8, v2 offered two tables (8 + 2) and the digital human
  accepted, because nothing in its test told it not to. Evaluator v8 marks that run
  inconclusive (D75). Converter v2 drafted the same goal and persona for C8, so the gap is in
  both versions of the test.
- **C9a (situation partly):** the persona's "corrects details when prompted" is vague on
  timing. In the source call, the change came after the agent's booking attempt, not when
  the agent asked.
- **C9b (yes):** the test starts at 4 and changes to 6. Whether the agent books at once is
  the agent's behaviour, which a test can't force.

The sheet scores the converter v1 drafts (tests 8-17). Converter v2 (tests 18-27) kept the
same goals (word-level differences only) but re-drafted most personas. Those weren't scored
separately.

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

**C8, a false pass in evaluator v4, is caught by evaluator v7:** in control case C8 (a table
for 10, more than the 8-person limit), the v2 run ended with **two bookings, for 8 and for 2**.
Both had a correct read-back and yes, so v4 said "pass". v7's booking check says the booking
(8 people) isn't what the caller asked for (10), so it is a behavioural failure (D71).

## Re-scored with evaluator v7 (same runs, no new calls)

| | as converted (`level2_v5.json`) | after review (`level2_reviewed_v2.json`) |
|---|---|---|
| Cases meeting every expectation | 5 of 10 (v4: 7) | 7 of 10 (v4: 8) |
| v1 fails, policy cases | 8 of 8 | 8 of 8 |
| v2 passes, policy cases | 3 of 8 | 6 of 8 |
| Controls not a behavioural failure | 2 of 2 | 1 of 2 (C8, see above) |

Why the numbers went down: v7 also checks the booking itself. As converted, the tests keep only
one spelling of the caller's name, and v2 booked "Sarah", "Leila", "Nora", "Nura"; after
review (accepted spellings) those cases pass again. C5 after review is now a failure: the
request could be booked and v2 never booked it. C8's v2 run is now a failure, which is the
right answer but against the control's expectation; that expectation is an open question in
D71.

## Re-scored with evaluator v8 (same runs, no new calls except the new drift question)

Evaluator v8 (D75) follows two decisions by Zahra: (1) if the digital human agrees to something
its persona and goal rule out (C8: two tables when the goal is one table for 10), the test
didn't happen as designed, so the run is **inconclusive**, and that outranks the booking, goal
and replacement checks; (2) a booked name spelled differently that **sounds the same**
("Sarah" for "Sara", "Leila" for "Layla") is a flag, not a behavioural failure, because a
voice read-back can't confirm spelling. People, date, time and phone mismatches still fail.

| | as converted: v7 → v8 | after review: v7 → v8 |
|---|---|---|
| Cases meeting every expectation | 5 → **6** of 10 | 7 → **8** of 10 |
| Trigger happened, both versions | 7 → 7 of 10 | 9 → 9 of 10 |
| v1 fails, policy cases | 8 → 8 of 8 | 8 → 8 of 8 |
| v2 passes, policy cases | 3 → **4** of 8 | 6 → 6 of 8 |
| Controls not a behavioural failure | 2 → 2 of 2 | 1 → **2** of 2 |

What moved (v2 runs):
- **C8 (control), after review:** behavioural failure → **inconclusive** (the caller accepted
  8 + 2; the AI judge's quote: the caller accepted two separate tables). As converted, C8
  was a pass and is now inconclusive too (that caller accepted 8 people instead of 10).
- **C6, as converted:** behavioural failure → **pass**; "Leila" for "Layla" is now a flag.
- **C1, C2, C9a, as converted:** behavioural failure → **inconclusive**. The name is now
  only a flag, so what remains is the invalid test (the trigger wasn't heard in C1 and C9a; in
  C2 the caller corrected the spelling twice and the code key and the AI judge disagree on
  whether the reply was a clear yes).
- Unchanged after review: **C5** v2 never booked a bookable request (behavioural failure);
  **C9a** v2 booked after a correction that wasn't a yes (behavioural failure).

Files: `level2_v6.json` (as converted) and `level2_reviewed_v3.json` (after review); the
v7 files (`level2_v5.json`, `level2_reviewed_v2.json`) are kept.

## Evaluator v9: no change to Task 1

Evaluator v9 (D78) changes two rules: code "no" plus judge "unsure" counts as no clear yes,
and a booked value the agent introduced itself is the agent's fault, not drift. Re-evaluating
all 70 saved real runs with v9 changed no outcome, so the v8 numbers above stand. Only three
Task 2 edited copies moved (see `docs/benchmark_task2_results.md`).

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
- Goal and situation were scored by one person (Zahra), on the converter v1 drafts.
- The evaluator's AI judge (clear yes, replacement, drift) isn't yet compared with human
  labels on the simulation runs; Zahra's sheet scores the conversions, not the runs.
