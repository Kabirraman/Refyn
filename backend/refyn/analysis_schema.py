from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String, Table, Uuid


def register(metadata):
    imports = Table(
        "repository_imports",
        metadata,
        Column("job_id", Uuid, ForeignKey("jobs.id"), primary_key=True),
        Column(
            "project_id", Uuid, ForeignKey("projects.id"), nullable=False, unique=True
        ),
        Column("active_owner", String, unique=True),
        Column("claimed_at", DateTime(timezone=True)),
        Column("commit_sha", String),
        Column("source_hash", String),
        Column("complete_hash", String),
        Column("scope", JSON),
        Column("counts", JSON),
    )
    files = Table(
        "source_files",
        metadata,
        Column("project_id", Uuid, ForeignKey("projects.id"), primary_key=True),
        Column("path", String, primary_key=True),
        Column("language", String, nullable=False),
        Column("sha256", String, nullable=False),
        Column("analysis", JSON, nullable=False),
        Column("scan", JSON),
    )
    findings = Table(
        "findings",
        metadata,
        Column("id", Uuid, primary_key=True),
        Column("job_id", Uuid, ForeignKey("jobs.id"), index=True, nullable=False),
        Column("tool", String, nullable=False),
        Column("rule", String, nullable=False),
        Column("path", String, nullable=False),
        Column("line", Integer, nullable=False),
        Column("severity", String, nullable=False),
        Column("message", String, nullable=False),
        Column("confidence", String),
    )
    return imports, files, findings
