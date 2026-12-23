"""The two dashboards (T2e, D70): "Is v2 better, and can I trust it?" and "Is the testing machine
working?".

What it does: loads every database run with its newest result, applies the filters, and
computes each number on both pages. Every number is a `Num` that remembers the runs behind it
(`key` -> run ids), so the website can list them and each run links to its evidence.

Latency and cost need the per-turn metrics and model usage that runs record since D74; older
runs are counted as "not recorded".
"""

import json
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import compare
import config
import db

FILTERS = ("agent", "test", "test_version", "mode", "outcome", "evaluator", "date_from", "date_to")
POLICY = ("read_back", "clear_yes")


@dataclass
class Num:
    """A count with the runs behind it: x of n, clickable."""
    key: str
    ids: list[str] = field(default_factory=list)
    n: int = 0

    @property
    def x(self) -> int:
        return len(self.ids)

    @property
    def ci(self):
        return compare.wilson(self.x, self.n)


class Board:
    """All runs after the filters, and every number keyed so it can be listed."""

    def __init__(self, conn, filters: dict):
        self.filters = {k: v for k, v in filters.items() if k in FILTERS and v not in (None, "")}
        self.all = load(conn)
        self.reviews = db.latest_reviews(conn)  # (run, evaluator version) -> newest review (D85)
        self.runs = [r for r in self.all if self._keep(r)]
        self.by_id = {r["run_id"]: r for r in self.runs}
        self.nums: dict[str, Num] = {}

    def _keep(self, r: dict) -> bool:
        f = self.filters
        return ((not f.get("agent") or r["agent_version"] == f["agent"])
                and (not f.get("test") or str(r["test_id"]) == str(f["test"]))
                and (not f.get("test_version") or str(r["test_version"]) == str(f["test_version"]))
                and (not f.get("mode") or r["mode_label"] == f["mode"])
                and (not f.get("outcome") or r["outcome"] == f["outcome"])
                and (not f.get("evaluator") or r["evaluator_version"] == f["evaluator"])
                and (not f.get("date_from") or r["created_at"][:10] >= f["date_from"])
                and (not f.get("date_to") or r["created_at"][:10] <= f["date_to"]))

    def num(self, key: str, runs: list[dict], pred, n: int | None = None) -> Num:
        out = Num(key, [r["run_id"] for r in runs if pred(r)], len(runs) if n is None else n)
        self.nums[key] = out
        return out

    def options(self) -> dict:
        col = lambda k: sorted({r[k] for r in self.all if r[k] is not None}, key=str)
        return {"agent": col("agent_version"), "test": col("test_id"),
                "test_version": col("test_version"), "mode": col("mode_label"),
                "outcome": col("outcome"), "evaluator": col("evaluator_version")}


# --- loading -------------------------------------------------------------------------

def load(conn) -> list[dict]:
    rows = conn.execute(
        "SELECT r.run_id, r.test_id, r.test_version, r.agent_version, r.trigger_mode, "
        "r.variant_id, r.settings_json, r.created_at, r.end_reason, res.outcome, "
        "res.evaluator_version, res.why, res.flags_json, res.evidence_json "
        "FROM runs r LEFT JOIN results res ON res.id = ("
        "  SELECT id FROM results WHERE run_id = r.run_id ORDER BY id DESC LIMIT 1) "
        "ORDER BY r.id").fetchall()
    out = []
    for row in rows:
        d = dict(row)
        d["flags"] = json.loads(d.pop("flags_json") or "[]")
        ev = json.loads(d.pop("evidence_json") or "{}")
        d["checks"] = ev.get("checks") or []
        d["test_sha256"] = json.loads(d["settings_json"] or "{}").get("test_sha256")
        d["mode_label"] = d["trigger_mode"] + (f" {d['variant_id']}" if d["variant_id"] else "")
        d["dir"] = config.RUNS_DIR / d["run_id"]
        out.append(d)
    return out


def verdicts(r: dict, base: str) -> list[str]:
    return [c["verdict"] for c in r["checks"] if c["id"].split(".")[0] == base]


def policy_state(r: dict) -> str | None:
    """followed / broken / unsure, or None when no create_booking was attempted."""
    v = verdicts(r, "read_back") + verdicts(r, "clear_yes")
    if not v:
        return None
    if "fail" in v:
        return "broken"
    return "unsure" if "?" in v else "followed"


def goal_state(r: dict) -> str | None:
    v = verdicts(r, "goal_met")
    return {"pass": "met", "fail": "not met", "?": "unsure"}.get(v[0]) if v else None


def not_exercised(r: dict) -> bool:
    return any(c["verdict"] != "pass" and c["id"] in ("trigger", "on_script")
               or c.get("why_unsure") == "test not exercised" for c in r["checks"])


def evaluator_issue(r: dict) -> bool:
    return any(c.get("why_unsure") == "evaluator error" for c in r["checks"])


def events(r: dict) -> list[dict]:
    f = Path(r["dir"]) / "events.jsonl"
    return [json.loads(l) for l in f.read_text().splitlines()] if f.exists() else []


def pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    if len(values) == 1:
        return values[0]
    return statistics.quantiles(values, n=100, method="inclusive")[int(q) - 1]


# --- per-run measurements (D74 metrics) ------------------------------------------------

def latency(r: dict) -> dict | None:
    """Reply latency per agent turn: the caller stopped speaking -> the agent started; and its
    parts (end of turn, transcription, LLM first token, TTS first audio). None if not recorded."""
    evs = events(r)
    turns = [e for e in evs if e["side"] == "agent" and e["type"] in ("heard_turn", "said")
             and e.get("metrics")]
    if not turns:
        return None
    out = defaultdict(list)
    last_user = None
    for e in turns:
        m = e["metrics"]
        if e["type"] == "heard_turn":
            last_user = m
            for k in ("end_of_turn_delay", "transcription_delay"):
                if m.get(k) is not None:
                    out[k].append(m[k])
        else:
            for k in ("llm_node_ttft", "tts_node_ttfb"):
                if m.get(k) is not None:
                    out[k].append(m[k])
            if last_user and m.get("started_speaking_at") and last_user.get("stopped_speaking_at"):
                gap = m["started_speaking_at"] - last_user["stopped_speaking_at"]
                if 0 <= gap < 60:
                    out["reply"].append(gap)
            last_user = None
    return dict(out)


def cost(r: dict) -> dict | None:
    """Estimated cost of one run from the recorded model usage and config.PRICES."""
    usage = [e for e in events(r) if e["type"] == "usage"]
    if not usage:
        return None
    total, parts = 0.0, Counter()
    for e in usage:  # one per side, for that side's whole session
        for u in e["usage"]:
            p = config.PRICES.get(u.get("model"), {})
            if "per_minute" in p:
                c = u.get("audio_duration", 0) / 60 * p["per_minute"]
            else:
                cached = u.get("input_cached_tokens", 0)
                c = ((u.get("input_tokens", 0) - cached) * p.get("input", 0)
                     + cached * p.get("cached", 0) + u.get("output_tokens", 0) * p.get("output", 0)) / 1e6
            parts[f"{e['side']}: {u.get('type', '')} {u.get('model')}"] += c
            total += c
    return {"total": total, "parts": dict(parts)}


# --- agent quality -----------------------------------------------------------------------

def quality(b: Board, target: int | None) -> dict:
    versions = sorted({r["agent_version"] for r in b.runs})
    per = {v: [r for r in b.runs if r["agent_version"] == v] for v in versions}
    cmp = compare.compare(b.runs, {}, "v1", "v2", target)
    cards = {}
    for v, rs in per.items():
        pol = [r for r in rs if policy_state(r) in ("followed", "broken")]
        goal = [r for r in rs if goal_state(r) in ("met", "not met")]
        by_test = defaultdict(list)
        for r in rs:
            by_test[r["test_id"]].append(r)
        cards[v] = {
            "policy": b.num(f"policy_followed:{v}", pol, lambda r: policy_state(r) == "followed"),
            "goal": b.num(f"goal_met:{v}", goal, lambda r: goal_state(r) == "met"),
            "inconclusive": b.num(f"inconclusive:{v}", rs, lambda r: r["outcome"] == "inconclusive"),
            "all_passed": _tests_all_passed(b, v, by_test),
            "overridden": b.num(f"reviews_overridden:{v}", reviewed(b, rs),
                                lambda r: review_of(b, r)["verdict"] == "override"),
        }
    matrix = {}
    for v, rs in per.items():
        cells = {}
        for p in ("followed", "broken", "unsure", None):
            for g in ("met", "not met", "unsure", None):
                n = b.num(f"matrix:{v}:{p}:{g}", rs,
                          lambda r, p=p, g=g: policy_state(r) == p and goal_state(r) == g, len(rs))
                if n.x:
                    cells[(p or "no booking attempt", g or "not checked")] = n
        matrix[v] = cells
    outcomes = {v: {o: b.num(f"outcome:{v}:{o}", rs, lambda r, o=o: r["outcome"] == o)
                    for o in ("pass", "behavioural failure", "inconclusive", "execution failure")}
                for v, rs in per.items()}
    fails = []
    bases = [c[0] for c in _criteria()]
    for base in bases:
        row = {"check": base, "label": dict((c[0], c[1]) for c in _criteria())[base], "per": {}}
        for v, rs in per.items():
            applies = [r for r in rs if verdicts(r, base)]
            row["per"][v] = b.num(f"fails:{base}:{v}", applies, lambda r: "fail" in verdicts(r, base))
        if any(n.x for n in row["per"].values()):
            fails.append(row)
    fails.sort(key=lambda row: -max(n.x for n in row["per"].values()))
    lat = {}
    for v, rs in per.items():
        vals, recorded = [], []
        for r in rs:
            m = latency(r)
            if m:
                recorded.append(r)
                vals += m.get("reply", [])
        lat[v] = {"p50": pct(vals, 50), "p95": pct(vals, 95), "turns": len(vals),
                  "runs": b.num(f"latency_recorded:{v}", rs, lambda r, ids={x['run_id'] for x in recorded}: r["run_id"] in ids)}
    return {"versions": versions, "compare": cmp, "cards": cards, "matrix": matrix,
            "outcomes": outcomes, "fails": fails, "latency": lat,
            "facts": fact_accuracy(b, per), "trust": trust(b)}


def review_of(b: Board, r: dict) -> dict | None:
    """The newest reviewer verdict on the result this run is counted with (D85)."""
    return b.reviews.get((r["run_id"], r["evaluator_version"]))


def reviewed(b: Board, rs: list[dict]) -> list[dict]:
    return [r for r in rs if review_of(b, r)]


def _criteria():
    import evaluator
    return evaluator.CRITERIA


def _tests_all_passed(b: Board, v: str, by_test: dict) -> Num:
    ids = [rs[-1]["run_id"] for t, rs in by_test.items() if all(r["outcome"] == "pass" for r in rs)]
    runs_of = [r["run_id"] for t, rs in by_test.items() if all(r["outcome"] == "pass" for r in rs)
               for r in rs]
    out = Num(f"all_passed:{v}", runs_of, len(by_test))
    out.tests = len(ids)
    b.nums[out.key] = out
    return out


def fact_accuracy(b: Board, per: dict) -> dict:
    """Per field: bookings whose value equals what the caller asked, from the evaluator's
    booking check (a field named in its failure reason was wrong)."""
    import convert
    out = {}
    for v, rs in per.items():
        row = {}
        booked = [r for r in rs if verdicts(r, "booking_matches") and verdicts(r, "booking_matches")[0] in ("pass", "fail")]
        for k in convert.FACT_KEYS:
            def right(r, k=k):
                c = next(c for c in r["checks"] if c["id"] == "booking_matches")
                return c["verdict"] == "pass" or not any(part.strip().startswith(f"{k}:")
                                                         for part in c["reason"].split(";"))
            row[k] = b.num(f"fact:{v}:{k}", booked, right)
        out[v] = row
    return out


def trust(b: Board) -> dict:
    rs = b.runs
    two_key = lambda r: any(c.get("why_unsure") == "code and AI disagree" for c in r["checks"])
    unsure = lambda r: any(c.get("why_unsure") == "judge unsure" for c in r["checks"])
    broken = lambda r: any("broken answer" in c["reason"] for c in r["checks"])
    judged = [r for r in rs if any("ai_judge" in c["decided_by"] for c in r["checks"]
                                   if c["verdict"] != "n/a")]
    evs = Counter(r["evaluator_version"] for r in rs)
    return {"evaluators": dict(evs),
            "two_key": b.num("trust:two_key", judged, two_key),
            "unsure": b.num("trust:judge_unsure", judged, unsure),
            "broken": b.num("trust:broken", judged, broken),
            "errors": b.num("trust:evaluator_error", rs, evaluator_issue),
            "review": b.num("trust:needs_review", rs, lambda r: two_key(r) or unsure(r)),
            "consistency": judge_consistency(), "human": human_agreement()}


def judge_consistency() -> dict | None:
    f = config.ROOT / "data" / "judge_consistency.json"
    return json.loads(f.read_text()) if f.exists() else None


def human_agreement() -> dict | None:
    """Agreement with human labels: from the scored human sheet, when Zahra has scored it."""
    f = config.ROOT / "benchmark" / "results" / "human_agreement.json"
    return json.loads(f.read_text()) if f.exists() else None


# --- system health -----------------------------------------------------------------------

def health(b: Board) -> dict:
    rs = b.runs
    stt = lambda r: any(f.startswith("STT mismatch") for f in r["flags"])
    cards = {"execution": b.num("health:execution", rs, lambda r: r["outcome"] == "execution failure"),
             "not_exercised": b.num("health:not_exercised", rs, not_exercised),
             "evaluator": b.num("health:evaluator", rs, lambda r: evaluator_issue(r) or r["outcome"] is None),
             "stt": b.num("health:stt", rs, stt)}
    causes = Counter()
    for r in rs:
        if r["outcome"] == "execution failure":
            c = next((c["reason"] for c in r["checks"] if c["id"] == "run_health"
                      and c["verdict"] == "fail"), r["why"] or "unknown")
            causes[c.split(";")[0]] += 1
    status = [{"cause": c, "num": b.num(f"cause:{i}", rs, lambda r, c=c: r["outcome"] == "execution failure" and
                                       (next((x["reason"] for x in r["checks"] if x["id"] == "run_health" and x["verdict"] == "fail"), r["why"] or "unknown").split(";")[0] == c))}
              for i, (c, _) in enumerate(causes.most_common())]
    outcome_rows = [{"cause": o, "num": b.num(f"status:{o}", rs, lambda r, o=o: r["outcome"] == o)}
                    for o in ("pass", "behavioural failure", "inconclusive", "execution failure", None)]
    validity = []
    for cid in ("trigger", "on_script"):
        applies = [r for r in rs if verdicts(r, cid)]
        validity.append({"check": cid, "label": dict((c[0], c[1]) for c in _criteria())[cid],
                         **{v: b.num(f"validity:{cid}:{v}", applies, lambda r, v=v: v in verdicts(r, cid))
                            for v in ("pass", "fail", "?")}})
    goal_ne = b.num("validity:goal_not_exercised", rs, lambda r: any(
        c["id"] == "goal_met" and c.get("why_unsure") == "test not exercised" for c in r["checks"]))
    fields = Counter(f.split(":")[1].strip() for r in rs for f in r["flags"] if f.startswith("STT mismatch"))
    stt_rows = [{"field": k, "num": b.num(f"stt:{k}", rs, lambda r, k=k: any(
        f.startswith(f"STT mismatch: {k}:") for f in r["flags"]))} for k, _ in fields.most_common()]
    # latency breakdown, retries, cost
    parts = defaultdict(list)
    recorded = []
    for r in rs:
        m = latency(r)
        if m:
            recorded.append(r["run_id"])
            for k, v in m.items():
                parts[k] += v
    breakdown = [{"part": k, "p50": pct(parts[k], 50), "p95": pct(parts[k], 95), "n": len(parts[k])}
                 for k in ("end_of_turn_delay", "transcription_delay", "llm_node_ttft", "tts_node_ttfb", "reply")]
    lat_runs = b.num("latency:recorded", rs, lambda r: r["run_id"] in recorded)
    retry = lambda r: len([c for c in r["checks"] if c["id"].startswith("read_back.")]) > 1
    refused = lambda r: any(e["type"] == "tool_error" for e in events(r))
    retries = {"attempts": b.num("retries:booking_attempts", rs, retry),
               "tool_errors": b.num("retries:tool_errors", rs, refused)}
    costs = {r["run_id"]: cost(r) for r in rs}
    priced = [c["total"] for c in costs.values() if c]
    cost_box = {"n": b.num("cost:recorded", rs, lambda r: bool(costs[r["run_id"]])),
                "mean": statistics.mean(priced) if priced else None,
                "p95": pct(priced, 95), "total": sum(priced) if priced else None}
    # chart: trigger not exercised over time (by hour)
    buckets = defaultdict(list)
    for r in rs:
        buckets[r["created_at"][:13]].append(r)
    over_time = [{"bucket": k, "num": b.num(f"ne_time:{k}", v, not_exercised)}
                 for k, v in sorted(buckets.items())]
    return {"cards": cards, "causes": status, "outcomes": outcome_rows, "validity": validity,
            "goal_ne": goal_ne, "stt": stt_rows, "breakdown": breakdown, "lat_runs": lat_runs,
            "retries": retries, "cost": cost_box, "over_time": over_time, "trust": trust(b)}


def runs_for(b: Board, key: str) -> list[dict]:
    """The runs behind a number (after computing both pages)."""
    quality(b, None)
    health(b)
    n = b.nums.get(key)
    return [b.by_id[i] for i in (n.ids if n else []) if i in b.by_id]


def board(filters: dict) -> Board:
    return Board(db.connect(), filters)
