"""Times each step of a run (BR-002.4).

Prints a line when a step starts and when it ends, so a run that is stopped part
way through still shows in its log the last step it reached, and adds up the
minutes per step for the run summary. A step that runs twice (classification
runs once for feeds and discovery and again for careers pages) is added up.
"""
from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Callable


class StepTimer:
    def __init__(self, *, clock: Callable[[], float] = time.monotonic, out: Callable[[str], None] = print):
        self._clock = clock
        self._out = out
        self.minutes: dict[str, float] = {}

    @contextmanager
    def step(self, name: str):
        started = self._clock()
        self._out(f"step {name}: started")
        try:
            yield
        finally:
            spent = (self._clock() - started) / 60.0
            self.minutes[name] = round(self.minutes.get(name, 0.0) + spent, 1)
            self._out(f"step {name}: finished in {spent:.1f} min")

    def summary_line(self) -> str | None:
        if not self.minutes:
            return None
        parts = ", ".join(f"{name} {minutes:.1f}" for name, minutes in self.minutes.items())
        return f"Step times: {parts} (minutes)."
