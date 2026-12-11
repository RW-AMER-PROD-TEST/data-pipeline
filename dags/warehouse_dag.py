"""Nightly warehouse DAG.

Scheduler-agnostic: the scheduler reads SCHEDULE, TASKS and DEPENDENCIES and
calls `jobs.nightly_load.main` with the run date. Retries and alerting
are the scheduler's job.
"""

SCHEDULE = "0 2 * * *"
TASKS = ["extract", "transform", "load", "verify"]
DEPENDENCIES = {
    "extract": [],
    "transform": ["extract"],
    "load": ["transform"],
    "verify": ["load"],
}
ENTRYPOINT = "python -m jobs.nightly_load --date {{ ds }}"
RETRIES = 2
RETRY_DELAY_MINUTES = 15
SLA_MINUTES = 90


def execution_order() -> list[str]:
    done: list[str] = []
    pending = dict(DEPENDENCIES)
    while pending:
        ready = [t for t, deps in pending.items() if all(d in done for d in deps)]
        if not ready:
            raise ValueError(f"cycle in DAG: {sorted(pending)}")
        for task in sorted(ready, key=TASKS.index):
            done.append(task)
            del pending[task]
    return done
