from datetime import datetime, timezone
from .api import workflow_events


def log_event(db, job_id, event, status, **details):
    db.execute(
        workflow_events.insert().values(
            job_id=job_id,
            event=event,
            status=status,
            at=datetime.now(timezone.utc),
            details=details,
        )
    )
