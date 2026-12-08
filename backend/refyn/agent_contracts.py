"""Validated contracts at model and isolated-execution boundaries."""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Advice(Contract):
    path: str
    line: int = Field(ge=1)
    evidence_id: str
    recommendation: str = Field(min_length=1, max_length=1200)
    risk: Literal["low", "medium", "high"] = "medium"
    suggested_tests: list[str] = Field(default_factory=list, max_length=8)


class Recommendations(Contract):
    items: list[Advice] = Field(max_length=40)


class Task(Contract):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,48}$")
    priority: int = Field(ge=1, le=5)
    path: str
    references: list[str] = Field(min_length=1, max_length=16)
    change: str = Field(min_length=1, max_length=1600)
    risk: Literal["low", "medium", "high"]
    dependencies: list[str] = Field(max_length=16)
    testing: list[str] = Field(min_length=1, max_length=16)
    strategy: Literal["ruff", "contextual"]
    rationale: str = Field(default="", max_length=1000)
    expected_effect: str = Field(default="", max_length=1000)


class Plan(Contract):
    tasks: list[Task] = Field(max_length=50)


class Edit(Contract):
    path: str
    before: str = Field(min_length=1, max_length=16000)
    after: str = Field(max_length=16000)


class Patch(Contract):
    edits: list[Edit] = Field(max_length=32)


class TestCase(Contract):
    kind: Literal["unit", "regression", "edge", "exception"]
    source: str = Field(min_length=1, max_length=16000)


class TestBundle(Contract):
    cases: list[TestCase] = Field(min_length=1, max_length=24)


class Execution(Contract):
    backend: Literal["trusted_local", "docker"]
    collection_errors: list[str] = Field(default_factory=list, max_length=10000)
    coverage_summary: dict[str, int | float | None] | None = None
    runtime: str
    revision_hash: str
    bundle_hash: str
    compiled: bool
    exit_code: int
    collected: int = Field(ge=0)
    test_ids: list[str] = Field(max_length=10000)
    passed: int = Field(ge=0)
    failed: int = Field(ge=0)
    errors: int = Field(ge=0)
    skipped: int = Field(ge=0)
    xfailed: int = Field(ge=0)
    xpassed: int = Field(ge=0)
    coverage: float | None = Field(ge=0, le=100)
    duration_seconds: float = Field(ge=0)
    failed_tests: list[str] = Field(default_factory=list, max_length=100)
    tool_versions: dict[str, str]
