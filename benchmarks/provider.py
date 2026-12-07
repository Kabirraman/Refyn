"""Bounded Gemini calls and validated per-request replay for curated fixtures."""

import ast
import hashlib
import json
import os
from importlib.metadata import version
from pathlib import Path
from tempfile import NamedTemporaryFile

from pydantic import Field

from backend.refyn.agent_contracts import Contract
from backend.refyn.gemini import Gemini, SYSTEM, WorkflowError


class DirectCandidate(Contract):
    source: str = Field(min_length=1, max_length=16384)


STOP_CODES = {
    "provider_auth_failed",
    "provider_model_not_found",
    "provider_quota_exhausted",
    "provider_rate_limit",
    "provider_capacity_limited",
    "provider_unavailable",
    "provider_timeout",
    "provider_transport_failure",
    "provider_gateway_timeout",
    "provider_internal_error",
    "invalid_provider_configuration",
}


class RequestBudget:
    def __init__(self, limit):
        self.remaining = limit
        self.stop_reason = None


class BenchmarkProvider:
    def __init__(self, model, budget, cache, refresh=False):
        self.model, self.budget, self.cache = model, budget, cache
        self.refresh = refresh
        self.calls = []
        self.client = None

    def close(self):
        if self.client:
            self.client.client.close()

    def ask(self, role, instruction, data, schema):
        identity = [
            1,
            self.model,
            version("google-genai"),
            SYSTEM,
            role,
            instruction,
            data,
            schema.model_json_schema(),
            {"temperature": 0, "max_output_tokens": 4096},
        ]
        key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        entry = self.cache / (key + ".json") if self.cache is not None else None
        if entry and not self.refresh and entry.is_file():
            try:
                cached = json.loads(entry.read_bytes())
                result = schema.model_validate(cached["response"])
                if schema is DirectCandidate:
                    ast.parse(result.source)
                tokens = cached.get("tokens")
                self.calls.append(
                    {
                        "role": role,
                        "model": self.model,
                        "cached": True,
                        "tokens": tokens
                        if type(tokens) is int and tokens >= 0
                        else None,
                    }
                )
                return result
            except (OSError, ValueError, SyntaxError, KeyError, TypeError):
                pass
        if self.budget.stop_reason:
            raise WorkflowError(self.budget.stop_reason)
        if not self.budget.remaining:
            raise WorkflowError("benchmark_request_budget_exhausted")
        if self.client is None:
            self.client = Gemini(self.model)
            self.client.max_attempts = 1
            self.client.fallback = None
        start = len(self.client.calls)
        try:
            result = self.client.ask(role, instruction, data, schema)
        except WorkflowError as exc:
            if str(exc) in STOP_CODES:
                self.budget.stop_reason = str(exc)
            raise
        finally:
            calls = self.client.calls[start:]
            self.calls.extend(calls)
            self.budget.remaining -= len(calls)
        if entry:
            try:
                if schema is DirectCandidate:
                    ast.parse(result.source)
                self.cache.mkdir(parents=True, exist_ok=True)
                with NamedTemporaryFile(dir=self.cache, delete=False) as temp:
                    temporary = Path(temp.name)
                    temp.write(
                        json.dumps(
                            {
                                "response": result.model_dump(),
                                "tokens": calls[-1].get("tokens"),
                            }
                        ).encode()
                    )
                try:
                    os.replace(temporary, entry)
                finally:
                    temporary.unlink(missing_ok=True)
            except (OSError, SyntaxError):
                pass
        return result


def provider_metrics(calls):
    fresh = [call for call in calls if not call.get("cached")]
    cached = [call for call in calls if call.get("cached")]
    return {
        "provider_calls": len(fresh),
        "cached_responses": len(cached),
        "unmetered_requests": sum(c.get("tokens") is None for c in fresh),
        "tokens": sum(c["tokens"] for c in fresh)
        if all(c.get("tokens") is not None for c in fresh)
        else None,
        "metered_tokens": sum(
            c["tokens"] for c in fresh if c.get("tokens") is not None
        ),
        "cached_tokens": sum(
            c["tokens"] for c in cached if c.get("tokens") is not None
        ),
        "provider_attempts": calls,
        "provenance": "mixed"
        if fresh and cached
        else "fresh"
        if fresh
        else "cached"
        if cached
        else None,
    }
