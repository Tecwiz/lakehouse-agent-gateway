# 0006. Generate Snowflake masking policies from the gateway's masking rules

Status: accepted

## Context

ADR 0001 puts masking in the database. In DuckDB mode the gateway builds masked tables from the rules in
`gateway.yaml`. In Snowflake mode the same rules had to be written again by hand as masking policies. Two
copies of a rule drift, and the agent would then see different data depending on the backend.

## Decision

- `python -m lakehouse_gateway.snowflake_setup` renders the Snowflake set-up SQL from the gateway config:
  one masking policy per mask type (`email`, `redact`, `partial`), applied to each configured column, plus
  the same fictional sample data the DuckDB backend loads.
- Each policy shows the real value only to `ANALYTICS_OWNER`, the role that owns the data. Every other
  role, including `AGENT_READER`, gets the masked value.
- `gateway.snowflake.yaml` must have the same limits, schemas and masking rules as `gateway.yaml`. A test
  checks this.
- A test translates each Snowflake mask expression to DuckDB with sqlglot and runs it next to the DuckDB
  mask on sample values. The outputs must be identical.

## Consequences

- One place to change a masking rule for both backends.
- The offline parity test covers the expressions, not Snowflake's own policy engine. The live tests in
  `tests/live` cover that.
- The generated script uses `ACCOUNTADMIN` to create roles, the user and the warehouse. That suits a
  sandbox. In a shared account, a platform team would run the equivalent through its own change process.
