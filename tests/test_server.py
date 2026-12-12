import asyncio
import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from lakehouse_gateway.audit import AuditLog
from lakehouse_gateway.server import build_server


def call(server, name, args):
    result = asyncio.run(server.call_tool(name, args))
    return json.loads(result.content[0].text)


@pytest.fixture
def server(config, catalog, backend):
    return build_server(config, catalog, backend)


def test_exposes_four_tools(server):
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert names == {"list_tables", "search_catalog", "describe_table", "run_query"}


def test_describe_marks_masked_columns(server):
    out = call(server, "describe_table", {"table": "analytics.customers"})
    masked = {c["column"] for c in out["columns"] if c["masked"]}
    assert masked == {"email", "full_name", "postcode"}
    assert out["owner"] == "Customer Data team"


def test_query_results_are_labelled_capped_and_flagged(server, config):
    out = call(server, "run_query", {"sql": "select customer_id, notes from analytics.customers", "purpose": "test"})
    assert "untrusted data" in out["data_notice"]
    assert out["row_count"] == config.limits.max_rows
    assert out["truncated"] is True
    assert any(f["column"] == "notes" for f in out["injection_flags"])


def test_denied_queries_raise_and_are_audited(server, config):
    with pytest.raises(ToolError):
        asyncio.run(server.call_tool("run_query", {"sql": "drop table analytics.orders"}))
    entries = AuditLog(config.audit_path).read()
    assert entries[-1]["status"] == "denied"
    assert entries[-1]["sql"] == "drop table analytics.orders"


def test_successful_queries_are_audited_with_executed_sql(server, config):
    call(server, "run_query", {"sql": "select count(*) from analytics.orders", "purpose": "count orders"})
    last = AuditLog(config.audit_path).read()[-1]
    assert last["status"] == "ok"
    assert last["purpose"] == "count orders"
    assert last["executed_sql"].endswith("LIMIT 200")
    assert last["tables"] == ["analytics.orders"]


def test_search_finds_business_terms(server):
    out = call(server, "search_catalog", {"term": "segment"})
    assert out["matches"][0]["table"] == "analytics.customers"
