-- Internship Watch: discovery stops in time (BR-002, issues/run-time.md).
--   discovery_minutes_per_run: how long the discovery step may run before it
--     stops starting new batches and leaves the rest for the next run. The
--     same kind of setting as careers_minutes_per_run.
--
--   npx wrangler d1 migrations apply internship-watch-db --local   (or --remote)

ALTER TABLE budget_settings ADD COLUMN discovery_minutes_per_run REAL NOT NULL DEFAULT 45;
