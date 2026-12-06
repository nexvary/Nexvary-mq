# Shared task ledger

Claim a Ready task before implementation. Update its assignee, branch, acceptance and evidence as work progresses. Sync linked GitHub issues when authorized. Supported states are Planned, Ready, In Progress, Blocked, Under Review, Verified and Completed.

| ID | Priority | Depends on | Assignee | Status | Acceptance | Tests | Commit / PR | Blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MQ-001 | P0 | — | Codex | Verified | Inspect both repositories, verify licensing and write baseline, validate and publish governance | Documentation checks passed; upstream 285 passed and 3 skipped | docs/stage-0-governance | Remote default branch has no commit |
| MQ-002 | P0 | MQ-001 | — | Planned | Establish Python API, reproducible checks and bilingual web foundation | Pending | — | — |
| MQ-003 | P0 | MQ-002 | — | Planned | Run deterministic QA on one Android emulator and capture real evidence | Pending | — | — |
| MQ-004 | P1 | MQ-002 | — | Planned | Review baselines for device isolation and provider budget enforcement | Pending | — | — |
