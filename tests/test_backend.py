import duckdb
import pytest

from lakehouse_gateway.backends import QueryTimeout


def test_only_governed_tables_are_visible(backend):
    assert backend.list_tables() == ["analytics.customers", "analytics.daily_revenue", "analytics.orders"]


def test_personal_data_is_masked(backend):
    _, rows = backend.run("SELECT full_name, email, postcode FROM analytics.customers LIMIT 20", 5)
    for name, email, postcode in rows:
        assert name == "[REDACTED]"
        assert email.startswith("***@")
        assert postcode.endswith(" ***")


def test_raw_data_is_not_reachable_even_without_the_guard(backend):
    with pytest.raises(duckdb.Error):
        backend.run("SELECT * FROM raw.customers", 5)


def test_engine_cannot_read_files_or_change_settings(backend):
    with pytest.raises(duckdb.Error):
        backend.run("SELECT * FROM read_csv('/etc/hosts')", 5)
    with pytest.raises(duckdb.Error):
        backend.run("SET enable_external_access = true", 5)


def test_long_queries_are_cancelled(backend):
    with pytest.raises(QueryTimeout):
        backend.run("SELECT count(*) FROM range(100000000000) t(i) WHERE i % 7 = 3", 0.3)


def test_describe_rejects_unknown_or_hidden_tables(backend):
    with pytest.raises(KeyError):
        backend.describe("raw.customers")
    with pytest.raises(KeyError):
        backend.describe("analytics.nope")
