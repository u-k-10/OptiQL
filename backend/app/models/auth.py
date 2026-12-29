import datetime
from pydantic import BaseModel, ConfigDict, Field


class UserRegisterRequest(BaseModel):
    """Payload for creating a new user account."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., description="User email address")
    password: str = Field(..., min_length=8, description="User password (minimum 8 characters)")


class UserLoginRequest(BaseModel):
    """Payload for user login authentication."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., description="User email address")
    password: str = Field(..., description="User password")


class UserResponse(BaseModel):
    """User account representation returned to client."""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(..., description="Unique user identifier")
    email: str = Field(..., description="User email address")
    is_active: bool = Field(default=True, description="Account active status")
    created_at: datetime.datetime = Field(..., description="Account creation timestamp")


class TokenResponse(BaseModel):
    """JWT bearer token response."""

    access_token: str = Field(..., description="JWT access token")
    token_type: str = Field(default="bearer", description="Token authorization type")
    user: UserResponse = Field(..., description="Authenticated user profile")
