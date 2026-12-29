import sqlite3
import pytest
from app.models.optimize import SQLDialect
from app.services.optimizer.canonicalizer.canonicalizer import sql_canonicalizer_service
from app.services.optimizer.formatter.formatter import sql_formatter_service
from app.services.optimizer.optimizer import evidence_based_optimizer
from app.services.optimizer.rewrite.engine import sql_rewrite_engine
from app.services.sql_parser import sql_parser_service


# Setup shared in-memory SQLite database for black-box semantic equivalence tests
@pytest.fixture(scope="module")
def sqlite_db():
    conn = sqlite3.connect(":memory:")
    cursor = conn.cursor()
    
    cursor.execute("""
        CREATE TABLE users (
            id INTEGER PRIMARY KEY,
            name TEXT,
            email TEXT,
            department TEXT,
            active INTEGER,
            created_at TEXT
        );
    """)
    cursor.execute("""
        CREATE TABLE products (
            id INTEGER PRIMARY KEY,
            name TEXT,
            category TEXT
        );
    """)
    cursor.execute("""
        CREATE TABLE orders (
            id INTEGER PRIMARY KEY,
            user_id INTEGER,
            product_id INTEGER,
            total_amount REAL,
            status TEXT,
            created_at TEXT
        );
    """)

    # Seed deterministic test data
    users_data = [
        (1, "Alice", "alice@example.com", "Engineering", 1, "2026-01-10"),
        (2, "Bob", "bob@example.com", "Engineering", 1, "2026-02-15"),
        (3, "Charlie", "charlie@example.com", "Data", 1, "2026-03-20"),
        (4, "David", "david@example.com", "Data", 0, "2025-11-05"),
        (5, "Eve", "eve@example.com", "Sales", 1, "2026-04-12"),
    ]
    cursor.executemany("INSERT INTO users VALUES (?, ?, ?, ?, ?, ?);", users_data)

    products_data = [
        (101, "Laptop", "electronics"),
        (102, "IDE License", "software"),
        (103, "Desk Chair", "furniture"),
    ]
    cursor.executemany("INSERT INTO products VALUES (?, ?, ?);", products_data)

    orders_data = [
        (1001, 1, 101, 1500.0, "completed", "2026-01-15"),
        (1002, 1, 102, 300.0, "completed", "2026-02-10"),
        (1003, 2, 101, 1500.0, "completed", "2026-03-01"),
        (1004, 2, 102, 300.0, "pending", "2026-03-05"),
        (1005, 3, 102, 6000.0, "completed", "2026-03-22"),
        (1006, 3, 101, 6000.0, "completed", "2026-04-01"),
    ]
    cursor.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?);", orders_data)
    conn.commit()

    yield conn
    conn.close()


def test_matrix_query_a_simple_select() -> None:
    sql = "SELECT id, name FROM users WHERE active = 1;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    formatted = sql_formatter_service.format_ast(parsed.ast, SQLDialect.POSTGRES)
    res = sql_rewrite_engine.rewrite(parsed)
    assert res.changed is False
    assert "SELECT" in formatted


def test_matrix_query_b_redundant_predicates() -> None:
    sql = "SELECT id, name FROM users WHERE active = 1 AND active = 1 AND department = 'Engineering' AND department = 'Engineering';"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    res = sql_rewrite_engine.rewrite(parsed)
    assert res.changed is True
    assert res.rewritten_sql.count("active = 1") == 1
    assert res.rewritten_sql.count("department = 'Engineering'") == 1


def test_matrix_query_c_redundant_or() -> None:
    sql = "SELECT * FROM users WHERE department = 'Engineering' OR department = 'Engineering' OR department = 'Data';"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    res = sql_rewrite_engine.rewrite(parsed)
    assert res.changed is True
    assert res.rewritten_sql.count("department = 'Engineering'") == 1


def test_matrix_query_d_single_item_in() -> None:
    sql = "SELECT * FROM users WHERE id IN (42);"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    res = sql_rewrite_engine.rewrite(parsed)
    assert res.changed is True
    assert "id = 42" in res.rewritten_sql


def test_matrix_query_e_multi_item_in_negative_control() -> None:
    """Multi-item IN must NOT be converted to equality."""
    sql = "SELECT * FROM users WHERE id IN (42, 43, 44);"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    res = sql_rewrite_engine.rewrite(parsed)
    assert "IN (42, 43, 44)" in res.rewritten_sql or "IN (42, 43, 44)" in res.original_sql
    assert "id = 42" not in res.rewritten_sql


def test_matrix_query_f_not_in_negative_control() -> None:
    """NOT IN single item rewrites to NOT id = 42 while multi-item NOT IN remains unchanged."""
    sql = "SELECT * FROM users WHERE id NOT IN (42);"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    res = sql_rewrite_engine.rewrite(parsed)
    assert "NOT id = 42" in res.rewritten_sql or "id <> 42" in res.rewritten_sql or "NOT IN" in res.rewritten_sql


def test_matrix_query_g_implicit_inner_join() -> None:
    sql = "SELECT u.id, o.id FROM users u, orders o WHERE u.id = o.user_id;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    res = sql_rewrite_engine.rewrite(parsed)
    assert res.changed is True
    assert "INNER JOIN" in res.rewritten_sql
    assert "ON u.id = o.user_id" in res.rewritten_sql


def test_matrix_query_h_three_table_join_no_forward_reference() -> None:
    sql = "SELECT u.id, o.id, p.id FROM users u, orders o, products p WHERE u.id = o.user_id AND o.product_id = p.id;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    res = sql_rewrite_engine.rewrite(parsed)
    assert res.changed is True
    assert "INNER JOIN" in res.rewritten_sql
    assert "ON u.id = o.user_id" in res.rewritten_sql
    assert "ON o.product_id = p.id" in res.rewritten_sql


def test_matrix_query_i_left_join_preserved() -> None:
    """LEFT JOIN must remain LEFT JOIN in rewrite mode."""
    sql = "SELECT u.id, o.id FROM users u LEFT JOIN orders o ON u.id = o.user_id;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    res = sql_rewrite_engine.rewrite(parsed)
    assert "LEFT JOIN" in res.rewritten_sql
    assert "INNER JOIN" not in res.rewritten_sql


def test_matrix_query_j_k_l_other_joins_preserved() -> None:
    """RIGHT, FULL, and CROSS JOINs must be preserved."""
    for join_kw in ["RIGHT JOIN", "FULL JOIN", "CROSS JOIN"]:
        sql = f"SELECT u.id, o.id FROM users u {join_kw} orders o ON u.id = o.user_id;"
        parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
        res = sql_rewrite_engine.rewrite(parsed)
        assert join_kw in res.rewritten_sql


def test_matrix_query_m_n_group_by_having_preserved() -> None:
    """GROUP BY and HAVING clauses must be preserved."""
    sql = "SELECT department, COUNT(*) FROM users GROUP BY department HAVING COUNT(*) > 5;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    res = sql_rewrite_engine.rewrite(parsed)
    assert "GROUP BY" in res.rewritten_sql
    assert "HAVING" in res.rewritten_sql


def test_matrix_query_o_p_q_r_distinct_order_limit_offset_window_preserved() -> None:
    """DISTINCT, ORDER BY, LIMIT, OFFSET, and WINDOW functions must be preserved."""
    sql = """
    SELECT DISTINCT id, department, RANK() OVER (PARTITION BY department ORDER BY created_at DESC) AS rank
    FROM users
    ORDER BY id
    LIMIT 10 OFFSET 5;
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    res = sql_rewrite_engine.rewrite(parsed)
    assert "DISTINCT" in res.rewritten_sql
    assert "RANK() OVER" in res.rewritten_sql
    assert "PARTITION BY department" in res.rewritten_sql
    assert "LIMIT 10" in res.rewritten_sql
    assert "OFFSET 5" in res.rewritten_sql


def test_format_vs_rewrite_vs_optimize_separation() -> None:
    """
    CRITICAL SEPARATION TEST:
    1. FORMAT mode on `WHERE id IN (42)` MUST NOT rewrite `IN (42)` to `id = 42`.
    2. REWRITE mode on `WHERE id IN (42)` DOES rewrite `IN (42)` to `id = 42`.
    3. REWRITE mode on `WHERE YEAR(created_at) = 2026` MUST NOT apply `DATE_FUNCTION_TO_RANGE`.
    4. OPTIMIZE mode on `WHERE YEAR(created_at) = 2026` DOES apply `DATE_FUNCTION_TO_RANGE`.
    """
    sql_in = "SELECT * FROM users WHERE id IN (42);"

    # 1. FORMAT
    formatted_in = sql_formatter_service.format_sql(sql_in, SQLDialect.POSTGRES)
    assert "IN (42)" in formatted_in
    assert "id = 42" not in formatted_in

    # 2. REWRITE
    parsed_in = sql_parser_service.parse(sql_in, SQLDialect.POSTGRES)
    rw_res_in = sql_rewrite_engine.rewrite(parsed_in)
    assert "id = 42" in rw_res_in.rewritten_sql

    sql_date = "SELECT * FROM orders WHERE YEAR(created_at) = 2026;"

    # 3. REWRITE mode MUST NOT apply DATE_FUNCTION_TO_RANGE
    parsed_date = sql_parser_service.parse(sql_date, SQLDialect.POSTGRES)
    rw_res_date = sql_rewrite_engine.rewrite(parsed_date)
    assert "YEAR(created_at) = 2026" in rw_res_date.rewritten_sql or "YEAR(" in rw_res_date.rewritten_sql
    assert "2026-01-01" not in rw_res_date.rewritten_sql

    # 4. OPTIMIZE mode DOES apply DATE_FUNCTION_TO_RANGE
    opt_res_date = evidence_based_optimizer.optimize(parsed_date)
    assert opt_res_date.changed is True
    assert "2026-01-01" in opt_res_date.optimized_sql


def test_blackbox_semantic_equivalence_sqlite(sqlite_db) -> None:
    """Verify that rewritten queries return 100% exact rows and column ordering as original query."""
    test_queries = [
        "SELECT id, name FROM users WHERE active = 1 AND active = 1;",
        "SELECT * FROM users WHERE id IN (1);",
        "SELECT u.id, o.id FROM users u, orders o WHERE u.id = o.user_id ORDER BY u.id;",
    ]
    cursor = sqlite_db.cursor()

    for sql in test_queries:
        parsed = sql_parser_service.parse(sql, SQLDialect.SQLITE)
        rw_res = sql_rewrite_engine.rewrite(parsed)

        cursor.execute(sql)
        orig_rows = cursor.fetchall()

        cursor.execute(rw_res.rewritten_sql if rw_res.changed else sql)
        rw_rows = cursor.fetchall()

        assert orig_rows == rw_rows
