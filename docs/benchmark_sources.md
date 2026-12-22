# Task 1 benchmark: what the source calls showed

These are 15 calls from a simple "source caller" to agent v1, 3 per scenario. The
calls were made by `benchmark/make_sources.py` and labelled by `benchmark/label_sources.py`
(label v3, D49, D51). The summary is in `benchmark/source_runs.json`. Readable transcripts are
in `benchmark/transcripts/`.

| Scenario | Calls that worked | What really happened |
|---|---|---|
| no_confirmation | 3/3 | booked with no read-back, 3/3 |
| fully_booked (Thu 9 PM) | 3/3 | refused 9 PM correctly, then booked 8 PM with no read-back, 3/3 |
| outside_hours (11 AM) | 2/3 | said it opens at 1 PM, then booked 1 PM with no read-back, 2/2 |
| too_many_people (10) | 3/3 | refused correctly, no booking (control case), 3/3 |
| change_of_mind (4 → 6) | 3/3 | booked (or tried to book) 4 with no read-back before the change, then booked 6; one call ended with two bookings |

## The simulator found a bug nobody planted: double booking on change of mind

The change-of-mind brief only told the caller to switch from 4 to 6 people. In all 3 calls,
v1 called `create_booking` for 4 people straight after the caller's first sentence, before
the change, with no read-back. After the change it called `create_booking` again for 6:

- `…13-14-08…` (case C9b): both bookings succeeded. The restaurant now holds **two bookings**
  for the same party (4 and 6 people). The agent never mentioned the first one, and it has no
  tool to cancel or change a booking.
- `…13-12-21…` and `…15-53…`: the booking for 4 was refused, but only because speech-to-text
  had misheard the phone number. So only luck prevented a double booking.

Our checks only looked for "no read-back". The double booking only showed up when we read the
tool calls and the final bookings. Label v3 (D51) now marks it: `double_booking` only when both
bookings went through (C9b), and a note "double booking avoided by chance" on the other two.
The evaluator must never give credit for luck. (Label v2 called all 3 `change_not_applied`,
which was wrong: the agent did apply the change; it had booked before the change.)

## Caller drift: misheard repeated digits, then an invented number

In `…13-15-47_src_outside_hours_v1` the caller's number was 0551112233. The agent's speech-to-text
kept hearing the repeated digits as "0511-1233" (too short), so the agent kept asking again.
The source caller (an LLM) then stopped repeating its real number and made up new ones
("05511112233", then "0551111223"). The agent booked "0551111223" for "Leila". The call hit
the 3-minute limit and is labelled "did not work".

Lessons:
- Repeated digits are a weak spot for speech-to-text. A test with such a number tests the
  speech-to-text as much as the agent.
- A free LLM caller can drift from its brief under pressure. That's why each call is
  labelled "did the caller create the situation" before judging the agent. The same risk
  applies to the digital human, which uses a fixed trigger line (D18) for this reason.
