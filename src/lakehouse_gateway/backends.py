"""Query backends.

DuckDBBackend runs fully offline on sample data. It loads raw tables, builds
governed (masked) tables in the allowed schema, drops the raw data, and then
locks the engine so it cannot read files, reach the network or change its own
settings.

SnowflakeBackend connects with a read-only role. Masking there must be enforced
by Snowflake masking policies on that role (see docs/adr/0001). It has not been
tested against a real Snowflake account.
"""

from __future__ import annotations

import os
import threading
from typing import Protocol

import duckdb

from . import sample_data
from .config import GatewayConfig


class QueryTimeout(RuntimeError):
    pass


class Backend(Protocol):
    dialect: str

    def list_tables(self) -> list[str]: ...
    def describe(self, table: str) -> list[dict]: ...
    def run(self, sql: str, timeout_seconds: float) -> tuple[list[str], list[tuple]]: ...


_MASK_SQL = {
    "email": "regexp_replace({col}, '^[^@]+', '***')",
    "redact": "'[REDACTED]'",
    "partial": "split_part({col}, ' ', 1) || ' ***'",
}


class DuckDBBackend:
    dialect = "duckdb"

    def __init__(self, config: GatewayConfig):
        self.config = config
        self.con = duckdb.connect(":memory:")
        self._load_raw()
        self._create_governed_views()
        self._lock_down()

    def _load_raw(self) -> None:
        c = self.con
        c.execute("CREATE SCHEMA raw")
        c.execute(
            "CREATE TABLE raw.customers (customer_id INTEGER, full_name VARCHAR, email VARCHAR, "
            "postcode VARCHAR, segment VARCHAR, signup_date DATE, notes VARCHAR)"
        )
        c.executemany("INSERT INTO raw.customers VALUES (?, ?, ?, ?, ?, ?, ?)", sample_data.customers())
        c.execute(
            "CREATE TABLE raw.orders (order_id INTEGER, customer_id INTEGER, order_date DATE, "
            "status VARCHAR, amount_gbp DECIMAL(10,2), channel VARCHAR)"
        )
        c.executemany("INSERT INTO raw.orders VALUES (?, ?, ?, ?, ?, ?)", sample_data.orders())

    def _create_governed_views(self) -> None:
        c = self.con
        schema = self.config.allowed_schemas[0]
        c.execute(f"CREATE SCHEMA {schema}")
        for table in ("customers", "orders"):
            cols = [r[0] for r in c.execute(f"DESCRIBE raw.{table}").fetchall()]
            select = []
            for col in cols:
                mask = self.config.masking.get(f"{table}.{col}")
                expr = _MASK_SQL[mask].format(col=col) if mask else col
                select.append(f"{expr} AS {col}")
            c.execute(f"CREATE TABLE {schema}.{table} AS SELECT {', '.join(select)} FROM raw.{table}")
        c.execute(
            f"CREATE VIEW {schema}.daily_revenue AS "
            "SELECT order_date, channel, count(*) AS orders, sum(amount_gbp) AS revenue_gbp "
            f"FROM {schema}.orders WHERE status IN ('paid', 'shipped') GROUP BY order_date, channel"
        )
        # Remove the unmasked data so it is not reachable even if the SQL guard were bypassed.
        c.execute("DROP SCHEMA raw CASCADE")

    def _lock_down(self) -> None:
        self.con.execute("SET enable_external_access = false")
        self.con.execute("SET lock_configuration = true")

    def list_tables(self) -> list[str]:
        rows = self.con.execute(
            "SELECT table_schema || '.' || table_name FROM information_schema.tables "
            "WHERE table_schema IN (SELECT unnest(?)) ORDER BY 1",
            [list(self.config.allowed_schemas)],
        ).fetchall()
        return [r[0] for r in rows]

    def describe(self, table: str) -> list[dict]:
        schema, _, name = table.lower().partition(".")
        if schema not in self.config.allowed_schemas or not name:
            raise KeyError(table)
        rows = self.con.execute(
            "SELECT column_name, data_type FROM information_schema.columns "
            "WHERE table_schema = ? AND table_name = ? ORDER BY ordinal_position",
            [schema, name],
        ).fetchall()
        if not rows:
            raise KeyError(table)
        return [{"column": r[0], "type": r[1]} for r in rows]

    def run(self, sql: str, timeout_seconds: float) -> tuple[list[str], list[tuple]]:
        cursor = self.con.cursor()
        timer = threading.Timer(timeout_seconds, cursor.interrupt)
        timer.start()
        try:
            result = cursor.execute(sql)
            columns = [d[0] for d in result.description]
            return columns, result.fetchall()
        except duckdb.InterruptException as err:
            raise QueryTimeout(f"Query cancelled after {timeout_seconds} seconds.") from err
        finally:
            timer.cancel()
            cursor.close()


class SnowflakeBackend:  # pragma: no cover - needs a real account; untested
    dialect = "snowflake"

    def __init__(self, config: GatewayConfig):
        import snowflake.connector  # optional dependency

        sf = config.snowflake
        self.config = config
        self.con = snowflake.connector.connect(
            account=os.environ[sf.get("account_env", "SNOWFLAKE_ACCOUNT")],
            user=os.environ[sf.get("user_env", "SNOWFLAKE_USER")],
            private_key_file=os.environ[sf.get("private_key_path_env", "SNOWFLAKE_PRIVATE_KEY_PATH")],
            role=sf["role"],
            warehouse=sf["warehouse"],
            database=sf["database"],
            session_parameters={"QUERY_TAG": "lakehouse-agent-gateway"},
        )

    def list_tables(self) -> list[str]:
        cur = self.con.cursor()
        cur.execute(
            "SELECT LOWER(table_schema || '.' || table_name) FROM information_schema.tables "
            "WHERE LOWER(table_schema) IN (" + ",".join(["%s"] * len(self.config.allowed_schemas)) + ")",
            list(self.config.allowed_schemas),
        )
        return sorted(r[0] for r in cur.fetchall())

    def describe(self, table: str) -> list[dict]:
        schema, _, name = table.lower().partition(".")
        if schema not in self.config.allowed_schemas:
            raise KeyError(table)
        cur = self.con.cursor()
        cur.execute(
            "SELECT LOWER(column_name), data_type FROM information_schema.columns "
            "WHERE LOWER(table_schema) = %s AND LOWER(table_name) = %s ORDER BY ordinal_position",
            [schema, name],
        )
        rows = cur.fetchall()
        if not rows:
            raise KeyError(table)
        return [{"column": r[0], "type": r[1]} for r in rows]

    def run(self, sql: str, timeout_seconds: float) -> tuple[list[str], list[tuple]]:
        cur = self.con.cursor()
        cur.execute(f"ALTER SESSION SET STATEMENT_TIMEOUT_IN_SECONDS = {int(timeout_seconds)}")
        cur.execute(sql)
        return [d[0].lower() for d in cur.description], cur.fetchall()


def make_backend(config: GatewayConfig) -> Backend:
    if config.backend == "snowflake":
        return SnowflakeBackend(config)
    return DuckDBBackend(config)
