import json
import math
from typing import Any, Dict, List, Optional
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.models import QueryHistory
from app.models.history import (
    HistoryDetailResponse,
    HistoryItemSummary,
    HistoryListResponse,
)

logger = get_logger(__name__)


class HistoryService:
    """Service managing database persistence, retrieval, and deletion of query optimization history."""

    async def save_history(
        self,
        db: AsyncSession,
        user_id: Optional[int],
        query_text: str,
        dialect: str,
        schema_text: Optional[str],
        optimized_text: Optional[str],
        status: str,
        issues_count: int,
        optimizations_count: int,
        index_recs_count: int,
        analysis_data: Optional[Dict[str, Any]],
        optimizations_data: List[Dict[str, Any]],
        index_recs_data: List[Dict[str, Any]],
        plan_analysis_data: Optional[Dict[str, Any]],
        ai_explanation: Optional[str],
        confidence: Optional[str],
    ) -> QueryHistory:
        """Create and persist a new query history entry."""
        entry = QueryHistory(
            user_id=user_id,
            query_text=query_text,
            dialect=dialect,
            schema_text=schema_text,
            optimized_text=optimized_text,
            status=status,
            issues_count=issues_count,
            optimizations_count=optimizations_count,
            index_recs_count=index_recs_count,
            analysis_json=json.dumps(analysis_data) if analysis_data else None,
            optimizations_json=json.dumps(optimizations_data) if optimizations_data else None,
            index_recs_json=json.dumps(index_recs_data) if index_recs_data else None,
            plan_analysis_json=json.dumps(plan_analysis_data) if plan_analysis_data else None,
            ai_explanation=ai_explanation,
            confidence=confidence,
        )
        db.add(entry)
        await db.commit()
        await db.refresh(entry)
        logger.info(
            "Saved optimization history | id=%d | user_id=%s | status=%s",
            entry.id,
            user_id,
            status,
        )
        return entry

    async def list_history(
        self,
        db: AsyncSession,
        user_id: int,
        page: int = 1,
        limit: int = 20,
        dialect: Optional[str] = None,
        status_filter: Optional[str] = None,
    ) -> HistoryListResponse:
        """Retrieve paginated query history records strictly scoped to authenticated user."""
        offset = (page - 1) * limit

        # Base query filter
        conditions = [QueryHistory.user_id == user_id]
        if dialect:
            conditions.append(QueryHistory.dialect == dialect)
        if status_filter:
            conditions.append(QueryHistory.status == status_filter)

        # Count total
        count_stmt = select(func.count(QueryHistory.id)).where(*conditions)
        count_res = await db.execute(count_stmt)
        total = count_res.scalar_one() or 0

        # Fetch page items
        stmt = (
            select(QueryHistory)
            .where(*conditions)
            .order_by(QueryHistory.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        result = await db.execute(stmt)
        rows = result.scalars().all()

        items = [
            HistoryItemSummary(
                id=row.id,
                query_text=row.query_text,
                dialect=row.dialect,
                status=row.status,
                issues_count=row.issues_count,
                optimizations_count=row.optimizations_count,
                index_recs_count=row.index_recs_count,
                confidence=row.confidence,
                created_at=row.created_at,
            )
            for row in rows
        ]

        total_pages = max(1, math.ceil(total / limit)) if total > 0 else 1

        return HistoryListResponse(
            items=items,
            total=total,
            page=page,
            limit=limit,
            total_pages=total_pages,
        )

    async def get_history_by_id(
        self,
        db: AsyncSession,
        history_id: int,
        user_id: int,
    ) -> Optional[HistoryDetailResponse]:
        """Fetch detailed optimization history entry scoped to user."""
        stmt = select(QueryHistory).where(
            QueryHistory.id == history_id, QueryHistory.user_id == user_id
        )
        result = await db.execute(stmt)
        row = result.scalar_one_or_none()
        if not row:
            return None

        analysis_dict = json.loads(row.analysis_json) if row.analysis_json else None
        opt_list = json.loads(row.optimizations_json) if row.optimizations_json else []
        idx_list = json.loads(row.index_recs_json) if row.index_recs_json else []
        plan_dict = json.loads(row.plan_analysis_json) if row.plan_analysis_json else None

        return HistoryDetailResponse(
            id=row.id,
            query_text=row.query_text,
            dialect=row.dialect,
            schema_text=row.schema_text,
            optimized_text=row.optimized_text,
            status=row.status,
            analysis=analysis_dict,
            optimizations=opt_list,
            index_recommendations=idx_list,
            plan_analysis=plan_dict,
            ai_explanation=row.ai_explanation,
            confidence=row.confidence,
            created_at=row.created_at,
        )

    async def delete_history(
        self,
        db: AsyncSession,
        history_id: int,
        user_id: int,
    ) -> bool:
        """Delete historical entry scoped to user. Returns True if deleted; else False."""
        stmt = (
            delete(QueryHistory)
            .where(QueryHistory.id == history_id, QueryHistory.user_id == user_id)
            .returning(QueryHistory.id)
        )
        res = await db.execute(stmt)
        await db.commit()
        deleted_id = res.scalar_one_or_none()
        return deleted_id is not None


# Global service instance
history_service = HistoryService()
