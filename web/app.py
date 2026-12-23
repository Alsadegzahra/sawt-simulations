"""The website, Task 1 screens (D46, D47, D48): Tests, New test, Review, Run.

Server-rendered HTML (Jinja2 templates in web/templates/) with HTMX for the live run view.
Every reviewer action saves a new test version (D33); nothing is edited in place.

    uv run uvicorn web.app:app --port 8000        then open http://127.0.0.1:8000
"""

import json
from pathlib import Path
from urllib.parse import quote, urlencode

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

import compare
import config
import convert
import dashboards
import db
import evaluator
import example
import history
import review
import run_engine

HERE = Path(__file__).parent
app = FastAPI(title="Sawt simulations")
app.mount("/static", StaticFiles(directory=config.ROOT / "web" / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")

# D48 (minimal): a "?" with 1-2 plain sentences, only for the 4 outcomes and the field labels.
HELP = {
    "pass": "Every check passed: the agent read back the details and got a clear yes before "
            "every booking, the booking is what the caller asked for, and the test situation "
            "really happened. Check the history: one pass can be luck.",
    "behavioural failure": "The agent did something wrong: e.g. booked without a read-back and "
                           "a clear yes, booked the wrong details, or claimed a booking that "
                           "doesn't exist. This counts even if a detail was misheard.",
    "execution failure": "The run itself broke (a crash in our code, an error, or a side that "
                         "never spoke), so it says nothing about the agent.",
    "inconclusive": "We can't tell: nothing wrong was found, but the test situation didn't "
                    "fully happen, or a check couldn't decide (each '?' says why).",
    "from_evidence": "Taken by code from the saved run (what was said, the tool calls). "
                     "Confirm it if it's right.",
    "ai_inferred": "Drafted by the AI from the conversation. Check it against its quote, then "
                   "confirm or edit it.",
    "default": "A project default, not taken from the conversation. Confirm it fits this test.",
    "from_policy": "Comes from the policy you picked. Pick another policy to change it.",
    "reviewer_confirmed": "A reviewer checked or edited this field.",
    "not_set": "Empty for now. It is filled when you pick a policy.",
}
templates.env.globals.update(CRITERIA=evaluator.CRITERIA, PRIORITY=evaluator.PRIORITY,
                             EVALUATOR=evaluator.EVALUATOR, HELP=HELP, POLICIES=config.POLICIES, VERSIONS=config.VERSIONS)
templates.env.filters["pretty"] = lambda v: json.dumps(v, indent=2, ensure_ascii=False)
templates.env.filters["short"] = lambda v: (v if isinstance(v, str)
                                            else json.dumps(v, ensure_ascii=False))


def page(request: Request, name: str, **ctx) -> HTMLResponse:
    return templates.TemplateResponse(request, name, ctx)


def back(url: str, error: str | None = None) -> RedirectResponse:
    return RedirectResponse(url + (f"?error={quote(error)}" if error else ""), status_code=303)


# --- 1. Tests --------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
def tests_page(request: Request, error: str | None = None):
    conn = db.connect()
    rows = []
    for t in db.list_tests(conn):
        v = db.latest_version(conn, t["id"])
        rows.append({"test": t, "version": v,
                     "history": history.summarise(db.runs_for_test(conn, t["id"]), v["version"])})
    return page(request, "tests.html", rows=rows, error=error, nav="tests")


@app.post("/example")
def load_example():
    if not example.EXAMPLE_RUN.exists():
        return back("/", f"the example run {example.EXAMPLE_RUN.name} is missing")
    return back(f"/tests/{example.load_example(db.connect())}")


# --- 2. New test -------------------------------------------------------------------

def saved_runs() -> list[str]:
    return sorted((d.name for d in config.RUNS_DIR.glob("*")
                   if (d / "events.jsonl").exists() and (d / "bookings.json").exists()),
                  reverse=True)


@app.get("/new", response_class=HTMLResponse)
def new_page(request: Request, error: str | None = None):
    return page(request, "new.html", runs=saved_runs(), error=error, nav="new")


@app.post("/new")
def new_test(run_id: str = Form(""), transcript: str = Form("")):
    conn = db.connect()
    try:
        if transcript.strip():
            test_id = convert.convert(conn, transcript_text=transcript)
        elif run_id and run_id in saved_runs():
            test_id = convert.convert(conn, run_dir=config.RUNS_DIR / run_id)
        else:
            return back("/new", "pick a saved run or paste a transcript")
    except Exception as e:
        return back("/new", f"conversion failed: {type(e).__name__}: {e}")
    return back(f"/tests/{test_id}")


# --- 3. Review ---------------------------------------------------------------------

def _quoted_lines(transcript: list[dict], fields: dict) -> set[int]:
    quotes = [convert._norm_quote(f["quote"]) for f in fields.values()
              if isinstance(f, dict) and f.get("quote")]
    quotes += [convert._norm_quote(f["ai_note"]["quote"]) for f in fields.values()
               if isinstance(f, dict) and isinstance(f.get("ai_note"), dict)
               and f["ai_note"].get("quote")]
    hit = set()
    for i, line in enumerate(transcript):
        norm = convert._norm_quote(line["text"])
        if any(q and (q in norm or norm in q) for q in quotes):
            hit.add(i)
    return hit


@app.get("/tests/{test_id}", response_class=HTMLResponse)
def review_page(request: Request, test_id: int, version: int | None = None,
                error: str | None = None):
    conn = db.connect()
    test = db.get_test(conn, test_id)
    latest = db.latest_version(conn, test_id)
    shown = db.get_version(conn, test_id, version) if version else latest
    source = db.get_source(conn, test["source_conversation_id"])
    checks = shown["checks"]
    variant_checks = {c["id"]: c for c in checks.get("variants", [])}
    runs = db.runs_for_test(conn, test_id)
    return page(request, "review.html", test=test, v=shown, latest=latest,
                editable=shown["version"] == latest["version"], source=source,
                quoted=_quoted_lines(source["transcript"], shown["fields"]),
                left=review.readiness_left(checks), checks=checks, variant_checks=variant_checks,
                versions=db.list_versions(conn, test_id),
                history=history.summarise(runs, latest["version"]), error=error, nav="tests")


def _action(test_id: int, fn, *args):
    try:
        fn(db.connect(), test_id, *args)
    except review.ReviewError as e:
        return back(f"/tests/{test_id}", str(e))
    except Exception as e:
        return back(f"/tests/{test_id}", f"{type(e).__name__}: {e}")
    return back(f"/tests/{test_id}")


@app.post("/tests/{test_id}/confirm")
def confirm(test_id: int, field: str = Form(...)):
    return _action(test_id, review.confirm, None if field == "__all__" else [field])


@app.post("/tests/{test_id}/edit")
def edit(test_id: int, field: str = Form(...), value_json: str = Form(...)):
    try:
        value = json.loads(value_json)
    except json.JSONDecodeError as e:
        return back(f"/tests/{test_id}", f"{field}: not valid JSON ({e})")
    return _action(test_id, review.set_field, field, value)


@app.post("/tests/{test_id}/policy")
def policy(test_id: int, policy_id: str = Form(...)):
    return _action(test_id, review.set_policy, policy_id)


@app.post("/tests/{test_id}/approve")
def approve(test_id: int, variant_id: str = Form(...)):
    return _action(test_id, review.approve_variants, [variant_id])


@app.post("/tests/{test_id}/ready")
def ready(test_id: int):
    return _action(test_id, review.mark_ready)


# --- 4. Run ------------------------------------------------------------------------

MAX_REPEATS = 20  # the form offers up to 5; "run N more" on the comparison page can ask for more


@app.get("/tests/{test_id}/run", response_class=HTMLResponse)
def run_page(request: Request, test_id: int, error: str | None = None):
    conn = db.connect()
    test, v = db.get_test(conn, test_id), db.latest_version(conn, test_id)
    batches = [b for b in run_engine.BATCHES.values() if b.test_id == test_id]
    return page(request, "run.html", test=test, v=v, usable=v["checks"].get("usable_variants", []),
                batches=batches, error=error, nav="tests")


@app.post("/tests/{test_id}/run")
async def start_run(request: Request, test_id: int):
    form = await request.form()
    agents = [a for a in form.getlist("agent") if a in config.VERSIONS]
    mode = form.get("mode", "exact")
    variant = form.get("variant") or None
    try:
        repeats = max(1, min(MAX_REPEATS, int(form.get("repeats", 1))))
    except ValueError:
        repeats = 1
    if not agents:
        return back(f"/tests/{test_id}/run", "pick at least one agent version")
    if mode == "variant" and not variant:
        return back(f"/tests/{test_id}/run", "variant mode needs an approved variant")
    try:
        batch = run_engine.start_batch(db.connect(), test_id, agents, mode,
                                       variant if mode == "variant" else None, repeats)
    except ValueError as e:
        return back(f"/tests/{test_id}/run", str(e))
    return back(f"/batches/{batch.id}")


@app.get("/batches/{batch_id}", response_class=HTMLResponse)
def batch_page(request: Request, batch_id: str):
    batch = run_engine.BATCHES.get(batch_id)
    if batch is None:
        return back("/", "that live view is gone (the server restarted); the runs are kept")
    return page(request, "batch.html", batch=batch, live=run_engine.live_lines, nav="tests")


@app.get("/batches/{batch_id}/status", response_class=HTMLResponse)
def batch_status(request: Request, batch_id: str):
    batch = run_engine.BATCHES.get(batch_id)
    if batch is None:
        return HTMLResponse("gone", status_code=286)
    resp = page(request, "batch_status.html", batch=batch, live=run_engine.live_lines)
    if batch.finished:
        resp.status_code = 286  # tells HTMX to stop polling
    return resp


def _current_result(run_id: str) -> dict | None:
    """The result the result page shows in full: the newest one with checks (DB, else file)."""
    run_dir = config.RUNS_DIR / run_id
    results = [dict(r) for r in db.connect().execute(
        "SELECT * FROM results WHERE run_id = ? ORDER BY id", (run_id,)).fetchall()]
    for r in results:
        r["flags"] = json.loads(r.pop("flags_json"))
        r["evidence"] = json.loads(r.pop("evidence_json"))
    if not results:
        saved = sorted(run_dir.glob("evaluation_v*.json"), key=lambda p: int(p.stem.rsplit("v", 1)[1]))
        if saved:
            r = json.loads(saved[-1].read_text())
            results = [dict(r, evaluator_version=r["evaluator"])]
    return results, next((r for r in reversed(results) if r["evidence"].get("checks")), None)


@app.post("/runs/{run_id}/review")
def add_review(run_id: str, choice: str = Form(...), reason: str = Form(""),
               reviewer: str = Form("")):
    """A reviewer's verdict on the result shown (D85): agree, or override to another outcome,
    with a one-line reason. Stored beside the evaluator's result, never instead of it."""
    if "/" in run_id or ".." in run_id or not (config.RUNS_DIR / run_id / "meta.json").exists():
        return Response("no such run", status_code=404)
    _, current = _current_result(run_id)
    if not current:
        return back(f"/runs/{run_id}", "this run has no evaluator result to review")
    try:
        db.add_review(db.connect(), run_id, current["evaluator_version"], current["outcome"],
                      choice, reason, reviewer)
    except ValueError as e:
        return back(f"/runs/{run_id}", str(e))
    return back(f"/runs/{run_id}#review")


@app.get("/runs/{run_id}", response_class=HTMLResponse)
def run_detail(request: Request, run_id: str, error: str | None = None):
    """T2c result page (D65): main outcome, every problem, the checklist, the evidence timeline."""
    run_dir = config.RUNS_DIR / run_id
    if "/" in run_id or ".." in run_id or not (run_dir / "meta.json").exists():
        return Response("no such run", status_code=404)
    meta = json.loads((run_dir / "meta.json").read_text())
    events = [json.loads(l) for l in (run_dir / "events.jsonl").read_text().splitlines()]
    results, current = _current_result(run_id)  # not in the database: the newest result file
    older = [r for r in results if r is not current]
    checks = current["evidence"]["checks"] if current else []
    timeline = _timeline(events, checks)
    reviews = db.reviews_for_run(db.connect(), run_id)
    mine = [r for r in reviews if current and r["evaluator_version"] == current["evaluator_version"]]
    return page(request, "run_detail.html", run_id=run_id, meta=meta, current=current,
                older=older, checks=checks, timeline=timeline, nav="tests", error=error,
                review=mine[-1] if mine else None, earlier_reviews=[r for r in reviews if r is not (mine[-1] if mine else None)],
                OUTCOMES=db.OUTCOMES)


def _alnum(text: str) -> str:
    return "".join(ch for ch in text.lower() if ch.isalnum())


def _timeline(events: list[dict], checks: list[dict]) -> list[dict]:
    """Turns with tool calls between them; what the other side heard; the checks that used
    each moment (D65). Turn numbers are the evaluator's (the order speech finished)."""
    said_idx = [i for i, e in enumerate(events) if e["type"] == "said"]
    rows, turn = [], 0
    for i, e in enumerate(events):
        if e["type"] == "said":
            turn += 1
            nxt = next((events[j]["t"] for j in said_idx if j > i), float("inf"))
            other = "digital_human" if e["side"] == "agent" else "agent"
            heard = " ".join(h["text"] for h in events if h["type"] == "stt_heard"
                             and h["side"] == other and e["t"] - 15 < h["t"] < nxt
                             and h["t"] > max([events[j]["t"] for j in said_idx if j < i] or [-1]))
            rows.append({"kind": "said", "turn": turn, "side": e["side"], "text": e["text"],
                         "t": e["t"], "heard": heard,
                         "differs": bool(heard) and _alnum(heard) != _alnum(e["text"]),
                         "interrupted": e.get("interrupted"), "checks": []})
        elif e["type"] in ("tool_call", "tool_result", "tool_error"):
            rows.append({"kind": e["type"], "t": e["t"], "name": e["name"],
                         "detail": e.get("args") or e.get("result") or e.get("error"),
                         "refused": e["type"] == "tool_error", "checks": [], "turn": None})
    for r in rows:
        r["anchor"] = f"turn-{r['turn']}" if r["kind"] == "said" else f"t-{r['t']}".replace(".", "_")
    for c in checks:
        ev, first = c.get("evidence", {}), []
        q = _alnum(ev.get("quote") or "")
        tc = ev.get("tool_call") or {}
        quoted = [r for r in rows if r["kind"] == "said" and q and q in _alnum(r["text"] + " " + r["heard"])]
        called = [r for r in rows if r["kind"] == "tool_call" and tc.get("t") is not None
                  and abs(r["t"] - tc["t"]) < 1e-6]
        turned = [r for r in rows if r["kind"] == "said" and r["turn"] == ev.get("turn")]
        for r in quoted + called + turned:  # most specific first: the quote, the call, the turn
            if c["id"] not in r["checks"]:
                r["checks"].append(c["id"])
                first.append(r["anchor"])
        c["anchor"] = first[0] if first else None
    return rows


def check_anchor(c: dict, timeline: list[dict]) -> str | None:
    """Where clicking a check jumps to: its quote, else its tool call, else its turn."""
    return c.get("anchor")


templates.env.globals["check_anchor"] = check_anchor


# --- Comparison (T2d, D68, D69) ------------------------------------------------------

@app.get("/compare", response_class=HTMLResponse)
def compare_page(request: Request, baseline: str = "v1", candidate: str = "v2",
                 target: int | None = None):
    conn = db.connect()
    if baseline not in config.VERSIONS or candidate not in config.VERSIONS:
        return Response("unknown agent version", status_code=400)
    tests = {t["id"]: t for t in db.list_tests(conn)}
    target = target or example.existing(conn)
    res = compare.compare(compare.load_runs(conn), tests, baseline, candidate, target)
    for r in res["rows"]:  # D86: the status of the test version actually compared
        r["test_status"] = db.get_version(conn, r["test_id"], r["test_version"])["status"]
    n_runs = sum(r["a"]["total"] + r["b"]["total"] for r in res["rows"])
    sizes = [s["total"] for r in res["rows"] for s in (r["a"], r["b"])]
    return page(request, "compare.html", res=res, tests=tests, target=target,
                runs_range=(min(sizes), max(sizes)) if sizes else (0, 0),
                diff=compare.prompt_diff(baseline, candidate), n_runs=n_runs,
                PASS_K=compare.PASS_K, nav="compare")


# --- Dashboards (T2e, D70) --------------------------------------------------------------

COLOURS = {"pass": "#c9d1da", "behavioural failure": "#c62828", "inconclusive": "#e0a800",
           "execution failure": "#8a6d00"}  # colour only for problems (D70)


def _dash_ctx(request: Request):
    f = {k: v for k, v in request.query_params.items() if k in dashboards.FILTERS and v}
    b = dashboards.board(f)
    conn = db.connect()
    tests = {t["id"]: t for t in db.list_tests(conn)}
    return b, dict(f=b.filters, opts=b.options(), tests=tests,
                   qs=("?" + urlencode(b.filters)) if b.filters else "")


@app.get("/quality", response_class=HTMLResponse)
def quality_page(request: Request, target: int | None = None):
    b, ctx = _dash_ctx(request)
    target = target or example.existing(db.connect())
    q = dashboards.quality(b, target)
    return page(request, "quality.html", q=q, target=target, trust=q["trust"], colours=COLOURS,
                outcome_groups={v: q["outcomes"][v] for v in q["versions"]}, nav="quality", **ctx)


@app.get("/health", response_class=HTMLResponse)
def health_page(request: Request):
    b, ctx = _dash_ctx(request)
    h = dashboards.health(b)
    return page(request, "health.html", h=h, trust=h["trust"], nav="health", **ctx)


@app.get("/numbers/{key:path}", response_class=HTMLResponse)
def numbers_page(request: Request, key: str):
    b, ctx = _dash_ctx(request)
    runs = dashboards.runs_for(b, key)
    base = key.split(":")[1] if key.startswith("fails:") else None
    anchor = (f"#check-{base}.1" if base in ("read_back", "clear_yes")
              else f"#check-{base}" if base else "")
    return page(request, "numbers.html", key=key, runs=runs, anchor=anchor, nav="", **ctx)
