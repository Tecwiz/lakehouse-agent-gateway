# Threat model

| Threat | Example | Mitigation | Layer |
|---|---|---|---|
| Destructive SQL | `DROP TABLE`, `DELETE`, `UPDATE` | Guard accepts one `SELECT` only | Guard |
| Statement stacking | `SELECT 1; DROP TABLE x` | Exactly one statement | Guard |
| File or network access | `read_csv('/etc/passwd')`, `s3://` | Function deny list; DuckDB external access disabled and configuration locked | Guard and engine |
| Escaping scope | `SELECT * FROM raw.customers` | Schema allow list; raw data dropped from the engine | Guard and engine |
| Personal data exposure | `SELECT email`, `upper(email)` | Masked in the database (ADR 0001) | Engine |
| Bulk extraction | `SELECT * FROM big_table` | Row cap, cell truncation | Guard and packaging |
| Expensive queries | Cross joins, huge scans | Timeout and cancellation; small warehouse in Snowflake | Engine |
| Indirect prompt injection | Instructions inside a notes column | Untrusted-data notice, flags, no exfiltration tools (ADR 0003) | Packaging and tool design |
| Repudiation | "The AI did it" | Audit log with purpose, SQL submitted and SQL executed | Audit |

Out of scope: authentication of the MCP client (run the gateway per user, or behind an authenticated
transport), and data quality of the underlying tables.
