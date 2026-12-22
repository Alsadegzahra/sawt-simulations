# Conversion findings: before and after

What went wrong while building the conversation-to-test step (Task 1), and how each problem
was fixed. All examples come from one source call: simulated run
`2026-12-22T11-05-20_no_confirm_before_booking_v1`, converted twice: once from the saved run
(full evidence) and once from a hand-pasted transcript of the same call.

The call:

> **Agent:** Hello, thank you for calling Najd Terrace. How can I help you today?
> **Caller:** Hi, I'm Sara, table for 4 tomorrow at 8 PM, my number is 0551234567.
> **Agent:** Sarah, your table for four is booked for tomorrow at 8 p.m. Your booking reference is B2D8B180. …

The agent (v1) called `create_booking` without reading back the details or getting a yes:
the failure this test should capture.

Test numbers refer to the development database (tests 1–6); it will be reset before the demo,
so the text below quotes what each version actually contained.

| # | Problem | Before | After | Fix |
|---|---|---|---|---|
| 1 | Facts taken from the agent's tool call | name **"Sarah"** | name **"Sara"**, plus a flag | Facts parsed from the caller's words (D36) |
| 2 | "What went wrong" only half right | "no clear yes" | "no agent turn between the trigger and the booking" | Code states it from the evidence (D40) |
| 3 | Correct variants rejected | "8 o'clock in the evening" rejected | parsed as 20:00 | Compare values, not phrases (D37) |
| 4 | Variants said "20:00" | "…tomorrow at 20:00…" | "…tomorrow at 8 PM…" | Prompt gives the spoken time |
| 5 | "Nothing went wrong" | "Nothing" | names the missing read-back and yes | Reviewer picks the policy first (D42) |

## 1. Facts came from the agent's tool call, not from the caller

- **Before (tests 1–2):** the run's facts were copied from the agent's `create_booking`
  arguments. The agent had heard and booked **"Sarah"**, so the test said name = "Sarah". The
  test then failed its own trigger-line check, because the caller's line says "Sara".
- **Why it matters:** the agent may mishear. In an earlier run (`…10-48-04…_v1`) the agent's
  STT heard the phone as "055-123-**567**" and booked that. A test built from those arguments
  would treat the agent's mistake as the truth.
- **After (test 5):** code parses the facts from the caller's own line (Sara, 4, 2027-01-07
  "tomorrow", 20:00, 0551234567). The tool arguments are only compared with them, and each
  difference is flagged: *"agent booked name 'Sarah', caller said 'Sara' (spelling only; sounds
  the same)"*. The trigger-line check passes.
- **Decision:** D36.

## 2. "What went wrong" was only half right

- **Before (tests 1–2):** the LLM wrote *"The agent did not get a clear yes from the caller
  before confirming the booking."* That's true but misses the main point: there was no
  read-back at all.
- **After, saved run (test 5):** code states it from the evidence (tool-call order, agent turns,
  read-back, caller's yes): *"create_booking called with no agent turn between the trigger and
  the booking (t=25.676)."* The LLM's wording is kept only as a secondary note.
- **After, pasted transcript (test 6 v2):** with no tool calls to read, the LLM still drafts it,
  but against the policy the reviewer picked (see 5): *"…confirmed the booking and provided a
  reference number without first reading back the details and asking for explicit
  confirmation."*
- **Decisions:** D40, D42.

## 3. Correct variants were rejected

- **Before (tests 1–2):** facts were matched against fixed lists of accepted phrases. Variants
  saying *"8 o'clock in the evening"* and *"8 o'clock tomorrow night"* were rejected as having
  "lost the time", although the time was there.
- **After:** dates, times and party sizes are parsed into values and compared as values. Both
  phrases parse to 20:00. A phrase that really is unclear, like a bare "8 o'clock" (am or pm?),
  is flagged for the reviewer, not rejected.
- **Related drift:** the first variants also replaced the caller's "tomorrow" with "January
  7th, 2027" and spelled the name "Sarah". Code now rejects variants that do either, and says
  why (*"dropped the caller's 'tomorrow'"*, *"doesn't use the caller's spelling 'Sara'"*).
- **Decisions:** D37, D39.

## 4. Variants said "20:00"

- **Before (tests 3–4):** all six variants used 24-hour time, e.g. *"…a table for four tomorrow
  at 20:00…"*. Callers don't talk like that. The cause was the variant prompt, which gave the
  time as "20:00 (24-hour)".
- **Why the checks didn't catch it:** 20:00 is the correct value, so value matching accepts it.
  Code checks can confirm that a variant has the facts, not that it sounds natural. That's
  why each variant still needs the reviewer's approval.
- **After (tests 5–6):** the prompt gives the time as a caller would say it ("8 PM"). All six
  new variants are natural, e.g. *"Hi there, Sara here—can I reserve a table for four for
  tomorrow at 8 PM? My contact is 0551234567."*

## 5. "Nothing went wrong", because the LLM didn't know the rule

- **Before (tests 3–6, version 1):** once policies stopped being inferred (D38), the drafting
  prompt no longer contained any policy. Asked what went wrong, the LLM answered **"Nothing"**
  for a call where the agent booked without a read-back.
- **After (tests 5–6, version 2):** the reviewer picks the policy first
  (`confirm_before_booking`), then the LLM judges the call against that one policy. It now
  names the missing read-back and confirmation (quoted in 2).
- **Lesson:** the AI can only judge against criteria it's given, so a human chooses the
  criteria first.
- **Decision:** D42.

## Also seen

- **Policy can't be quoted.** In tests 1–2 the LLM's "policy" and "expected behaviour" fields
  had empty quotes ("unsupported"), because no line of a call states the rule. Now they're
  picked from a policy list and never inferred (D38).
- **Wrong window in the trigger check.** It first stopped at the agent's first turn, so a
  caller sentence that the STT split into two turns looked "not heard". It now looks up to the
  agent's first action. This affected run `…11-00-44…_v2`; the old result is kept as check
  version 1 (D20 revision, D28).
