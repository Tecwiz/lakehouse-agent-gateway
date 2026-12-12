# 0004. Audit every tool call

Status: accepted

## Context

Regulated organisations need to show who accessed which data, why, and what the AI actually ran.

## Decision

Write one JSON line per tool call: timestamp, caller, tool, status (ok, denied, timeout, error), the
purpose the agent gave, the SQL submitted, the SQL executed after the guard, tables touched, rows returned,
injection flags and duration. Denied queries are logged with the reason.

## Consequences

- The log is append-only from the gateway's side. Ship it to your log platform for retention and alerting.
- The caller comes from `GATEWAY_CALLER` or the operating system user, so set it per deployment.
