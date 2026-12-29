from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.core.logging import get_logger
from app.db.models import User
from app.models.history import (
    HistoryDetailResponse,
    HistoryListResponse,
)
from app.services.history_service import history_service

logger = get_logger(__name__)

router = APIRouter()


@router.get(
    "/history",
    response_model=HistoryListResponse,
    status_code=status.HTTP_200_OK,
    summary="List User Query History",
    description="Returns a paginated list of previous optimization runs strictly isolated to the authenticated user.",
)
async def list_history(
    page: int = Query(default=1, ge=1, description="Page number"),
    limit: int = Query(default=20, ge=1, le=100, description="Items per page"),
    dialect: Optional[str] = Query(default=None, description="Filter by dialect"),
    status_filter: Optional[str] = Query(default=None, alias="status", description="Filter by status"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HistoryListResponse:
    """List historical queries belonging to the authenticated caller."""
    return await history_service.list_history(
        db=db,
        user_id=current_user.id,
        page=page,
        limit=limit,
        dialect=dialect,
        status_filter=status_filter,
    )


@router.get(
    "/history/{history_id}",
    response_model=HistoryDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Get History Record Details",
    description="Retrieves the full analysis and optimization details for a specific history item.",
)
async def get_history_detail(
    history_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HistoryDetailResponse:
    """Fetch full history details for an optimization run owned by current user."""
    item = await history_service.get_history_by_id(
        db=db, history_id=history_id, user_id=current_user.id
    )
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="History record not found.",
        )
    return item


@router.delete(
    "/history/{history_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete History Record",
    description="Removes a specific optimization history entry owned by current user.",
)
async def delete_history_item(
    history_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Delete history entry owned by current user."""
    deleted = await history_service.delete_history(
        db=db, history_id=history_id, user_id=current_user.id
    )
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="History record not found.",
        )
