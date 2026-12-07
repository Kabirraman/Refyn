"""Durable modernization evidence and project lifecycle records."""

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    update,
    Table,
    Uuid,
)


def register_persistence(metadata):
    users = Table("users", metadata, Column("id", String, primary_key=True))
    tables = []
    for name in ("migration_tasks", "revisions", "test_bundles", "verification_runs"):
        tables.append(
            Table(
                name,
                metadata,
                Column("job_id", Uuid, ForeignKey("jobs.id"), primary_key=True),
                Column("key", String, primary_key=True),
                Column("payload", JSON, nullable=False),
            )
        )
    audit = Table(
        "audit_events",
        metadata,
        Column("id", Integer, primary_key=True),
        Column(
            "project_id", Uuid, ForeignKey("projects.id"), nullable=False, index=True
        ),
        Column("actor", String, nullable=False),
        Column("action", String, nullable=False),
        Column("at", DateTime(timezone=True), nullable=False),
    )
    return users, *tables, audit


def insert_once(db, table, **values):
    if db.dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    db.execute(insert(table).values(**values).on_conflict_do_nothing())


def persist_evidence(db, tables, job_id, state, sequence):
    tasks, revisions, bundles, verification = tables
    for task in state.get("plan", []):
        insert_once(db, tasks, job_id=job_id, key=task["id"], payload=task)
    if state.get("revision_id"):
        insert_once(
            db,
            revisions,
            job_id=job_id,
            key=state["revision_id"],
            payload={
                key: state.get(key)
                for key in ("revision_id", "candidate", "attempt", "diff")
            },
        )
    if state.get("test_hash"):
        insert_once(
            db,
            bundles,
            job_id=job_id,
            key=state["test_hash"],
            payload=state.get("bundle_manifest") or {"sha256": state["test_hash"]},
        )
    if state.get("event") in {"baseline", "coordinator"}:
        insert_once(
            db,
            verification,
            job_id=job_id,
            key=str(sequence),
            payload={
                key: state.get(key)
                for key in (
                    "event",
                    "status",
                    "revision_id",
                    "baseline",
                    "verification",
                    "verification_status",
                    "errors",
                )
            },
        )


def lock_owner(db, users, owner):
    """Serialize admission across import and modernization queues."""
    insert_once(db, users, id=owner)
    db.execute(update(users).where(users.c.id == owner).values(id=owner))
