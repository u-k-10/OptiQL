import pytest
from app.models.optimize import SQLDialect
from app.services.ai.semantic_validator import semantic_ai_validator
from app.services.optimization_engine import optimization_engine
from app.services.semantic_evaluator import semantic_evaluator
from app.services.sql_parser import SQLParseError, sql_parser_service
from tests.unit.test_semantic_equivalence import SCHEMA_DDL, SEED_DATA_SQL


@pytest.mark.parametrize(
    "name,query,expect_valid,should_change",
    [
        (
            "1_simple_select",
            "SELECT id, name FROM users WHERE active = 1;",
            True,
            False,
        ),
        (
            "2_select_star",
            "SELECT * FROM users WHERE active = 1;",
            True,
            False,
        ),
        (
            "3_implicit_2_table_join",
            "SELECT u.name, o.total_amount FROM users u, orders o WHERE u.id = o.user_id AND u.active = 1;",
            True,
            True,
        ),
        (
            "4_implicit_3_table_join",
            "SELECT u.name, o.total_amount, p.category FROM users u, orders o, products p WHERE u.id = o.user_id AND o.product_id = p.id AND u.active = 1;",
            True,
            True,
        ),
        (
            "5_implicit_4_table_join",
            "SELECT u.name, o.total_amount, p.category, i.item_name FROM users u, orders o, products p, items i WHERE u.id = o.user_id AND o.product_id = p.id AND i.order_id = o.id AND u.active = 1;",
            True,
            True,
        ),
        (
            "6_non_adjacent_join_preds",
            "SELECT u.name, o.total_amount, p.category FROM users u, orders o, products p WHERE p.id = o.product_id AND u.active = 1 AND o.user_id = u.id;",
            True,
            True,
        ),
        (
            "7_multiple_join_preds_same_table",
            "SELECT u.name, o.total_amount FROM users u, orders o WHERE u.id = o.user_id AND u.department = 'Engineering';",
            True,
            True,
        ),
        (
            "8_left_join_preserved",
            "SELECT u.name, o.total_amount FROM users u LEFT JOIN orders o ON u.id = o.user_id WHERE u.active = 1;",
            True,
            False,
        ),
        (
            "9_right_join_preserved",
            "SELECT u.name, o.total_amount FROM users u RIGHT JOIN orders o ON u.id = o.user_id;",
            True,
            False,
        ),
        (
            "10_full_join_preserved",
            "SELECT u.name, o.total_amount FROM users u FULL OUTER JOIN orders o ON u.id = o.user_id;",
            True,
            False,
        ),
        (
            "11_cross_join_preserved",
            "SELECT u.name, p.category FROM users u CROSS JOIN products p WHERE u.active = 1;",
            True,
            False,
        ),
        (
            "12_nested_joins",
            "SELECT u.name, o.total_amount, i.item_name FROM users u INNER JOIN orders o ON u.id = o.user_id LEFT JOIN items i ON o.id = i.order_id WHERE u.active = 1;",
            True,
            False,
        ),
        (
            "13_cte_simple",
            "WITH active_users AS (SELECT id, name FROM users WHERE active = 1) SELECT * FROM active_users;",
            True,
            False,
        ),
        (
            "14_multiple_ctes",
            "WITH u_cte AS (SELECT id, name FROM users WHERE active = 1), o_cte AS (SELECT id, user_id, total_amount FROM orders WHERE status = 'completed') SELECT u_cte.name, o_cte.total_amount FROM u_cte, o_cte WHERE u_cte.id = o_cte.user_id;",
            True,
            True,
        ),
        (
            "15_nested_cte",
            "WITH base AS (SELECT id, user_id, total_amount FROM orders WHERE status = 'completed'), agg AS (SELECT user_id, SUM(total_amount) AS rev FROM base GROUP BY user_id) SELECT * FROM agg WHERE rev > 1000;",
            True,
            False,
        ),
        (
            "16_in_subquery",
            "SELECT name FROM users WHERE id IN (SELECT user_id FROM orders WHERE total_amount > 1000);",
            True,
            False,
        ),
        (
            "17_exists_subquery",
            "SELECT name FROM users u WHERE EXISTS (SELECT 1 FROM orders o WHERE o.user_id = u.id AND o.total_amount > 2000);",
            True,
            False,
        ),
        (
            "18_scalar_subquery",
            "SELECT name, (SELECT MAX(total_amount) FROM orders WHERE user_id = users.id) AS max_spent FROM users WHERE active = 1;",
            True,
            False,
        ),
        (
            "19_derived_table",
            "SELECT dt.dept, dt.user_count FROM (SELECT department AS dept, COUNT(*) AS user_count FROM users GROUP BY department) dt WHERE dt.user_count > 1;",
            True,
            False,
        ),
        (
            "20_nested_derived_table",
            "SELECT * FROM (SELECT dt.user_id, dt.avg_spend FROM (SELECT user_id, AVG(total_amount) AS avg_spend FROM orders GROUP BY user_id) dt WHERE dt.avg_spend > 500) outer_dt;",
            True,
            False,
        ),
        (
            "21_year_function_filter",
            "SELECT * FROM orders WHERE YEAR(created_at) = 2026;",
            True,
            True,
        ),
        (
            "22_date_function_filter",
            "SELECT * FROM orders WHERE DATE(created_at) = '2026-03-12';",
            True,
            True,
        ),
        (
            "23_having_non_aggregate_pushdown",
            "SELECT user_id, SUM(total_amount) AS total FROM orders GROUP BY user_id HAVING user_id > 1 AND SUM(total_amount) > 1000;",
            True,
            True,
        ),
        (
            "24_group_by_with_aggregate_having",
            "SELECT department, COUNT(*) FROM users GROUP BY department HAVING COUNT(*) > 1;",
            True,
            False,
        ),
        (
            "25_distinct_query",
            "SELECT DISTINCT department FROM users WHERE active = 1;",
            True,
            False,
        ),
        (
            "26_window_function",
            "SELECT id, user_id, total_amount, RANK() OVER (PARTITION BY user_id ORDER BY total_amount DESC) AS rnk FROM orders;",
            True,
            False,
        ),
        (
            "27_limit_offset",
            "SELECT id, name FROM users ORDER BY id LIMIT 10 OFFSET 5;",
            True,
            False,
        ),
        (
            "28_order_by_multiple_columns",
            "SELECT id, name, department FROM users ORDER BY department ASC, id DESC;",
            True,
            False,
        ),
        (
            "29_null_predicates",
            "SELECT id, user_id, total_amount FROM orders WHERE user_id IS NOT NULL AND status IS NOT NULL;",
            True,
            False,
        ),
        (
            "30_between_predicate",
            "SELECT * FROM orders WHERE total_amount BETWEEN 500 AND 2000;",
            True,
            False,
        ),
        (
            "31_case_expression",
            "SELECT id, total_amount, CASE WHEN total_amount > 2000 THEN 'HIGH' WHEN total_amount > 1000 THEN 'MED' ELSE 'LOW' END AS tier FROM orders;",
            True,
            False,
        ),
        (
            "32_or_duplicate_deduplication",
            "SELECT * FROM orders WHERE status = 'completed' OR status = 'completed' OR total_amount > 3000;",
            True,
            True,
        ),
        (
            "33_and_duplicate_deduplication",
            "SELECT * FROM users WHERE active = 1 AND active = 1 AND department = 'Engineering';",
            True,
            True,
        ),
        (
            "34_single_item_in_simplification",
            "SELECT * FROM users WHERE department IN ('Engineering');",
            True,
            True,
        ),
        (
            "35_redundant_boolean_constant",
            "SELECT * FROM users WHERE active = 1 AND TRUE;",
            True,
            True,
        ),
    ],
)
def test_adversarial_queries_matrix(
    name: str, query: str, expect_valid: bool, should_change: bool
) -> None:
    """Rigorously test matrix of adversarial queries for syntax validity, semantic preservation, and idempotence."""
    parsed = sql_parser_service.parse(query, SQLDialect.POSTGRES)
    res = optimization_engine.optimize(parsed)

    assert res is not None
    if should_change:
        assert res.changed is True
        assert res.optimized_sql is not None

        # 1. SQL Validity Invariant: Re-parse must succeed
        reparsed = sql_parser_service.parse(res.optimized_sql, SQLDialect.POSTGRES)
        assert reparsed is not None

        # 2. Semantic Validator Invariant
        val_res = semantic_ai_validator.validate(parsed, reparsed)
        assert val_res.accepted is True, f"Semantic validator rejected rewrite: {val_res.rejection_reason}"

        # 3. Idempotence Invariant
        res2 = optimization_engine.optimize(reparsed)
        assert res2.changed is False, "Second pass was not idempotent"

        # 4. Live DB Execution Equivalence (if SQLite compatible)
        eval_res = semantic_evaluator.evaluate_sqlite_equivalence(
            SCHEMA_DDL, SEED_DATA_SQL, query, res.optimized_sql
        )
        assert eval_res.is_equivalent is True, f"Execution mismatch: {eval_res.mismatches}"
    else:
        assert res.changed is False


def test_adversarial_malformed_syntax_rejected() -> None:
    """Ensure malformed SQL is safely rejected with SQLParseError without crashing."""
    with pytest.raises(SQLParseError):
        sql_parser_service.parse("SELECT FROM WHERE 1 = ;", SQLDialect.POSTGRES)


def test_adversarial_multi_statement_rejected() -> None:
    """Ensure multi-statement injection is safely rejected."""
    with pytest.raises(SQLParseError):
        sql_parser_service.parse("SELECT 1; DROP TABLE users;", SQLDialect.POSTGRES)


def test_adversarial_dml_statements_parsed_safely() -> None:
    """Ensure UPDATE / DELETE statements parse safely and are preserved."""
    upd = "UPDATE users SET active = 0 WHERE id = 5;"
    parsed_upd = sql_parser_service.parse(upd, SQLDialect.POSTGRES)
    assert parsed_upd.structure.query_type == "UPDATE"
    res_upd = optimization_engine.optimize(parsed_upd)
    assert res_upd.changed is False

    dele = "DELETE FROM orders WHERE id = 101;"
    parsed_del = sql_parser_service.parse(dele, SQLDialect.POSTGRES)
    assert parsed_del.structure.query_type == "DELETE"
    res_del = optimization_engine.optimize(parsed_del)
    assert res_del.changed is False
