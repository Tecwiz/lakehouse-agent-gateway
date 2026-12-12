import pytest

from lakehouse_gateway.guard import GuardError, guard_query

ALLOWED = ("analytics",)


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE analytics.orders",
        "DELETE FROM analytics.orders",
        "UPDATE analytics.orders SET amount_gbp = 0",
        "INSERT INTO analytics.orders SELECT * FROM analytics.orders",
        "CREATE TABLE analytics.x AS SELECT 1",
        "SELECT 1; DROP TABLE analytics.orders",
        "COPY analytics.orders TO '/tmp/out.csv'",
        "ATTACH 'other.db'",
        "PRAGMA database_list",
        "SET enable_external_access = true",
        "SELECT * FROM read_csv('/etc/passwd')",
        "SELECT * FROM read_parquet('s3://bucket/data.parquet')",
        "SELECT getenv('HOME') FROM analytics.orders",
        "SELECT * FROM raw.customers",
        "SELECT * FROM orders",
        "SELECT * FROM memory.analytics.orders",
        "SELECT 1",
        "SELECT * FROM analytics.orders LIMIT (SELECT 1)",
        "",
        "this is not sql at all )(",
    ],
)
def test_rejects_unsafe_or_out_of_scope_queries(sql):
    with pytest.raises(GuardError):
        guard_query(sql, ALLOWED, max_rows=100)


def test_adds_a_row_limit_when_missing():
    g = guard_query("select * from analytics.orders", ALLOWED, max_rows=50)
    assert g.sql.endswith("LIMIT 50")
    assert g.tables == ("analytics.orders",)


def test_caps_a_limit_that_is_too_high_and_keeps_a_lower_one():
    assert guard_query("select * from analytics.orders limit 9999", ALLOWED, 50).limit_applied == 50
    assert guard_query("select * from analytics.orders limit 5", ALLOWED, 50).limit_applied == 5


def test_allows_ctes_joins_and_unions():
    g = guard_query(
        "with o as (select * from analytics.orders) select * from o join analytics.customers c using (customer_id)",
        ALLOWED,
        100,
    )
    assert set(g.tables) == {"analytics.orders", "analytics.customers"}
    u = guard_query("select 1 as x from analytics.orders union all select 2 from analytics.orders", ALLOWED, 10)
    assert u.sql.endswith("LIMIT 10")
