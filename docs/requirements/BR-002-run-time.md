# BR-002 — The daily search always finishes, and never throws away what it found

| | |
| --- | --- |
| Status | **Approved by Henry, 2026-12-22** ("also change time to look overall to 2 hours") |
| Owner | Henry McGee |
| Written | 2026-12-22 |
| Evidence | GitHub Actions runs of `daily-search.yml`, 2026-12-08 to 2026-12-22 |
| Spec that implements it | `issues/run-time.md` |
| Follows from | BR-001 and BR-004, which both kept run time out of scope as candidate BR-002 |

A business requirement says what the product must achieve and how we will know. It names
no files, tables or code.

---

## 1. The business need

The daily search is the product. Most mornings it no longer finishes.

- **9 of the 16 daily searches from December 8 to 22 were stopped** at the workflow's
  60-minute limit, including December 21 and 22. The 7 that finished took 39 to 59
  minutes, so the search has been running at the edge of its limit for weeks.
- **A stopped search throws away what discovery found.** Discovery, the most expensive
  step, keeps everything it finds until its last batch is done. When the search is
  stopped part way through discovery, every posting already found is lost, along with
  the money spent finding it.
- **A stopped search leaves no trace of where it stopped.** Its log is empty, and the run
  records no time per step, so there is no way to tell which step ran long.
- Discovery is the only expensive step with no time limit. Careers pages stop at 10
  minutes. Discovery can make five or more calls to Claude in a row, each allowed 15
  minutes, so on a slow day it alone can outlast the whole search.

## 2. Who this is for

| Stakeholder | What they need from this |
| --- | --- |
| Henry, as the primary user | A search that finishes every morning, so new postings reach the dashboard |
| Henry, as the owner | Not to pay for searches whose results are thrown away; to see which step is slow |

## 3. Requirements

**BR-002.1 — The search finishes.**
The daily search finishes and records its results on every run, inside the time the
owner allows for it. The owner allows 2 hours.

**BR-002.2 — Discovery stops in time, and says so.**
Discovery works within a time limit the owner sets. When it runs out of time it stops
cleanly, says how many companies it did not reach, and those companies go first on the
next run.

**BR-002.3 — What has been found is kept.**
Postings discovery has found are kept as soon as each part of the work finishes, so a
search that is stopped for any reason loses only the part in progress.

**BR-002.4 — The owner can see where the time went.**
Each run records how long each step took, and a stopped run still shows the last step
it reached.

## 4. How we will know

Baselines are the daily searches of 2026-12-08 to 2026-12-22.

| Measure | Requirement | Today | Target |
| --- | --- | --- | --- |
| Daily searches stopped by the time limit | BR-002.1 | 9 of 16 | 0 |
| Discovery running past its own limit | BR-002.2 | No limit | Never more than one call's worth over |
| Postings found by discovery lost when a search is stopped | BR-002.3 | All of them | Only the batch in progress |
| Runs where the time per step can be read | BR-002.4 | 0 | Every run, stopped or not |

## 5. Constraints

- Spending per run must not rise. Stopping earlier should lower it.
- Companies not reached are searched on the next run, not skipped for good.
- The project rule stands: anything Claude-powered records its usage, including calls
  made by a search that is later stopped.

## 6. Assumptions to confirm

- **Which step runs long is not confirmed.** The finished runs point at discovery, which
  makes five batches of calls in a row. The first runs after this ships will show the
  time per step, and the discovery limit may need to move once they do.
- The 45-minute discovery limit is a starting value, chosen so the steps' limits add up
  to well under 2 hours. It is a setting, not a constant.

## 7. Out of scope

- Running discovery calls side by side to make it faster. That is a separate decision,
  because it may meet Claude's rate limits.
- Checking that postings found by web search are still open (candidate BR-003).

## 8. Traceability

| Requirement | Spec acceptance criteria |
| --- | --- |
| BR-002.1 The search finishes | 1, 2 |
| BR-002.2 Discovery stops in time, and says so | 3, 4, 5 |
| BR-002.3 What has been found is kept | 6, 7 |
| BR-002.4 The owner can see where the time went | 8, 9 |
| Process, not a business requirement | 10 (tests pass) |

## 9. Approval

| | Name | Date |
| --- | --- | --- |
| Approved by | Henry McGee | 2026-12-22 |
