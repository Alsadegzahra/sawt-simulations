# sawt-simulations — working rules

Voice-agent simulations product (Sawt take-home). LiveKit Agents SDK, Python 3.12, managed with uv.
Use case: restaurant table booking. Policy under test: the agent must read back the booking
details and get a "yes" before calling `create_booking`.

## Rules

- **The user makes the design decisions.** Before any design choice, present 2-3 options with
  trade-offs and wait for the user's answer. Never decide silently.
- **Keep DECISIONS.md up to date.** For every decision, record: the options, the choice, why,
  and what would change the user's mind.
- **Keys only in `.env`, never committed.** `.gitignore` excludes `.env`; `.env.example` lists the
  variable names with no values.
- **Keep it small and runnable.** Explain what each file does in plain words.
- Check the current LiveKit Agents docs (and the installed SDK) before writing LiveKit code;
  the API changes between versions.
