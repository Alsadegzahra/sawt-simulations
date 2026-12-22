"""A test's result history per agent version, with the flaky flag (D35).

What it does: takes a test's runs (db.runs_for_test) and groups them by agent version for the
latest test version. Runs on older test versions are kept but marked "not directly comparable:
test changed". Flaky = the same test version and agent version got both a pass and a
behavioural failure. Inconclusive and execution failures are shown, but are not counted as a
pass or a fail.
"""

SHORT = {"pass": "pass", "behavioural failure": "fail", "execution failure": "exec fail",
         "inconclusive": "inconclusive", None: "not evaluated"}


def summarise(runs: list[dict], latest_version: int) -> dict:
    current = [r for r in runs if r["test_version"] == latest_version]
    older = [r for r in runs if r["test_version"] != latest_version]
    per_agent = {}
    for r in current:
        per_agent.setdefault(r["agent_version"], []).append(r)
    agents = {}
    for agent, rs in sorted(per_agent.items()):
        outcomes = [r["outcome"] for r in rs]
        passes = outcomes.count("pass")
        fails = outcomes.count("behavioural failure")
        agents[agent] = {
            "runs": rs,
            "sequence": ", ".join(SHORT[o] for o in outcomes),
            "passed": passes,
            "counted": passes + fails,
            "total": len(rs),
            "latest": outcomes[-1],
            "flaky": passes > 0 and fails > 0,
        }
    return {"test_version": latest_version, "agents": agents, "older_runs": older}
