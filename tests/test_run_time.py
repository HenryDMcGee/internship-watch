"""BR-002 (issues/run-time.md): the daily search always finishes, and never throws
away what it found. Each test names the acceptance criterion it pins down."""
import asyncio
import json
import re
from pathlib import Path

import pytest

import job.run as run_module
from job.agent import client as agent_client
from job.agent import discovery as discovery_mod
from job.agent import pipeline as pipeline_mod
from job.agent.budgets import BudgetStatus
from job.agent.client import ClaudeLimitError, ClaudeStepResult
from job.agent.discovery import run_discovery
from job.fetchers import careers_pages as cp

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = (ROOT / ".github/workflows/daily-search.yml", ROOT / "docs/pending-workflows/daily-search.yml")

TITLES_DOC = {"titles": [{"title": "PM Intern", "active": True}], "exclude_words": []}
LOCATIONS = {"countries": ["US"], "include_remote": False}
SETTINGS = {
    "daily_usd_budget": 10.0, "monthly_usd_budget": 100.0, "daily_search_budget": 100,
    "share_discovery": 0.60, "share_scout": 0.20,
    "share_classification": 0.15, "share_improvement": 0.05,
    "model_discovery": "sonnet", "model_scout": "sonnet", "model_classification": "haiku",
    "model_improvement": "sonnet", "search_limit_per_run": 35, "search_limit_per_company": 5,
}


def run(coro):
    return asyncio.run(coro)


def _companies(n):
    return [{"id": i, "name": f"Company {i:03d}", "rank": i} for i in range(1, n + 1)]


def _batch_names(prompt):
    return [n.strip() for n in re.search(r"watch list: (.*?)\.\nLook only", prompt, re.S).group(1).split(";")]


def _reply(names, *, with_posting=False):
    entries = []
    for n in names:
        postings = "none found"
        if with_posting:
            slug = n.lower().replace(" ", "-")
            postings = [{"title": "PM Intern", "url": f"https://jobs.example/{slug}", "location_text": "New York, NY"}]
        entries.append({"company_name": n, "searched": True, "queries": [f"{n} MBA PM intern"], "postings": postings})
    return json.dumps({"companies": entries})


class FakeClock:
    def __init__(self, start=0.0):
        self.now = start

    def __call__(self):
        return self.now


def _timed_fake(clock, *, seconds_per_call, with_posting=False):
    """A discovery `run_claude` stand-in where every call takes `seconds_per_call`."""
    calls = []

    def fake(step, prompt, *, model, **kw):
        names = _batch_names(prompt)
        calls.append({"names": names, "kw": kw})
        clock.now += seconds_per_call
        return ClaudeStepResult(step=step, model=model, web_searches=len(names),
                                text=_reply(names, with_posting=with_posting))

    fake.calls = calls
    return fake


# --- 1, 2: the workflow ------------------------------------------------------------

@pytest.mark.parametrize("path", WORKFLOWS, ids=["installed", "pending"])
def test_daily_search_workflow_allows_two_hours(path):
    """Criterion 1."""
    text = path.read_text()
    assert re.search(r"^\s*timeout-minutes:\s*120\s*$", text, re.M), f"{path} must set timeout-minutes: 120"


@pytest.mark.parametrize("path", WORKFLOWS, ids=["installed", "pending"])
def test_daily_job_step_writes_its_output_unbuffered(path):
    """Criterion 2: a cancelled run's log must show how far it got."""
    text = path.read_text()
    step = text[text.index("- name: Run the daily job"):text.index("run: python -m job.run")]
    assert re.search(r'PYTHONUNBUFFERED:\s*"?1"?', step)


# --- 3, 4, 5: the discovery time limit ---------------------------------------------

def test_discovery_minutes_per_run_defaults_to_45(empty_db):
    """Criterion 3."""
    row = run(empty_db.first("SELECT discovery_minutes_per_run FROM budget_settings WHERE id = 1"))
    assert row["discovery_minutes_per_run"] == 45


def test_discovery_stops_starting_batches_at_its_deadline():
    """Criterion 4: 60 companies make 3 batches; each call takes 25 minutes and the
    limit is 45, so the third batch is never started and nothing is retried."""
    clock = FakeClock()
    fake = _timed_fake(clock, seconds_per_call=1500)
    report = run_discovery(
        _companies(60), TITLES_DOC, LOCATIONS, None, model="sonnet", run_claude=fake,
        search_limit_per_run=500, deadline=45 * 60, clock=clock, time_limit_minutes=45,
    )
    assert len(fake.calls) == 2
    assert report.out_of_time is True
    assert len(report.unsearched) == 20
    assert "45-minute limit" in report.failed_reason
    assert "20 companies left for the next run" in report.failed_reason


def test_discovery_with_time_to_spare_runs_every_batch():
    clock = FakeClock()
    fake = _timed_fake(clock, seconds_per_call=60)
    report = run_discovery(
        _companies(60), TITLES_DOC, LOCATIONS, None, model="sonnet", run_claude=fake,
        search_limit_per_run=500, deadline=45 * 60, clock=clock, time_limit_minutes=45,
    )
    assert len(fake.calls) == 3
    assert report.out_of_time is False
    assert report.unsearched == []


def test_a_batch_started_near_the_deadline_gets_the_time_left_as_its_timeout():
    """Criterion 5."""
    clock = FakeClock()
    fake = _timed_fake(clock, seconds_per_call=10)
    run_discovery(
        _companies(5), TITLES_DOC, LOCATIONS, None, model="sonnet", run_claude=fake,
        search_limit_per_run=500, deadline=600, clock=clock, time_limit_minutes=10,
    )
    assert fake.calls[0]["kw"].get("timeout") == 600


def test_a_batch_with_more_than_the_step_timeout_left_keeps_the_normal_timeout():
    clock = FakeClock()
    fake = _timed_fake(clock, seconds_per_call=10)
    run_discovery(
        _companies(5), TITLES_DOC, LOCATIONS, None, model="sonnet", run_claude=fake,
        search_limit_per_run=500, deadline=45 * 60, clock=clock, time_limit_minutes=45,
    )
    assert "timeout" not in fake.calls[0]["kw"]


def test_the_daily_run_gives_discovery_its_minutes_from_settings(empty_db, monkeypatch):
    """Criterion 3: the deadline is `discovery_minutes_per_run` from when discovery starts."""
    run(empty_db.run("INSERT INTO companies (name, status) VALUES ('Acme', 'pinned')"))
    run_id = run(empty_db.run("INSERT INTO runs (kind, started_at, status) VALUES ('daily', '2026-12-22T08:00:00', 'running')"))
    monkeypatch.setattr(pipeline_mod, "clock", lambda: 5000.0)
    seen = {}

    def fake_run_discovery(companies, titles_doc, locations_setting, search_plan, **kw):
        seen.update(kw)
        return kw["report"]

    monkeypatch.setattr(discovery_mod, "run_discovery", fake_run_discovery)
    settings = dict(SETTINGS, discovery_minutes_per_run=30)
    run(pipeline_mod.run_agent_steps(
        empty_db, run_id=run_id, companies=[{"id": 1, "name": "Acme", "feed_type": None}],
        titles_doc=TITLES_DOC, locations_setting=LOCATIONS, budget_settings=settings,
        status=BudgetStatus(settings=settings), today="2026-12-22", now_iso="2026-12-22T08:00:00",
        run_claude=lambda step, prompt, *, model, **kw: ClaudeStepResult(step=step, model=model, text="{}"),
    ))
    assert seen["deadline"] == 5000.0 + 30 * 60
    assert seen["time_limit_minutes"] == 30


# --- 6, 7: saving as each batch finishes -------------------------------------------

def test_on_batch_is_called_once_per_finished_batch_with_its_results_and_usage():
    """Criterion 6."""
    clock = FakeClock()
    fake = _timed_fake(clock, seconds_per_call=1, with_posting=True)
    seen = []
    report = run_discovery(
        _companies(40), TITLES_DOC, LOCATIONS, None, model="sonnet", run_claude=fake,
        search_limit_per_run=500, on_batch=seen.append,
    )
    assert len(seen) == 2
    for done, call in zip(seen, fake.calls):
        assert {r["company_name"] for r in done.results} == set(call["names"])
        assert len(done.usage) == 1
        assert done.searched_ids == {c["id"] for c in _companies(40) if c["name"] in call["names"]}
    assert report.usage == []
    assert len(report.results) == 40


def test_postings_from_finished_batches_are_kept_when_a_later_batch_hits_a_limit(empty_db):
    """Criterion 7: batch 1 finds postings, batch 2 hits a usage limit. Batch 1's
    postings and usage are already saved."""
    for i in range(1, 41):
        run(empty_db.run("INSERT INTO companies (name, status) VALUES (?, 'pinned')", f"Company {i:03d}"))
    run_id = run(empty_db.run("INSERT INTO runs (kind, started_at, status) VALUES ('daily', '2026-12-22T08:00:00', 'running')"))
    discovery_calls = []

    def fake(step, prompt, *, model, **kw):
        if step == "discovery":
            discovery_calls.append(step)
            if len(discovery_calls) == 2:
                raise ClaudeLimitError("usage limit reached")
            return ClaudeStepResult(step=step, model=model, web_searches=20,
                                    text=_reply(_batch_names(prompt), with_posting=True))
        return ClaudeStepResult(step=step, model=model, text="{}")

    companies = [{"id": i, "name": f"Company {i:03d}", "feed_type": None} for i in range(1, 41)]
    outcome = run(pipeline_mod.run_agent_steps(
        empty_db, run_id=run_id, companies=companies,
        titles_doc=TITLES_DOC, locations_setting=LOCATIONS, budget_settings=dict(SETTINGS, search_limit_per_run=40),
        status=BudgetStatus(settings=SETTINGS), today="2026-12-22", now_iso="2026-12-22T08:00:00", run_claude=fake,
    ))
    assert outcome["claude_limit_hit"] is True
    postings = run(empty_db.all("SELECT * FROM postings"))
    assert len(postings) == 20
    usage = run(empty_db.all("SELECT * FROM usage WHERE step = 'discovery'"))
    assert len(usage) == 1
    assert outcome["discovery_new_count"] == 20
    searched = run(empty_db.all("SELECT id FROM companies WHERE last_discovery_searched_at IS NOT NULL"))
    assert len(searched) == 20


# --- 8, 9: step times ---------------------------------------------------------------

def test_step_timer_prints_each_step_start_and_end_and_adds_up_minutes():
    """Criterion 9."""
    from job import step_timer

    clock = FakeClock()
    lines = []
    timer = step_timer.StepTimer(clock=clock, out=lines.append)
    with timer.step("feeds"):
        clock.now += 480
    with timer.step("classification"):
        clock.now += 30
    with timer.step("classification"):
        clock.now += 30
    assert timer.minutes == {"feeds": 8.0, "classification": 1.0}
    assert lines[0].startswith("step feeds: started")
    assert lines[1].startswith("step feeds: finished in 8.0 min")
    assert len(lines) == 6
    assert timer.summary_line() == "Step times: feeds 8.0, classification 1.0 (minutes)."


def test_step_timer_records_a_step_that_raises():
    from job import step_timer

    clock = FakeClock()
    timer = step_timer.StepTimer(clock=clock, out=lambda line: None)
    with pytest.raises(RuntimeError):
        with timer.step("scout"):
            clock.now += 60
            raise RuntimeError("boom")
    assert timer.minutes == {"scout": 1.0}


def test_daily_run_saves_step_minutes_and_shows_step_times_in_the_summary(empty_db, monkeypatch):
    """Criterion 8."""
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "test-token")
    run(empty_db.run(
        "INSERT INTO companies (name, status, careers_url) VALUES ('Acme', 'pinned', 'https://acme.example/careers')"
    ))
    monkeypatch.setattr(run_module.careers_pages, "run_careers_pages",
                        lambda candidates, **kw: cp.CareersRunOutcome(pages=[], browser_run_minutes_used=0.0, switch_reason=None))
    replies = {"discovery": '{"companies": []}', "scout": '{"sources": []}', "careers_repair": '{"replacements": []}',
               "improvement": '{"search_plan": null, "proposals": [], "title_suggestions": []}'}
    monkeypatch.setattr(agent_client, "run_claude_step",
                        lambda step, prompt, *, model, **kw: ClaudeStepResult(step=step, model=model, text=replies.get(step, "{}")))
    result = run(run_module.run(empty_db, kind="daily"))
    minutes = result["agent_outcome"]["step_minutes"]
    for step in ("feeds", "discovery", "careers pages", "scout", "improvement", "status checks"):
        assert step in minutes, step
    assert "Step times: feeds" in result["summary"]
    row = run(empty_db.first("SELECT summary FROM runs WHERE id = ?", result["run_id"]))
    assert "Step times: feeds" in row["summary"]
