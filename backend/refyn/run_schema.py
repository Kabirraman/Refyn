"""Persistent agent requests and per-stage evidence."""

from sqlalchemy import JSON, Column, DateTime, ForeignKey, String, Table, Uuid


def register_runs(metadata):
    return Table(
        "agent_runs",
        metadata,
        Column("job_id", Uuid, ForeignKey("jobs.id"), primary_key=True),
        Column("active_owner", String, unique=True),
        Column("consent_at", DateTime(timezone=True), nullable=False),
        Column("heartbeat", DateTime(timezone=True)),
        Column("checkpoints", JSON, nullable=False),
        Column("usage", JSON, nullable=False),
        Column("provider_model", String(80)),
        Column("mode", String(32), nullable=False, server_default="modernization"),
    )
