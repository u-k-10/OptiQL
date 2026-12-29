from dataclasses import dataclass, field
import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Tuple
import sqlglot
from sqlglot import exp

from app.core.logging import get_logger
from app.models.optimize import SQLDialect
from app.services.sql_parser import sql_parser_service

logger = get_logger(__name__)


@dataclass
class EquivalenceResult:
    """Detailed execution-based semantic equivalence result comparing original and candidate queries."""

    is_equivalent: bool
    original_row_count: int = 0
    optimized_row_count: int = 0
    original_columns: List[str] = field(default_factory=list)
    optimized_columns: List[str] = field(default_factory=list)
    mismatches: List[str] = field(default_factory=list)
    execution_error: Optional[str] = None
    original_sample: List[Tuple[Any, ...]] = field(default_factory=list)
    optimized_sample: List[Tuple[Any, ...]] = field(default_factory=list)


class SemanticExecutionEvaluator:
    """
    Execution-based semantic evaluator that verifies query output equivalence
    by running original and optimized SQL against an ephemeral database with deterministic fixtures.
    """

    def evaluate_sqlite_equivalence(
        self,
        schema_ddl: str,
        seed_sql: str,
        original_sql: str,
        optimized_sql: str,
    ) -> EquivalenceResult:
        """
        Execute both original and optimized SQL against an isolated SQLite in-memory database
        and verify exact row-by-row, column-by-column, and NULL-handling equivalence.
        """
        conn = sqlite3.connect(":memory:")
        # Register standard SQL function extensions
        conn.create_function(
            "YEAR",
            1,
            lambda v: int(str(v)[:4]) if v and str(v)[:4].isdigit() else None,
        )
        conn.create_function(
            "DATE",
            1,
            lambda v: str(v)[:10] if v else None,
        )
        conn.create_function(
            "DATE_TRUNC",
            2,
            lambda unit, v: f"{str(v)[:7]}-01 00:00:00" if v and str(unit).lower() in ("month", "'month'") else (str(v)[:10] if v else None),
        )
        cursor = conn.cursor()

        try:
            # 1. Execute DDL statements
            for stmt in schema_ddl.strip().split(";"):
                cleaned = stmt.strip()
                if cleaned:
                    cursor.execute(cleaned)

            # 2. Execute Seed Data statements
            for stmt in seed_sql.strip().split(";"):
                cleaned = stmt.strip()
                if cleaned:
                    cursor.execute(cleaned)
            conn.commit()

            # 3. Execute Original Query (direct with SQLite functions or fallback transpile)
            try:
                cursor.execute(original_sql)
            except Exception:
                orig_transpiled = sqlglot.transpile(original_sql, read="postgres", write="sqlite")[0]
                cursor.execute(orig_transpiled)
            orig_cols = [desc[0] for desc in cursor.description] if cursor.description else []
            orig_rows = cursor.fetchall()

            # 4. Execute Optimized Query (direct with SQLite functions or fallback transpile)
            try:
                cursor.execute(optimized_sql)
            except Exception:
                opt_transpiled = sqlglot.transpile(optimized_sql, read="postgres", write="sqlite")[0]
                cursor.execute(opt_transpiled)
            opt_cols = [desc[0] for desc in cursor.description] if cursor.description else []
            opt_rows = cursor.fetchall()

            # 6. Check for ORDER BY clause in AST
            orig_ast = sqlglot.parse_one(original_sql)
            has_order_by = orig_ast.find(exp.Order) is not None

            # 7. Compare results
            mismatches: List[str] = []

            # Check column count
            if len(orig_cols) != len(opt_cols):
                mismatches.append(
                    f"Column count mismatch: original has {len(orig_cols)} ({orig_cols}), "
                    f"optimized has {len(opt_cols)} ({opt_cols})."
                )

            # Check row count
            if len(orig_rows) != len(opt_rows):
                mismatches.append(
                    f"Row count mismatch: original returned {len(orig_rows)} rows, "
                    f"optimized returned {len(opt_rows)} rows."
                )

            # Compare rows
            if not mismatches:
                if has_order_by:
                    # Exact sequence matching required
                    if orig_rows != opt_rows:
                        mismatches.append("Ordered result sets do not match in sequence or values.")
                else:
                    # Multiset comparison using canonical sorting (safe with None/NULL)
                    def canonical_key(row: Tuple[Any, ...]) -> Tuple[Any, ...]:
                        return tuple((0, str(v)) if v is not None else (1, "") for v in row)

                    sorted_orig = sorted(orig_rows, key=canonical_key)
                    sorted_opt = sorted(opt_rows, key=canonical_key)

                    if sorted_orig != sorted_opt:
                        mismatches.append("Unordered multiset rows do not match.")

            is_eq = len(mismatches) == 0

            return EquivalenceResult(
                is_equivalent=is_eq,
                original_row_count=len(orig_rows),
                optimized_row_count=len(opt_rows),
                original_columns=orig_cols,
                optimized_columns=opt_cols,
                mismatches=mismatches,
                original_sample=orig_rows[:5],
                optimized_sample=opt_rows[:5],
            )

        except Exception as exc:
            logger.warning("Execution equivalence evaluation failed: %s", exc)
            return EquivalenceResult(
                is_equivalent=False,
                execution_error=str(exc),
                mismatches=[f"Execution exception: {str(exc)}"],
            )
        finally:
            conn.close()


# Global service instance
semantic_evaluator = SemanticExecutionEvaluator()
