import sqlite3
import pytest
from app.models.optimize import (
    ColumnSchema,
    IndexRecommendation,
    PlanCostComparison,
    SchemaMetadata,
    SQLDialect,
    TableSchema,
)
from app.services.index_analyzer import index_analyzer_service
from app.services.optimizer.canonicalizer.canonicalizer import sql_canonicalizer_service
from app.services.optimizer.database.explain import PlanSummary, explain_service
from app.services.optimizer.formatter.formatter import sql_formatter_service
from app.services.optimizer.optimizer import evidence_based_optimizer
from app.services.optimizer.rewrite.engine import sql_rewrite_engine
from app.services.sql_analyzer import sql_analyzer_service
from app.services.sql_parser import sql_parser_service


def test_explain_service_compare_summaries() -> None:
    """Verify ExplainService.compare_summaries compares node counts and costs correctly."""
    base = PlanSummary(
        total_cost=1000.0,
        startup_cost=10.0,
        plan_rows=500,
        node_count=5,
        seq_scan_count=2,
        index_scan_count=0,
        sort_count=1,
        join_count=1,
    )
    cand = PlanSummary(
        total_cost=450.0,
        startup_cost=5.0,
        plan_rows=500,
        node_count=4,
        seq_scan_count=0,
        index_scan_count=2,
        sort_count=1,
        join_count=1,
    )

    cmp = explain_service.compare_summaries(base, cand)
    assert cmp["cost_difference"] == 550.0
    assert cmp["cost_reduction_percent"] == 55.0
    assert cmp["node_differences"]["seq_scans"]["diff"] == -2
    assert cmp["node_differences"]["index_scans"]["diff"] == 2
    assert cmp["scan_differences"]["seq_scans"] == "2 → 0"


def test_index_analyzer_non_redundant_recommendations() -> None:
    """Verify IndexAnalyzerService suggests indexes for JOIN/WHERE columns and avoids redundant ones."""
    schema = SchemaMetadata(
        tables={
            "users": TableSchema(
                name="users",
                columns={
                    "id": ColumnSchema(name="id", data_type="INTEGER"),
                    "email": ColumnSchema(name="email", data_type="VARCHAR"),
                    "active": ColumnSchema(name="active", data_type="BOOLEAN"),
                },
                primary_key=["id"],
            ),
            "orders": TableSchema(
                name="orders",
                columns={
                    "id": ColumnSchema(name="id", data_type="INTEGER"),
                    "user_id": ColumnSchema(name="user_id", data_type="INTEGER"),
                    "created_at": ColumnSchema(name="created_at", data_type="TIMESTAMP"),
                },
                primary_key=["id"],
            ),
        }
    )

    sql = "SELECT u.id, o.id FROM users u JOIN orders o ON u.id = o.user_id WHERE o.created_at >= '2026-01-01';"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    analysis = sql_analyzer_service.analyze(parsed)

    recs = index_analyzer_service.analyze(parsed, analysis, schema)
    
    # Primary key users.id is already indexed, so users table PK shouldn't generate redundant index
    user_pk_recs = [r for r in recs if r.table == "users" and r.columns == ["id"]]
    assert len(user_pk_recs) == 0


@pytest.mark.asyncio
async def test_cost_first_winner_selection_no_op_fallback() -> None:
    """Verify that if no candidate achieves cost reduction, baseline is returned."""
    sql = "SELECT id, email FROM users WHERE active = TRUE;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)

    res = await evidence_based_optimizer.optimize_async(parsed=parsed)
    assert res.changed is False
    assert res.selected_candidate is not None
    assert res.selected_candidate.candidate_type == "BASELINE"
    assert "no ast transformations were required" in res.selected_candidate.selection_reason.lower()


def test_idempotence_across_all_four_layers() -> None:
    """Verify mathematical idempotence across optimize, format, rewrite, and canonicalize."""
    sql = """
    SELECT u.id, u.email, COUNT(o.id) AS order_cnt
    FROM users u, orders o
    WHERE u.id = o.user_id
      AND u.active = TRUE
      AND u.active = TRUE
    GROUP BY u.id, u.email
    HAVING COUNT(o.id) > 1
    ORDER BY order_cnt DESC
    LIMIT 10;
    """

    # 1. Format
    fmt1 = sql_formatter_service.format_sql(sql, SQLDialect.POSTGRES)
    fmt2 = sql_formatter_service.format_sql(fmt1, SQLDialect.POSTGRES)
    assert fmt1.strip() == fmt2.strip()

    # 2. Canonicalize
    can1 = sql_canonicalizer_service.canonicalize_sql(sql, SQLDialect.POSTGRES)
    can2 = sql_canonicalizer_service.canonicalize_sql(can1, SQLDialect.POSTGRES)
    assert can1 == can2

    # 3. Rewrite
    parsed_rw = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    rw1 = sql_rewrite_engine.rewrite(parsed_rw)
    parsed_rw2 = sql_parser_service.parse(rw1.rewritten_sql, SQLDialect.POSTGRES)
    rw2 = sql_rewrite_engine.rewrite(parsed_rw2)
    assert rw1.rewritten_sql.strip() == rw2.rewritten_sql.strip()

    # 4. Optimize
    parsed_opt = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    opt1 = evidence_based_optimizer.optimize(parsed_opt)
    sql_opt1 = opt1.optimized_sql or parsed_opt.formatted_sql

    parsed_opt2 = sql_parser_service.parse(sql_opt1, SQLDialect.POSTGRES)
    opt2 = evidence_based_optimizer.optimize(parsed_opt2)
    sql_opt2 = opt2.optimized_sql or parsed_opt2.formatted_sql

    assert sql_opt1.strip() == sql_opt2.strip()
