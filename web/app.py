"""The website, Task 1 screens (D46, D47, D48): Tests, New test, Review, Run.

Server-rendered HTML (Jinja2 templates in web/templates/) with HTMX for the live run view.
Every reviewer action saves a new test version (D33); nothing is edited in place.

    uv run uvicorn web.app:app --port 8000        then open http://127.0.0.1:8000
"""

import json
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

import config
import convert
import db
import example
import history
import review
import run_engine

HERE = Path(__file__).parent
app = FastAPI(title="Sawt simulations")
app.mount("/static", StaticFiles(directory=config.ROOT / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")

# D48 (minimal): a "?" with 1-2 plain sentences, only for the 4 outcomes and the field labels.
HELP = {
    "pass": "The agent read back the details and got a yes before booking, and the test "
            "situation really happened. Check the history: one pass can be luck.",
    "behavioural failure": "The agent broke the policy, e.g. it booked before reading back the "
                           "details and getting a yes. This counts even if a detail was misheard.",
    "execution failure": "The run itself broke (a crash in our code, an error, or a side that "
                         "never spoke), so it says nothing about the agent.",
    "inconclusive": "We can't tell: no rule was broken, but the test situation didn't fully "
                    "happen (e.g. a detail was misheard) or no booking was made.",
    "from_evidence": "Taken by code from the saved run (what was said, the tool calls). "
                     "Confirm it if it's right.",
    "ai_inferred": "Drafted by the AI from the conversation. Check it against its quote, then "
                   "confirm or edit it.",
    "default": "A project default, not taken from the conversation. Confirm it fits this test.",
    "from_policy": "Comes from the policy you picked. Pick another policy to change it.",
    "reviewer_confirmed": "A reviewer checked or edited this field.",
    "not_set": "Empty for now. It is filled when you pick a policy.",
}
templates.env.globals.update(HELP=HELP, POLICIES=config.POLICIES, VERSIONS=config.VERSIONS)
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
        repeats = max(1, min(5, int(form.get("repeats", 1))))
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


@app.get("/runs/{run_id}", response_class=HTMLResponse)
def run_detail(request: Request, run_id: str):
    run_dir = config.RUNS_DIR / run_id
    if "/" in run_id or ".." in run_id or not (run_dir / "meta.json").exists():
        return Response("no such run", status_code=404)
    meta = json.loads((run_dir / "meta.json").read_text())
    events = [json.loads(l) for l in (run_dir / "events.jsonl").read_text().splitlines()]
    conn = db.connect()
    results = [dict(r) for r in conn.execute(
        "SELECT * FROM results WHERE run_id = ? ORDER BY id", (run_id,)).fetchall()]
    for r in results:
        r["flags"] = json.loads(r.pop("flags_json"))
        r["evidence"] = json.loads(r.pop("evidence_json"))
    trig = sorted(run_dir.glob("trigger_check_v*.json"), key=lambda p: int(p.stem.rsplit("v", 1)[1]))
    shown = [e for e in events if e["type"] in ("said", "tool_call", "tool_result", "tool_error")]
    return page(request, "run_detail.html", run_id=run_id, meta=meta, events=shown,
                results=results, trigger=json.loads(trig[-1].read_text()) if trig else None,
                nav="tests")
