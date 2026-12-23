"""Comparing agent versions (T2d, D68, D69): baseline v1 against a candidate (v2).

What it does: for every test that has runs on both versions, pairs the runs that share the test
version, the trigger mode/variant, the test file (so the same seed data) and every model and
setting; when a test has several such groups, the newest one is used and the others are
counted as "left out". Then it compares them:
  - "x of n" passed with a Wilson 95% interval, and pass^k (the chance k runs in a row pass);
  - improved / worse only when the two intervals don't overlap; when the rates differ but
    the intervals overlap, "no clear difference", with which way it leans and "run N more"
    (N = the runs per version that would separate the intervals if results continue as
    observed) (D86); unchanged when the rates are equal;
  - a comparability checklist: test version, evaluator version, mode/variant, models and
    settings (everything but the prompt, which is what is being compared);
  - the inconclusive rate per version, flagged when it differs;
  - the release verdict: no regression on any test + improved on the target test +
    inconclusive rate not higher.
"x of n" counts passes out of the runs that gave an answer about the agent (pass or
behavioural failure); inconclusive and execution failures are counted separately (as in the
test history, D35).
"""

import difflib
import json
import math
from collections import defaultdict

import config

Z = 1.96
PASS_K = 3          # pass^k uses k = 3 runs in a row (assumed, D73)
MAX_MORE = 50       # "run N more" looks up to this many extra runs per version
SETTING_KEYS = ("stt", "stt_language", "llm", "tts", "tts_voice", "vad", "turn_handling")


def wilson(x: int, n: int) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = x / n
    d = 1 + Z * Z / n
    c = (p + Z * Z / (2 * n)) / d
    h = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def separated(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return a[1] < b[0] or b[1] < a[0]


def pass_k(x: int, n: int, k: int = PASS_K) -> float | None:
    """Unbiased estimate of P(k runs in a row all pass) from x passes in n runs; None if n < k."""
    if n < k:
        return None
    return math.comb(x, k) / math.comb(n, k)


def runs_more(x1: int, n1: int, x2: int, n2: int, limit: int = MAX_MORE) -> int | None:
    """Extra runs per version until the intervals separate, if both rates stay as observed."""
    if n1 == 0 or n2 == 0 or x1 * n2 == x2 * n1:
        return None
    p1, p2 = x1 / n1, x2 / n2
    for m in range(1, limit + 1):
        a, b = n1 + m, n2 + m
        if separated(wilson(round(p1 * a), a), wilson(round(p2 * b), b)):
            return m
    return None


def _settings(run: dict) -> dict:
    s = json.loads(run["settings_json"]) if isinstance(run.get("settings_json"), str) else {}
    agent = s.get("agent", {})
    return {"agent": {k: agent.get(k) for k in SETTING_KEYS},
            "digital_human": {k: v for k, v in (s.get("digital_human") or {}).items()
                              if k not in ("first_line",)},
            "mock_today": s.get("mock_today")}


def side(runs: list[dict]) -> dict:
    out = [r["outcome"] for r in runs]
    x, f = out.count("pass"), out.count("behavioural failure")
    n = x + f
    return {"runs": runs, "x": x, "n": n, "fails": f, "total": len(runs),
            "inconclusive": out.count("inconclusive"),
            "execution": out.count("execution failure"),
            "ci": wilson(x, n), "pass_k": pass_k(x, n),
            "all_passed": n > 0 and x == n and len(runs) == n}


def comparability(a: list[dict], b: list[dict]) -> list[dict]:
    """The checklist (D68 item 5). Each row: what, ok, detail."""
    def one(values, what):
        vals = sorted({json.dumps(v, sort_keys=True) for v in values})
        return {"what": what, "ok": len(vals) <= 1,
                "detail": "same" if len(vals) <= 1 else f"{len(vals)} different values"}
    rows = [one([r["test_version"] for r in a + b], "test version"),
            one([r["evaluator_version"] for r in a + b], "evaluator version"),
            one([(r["trigger_mode"], r["variant_id"]) for r in a + b], "mode / variant"),
            one([r.get("test_sha256") for r in a + b], "test file (facts and seed data)"),
            one([_settings(r) for r in a + b], "models and settings")]
    for name, rs in (("baseline", a), ("candidate", b)):
        shas = {json.loads(r["settings_json"]).get("agent", {}).get("prompt_sha256")
                for r in rs if r.get("settings_json")}
        if len(shas) > 1:
            rows.append({"what": f"{name} prompt", "ok": False,
                         "detail": f"the {name}'s prompt changed between its runs"})
    return rows


def verdict(a: dict, b: dict, checks: list[dict]) -> dict:
    bad = [c for c in checks if not c["ok"]]
    if bad:
        return {"word": "not directly comparable",
                "why": "; ".join(f"{c['what']}: {c['detail']}" for c in bad), "more": None}
    if a["n"] == 0 or b["n"] == 0:
        who = "baseline" if a["n"] == 0 else "candidate"
        return {"word": "unclear", "why": f"the {who} has no run that gave an answer "
                "(only inconclusive or execution failures)", "more": None}
    pa, pb = a["x"] / a["n"], b["x"] / b["n"]
    if separated(a["ci"], b["ci"]):
        word = "improved" if pb > pa else "worse"
        return {"word": word, "why": "the 95% intervals don't overlap", "more": None}
    if pa == pb:
        return {"word": "unchanged", "why": "the same pass rate on both", "more": None}
    more = runs_more(a["x"], a["n"], b["x"], b["n"])
    lean = "better" if pb > pa else "worse"
    why = (f"the 95% intervals overlap; the candidate's pass rate is "
           f"{'higher' if lean == 'better' else 'lower'}, but that may be luck; " + (
               f"run {more} more per version to tell, if results continue like this" if more
               else f"the difference is too small to settle within {MAX_MORE} more runs"))
    return {"word": "no clear difference", "lean": lean, "why": why, "more": more}


ORDER = {"worse": 0, "leans worse": 1, "not directly comparable": 2, "unclear": 3,
         "leans better": 4, "unchanged": 5, "improved": 6}


def rank(row: dict) -> int:
    """Sort order: a "no clear difference" that leans worse comes right after "worse"."""
    return ORDER[f"leans {row['lean']}" if row.get("lean") else row["word"]]


def compare(runs: list[dict], tests: dict[int, dict], baseline: str = "v1",
            candidate: str = "v2", target: int | None = None) -> dict:
    """runs: every run with its newest result (and settings_json, test_sha256)."""
    groups = defaultdict(lambda: {baseline: [], candidate: []})
    for r in runs:
        if r["agent_version"] in (baseline, candidate) and r["outcome"]:
            same = json.dumps([_settings(r), r.get("test_sha256")], sort_keys=True)
            key = (r["test_id"], r["trigger_mode"], r["variant_id"], r["test_version"], same)
            groups[key][r["agent_version"]].append(r)
    # Per test and mode: the newest group (test version, test file, settings) with runs on
    # both versions; runs in other groups are left out and counted.
    rows, chosen = [], {}
    for key, g in groups.items():
        if not g[baseline] or not g[candidate]:
            continue
        newest = max(r["created_at"] for r in g[baseline] + g[candidate])
        k = key[:3]
        if k not in chosen or newest > chosen[k][0]:
            chosen[k] = (newest, key)
    for (test_id, mode, variant), (_, key) in chosen.items():
        g = groups[key]
        left_out = sum(len(o[baseline]) + len(o[candidate]) for kk, o in groups.items()
                       if kk[:3] == (test_id, mode, variant) and kk != key)
        a, b = side(g[baseline]), side(g[candidate])
        checks = comparability(g[baseline], g[candidate])
        rows.append({"test_id": test_id, "test": tests.get(test_id, {}), "test_version": key[3],
                     "mode": mode, "variant": variant, "a": a, "b": b, "checks": checks,
                     "left_out": left_out, **verdict(a, b, checks)})
    rows.sort(key=lambda r: (rank(r), r["test_id"]))
    inc = {}
    for name in (baseline, candidate):
        rs = [r for row in rows for r in row["a" if name == baseline else "b"]["runs"]]
        x = sum(r["outcome"] == "inconclusive" for r in rs)
        inc[name] = {"x": x, "n": len(rs), "ci": wilson(x, len(rs))}
    ia, ib = inc[baseline], inc[candidate]
    rate = lambda d: d["x"] / d["n"] if d["n"] else 0.0
    inc_flag = None
    if ia["n"] and ib["n"] and ia["x"] * ib["n"] != ib["x"] * ia["n"]:
        inc_flag = ("differs" if separated(ia["ci"], ib["ci"]) else "looks different") + (
            f": {candidate} is inconclusive more often" if rate(ib) > rate(ia)
            else f": {candidate} is inconclusive less often")
    return {"baseline": baseline, "candidate": candidate, "rows": rows, "inconclusive": inc,
            "inconclusive_flag": inc_flag,
            "release": release(rows, target, rate(ib) <= rate(ia), baseline, candidate)}


def release(rows: list[dict], target: int | None, inc_ok: bool, baseline: str,
            candidate: str) -> dict:
    """D68 item 6: no regression on any test + improved on the target test + inconclusive
    rate not higher."""
    reasons, pending = [], []
    worse = [r for r in rows if r["word"] == "worse"]
    looks_worse = [r for r in rows if r.get("lean") == "worse"]
    tgt = next((r for r in rows if r["test_id"] == target and r["mode"] == "exact"), None) or \
        next((r for r in rows if r["test_id"] == target), None)
    if worse:
        reasons.append(f"regression on {len(worse)} test(s): " +
                       ", ".join(f"#{r['test_id']}" for r in worse))
    if looks_worse:
        pending.append(f"{len(looks_worse)} test(s) show no clear difference but a lower "
                       "pass rate, not settled: " +
                       ", ".join(f"#{r['test_id']}" for r in looks_worse))
    if tgt is None:
        pending.append("the target test has no comparable runs on both versions")
    elif tgt["word"] in ("worse",):
        pass  # already a regression
    elif tgt["word"] != "improved":
        pending.append(f"the target test #{tgt['test_id']} is '{tgt['word']}', not 'improved'")
    if not inc_ok:
        reasons.append(f"{candidate} is inconclusive more often than {baseline}")
    if reasons:
        return {"word": f"Don't release {candidate}", "reasons": reasons + pending}
    if pending:
        return {"word": "Not decided yet", "reasons": pending}
    return {"word": f"Release {candidate}",
            "reasons": [f"no regression on any test; improved on the target test "
                        f"#{tgt['test_id']}; inconclusive rate not higher"]}


def prompt_diff(a: str = "v1", b: str = "v2") -> list[dict]:
    """The two prompt files, line by line (D68 item 7)."""
    pa = (config.ROOT / "prompts" / f"{a}.md").read_text().splitlines()
    pb = (config.ROOT / "prompts" / f"{b}.md").read_text().splitlines()
    out = []
    for line in difflib.unified_diff(pa, pb, f"prompts/{a}.md", f"prompts/{b}.md", lineterm="", n=2):
        kind = ("head" if line.startswith(("---", "+++", "@@")) else
                "add" if line.startswith("+") else "del" if line.startswith("-") else "same")
        out.append({"kind": kind, "text": line})
    return out


def load_runs(conn) -> list[dict]:
    """Every database run with its newest result, its saved settings and test file hash."""
    rows = conn.execute(
        "SELECT r.run_id, r.test_id, r.test_version, r.agent_version, r.trigger_mode, "
        "r.variant_id, r.settings_json, r.created_at, res.outcome, res.evaluator_version "
        "FROM runs r LEFT JOIN results res ON res.id = ("
        "  SELECT id FROM results WHERE run_id = r.run_id ORDER BY id DESC LIMIT 1) "
        "ORDER BY r.id").fetchall()
    out = []
    for row in rows:
        d = dict(row)
        d["test_sha256"] = json.loads(d["settings_json"] or "{}").get("test_sha256")
        out.append(d)
    return out
