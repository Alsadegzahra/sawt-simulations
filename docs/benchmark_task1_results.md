# Task 1 benchmark: results so far (interim)

Does a converted test keep the original conversation's goal, facts and failure situation, and
does it still catch the failure? Design: D43 (Zahra's answer key, written before any
conversion), D49-D51 (10 cases), D57 (scoring details). Code:
`benchmark/run_benchmark.py`. Results: `benchmark/results/`.

**Not yet scored:** goal and situation preservation (Zahra's sheet,
`benchmark/results/human_sheet_v1.json`) and reviewer effort (fields Zahra has to change in
review).

## Answer key

`benchmark/answer_key_template.json`, filled by Zahra. It is valid: 10 cases, every fact
reviewer_confirmed, failure_types from the allowed list.

## Level 1: facts, by code (`level1_v1.json`)

- **Facts correct: 44 / 50 (88%).**
- **Invented facts: 0** (none from code, none from the AI). In the control cases nobody gave
  a name or phone, and the converter correctly left both empty.
- **All 6 misses have one cause: the caller changed a detail during the call, and code keeps
  the first value the caller said.**

| Case | Fact | Converted (first mention) | Answer key (final) |
|---|---|---|---|
| C3, C4 (fully booked) | time | 21:00 | 20:00 |
| C5, C6 (outside hours) | time | 11:00 | 13:00 |
| C9a, C9b (change of mind) | people | 4 | 6 |

The misses are the same for saved runs and pasted transcripts, so the input type made no
difference to the facts.

## Level 2: run each converted test as converted, once on v1 and once on v2 (`level2_v3.json`)

The tests ran **as converted** (drafts, no reviewer edits) with evaluator v3.

| | Result |
|---|---|
| v1 caught failing (8 failure cases) | **8 / 8** behavioural failures |
| v2 passes (8 failure cases) | **0 / 8**: 7 inconclusive, 1 behavioural failure (C9b) |
| Control cases (C7, C8): no false failure on either version | **2 / 2** |
| Trigger check "yes" on both runs | **0 / 10** |

**Why v2 never passes:** the trigger check, which a pass requires (D20), failed in every case,
for two reasons:
1. **The trigger needs all 5 facts in the caller's first line.** Only C1 and C9a/C9b had that
   in the source call. In the other cases the caller gave the name and phone later (or never,
   C7/C8), so the converted trigger line can't contain them. The "all details at once"
   trigger shape (D34) fits only the no-confirmation situation, not the others.
2. **Accepted name spellings aren't filled in by conversion.** C1 and C9a/C9b failed only
   because the agent's STT heard "Sarah" / "Nura" and the converted test accepts only the
   caller's own spelling. D23 makes accepted spellings a reviewer field; these drafts weren't
   reviewed.

**C9b on v2** (behavioural failure, evaluator v3). After the change to 6 people, the agent's
second read-back gave people, date, time and phone but not the name. The name was only in the
first read-back, for 4 people. Under the strict rule (all 5 values in one read-back before the
booking) this is a failure. A reasonable reviewer might call it a pass. Zahra to decide; T2a
(D59) will have to settle it.

**C8 on v2:** v2 booked a table for 8 after a correct read-back and yes. No rule was
broken, so it is inconclusive (the trigger check failed).

## Problems found and fixed during the benchmark

- **Evaluator false failures (D58):** v2 runs C3 and C5 were first marked behavioural
  failures, because the caller's yes was timed by the end of its whole turn. Fixed in
  evaluator v3 and re-evaluated from the saved records (`level2_v2.json`).
- **Cut-off triggers (D60):** in 3 runs the end of the greeting cut off the digital human's
  trigger. Fixed, and the 3 runs were rerun (`level2_v3.json`, which lists the replaced runs).

## Limits

- 10 cases, one use case, one policy; one run per agent version per test (Level 2 results
  can be luck).
- The source conversations come from our own LLM source caller against v1, not from real
  customers.
- Level 2 tests the unreviewed drafts. A reviewed test (fixed facts, accepted spellings)
  would likely do better, but that isn't measured here.
- The evaluator is the simple code check (v3); the full T2a evaluator (D59) isn't built yet.
