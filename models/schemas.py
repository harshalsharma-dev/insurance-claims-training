from decimal import Decimal
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field

T = TypeVar("T")


# Claim creation
class CreateClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    policy_number: str = Field(min_length=5, max_length=10)
    claim_amount: Decimal = Field(gt=0, lt=100000)
    description: str | None = None


class ClaimCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    policy_number: str = Field(min_length=5, max_length=10)
    claim_amount: Decimal = Field(gt=0, lt=100000)
    priority: Literal["Low", "Medium", "High"] = "Medium"
    description: str | None = None


# Full claim update
class UpdateClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    policy_number: str = Field(min_length=5, max_length=10)
    status: Literal["Submitted", "Under Review", "Approved", "Rejected", "Settled"]
    claim_amount: Decimal = Field(gt=0, lt=100000)
    description: str | None = None


class ClaimUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    policy_number: str = Field(min_length=5, max_length=10)
    status: Literal["Submitted", "Under Review", "Approved", "Rejected", "Settled"]
    priority: Literal["Low", "Medium", "High"]
    claim_amount: Decimal = Field(gt=0, lt=100000)
    description: str | None = None


# Partial claim update
class ClaimPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claim_amount: Decimal | None = Field(default=None, gt=0, lt=100000)
    status: (
        Literal["Submitted", "Under Review", "Approved", "Rejected", "Settled"] | None
    ) = None
    priority: Literal["Low", "Medium", "High"] | None = None
    description: str | None = None


# Claim responses
class CreateClaimDetailResponse(BaseModel):
    policy_number: str
    claim_type: str
    claim_amount: Decimal


class CreateClaimResponse(BaseModel):
    message: str
    claim: CreateClaimDetailResponse


class ClaimsResponse(BaseModel):
    claim_id: int
    policy_number: str
    claim_type: str
    claim_amount: Decimal
    status: str


class ClaimOut(BaseModel):
    claim_id: int
    user_id: int
    policy_id: int
    claim_type: str
    claim_amount: Decimal
    status: str
    priority: str
    description: str | None = None

    model_config = ConfigDict(from_attributes=True)


# Authentication schemas
class UserSignup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    email: EmailStr
    phone_number: str | None = None
    password: str = Field(min_length=8)


class UserSignupResponse(BaseModel):
    user_id: int
    name: str
    email: EmailStr
    phone_number: str | None
    role: str


class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str


class RefreshTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    refresh_token: str


# Standard API response schemas
class APIResponse(BaseModel, Generic[T]):
    message: str
    data: T | None = None


class APIError(BaseModel):
    message: str
    detail: str | None = None


class PaginatedResponse(BaseModel, Generic[T]):
    total: int
    page: int
    limit: int
    items: list[T]
