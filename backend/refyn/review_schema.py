from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Uuid,
    JSON,
)


def register_review(metadata: MetaData):
    events = Table(
        "workflow_events",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("job_id", Uuid, ForeignKey("jobs.id"), nullable=False, index=True),
        Column("event", String, nullable=False),
        Column("status", String, nullable=False),
        Column("at", DateTime(timezone=True), nullable=False),
        Column("details", JSON, nullable=False),
    )
    approvals = Table(
        "approvals",
        metadata,
        Column("job_id", Uuid, ForeignKey("jobs.id"), primary_key=True),
        Column("reviewer", String, nullable=False),
        Column("decision", String, nullable=False),
        Column("revision_id", String, nullable=False),
        Column("revision_hash", String, nullable=False),
        Column("bundle_hash", String, nullable=False),
        Column("evidence_hash", String, nullable=False),
        Column("explanation", String, nullable=False),
        Column("at", DateTime(timezone=True), nullable=False),
    )
    return events, approvals
