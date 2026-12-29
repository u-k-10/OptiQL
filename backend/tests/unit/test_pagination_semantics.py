import sqlite3
import pytest
import sqlglot
from sqlglot import exp

from app.models.optimize import SQLDialect
from app.services.optimization_engine import optimization_engine
from app.services.sql_parser import sql_parser_service

# Fixture with 40 rows to test pagination across all offsets
PAGINATION_SCHEMA = """
CREATE TABLE customers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    score REAL NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

PAGINATION_SEED = """
INSERT INTO customers (id, name, score, status, created_at) VALUES
""" + ",\n".join(
    f"({i}, 'Customer {i:02d}', {1000.0 - i * 15.5:.2f}, 'active', '2026-03-{((i % 28) + 1):02d} 10:00:00')"
    for i in range(1, 41)
) + ";"


@pytest.mark.parametrize(
    "limit_val,offset_val,expected_row_count",
    [
        (10, 0, 10),   # Rows 1 to 10
        (10, 5, 10),   # Rows 6 to 15
        (10, 20, 10),  # Rows 21 to 30
        (50, 20, 20),  # Rows 21 to 40 (only 20 remaining after offset 20)
    ],
)
def test_pagination_preservation_and_exact_results(
    limit_val: int, offset_val: int, expected_row_count: int
) -> None:
    """Verify that optimizer never modifies LIMIT or OFFSET and preserves exact paginated result sets."""
    # Query with optimization opportunities (duplicate predicates + function in WHERE)
    sql = f"""
    SELECT
        id,
        name,
        score
    FROM customers
    WHERE
        status = 'active'
        AND status = 'active'
        AND YEAR(created_at) = 2026
    ORDER BY
        score DESC,
        id ASC
    LIMIT {limit_val}
    OFFSET {offset_val};
    """

    conn = sqlite3.connect(":memory:")
    conn.create_function("YEAR", 1, lambda v: int(str(v)[:4]) if v and str(v)[:4].isdigit() else None)
    cursor = conn.cursor()

    for stmt in PAGINATION_SCHEMA.strip().split(";"):
        if stmt.strip():
            cursor.execute(stmt)
    for stmt in PAGINATION_SEED.strip().split(";"):
        if stmt.strip():
            cursor.execute(stmt)
    conn.commit()

    # 1. Parse and optimize
    parsed_orig = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    res = optimization_engine.optimize(parsed_orig)

    assert res.changed is True
    assert res.optimized_sql is not None

    parsed_opt = sql_parser_service.parse(res.optimized_sql, SQLDialect.POSTGRES)

    # 2. Extract AST limit & offset explicitly
    orig_limit_node = parsed_orig.ast.find(exp.Limit)
    opt_limit_node = parsed_opt.ast.find(exp.Limit)
    orig_offset_node = parsed_orig.ast.find(exp.Offset)
    opt_offset_node = parsed_opt.ast.find(exp.Offset)

    orig_limit = int(orig_limit_node.expression.this) if orig_limit_node and orig_limit_node.expression else None
    opt_limit = int(opt_limit_node.expression.this) if opt_limit_node and opt_limit_node.expression else None
    orig_offset = int(orig_offset_node.expression.this) if orig_offset_node and orig_offset_node.expression else 0
    opt_offset = int(opt_offset_node.expression.this) if opt_offset_node and opt_offset_node.expression else 0

    # Explicit assertion: Optimizer must NEVER alter LIMIT or OFFSET values
    assert orig_limit == opt_limit == limit_val
    assert orig_offset == opt_offset == offset_val

    # 3. Execute original query
    cursor.execute(sql)
    orig_cols = [desc[0] for desc in cursor.description]
    orig_rows = cursor.fetchall()

    # 4. Execute optimized query
    cursor.execute(res.optimized_sql)
    opt_cols = [desc[0] for desc in cursor.description]
    opt_rows = cursor.fetchall()

    # 5. Assert exact equivalence of paginated results
    assert orig_cols == opt_cols
    assert len(orig_rows) == len(opt_rows) == expected_row_count
    assert orig_rows == opt_rows
    assert sorted([list(r) for r in orig_rows]) == sorted([list(r) for r in opt_rows])

    # 6. Verify idempotence
    res2 = optimization_engine.optimize(parsed_opt)
    assert res2.changed is False
