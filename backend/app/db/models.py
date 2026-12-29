import datetime
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.db.base import Base


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


class User(Base):
    """User account entity for authentication and isolated optimization history."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    is_superuser = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    history_entries = relationship(
        "QueryHistory", back_populates="user", cascade="all, delete-orphan"
    )


class QueryHistory(Base):
    """Historical record of an executed SQL query optimization and analysis."""

    __tablename__ = "query_history"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    query_text = Column(Text, nullable=False)
    dialect = Column(String(50), default="postgres", nullable=False)
    schema_text = Column(Text, nullable=True)
    optimized_text = Column(Text, nullable=True)
    status = Column(String(50), default="analyzed", nullable=False)
    issues_count = Column(Integer, default=0, nullable=False)
    optimizations_count = Column(Integer, default=0, nullable=False)
    index_recs_count = Column(Integer, default=0, nullable=False)
    analysis_json = Column(Text, nullable=True)
    optimizations_json = Column(Text, nullable=True)
    index_recs_json = Column(Text, nullable=True)
    plan_analysis_json = Column(Text, nullable=True)
    ai_explanation = Column(Text, nullable=True)
    confidence = Column(String(50), nullable=True)
    created_at = Column(DateTime, default=utc_now, index=True, nullable=False)

    user = relationship("User", back_populates="history_entries")
