# Lakehouse Agent Gateway

A governed, read-only [Model Context Protocol](https://modelcontextprotocol.io) (MCP) server that lets AI agents
query lakehouse data safely.

Every organisation wants people to "ask the data a question" through an AI assistant. Very few can let an agent
near the warehouse, because an agent will happily run whatever SQL it writes, read personal data, and follow
instructions hidden in a free-text column. This gateway puts the controls in front of the agent:

| Control | How |
|---|---|
| Read-only | A SQL guard parses every query and accepts a single `SELECT` only. No DDL, DML, `COPY`, `ATTACH`, `SET` or file and network functions. |
| Scoped | Only tables in the allowed schemas are visible. Anything else is rejected before it reaches the database. |
| Masked | Personal data is masked in the database layer, not in the prompt. The agent never receives the real values. |
| Bounded | Every result is capped in rows, long text is truncated, and slow queries are cancelled. |
| Injection-aware | Results are labelled as untrusted data, and text that looks like an instruction to an AI is flagged. |
| Audited | Every call is written to an append-only JSON Lines log: who, why, the SQL submitted, the SQL run, rows returned. |
| Measured | An evaluation set of business questions with reference answers scores an agent's accuracy. |

It runs fully offline on DuckDB with fictional sample data, so you can try it in two minutes without a cloud
account. A Snowflake backend is included for real use (see [status](#status)).

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest                                   # guard, masking, lockdown, server, evals, Snowflake offline tests
python evals/run_evals.py --answers gold # reference answers score 7/7
python -m lakehouse_gateway              # start the MCP server on stdio
```

### Use it from an MCP client

Add the server to your client's MCP configuration. For Claude Desktop, `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "lakehouse": {
      "command": "/path/to/.venv/bin/lakehouse-gateway",
      "args": ["--config", "/path/to/gateway.yaml", "--catalog", "/path/to/catalog.yaml"]
    }
  }
}
```

Then ask, for example: "Which sales channel brought in the most revenue, and what share of orders came through
the app?" The agent searches the catalogue, describes the tables, and runs governed queries. Each step is in
`.gateway/audit.jsonl`.

## Tools

| Tool | Purpose |
|---|---|
| `list_tables` | Tables and views the agent may query, with descriptions. |
| `search_catalog(term)` | Find tables and columns by business term, for example "revenue". |
| `describe_table(table)` | Columns, types, meanings, owner, upstream sources and which columns are masked. |
| `run_query(sql, purpose)` | Run one governed `SELECT`. The purpose is recorded in the audit log. |

## How it works

```
AI agent ──MCP──▶ gateway ─┬─ SQL guard (parse, allow-list, row cap)
                           ├─ backend: DuckDB (governed tables, engine locked) or Snowflake (read-only role, masking policies)
                           ├─ untrusted-data packaging (label, truncate, flag)
                           └─ audit log (JSON Lines)
```

Two independent layers stop a bad query. The guard rejects it before it runs, and the database itself cannot do
harm: in DuckDB mode the unmasked data is dropped after the governed tables are built, and the engine is locked
so it cannot read files, reach the network or change its settings. In Snowflake mode the agent's role is
read-only and masking policies apply to it. See the decision records in [`docs/adr`](docs/adr) and the
[threat model](docs/threat-model.md).

## Configuration

- [`gateway.yaml`](gateway.yaml): backend, limits, allowed schemas, masking rules, audit path, Snowflake settings.
- [`gateway.snowflake.yaml`](gateway.snowflake.yaml): the same rules for the Snowflake backend.
- [`catalog.yaml`](catalog.yaml): business descriptions, owners and upstream lineage for each table.

## Evaluating an agent

```bash
python evals/run_evals.py --answers my_answers.jsonl   # score saved answers: {"id": ..., "sql": ...} per line
ANTHROPIC_API_KEY=... python evals/run_evals.py --agent claude   # run Claude through the gateway, then score it
```

An answer is correct when its query returns the same result set as the reference. Add your own questions to
[`evals/questions.yaml`](evals/questions.yaml).

## Testing against Snowflake

The Snowflake backend connects as a key-pair service user, `GATEWAY_AGENT`, with one read-only role and no
secondary roles ([ADR 0005](docs/adr/0005-live-test-with-a-key-pair-service-user.md)). Its masking policies
are generated from the same rules as `gateway.yaml`, so both backends show the agent the same data
([ADR 0006](docs/adr/0006-generate-snowflake-masking-from-gateway-config.md)).

```bash
python -m lakehouse_gateway.snowflake_setup --config gateway.snowflake.yaml > setup.sql   # set-up SQL for Snowflake CLI
GATEWAY_LIVE_SNOWFLAKE=1 pytest -v tests/live                                             # live tests, skipped by default
python evals/run_evals.py --answers gold --config gateway.snowflake.yaml                  # evaluation on Snowflake
```

The live tests check masking, that every evaluation question gives the same answer on Snowflake as on DuckDB,
that Snowflake itself refuses writes sent straight to the backend with the guard bypassed, and that slow
queries are cancelled. Step-by-step instructions for a trial account are in
[docs/runbook-real-account.md](docs/runbook-real-account.md).

## Status

- DuckDB backend, guard, masking, audit, evaluation scoring: tested (see CI).
- Snowflake set-up SQL and backend: offline tests in CI, using a fake connector and a check that the Snowflake
  masks give the same values as the DuckDB masks.
- Snowflake backend against a real account: **passed** on a Snowflake trial account (Enterprise, AWS eu-west-2), 27 December 2026. Set-up script, all 13 live tests (masking, matching DuckDB answers, refused writes, query timeout, MCP end to end) and the evaluation set (7 of 7 correct) passed, signing in as a key-pair service user.
- `--agent claude` evaluation mode: **not yet run**; it needs an API key and is not part of CI.

## Built with

Python, the MCP Python SDK (v2), DuckDB, sqlglot. Built hands-on with agentic AI tools working under the rules
in [`CLAUDE.md`](CLAUDE.md).

## Licence

MIT. Sample data is fictional.
