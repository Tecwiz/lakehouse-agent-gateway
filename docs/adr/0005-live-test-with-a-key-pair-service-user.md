# 0005. Test the Snowflake backend live, as a key-pair service user with one role

Status: accepted

## Context

The Snowflake backend was written against the Python connector but never run. Its claims (read-only,
masked, bounded) rest on how Snowflake grants, masking policies and timeouts behave, which unit tests
with a fake connector cannot prove.

Two details matter for the agent's connection:

- Newer Snowflake users default to all secondary roles. A session started with a read-only role could
  then also use the privileges of any other role granted to the same user.
- Snowflake trial accounts have no SSO and cannot use Duo for multi-factor authentication, so a person's
  password is a poor fit for a long-running server.

## Decision

- The gateway connects as a dedicated service user, `GATEWAY_AGENT` (`TYPE = SERVICE`), with key-pair
  authentication only, `DEFAULT_SECONDARY_ROLES = ()`, and the single role `AGENT_READER`.
- The backend also runs `USE SECONDARY ROLES NONE` as soon as it connects, so the session only ever has
  the configured role, even if someone grants the user more roles later.
- `AGENT_READER` gets `USAGE` on the warehouse, database and schema and `SELECT` on its tables and views.
  Nothing else. A test checks the generated SQL for this.
- A Snowflake statement timeout (error 630) is reported to the agent as a cancelled query, as in DuckDB.
- `tests/live` runs against a real account when `GATEWAY_LIVE_SNOWFLAKE=1`. It checks masking, that every
  evaluation question gives the same answer as DuckDB, that Snowflake itself refuses writes sent straight
  to the backend (guard bypassed), and that slow queries are cancelled. CI skips it.

## Consequences

- The read-only promise no longer depends on the SQL guard alone in Snowflake mode either: the role
  cannot write, and the live tests show it.
- The private key for the service user lives on the machine that runs the gateway. The runbook keeps it
  outside synced folders and deletes it at teardown.
- Until the live tests have passed against a real account, the README keeps the Snowflake backend marked
  as untested.

## Pages checked (December 2026)

- Snowflake, [Key-pair authentication and key-pair rotation](https://docs.snowflake.com/en/user-guide/key-pair-auth).
- Snowflake, [Trial accounts](https://docs.snowflake.com/en/user-guide/admin-trial-account): Duo MFA not available on trials.
- Snowflake, [Understanding column-level security](https://docs.snowflake.com/en/user-guide/security-column-intro):
  masking policies need Enterprise Edition or higher.
