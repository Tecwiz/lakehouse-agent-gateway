"""SQL guard: only single, read-only queries over allowed schemas get through.

This is one layer of defence. The database role and governed views are the
other (see docs/adr/0001 and 0002). The guard fails closed: anything it
cannot parse or does not recognise is rejected.
"""

from __future__ import annotations

from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

# Statement types that change data, schema, session or files.
_FORBIDDEN_NODES = tuple(
    getattr(exp, name)
    for name in (
        "Insert",
        "Update",
        "Delete",
        "Merge",
        "Drop",
        "Create",
        "Alter",
        "Command",
        "Copy",
        "Pragma",
        "Set",
        "Use",
        "Grant",
        "Transaction",
        "Commit",
        "Rollback",
        "Attach",
        "Detach",
        "Describe",
        "Into",
        "LoadData",
        "Export",
        "Install",
    )
    if hasattr(exp, name)
)

# Functions that read files, reach the network or inspect the engine.
_FORBIDDEN_FUNCTION_PREFIXES = ("read_", "glob", "parquet_", "iceberg_", "delta_", "http", "s3")
_FORBIDDEN_FUNCTIONS = {
    "query",
    "query_table",
    "sniff_csv",
    "getenv",
    "current_setting",
    "load_extension",
    "system",
    "pg_read_file",
    "duckdb_settings",
    "duckdb_secrets",
    "duckdb_extensions",
    "duckdb_databases",
    "external_function",
    "system$get_predecessor_return_value",
}


class GuardError(ValueError):
    """Raised when a query is not allowed. The message is safe to show the agent."""


@dataclass(frozen=True)
class GuardedQuery:
    original_sql: str
    sql: str
    tables: tuple[str, ...]
    limit_applied: int


def _function_name(node: exp.Expression) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.name).lower()
    return (node.sql_name() or node.key).lower()


def guard_query(sql: str, allowed_schemas: tuple[str, ...], max_rows: int, dialect: str = "duckdb") -> GuardedQuery:
    """Validate a query and return a rewritten version with a row limit."""
    text = (sql or "").strip().rstrip(";").strip()
    if not text:
        raise GuardError("Empty query.")
    if len(text) > 20_000:
        raise GuardError("Query is too long.")

    try:
        statements = sqlglot.parse(text, read=dialect)
    except ParseError as err:
        raise GuardError(f"Could not parse the query: {str(err).splitlines()[0]}") from err

    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        raise GuardError("Send exactly one statement.")
    tree = statements[0]

    if not isinstance(tree, exp.Query):
        raise GuardError("Only SELECT queries are allowed.")

    for node in tree.walk():
        if isinstance(node, _FORBIDDEN_NODES):
            raise GuardError(f"{node.key.upper()} is not allowed. This gateway is read-only.")
        if isinstance(node, exp.Func):
            name = _function_name(node)
            if name in _FORBIDDEN_FUNCTIONS or name.startswith(_FORBIDDEN_FUNCTION_PREFIXES):
                raise GuardError(f"Function {name}() is not allowed.")

    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    tables = []
    for table in tree.find_all(exp.Table):
        if isinstance(table.this, exp.Func) or table.args.get("this") is None:
            raise GuardError("Table functions are not allowed. Query tables or views by name.")
        name = table.name.lower()
        schema = (table.db or "").lower()
        if not schema and name in cte_names:
            continue
        if table.catalog:
            raise GuardError("Use schema.table names without a database or catalog prefix.")
        if schema not in allowed_schemas:
            allowed = ", ".join(allowed_schemas)
            raise GuardError(f"Table {table.sql()} is outside the allowed schemas ({allowed}). Use schema.table.")
        tables.append(f"{schema}.{name}")

    if not tables:
        raise GuardError("The query must read from at least one allowed table.")

    limit_node = tree.args.get("limit")
    limit_value = None
    if limit_node is not None:
        literal = limit_node.expression
        if isinstance(literal, exp.Literal) and literal.is_int:
            limit_value = int(literal.this)
        else:
            raise GuardError("LIMIT must be a whole number.")
    applied = max_rows if limit_value is None else min(limit_value, max_rows)
    if isinstance(tree, exp.Select):
        rewritten = tree.copy()
        rewritten.set("limit", exp.Limit(expression=exp.Literal.number(applied)))
    else:
        # UNION and other set operations: wrap so the cap applies to the whole result.
        rewritten = exp.select("*").from_(tree.subquery("q")).limit(applied)

    return GuardedQuery(
        original_sql=sql,
        sql=rewritten.sql(dialect=dialect),
        tables=tuple(sorted(set(tables))),
        limit_applied=applied,
    )
