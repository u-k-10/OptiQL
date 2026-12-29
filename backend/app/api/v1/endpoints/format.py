from typing import Optional
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.core.exceptions import SQLParseError
from app.models.optimize import SQLDialect
from app.services.optimizer.formatter.formatter import sql_formatter_service
from app.services.sql_parser import sql_parser_service

router = APIRouter()


class FormatRequest(BaseModel):
    query: str = Field(..., description="SQL query string to format")
    dialect: SQLDialect = Field(default=SQLDialect.POSTGRES, description="SQL dialect")


class FormatResponse(BaseModel):
    status: str = Field(default="formatted")
    original_query: str
    formatted_query: str
    dialect: SQLDialect


@router.post("/format", response_model=FormatResponse, status_code=status.HTTP_200_OK)
def format_sql_query(request: FormatRequest) -> FormatResponse:
    """
    Format SQL query string into presentation-ready SQL with proper indentation and keyword casing.
    Presentation ONLY — strictly preserves AST semantics without modifying clauses or filters.
    """
    try:
        parsed = sql_parser_service.parse(request.query, request.dialect)
        formatted = sql_formatter_service.format_ast(parsed.ast, request.dialect)
        return FormatResponse(
            status="formatted",
            original_query=request.query,
            formatted_query=formatted,
            dialect=request.dialect,
        )
    except SQLParseError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
