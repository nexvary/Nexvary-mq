# Data design

There is no persisted schema in Stage 0. Before persistence, define project foreign keys and ownership, session lifecycle and retry semantics, artifact metadata and retention, and provider budget accounting. Test migrations and rollback in SQLite and PostgreSQL before supporting both.
