# ADR 0001 — Separate orchestration from device execution

Status: Accepted for foundation design.

Use a modular API and web client with isolated device workers. The isolated boundary keeps untrusted builds and device operations away from control-plane keys and storage. Select a small local worker first. Add shared job infrastructure after cross-process delivery and concurrency needs are measured. Reuse upstream offline components after their contracts and provenance pass review.
