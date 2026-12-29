from typing import List, Optional
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.core.exceptions import SQLParseError
from app.models.optimize import OptimizationItem, SQLDialect
from app.services.optimizer.rewrite.engine import sql_rewrite_engine
from app.services.sql_parser import sql_parser_service

router = APIRouter()


class RewriteRequest(BaseModel):
    query: str = Field(..., description="SQL query string to rewrite")
    dialect: SQLDialect = Field(default=SQLDialect.POSTGRES, description="SQL dialect")


class RewriteResponse(BaseModel):
    status: str = Field(default="rewritten")
    original_query: str
    rewritten_query: str
    dialect: SQLDialect
    changed: bool
    transformations: List[OptimizationItem] = Field(default_factory=list)
    validation_accepted: bool = True
    validation_reason: Optional[str] = None


@router.post("/rewrite", response_model=RewriteResponse, status_code=status.HTTP_200_OK)
def rewrite_sql_query(request: RewriteRequest) -> RewriteResponse:
    """
    Perform safe structural and canonical SQL rewrites (Category: REWRITE, Safety: SAFE).
    Applies single IN simplifications, boolean/OR deduplications, and explicit join conversions.
    """
    try:
        parsed = sql_parser_service.parse(request.query, request.dialect)
        res = sql_rewrite_engine.rewrite(parsed)
        return RewriteResponse(
            status="rewritten" if res.changed else "unchanged",
            original_query=request.query,
            rewritten_query=res.rewritten_sql,
            dialect=request.dialect,
            changed=res.changed,
            transformations=res.transformations,
            validation_accepted=res.validation_accepted,
            validation_reason=res.validation_reason,
        )
    except SQLParseError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
