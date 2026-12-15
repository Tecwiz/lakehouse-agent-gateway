# 0001. Mask personal data in the database, not in the prompt

Status: accepted

## Context

Agents need to join and count customers, but must not see names, emails or full postcodes. Options:

1. Tell the agent not to select personal columns.
2. Post-process results in the gateway and mask values before returning them.
3. Mask in the database, so the agent's connection never receives real values.

Option 1 relies on the model's good behaviour. Option 2 is fragile: an expression such as
`upper(email)` or `email || ''` changes the column name and slips past a name-based filter.

## Decision

Option 3. In DuckDB mode the gateway builds governed tables with masking expressions, then drops the raw
data from the engine. In Snowflake mode the agent's role has masking policies on the same columns.

## Consequences

- Masking holds whatever SQL the agent writes, including expressions, joins and CTEs.
- Masking rules live in `gateway.yaml`. The Snowflake masking policies are generated from them (ADR 0006).
- `describe_table` tells the agent which columns are masked, so it does not try to analyse them.
