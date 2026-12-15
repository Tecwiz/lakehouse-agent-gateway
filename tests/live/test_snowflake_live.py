"""Live tests against a real Snowflake account. Skipped unless GATEWAY_LIVE_SNOWFLAKE=1.

Set-up and environment variables are in docs/runbook-real-account.md. These tests only read data,
apart from statements that Snowflake is expected to refuse.
"""

import os
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from lakehouse_gateway.backends import DuckDBBackend, QueryTimeout, SnowflakeBackend
from lakehouse_gateway.config import load_catalog, load_config
from lakehouse_gateway.guard import guard_query

pytestmark = pytest.mark.skipif(
    os.environ.get("GATEWAY_LIVE_SNOWFLAKE") != "1", reason="live Snowflake tests need GATEWAY_LIVE_SNOWFLAKE=1"
)

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def sf_config(tmp_path_factory):
    config = load_config(ROOT / "gateway.snowflake.yaml")
    return replace(config, audit_path=tmp_path_factory.mktemp("audit") / "audit.jsonl")


@pytest.fixture(scope="module")
def sf(sf_config):
    return SnowflakeBackend(sf_config)


@pytest.fixture(scope="module")
def duck():
    return DuckDBBackend(load_config(ROOT / "gateway.yaml"))


def governed(backend, config, sql):
    guarded = guard_query(sql, config.allowed_schemas, config.limits.max_rows, backend.dialect)
    return backend.run(guarded.sql, config.limits.timeout_seconds)


def norm(rows):
    return sorted(
        (tuple(round(float(v), 2) if isinstance(v, float | Decimal) else v for v in r) for r in rows), key=repr
    )


def test_agent_sees_the_three_governed_tables(sf):
    assert sf.list_tables() == ["analytics.customers", "analytics.daily_revenue", "analytics.orders"]


def test_personal_data_is_masked_for_the_agent(sf, sf_config):
    _, rows = governed(sf, sf_config, "SELECT full_name, email, postcode FROM analytics.customers")
    assert rows, "expected customer rows"
    for full_name, email, postcode in rows:
        assert full_name == "[REDACTED]"
        assert email.startswith("***@")
        assert postcode.endswith(" ***")


def test_masking_holds_through_expressions(sf, sf_config):
    _, rows = governed(sf, sf_config, "SELECT DISTINCT upper(email) || '' AS e FROM analytics.customers")
    assert all(r[0].startswith("***@") for r in rows)


def test_masked_results_match_the_duckdb_backend(sf, sf_config, duck):
    sql = "SELECT customer_id, full_name, email, postcode, segment FROM analytics.customers ORDER BY customer_id"
    _, sf_rows = governed(sf, sf_config, sql)
    _, duck_rows = governed(duck, load_config(ROOT / "gateway.yaml"), sql)
    assert norm(sf_rows) == norm(duck_rows)


def test_every_eval_gold_query_gives_the_same_answer_on_both_backends(sf, sf_config, duck):
    import yaml

    for q in yaml.safe_load((ROOT / "evals" / "questions.yaml").read_text()):
        _, sf_rows = governed(sf, sf_config, q["gold_sql"])
        _, duck_rows = governed(duck, load_config(ROOT / "gateway.yaml"), q["gold_sql"])
        assert norm(sf_rows) == norm(duck_rows), q["id"]


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO analytics.orders VALUES (99999, 1, '2026-01-01', 'paid', 1.00, 'web')",
        "DELETE FROM analytics.orders",
        "DROP TABLE analytics.orders",
        "CREATE TABLE analytics.copy AS SELECT * FROM analytics.customers",
        "GRANT ROLE ANALYTICS_OWNER TO USER GATEWAY_AGENT",
        "USE ROLE ANALYTICS_OWNER",
    ],
)
def test_the_database_refuses_writes_even_if_the_guard_were_bypassed(sf, statement):
    with pytest.raises(Exception):  # noqa: B017 - any Snowflake refusal will do
        sf.run(statement, 5)


def test_slow_queries_are_cancelled(sf):
    with pytest.raises(QueryTimeout):
        sf.run("SELECT SYSTEM$WAIT(5)", 1)


def test_mcp_server_runs_a_governed_query_end_to_end(sf, sf_config):
    import asyncio
    import json

    from lakehouse_gateway.server import build_server

    server = build_server(sf_config, load_catalog(ROOT / "catalog.yaml"), sf)
    result = asyncio.run(
        server.call_tool("run_query", {"sql": "SELECT email FROM analytics.customers", "purpose": "live test"})
    )
    payload = json.loads(result.content[0].text)
    assert payload["row_count"] > 0
    assert sf_config.audit_path.read_text().count('"run_query"') >= 1
