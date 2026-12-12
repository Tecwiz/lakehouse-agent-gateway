# 0002. Parse and allow-list SQL, and fail closed

Status: accepted

## Context

Keyword filters ("reject queries containing DROP") are easy to defeat with comments, casing or quoting,
and they reject safe queries that mention a keyword inside a string.

## Decision

Parse every query with sqlglot and inspect the syntax tree. Accept exactly one statement, which must be a
query. Reject any write, schema, session or file node anywhere in the tree, any function that reads files,
reaches the network or inspects the engine, any table function, and any table outside the allowed schemas.
Anything that does not parse is rejected. The guard adds or lowers `LIMIT` to the configured cap.

## Consequences

- The guard explains its refusals in plain words, so the agent can correct itself.
- It is one layer, not the only one: the database role and engine lock-down (0001, 0003) still apply.
- New database functions need reviewing against the deny list as engines evolve.
