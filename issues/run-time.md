# Finish every daily search: a 2-hour limit, a discovery time limit, and nothing found thrown away

Implements `docs/requirements/BR-002-run-time.md`. Every acceptance criterion names the
requirement it serves. Where the build departs from this text, this text is changed
first and the change is marked **Changed**.

## What the runs show

GitHub Actions runs of `daily-search.yml`, 2026-12-08 to 2026-12-22.

- 16 daily searches. 9 cancelled at `timeout-minutes: 60` (December 8, 10, 11, 12, 15,
  17, 18, 21 and 22). 7 finished, each taking between 39 and 59 minutes of
  workflow time.
- Every cancelled run's "Run the daily job" log is empty. `python -m job.run` writes to
  a pipe, so Python holds its output in a buffer that is lost when the step is cancelled.
- `health.step_breakdown` is only filled after several days with no new postings, so no
  run records time per step.
- On the finished run of December 20, the careers step took 6.2 minutes of its 10. By
  minute 30, discovery had finished 3 of its 5 batches.
- `discovery.run_discovery` runs its batches one after another, then a retry batch for
  companies not searched. Each batch is one `claude` call with `STEP_TIMEOUT_SECONDS`
  of 900. Five batches and a retry can take 90 minutes.
- `pipeline.run_agent_steps` stores discovery's results, and records its usage, only
  after `run_discovery` returns. A run cancelled during discovery keeps nothing it found
  and records none of the calls it paid for.

## The fixes

### Functionality

- The daily search may run for up to 2 hours.
- Discovery stops starting new batches when its time limit is near. The run summary says
  so, for example "Discovery stopped at its 45-minute limit; 18 companies left for the
  next run." Those companies are the least recently searched, so they go first next run.
- Postings discovery finds are saved, and its usage recorded, as each batch finishes.
- The run summary shows the minutes each step took, just before the run time, for example "Step times: feeds 8,
  discovery 31, classification 1, careers pages 6, scout 4, status checks 3 (minutes)."
- A stopped run's log shows each step as it starts and ends.

### Technical changes

**Workflow.** In `daily-search.yml`, `timeout-minutes: 120`, and
`PYTHONUNBUFFERED: "1"` in the job step's `env:`. The installed file under
`.github/workflows/` and the copy in `docs/pending-workflows/` are kept identical.

**Discovery time limit.** New column `budget_settings.discovery_minutes_per_run`
(migration `0019_discovery_time_budget.sql`, `REAL NOT NULL DEFAULT 45`), the same kind
of setting as `careers_minutes_per_run`. `run_discovery` takes `deadline` and `clock`.
Before each batch, including retries, it checks the time left. With less than
`MIN_BATCH_SECONDS` (120) left, that batch and every later one are not started, their
companies are counted as not reached, and `report.out_of_time` is set. A batch that does
start gets a timeout of `min(900, seconds left)`.

**Save as each batch finishes.** `run_discovery` takes `on_batch`, called after each
batch with that batch's results and usage. The pipeline runs discovery off the event loop
(`asyncio.to_thread`) and its `on_batch` records the usage, stores the results, and
updates `last_discovery_searched_at` for that batch on the main loop, so nothing is held
until the end. Results are stored once.

**Step times.** `job/run.py` times each step with `clock()` and prints a line when each
starts and ends, with the time. The minutes per step go into `agent_outcome["step_minutes"]`,
which is saved with the run, and into the run summary.

### Architecture

No new services, permissions or secrets. One new column with a default. Claude spending
per run goes down, since calls are no longer made and then thrown away.

## Acceptance criteria

1. **BR-002.1** The pending and installed `daily-search.yml` both have
   `timeout-minutes: 120`.
2. **BR-002.1** The step that runs `python -m job.run` sets `PYTHONUNBUFFERED`.
3. **BR-002.2** `budget_settings.discovery_minutes_per_run` defaults to 45, and the
   daily run gives discovery a deadline of that many minutes from when it starts.
4. **BR-002.2** With a clock that passes the deadline after the first batch, no later
   batch or retry is started, the companies not reached are listed, and the reason says
   discovery stopped at its time limit.
5. **BR-002.2** A batch started with less than 900 seconds left is given the time left as
   its timeout.
6. **BR-002.3** `on_batch` is called once per finished batch with that batch's results
   and usage, and `report.usage` is empty afterwards so nothing is recorded twice.
7. **BR-002.3** When a later batch raises a usage-limit error, the postings and usage of
   the batches before it are already in the database.
8. **BR-002.4** The run summary includes the step times, just before the run time, and
   `agent_outcome["step_minutes"]` has a value for each step that ran.
9. **BR-002.4** Each step prints a line when it starts and when it ends.
10. All pytest, Jest and Playwright suites pass, with both frontend coverage gates at 80%
    or more.

## Out of scope

- Running discovery batches side by side.
- Showing the discovery limit in the Budgets dialog. The careers limit is not shown there
  either; both can move into the dialog together later.
