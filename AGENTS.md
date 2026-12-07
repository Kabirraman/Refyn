# Refyn engineering guidance

Use the v2 SRS acceptance criteria. Preserve original source and frozen tests. Run repository code only through the restricted runner. Record actual test outcomes in IMPLEMENTATION_STATUS.md at each phase boundary.

Use the Windows launcher and SQLite for local checks unless a disposable PostgreSQL instance is explicitly available. Never use local verification as production sandbox evidence. During the deferred Docker phase, treat container artifacts as untested and keep runtime verification pending by default. Record real executions, contract-test evidence and pending checks distinctly in the traceability matrix.
