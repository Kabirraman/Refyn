"""Refresh a claimed job while its worker is alive, within the job's time budget."""

from contextlib import contextmanager
from datetime import datetime, timezone
from threading import Event, Thread
import time

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError


@contextmanager
def heartbeat(engine, table, job_id, timestamp, budget=900):
    from .api import jobs

    stop = Event()
    deadline = time.monotonic() + budget

    def renew():
        while not stop.wait(20) and time.monotonic() < deadline:
            try:
                with engine.begin() as db:
                    db.execute(
                        select(jobs.c.id).where(jobs.c.id == job_id).with_for_update()
                    )
                    changed = db.execute(
                        update(table)
                        .where(
                            table.c.job_id == job_id, table.c.active_owner.is_not(None)
                        )
                        .values({timestamp: datetime.now(timezone.utc)})
                    )
                    if not changed.rowcount:
                        return
            except SQLAlchemyError:
                # A transient outage must not make the worker abandon its checkpoint.
                continue

    thread = Thread(target=renew, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=1)
