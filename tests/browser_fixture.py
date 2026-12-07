"""Local browser-test API. Keep test records in an isolated in-memory database."""
import os
from datetime import datetime, timezone
from hashlib import sha256
from uuid import uuid4
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
import uvicorn
from backend.refyn.api import create_app, metadata, projects, jobs

if __name__ == "__main__":
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread":False})
    metadata.create_all(engine)
    project_id = uuid4()
    with engine.begin() as conn:
        conn.execute(projects.insert().values(id=project_id, owner_id="fixture", repository_url="https://github.com/fixture/browser-check.git"))
        for status in ["RUNNING", "FAILED", "CANCELLED", "COMPLETED"]:
            conn.execute(jobs.insert().values(id=uuid4(), project_id=project_id, status=status, stage=status,
                                              created_at=datetime.now(timezone.utc), attempts=1))
    digest = sha256(b"local-browser-fixture-testing-only").hexdigest()
    uvicorn.run(create_app(engine, {digest:"fixture"}), host="127.0.0.1", port=int(os.getenv('REFYN_TEST_API_PORT', '8000')))
