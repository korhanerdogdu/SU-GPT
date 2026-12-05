"""Real, student-visible progress for ``POST /ask/stream``.

The streaming endpoint binds a :class:`Reporter` for the duration of one answer. The pipeline's
own building blocks (profile reads, the degree audit, the planners, retrieval, the provider call,
output validation) announce themselves through :func:`stage` when they actually start; without a
bound reporter -- ``POST /ask/``, evaluation scripts, other routes -- the call is a no-op.

What is reported is deliberately coarse and public:

* only stage identifiers from :data:`STAGES`; never question text, document content, model
  output, hidden reasoning or identifiers;
* a stage is reported the first time it starts, so the list the student sees is the honest order
  in which the work began (a stage re-entered later is not repeated);
* nothing is reported before the request has passed authorization, content safety, the prompt
  guardrail and admission: the first hook (:data:`UNDERSTAND`) sits after those gates, so a
  refused request never shows steps it did not take;
* the outcome is honest: when the pipeline ends without an answer (an abstention, a provider
  failure or rate limit, an error), the stage that was running is closed as
  :data:`INCOMPLETE` instead of ``done``, so the student never sees every step ticked for a
  question that was not answered.

The bound reporter travels in a :class:`contextvars.ContextVar`, so it follows the request into
``asyncio.to_thread`` workers (provider call, chain construction) and never leaks between
concurrent requests.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Callable, Iterator

UNDERSTAND = "understand"  # intent, follow-up rewrite and command parsing
PROFILE = "profile"  # the student's saved program, entry term and course history
CREDITS = "credits"  # deterministic degree audit
PLAN = "plan"  # deterministic course planner
SCHEDULE = "schedule"  # timetable construction / conflict checks
GPA = "gpa"  # GPA projection
MAJOR = "major"  # major-selection quiz evaluation
SEARCH = "search"  # official lookups and retrieval over the public corpus
RANK = "rank"  # second-stage reranking, only when it actually runs
WRITE = "write"  # provider call that drafts the answer
CHECK = "check"  # output, citation and language validation of the drafted answer

STAGES: tuple[str, ...] = (
    UNDERSTAND, PROFILE, CREDITS, PLAN, SCHEDULE, GPA, MAJOR, SEARCH, RANK, WRITE, CHECK,
)

#: Event states. ``active`` and ``done`` are the original contract; ``incomplete`` is additive
#: (older clients ignore unknown states) and closes the last stage of an unanswered question.
ACTIVE = "active"
DONE = "done"
INCOMPLETE = "incomplete"

Event = dict[str, str]


class Reporter:
    """Turns stage entries into ordered ``status`` events for one request (thread-safe)."""

    def __init__(self, emit: Callable[[Event], None]):
        self._emit = emit
        self._lock = threading.Lock()
        self._seen: list[str] = []
        self._active: str | None = None

    @property
    def stages(self) -> tuple[str, ...]:
        return tuple(self._seen)

    def enter(self, name: str) -> None:
        if name not in STAGES:
            raise ValueError(f"unknown pipeline stage: {name}")
        with self._lock:
            if name in self._seen:
                return
            if self._active is not None:
                self._emit({"type": "status", "stage": self._active, "state": "done"})
            self._seen.append(name)
            self._active = name
            self._emit({"type": "status", "stage": name, "state": "active"})

    def finish(self, *, answered: bool = True) -> None:
        """Close the stage that was running when the pipeline returned.

        ``answered=False`` (abstention, provider failure, rate limit, error) closes it as
        :data:`INCOMPLETE`: the work up to that stage happened, the answer did not.
        """
        with self._lock:
            if self._active is not None:
                state = DONE if answered else INCOMPLETE
                self._emit({"type": "status", "stage": self._active, "state": state})
                self._active = None


_CURRENT: ContextVar[Reporter | None] = ContextVar("advisu_pipeline_progress", default=None)


def stage(name: str) -> None:
    """Report that pipeline stage ``name`` has started (no-op unless a stream is listening)."""
    reporter = _CURRENT.get()
    if reporter is not None:
        reporter.enter(name)


def is_reporting() -> bool:
    """True while a ``/ask/stream`` reporter is bound to the running request."""
    return _CURRENT.get() is not None


@contextmanager
def reporting(reporter: Reporter) -> Iterator[Reporter]:
    """Bind ``reporter`` for the code running inside this block (and threads it spawns)."""
    token = _CURRENT.set(reporter)
    try:
        yield reporter
    finally:
        _CURRENT.reset(token)
