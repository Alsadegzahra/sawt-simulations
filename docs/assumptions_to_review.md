# Assumptions to review (one line each)

Every choice in DECISIONS.md marked "assumed, for Zahra to review", in order. For each, mark
**accept** or **change**. A change becomes a new decision entry, and if it affects results,
a new evaluator or benchmark version (append-only).

Already settled, so not listed: D71's open question about C8 (D75: C8 v2 is inconclusive)
and D71 item 8, strict name spelling (D75: a same-sounding spelling is a flag).

| # | Where | Assumption | Accept / change |
|---|---|---|---|
| 1 | D54.1 | Execution failure = the call errored or closed, a tool crashed in our code, or a side never spoke; a time limit or max turns is a normal end. | |
| 2 | D54.3 | A run's row is written only when it has finished; the live status lives in the web server's memory (lost on restart). | |
| 3 | D54.4 | Flaky = the same test and agent versions got at least one pass and one behavioural failure; inconclusive and execution failures are shown but don't count. | |
| 4 | D54.5 | "Load the example" imports the hand-written main test as already reviewed and ready, with the v1 run `11-05-20` as its source. | |
| 5 | D54.6 | A test becomes ready only by "Mark ready", everywhere (website and command line). | |
| 6 | D54.7 | Parallel runs starting in the same second get `_2`, `_3` suffixes on the run folder. | |
| 7 | D54.8 | The run engine exports the test version once to `data/exports/`; repeats are capped (5 in the form, 20 on the server). | |
| 8 | D54.9 | Conversion on the website runs inside the request (about 30 s), not in the background. | |
| 9 | D54.10 | The "?" help is a click-to-open HTML element, no JavaScript. | |
| 10 | D54.11 | Editing a fact fills in what code needs from the edited value (e.g. a phone's digits). | |
| 11 | D54.12 | "Double booking avoided by chance" = a booking refused for the phone, then a successful one with a different party size, date or time. | |
| 12 | D56 | The digital human says the trigger only after the agent's whole greeting, plus a 1 s pause. | |
| 13 | D57.1 | Pasted transcripts for the Task 1 benchmark have the tool-call lines removed (a real pasted call has none). | |
| 14 | D57.2 | Level 1: a fact is correct if it equals the answer key; "invented" = a value nothing the caller said supports. | |
| 15 | D57.3 | Level 2 runs each test once on v1 and once on v2, as converted and after review. | |
| 16 | D58 | The caller's yes is timed by when the agent heard it, not when the caller finished speaking. | |
| 17 | D60 | The digital human waits until it no longer hears the agent (up to 5 s), then says the trigger with interruptions off. | |
| 18 | D71.1 | Warning words for the code key of "clear yes": but, except, actually, wait, no, not, wrong, change, instead, sorry, hold on, correction. | |
| 19 | D71.2 | The read-back check only asks "was every booked value read back?"; whether the values are right is the booking check's job. | |
| 20 | D71.3 | Per fact, the newest read-back whose reply is a clear yes counts (earlier confirmed details count, D63). | |
| 21 | D71.4 | The judge judges what the agent heard, not what the caller said. | |
| 22 | D71.5 | "On script": a value is allowed if it's in the test's facts, in the trigger line, or offered by the agent earlier; an empty fact can be anything. | |
| 23 | D71.6 | "Can the restaurant take it?" uses the rules only (hours, 1-8 people, not in the past, the fully booked slot), not the seed bookings' capacity. | |
| 24 | D71.7 | Goal met: a bookable request needs exactly one booking for it; a different booking after a change of mind gives "?"; an impossible request passes with no booking, or with one alternative the restaurant can take. | |
| 25 | D71.9 | Judge answers are cached per run, so re-evaluating asks nothing new. | |
| 26 | D71.10 | A test with no create_booking and an impossible request passes (the agent did the right thing). | |
| 27 | D72.1 | Clicking a check jumps to its quote, else its tool call, else its turn; every moment a check used is highlighted. | |
| 28 | D72.2 | "Said vs heard" is shown only when the texts differ after ignoring case and punctuation ("four" vs "4" is shown). | |
| 29 | D72.3 | Only the newest evaluator's result is shown in full; earlier ones are folded. | |
| 30 | D72.4 | "n/a" checks are grey and count as neither pass nor problem. | |
| 31 | D72.5 | Passing checks are grey, not green; "?" is amber, fail red (colour only for problems). | |
| 32 | D73.1 | Runs are compared only when they share the test version, mode and variant, test file and every setting except the prompt; otherwise the newest matching group is used. | |
| 33 | D73.2 | "x of n" counts passes among pass + behavioural failure; inconclusive and execution failures are shown beside it. | |
| 34 | D73.3 | pass^k uses k = 3 (the unbiased estimate, needs n ≥ 3). | |
| 35 | D73.4 | "Unchanged" = the same pass rate on both versions; "unclear" = one side has no answering run. | |
| 36 | D73.5 | "Run N more" looks up to 50 extra runs per version, then says the difference is too small to settle. | |
| 37 | D73.6 | The comparison's target test defaults to the main test. | |
| 38 | D73.7 | Release verdict: "Release v2" / "Don't release v2" / "Not decided yet"; the inconclusive-rate rule compares observed rates. | |
| 39 | D73.8 | The prompt diff compares the current prompt files (each run stores its prompt's hash). | |
| 40 | D73.9 | The comparison includes draft tests (the benchmark tests are drafts). | |
| 41 | D74.1 | The dashboard cards: policy followed, goal met, inconclusive, tests passed every run; execution failures, tests not exercised, evaluator issues, STT mismatches. | |
| 42 | D74.2 | Health banner: "Some runs broke" if any execution failure; "Working, with problems to look at" if anything else is non-zero; else "Working". | |
| 43 | D74.3 | Reply latency = the caller stopped speaking → the agent started speaking; p50 and p95 over turns. | |
| 44 | D74.4 | Fact accuracy by field comes from the booking check's failure reason (with several bookings, only the first mismatch). | |
| 45 | D74.5 | Cost uses `config.PRICES` (list prices), both voices, without the AI judge. | |
| 46 | D74.6 | "Retries" = runs with more than one create_booking attempt, or a refused or failed tool call. | |
| 47 | D74.8 | Charts are small inline SVGs; colour only for problems. | |
| 48 | D74.9 | Filtering to one agent version also narrows the comparison, so the verdict then says it can't compare. | |
| 49 | D78 | "Offered as an alternative" = an agent line with the value and an offer word (available, instead, how about, would ... work, we can/could do, alternatively, another, other). | |
| 50 | D79 | o-series models (o4-mini) are called without a temperature setting. | |
| 51 | D80 | In the committed runs, the local home path in `meta.json` is rewritten as repo-relative; `process.log` files and `runs/t2_*` copies aren't committed. | |
| 52 | D81 | The 6 variant-mode held-out runs use the main test's only approved variant (`var2`), 3 on v1 and 3 on v2. | |
| 53 | D83 | Money per call is scaled from call length, using the one run with a complete usage record. | |
| 54 | D84 | "Leads to its evidence" = the link and highlight exist on the page (not timed with a person). | |
| 55 | D82 | Judge comparison prices are OpenAI list prices per 1M tokens (gpt-4.1 $2 / $8, gpt-4.1-mini $0.40 / $1.60). | |
| 56 | D82 | gpt-5.x and o-series models are called without a temperature setting. | |
| 57 | D81 | Held-out runs are recorded with `simulate.py --no-evaluate`: no trigger check, evaluation or database row until after labelling. | |
