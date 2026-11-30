import asyncio
import hashlib
import json
import logging
import time

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Cookie,
    Depends,
    Header,
    HTTPException,
    Request,
    Response,
)
from redis.exceptions import RedisError
from sqlalchemy.orm import Session

from database import get_db
from models.db_models import Claim, Policy, User
from models.schemas import (
    APIResponse,
    ClaimCreate,
    ClaimOut,
    ClaimPatch,
    ClaimUpdate,
    PaginatedResponse,
)
from utils.cache import (
    get_cached_claims,
    get_claims_cache_key,
    invalidate_claims_cache,
    set_cached_claims,
)
from utils.dependencies import (
    APIKeyChecker,
    get_current_user,
    pagination_params,
)
from utils.notifications import send_claim_notification
from utils.rate_limiter import check_token_bucket
from utils.token_blocklist import redis_client

logger = logging.getLogger(__name__)

router = APIRouter()
verify_api_key_class = APIKeyChecker("insurance-training-key")


# Admins can access all claims.
# Claimants can access only their own claims.
def get_claims_query(db: Session, current_user: User):
    query = db.query(Claim)

    if current_user.role != "admin":
        query = query.filter(Claim.user_id == current_user.user_id)

    return query


# Associate a policy with a user if not already associated.
def associate_policy_with_user(
    db: Session,
    user: User,
    policy: Policy,
):
    existing_association = (
        db.query(Claim.__table__.metadata.tables["user_policies"])
        .filter_by(
            user_id=user.user_id,
            policy_id=policy.policy_id,
        )
        .first()
    )

    if not existing_association:
        user.policies.append(policy)


# Invalidate cached claims safely
def clear_claims_cache():
    try:
        invalidate_claims_cache()
    except RedisError:
        # Database operation has already succeeded.
        # Remaining cache entries will expire through TTL.
        pass


# Test database connection with API key dependency
@router.get(
    "/test-db",
    dependencies=[Depends(verify_api_key_class)],
)
def test_database(db: Session = Depends(get_db)):
    return {"message": "Database session received successfully"}


# Cookie testing route
@router.get("/cookie")
def set_delete_cookies(
    response: Response,
    user_agent: str = Header(default=None),
    session_id: str = Cookie(default=None),
):
    response.headers["X-System-Name"] = "Insurance-Claims-API"

    response.set_cookie(
        key="session_id",
        value="session123",
        httponly=True,
        secure=True,
        samesite="lax",
    )

    if session_id:
        response.delete_cookie(
            key="session_id",
            httponly=True,
            secure=True,
        )

    return {}


# Search claims
@router.get(
    "/search",
    response_model=PaginatedResponse[ClaimOut],
    summary="Search insurance claims by type",
    description="""
    Searches insurance claims using the claim type.

    - Supports partial, case-insensitive matching through the `q` parameter.
    - Claimants can search only their own claims.
    - Admin users can search all claims.
    - Supports pagination using skip and limit query parameters.
    - Returns total matching records, current page, page limit, and items.
    - Rate limiting is applied to search requests.
    """,
    responses={
        200: {
            "description": "Paginated matching insurance claims retrieved successfully.",
            "content": {
                "application/json": {
                    "example": {
                        "total": 1,
                        "page": 1,
                        "limit": 10,
                        "items": [
                            {
                                "claim_id": 101,
                                "user_id": 2,
                                "policy_id": 1,
                                "claim_type": "Motor",
                                "claim_amount": "50000.00",
                                "status": "Submitted",
                                "description": "Vehicle accident damage",
                                "priority": "Medium",
                            }
                        ],
                    }
                }
            },
        },
        401: {
            "description": "Authentication required.",
            "content": {
                "application/json": {
                    "example": {"detail": "Could not validate credentials"}
                }
            },
        },
        429: {
            "description": "Too many search requests.",
            "content": {
                "application/json": {
                    "example": {"detail": "Too many search requests. Try again later."}
                }
            },
        },
        503: {
            "description": "Rate limiting service unavailable.",
            "content": {
                "application/json": {
                    "example": {
                        "detail": "Rate limiting service temporarily unavailable"
                    }
                }
            },
        },
        422: {"description": "Invalid query or pagination parameters."},
    },
)
def search_claims_by_type(
    request: Request,
    q: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    pagination: dict = Depends(pagination_params),
):
    client_ip = request.client.host if request.client else "unknown"

    try:
        allowed, _remaining_tokens, retry_after = check_token_bucket(client_ip)
    except RedisError:
        raise HTTPException(
            status_code=503,
            detail="Rate limiting service temporarily unavailable",
        )

    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Too many search requests. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    query = get_claims_query(db, current_user)

    if q:
        query = query.filter(Claim.claim_type.ilike(f"%{q}%"))

    total = query.count()
    skip = pagination["skip"]
    limit = pagination["limit"]
    page = (skip // limit) + 1

    claims = query.order_by(Claim.claim_id).offset(skip).limit(limit).all()

    return {
        "total": total,
        "page": page,
        "limit": limit,
        "items": claims,
    }


# Get all claims with Redis caching
@router.get(
    "",
    response_model=PaginatedResponse[ClaimOut],
    summary="Retrieve all insurance claims",
    description="""
    Retrieves insurance claims based on the authenticated user's role.

    - Admin users can retrieve all insurance claims.
    - Claimants can retrieve only their own claims.
    - Supports pagination using skip and limit query parameters.
    - Returns total matching records, current page, page limit, and items.
    - Results are cached in Redis to improve performance.
    """,
    responses={
        200: {
            "description": "Paginated insurance claims retrieved successfully.",
            "content": {
                "application/json": {
                    "example": {
                        "total": 25,
                        "page": 1,
                        "limit": 10,
                        "items": [
                            {
                                "claim_id": 101,
                                "user_id": 2,
                                "policy_id": 1,
                                "claim_type": "Motor",
                                "claim_amount": "50000.00",
                                "status": "Submitted",
                                "description": "Vehicle accident damage",
                                "priority": "Medium",
                            }
                        ],
                    }
                }
            },
        },
        401: {
            "description": "Authentication required.",
        },
        422: {
            "description": "Invalid pagination parameters.",
        },
    },
)
def get_claims(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    pagination: dict = Depends(pagination_params),
):
    skip = pagination["skip"]
    limit = pagination["limit"]
    page = (skip // limit) + 1

    # Generate a unique cache key
    cache_key = get_claims_cache_key(
        user_id=current_user.user_id,
        role=current_user.role,
        skip=skip,
        limit=limit,
    )

    # Try retrieving claims from Redis
    try:
        cached_claims = get_cached_claims(cache_key)

        if cached_claims is not None:
            return cached_claims

    except RedisError:
        pass

    # Get total matching claims before pagination
    total = get_claims_query(db, current_user).count()

    # Fetch paginated claims
    claims = (
        get_claims_query(db, current_user)
        .order_by(Claim.claim_id)
        .offset(skip)
        .limit(limit)
        .all()
    )

    # Convert SQLAlchemy objects into JSON-compatible dictionaries
    claims_data = [
        ClaimOut.model_validate(claim).model_dump(mode="json") for claim in claims
    ]

    response_data = {
        "total": total,
        "page": page,
        "limit": limit,
        "items": claims_data,
    }

    # Store the complete paginated response in Redis
    try:
        set_cached_claims(cache_key, response_data)

    except RedisError:
        pass

    return response_data


# Create claim
@router.post(
    "",
    response_model=ClaimOut,
    status_code=201,
    summary="Create a new insurance claim",
    description="""
    Creates a new insurance claim for the authenticated user.

    The policy number must belong to one of the predefined insurance policies.
    Claim type is automatically determined from the selected policy.

    A notification is scheduled after successful claim creation.
    """,
    responses={
        201: {
            "description": "Insurance claim successfully created.",
            "content": {
                "application/json": {
                    "example": {
                        "claim_id": 101,
                        "user_id": 2,
                        "policy_id": 1,
                        "claim_type": "Motor",
                        "claim_amount": "50000.00",
                        "status": "Submitted",
                        "description": "Vehicle accident damage",
                        "priority": "Medium",
                    }
                }
            },
        },
        404: {
            "description": "Policy not found.",
            "content": {
                "application/json": {"example": {"detail": "Policy not found"}}
            },
        },
        401: {
            "description": "Authentication required.",
        },
    },
)
def create_claim(
    payload: ClaimCreate,
    background_tasks: BackgroundTasks,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Find one of the three predefined policies.
    policy = (
        db.query(Policy).filter(Policy.policy_number == payload.policy_number).first()
    )

    if not policy:
        raise HTTPException(
            status_code=404,
            detail="Policy not found",
        )

    idempotency_cache_key = None

    if idempotency_key:
        if len(idempotency_key) > 255:
            raise HTTPException(
                status_code=400,
                detail="Idempotency-Key must not exceed 255 characters",
            )

        # Generate a fingerprint of the request payload.
        payload_hash = hashlib.sha256(
            json.dumps(payload.model_dump(mode="json"), sort_keys=True).encode()
        ).hexdigest()

        # Scope the key to the authenticated user.
        key_hash = hashlib.sha256(idempotency_key.encode()).hexdigest()
        idempotency_cache_key = f"idempotency:{current_user.user_id}:{key_hash}"

        try:
            existing_request = redis_client.get(idempotency_cache_key)

            if existing_request:
                existing_data = json.loads(existing_request)

                if existing_data["payload_hash"] != payload_hash:
                    raise HTTPException(
                        status_code=409,
                        detail="Idempotency-Key already used with a different payload",
                    )

                if existing_data.get("response") is None:
                    raise HTTPException(
                        status_code=409,
                        detail="Request with this Idempotency-Key is still processing",
                    )

                return existing_data["response"]

            # Reserve the key to prevent simultaneous duplicate requests.
            reserved = redis_client.set(
                name=idempotency_cache_key,
                value=json.dumps(
                    {
                        "payload_hash": payload_hash,
                        "response": None,
                    }
                ),
                ex=86400,
                nx=True,
            )

            if not reserved:
                raise HTTPException(
                    status_code=409,
                    detail="Request with this Idempotency-Key is already processing",
                )

        except RedisError:
            raise HTTPException(
                status_code=503,
                detail="Idempotency service is temporarily unavailable",
            )

    # Associate this policy with the logged-in user.
    associate_policy_with_user(db, current_user, policy)

    # Claim type is determined automatically from the policy.
    new_claim = Claim(
        user_id=current_user.user_id,
        policy_id=policy.policy_id,
        claim_type=policy.policy_type,
        claim_amount=payload.claim_amount,
        description=payload.description,
        priority=payload.priority,
    )

    db.add(new_claim)
    db.commit()
    db.refresh(new_claim)

    clear_claims_cache()

    # Schedule notification after successful claim creation.
    background_tasks.add_task(
        send_claim_notification,
        current_user.email,
        new_claim.claim_id,
    )

    # Store the successful response for future retries.
    if idempotency_cache_key:
        response_data = ClaimOut.model_validate(new_claim).model_dump(mode="json")

        redis_client.set(
            name=idempotency_cache_key,
            value=json.dumps(
                {
                    "payload_hash": payload_hash,
                    "response": response_data,
                }
            ),
            ex=86400,
        )

    return new_claim


# Update complete claim
@router.put(
    "/{claim_id}",
    response_model=APIResponse[ClaimOut],
    summary="Update an insurance claim",
    description="""
    Updates an existing insurance claim using the provided details.

    - Admin users can update any claim.
    - Claimants can update only their own claims.
    - Only admins can change the claim status.
    - The policy number must belong to a predefined policy.
    - The claim type is automatically derived from the selected policy.
    - The updated claim is returned after saving changes.
    """,
    responses={
        200: {
            "description": "Insurance claim updated successfully.",
            "content": {
                "application/json": {
                    "example": {
                        "message": "Claim updated successfully",
                        "data": {
                            "claim_id": 101,
                            "user_id": 2,
                            "policy_id": 1,
                            "claim_type": "Motor",
                            "claim_amount": "60000.00",
                            "status": "Under Review",
                            "description": "Updated vehicle accident damage",
                            "priority": "High",
                        },
                    },
                }
            },
        },
        401: {
            "description": "Authentication required.",
            "content": {
                "application/json": {
                    "example": {"detail": "Could not validate credentials"}
                }
            },
        },
        403: {
            "description": "Insufficient permissions to update claim status.",
            "content": {
                "application/json": {
                    "example": {"detail": "Only admins can update claim status"}
                }
            },
        },
        404: {
            "description": "Claim or policy not found.",
            "content": {
                "application/json": {
                    "examples": {
                        "claim_not_found": {
                            "summary": "Claim not found",
                            "value": {"detail": "Claim with ID 101 not found"},
                        },
                        "policy_not_found": {
                            "summary": "Policy not found",
                            "value": {"detail": "Policy not found"},
                        },
                    }
                }
            },
        },
        422: {"description": "Invalid claim ID or request payload."},
    },
)
def update_claim(
    claim_id: int,
    payload: ClaimUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    existing_claim = (
        get_claims_query(db, current_user).filter(Claim.claim_id == claim_id).first()
    )

    if not existing_claim:
        raise HTTPException(
            status_code=404,
            detail=f"Claim with ID {claim_id} not found",
        )

    # Only admins can approve or reject claims
    if current_user.role != "admin" and payload.status != existing_claim.status:
        raise HTTPException(
            status_code=403,
            detail="Only admins can update claim status",
        )

    # Find the requested predefined policy
    policy = (
        db.query(Policy).filter(Policy.policy_number == payload.policy_number).first()
    )

    if not policy:
        raise HTTPException(
            status_code=404,
            detail="Policy not found",
        )

    # Associate the policy with the actual claim owner.
    claim_owner = existing_claim.user
    associate_policy_with_user(db, claim_owner, policy)

    existing_claim.policy_id = policy.policy_id
    existing_claim.claim_type = policy.policy_type
    existing_claim.claim_amount = payload.claim_amount
    existing_claim.status = payload.status
    existing_claim.description = payload.description
    existing_claim.priority = payload.priority

    db.commit()
    db.refresh(existing_claim)

    clear_claims_cache()

    return {
        "message": "Claim updated successfully",
        "data": existing_claim,
    }


# Partially update claim
@router.patch(
    "/{claim_id}",
    response_model=APIResponse[ClaimOut],
    summary="Partially update an insurance claim",
    description="""
    Updates selected fields of an existing insurance claim.

    - Clients can update only the fields provided in the request.
    - Unspecified fields remain unchanged.
    - Admin users can update any claim.
    - Claimants can update only their own claims.
    - Only admins can update the claim status.
    - Changes are saved to the database.
    - The Redis claims cache is cleared after a successful update.
    """,
    responses={
        200: {
            "description": "Insurance claim partially updated successfully.",
            "content": {
                "application/json": {
                    "example": {
                        "message": "Claim partially updated successfully",
                        "data": {
                            "claim_id": 101,
                            "user_id": 2,
                            "policy_id": 1,
                            "claim_type": "Motor",
                            "claim_amount": "55000.00",
                            "status": "Submitted",
                            "description": "Updated accident damage details",
                            "priority": "High",
                        },
                    },
                }
            },
        },
        401: {
            "description": "Authentication required.",
            "content": {
                "application/json": {
                    "example": {"detail": "Could not validate credentials"}
                }
            },
        },
        403: {
            "description": "Insufficient permissions to update claim status.",
            "content": {
                "application/json": {
                    "example": {"detail": "Only admins can update claim status"}
                }
            },
        },
        404: {
            "description": "Claim not found or access denied.",
            "content": {
                "application/json": {
                    "example": {"detail": "Claim with ID 101 not found"}
                }
            },
        },
        422: {"description": "Invalid claim ID or request payload."},
    },
)
def patch_claim(
    claim_id: int,
    payload: ClaimPatch,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    existing_claim = (
        get_claims_query(db, current_user).filter(Claim.claim_id == claim_id).first()
    )

    if not existing_claim:
        raise HTTPException(
            status_code=404,
            detail=f"Claim with ID {claim_id} not found",
        )

    update_data = payload.model_dump(exclude_unset=True)

    # Only admins can approve or reject claims
    if "status" in update_data and current_user.role != "admin":
        raise HTTPException(
            status_code=403,
            detail="Only admins can update claim status",
        )

    for field, value in update_data.items():
        setattr(existing_claim, field, value)

    db.commit()
    db.refresh(existing_claim)

    clear_claims_cache()

    return {
        "message": "Claim partially updated successfully",
        "data": existing_claim,
    }


# Delete claim
@router.delete(
    "/{claim_id}",
    status_code=204,
    summary="Delete an insurance claim",
    description="""
    Permanently deletes an existing insurance claim.

    - Admin users can delete any claim.
    - Claimants can delete only their own claims.
    - Returns 404 if the claim does not exist or the user does not have access.
    - Clears the Redis claims cache after successful deletion.
    - Returns an empty response with HTTP 204 on success.
    """,
    responses={
        204: {"description": "Insurance claim deleted successfully. No response body."},
        401: {
            "description": "Authentication required.",
            "content": {
                "application/json": {
                    "example": {"detail": "Could not validate credentials"}
                }
            },
        },
        404: {
            "description": "Claim not found or access denied.",
            "content": {
                "application/json": {
                    "example": {"detail": "Claim with ID 101 not found"}
                }
            },
        },
        422: {"description": "Invalid claim ID."},
    },
)
def delete_claim(
    claim_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    existing_claim = (
        get_claims_query(db, current_user).filter(Claim.claim_id == claim_id).first()
    )

    if not existing_claim:
        raise HTTPException(
            status_code=404,
            detail=f"Claim with ID {claim_id} not found",
        )

    db.delete(existing_claim)
    db.commit()

    clear_claims_cache()

    return Response(status_code=204)


# Get claim by ID
@router.get(
    "/{claim_id}",
    response_model=APIResponse[ClaimOut],
    summary="Retrieve an insurance claim by ID",
    description="""
    Retrieves detailed information about a specific insurance claim.

    - Admin users can retrieve any claim.
    - Claimants can retrieve only their own claims.
    - Returns 404 if the claim does not exist or the user does not have access.
    """,
    responses={
        200: {
            "description": "Insurance claim retrieved successfully.",
            "content": {
                "application/json": {
                    "example": {
                        "message": "Claim retrieved successfully",
                        "data": {
                            "claim_id": 101,
                            "user_id": 2,
                            "policy_id": 1,
                            "claim_type": "Motor",
                            "claim_amount": "50000.00",
                            "status": "Submitted",
                            "description": "Vehicle accident damage",
                            "priority": "Medium",
                        },
                    }
                }
            },
        },
        401: {
            "description": "Authentication required.",
            "content": {
                "application/json": {
                    "example": {"detail": "Could not validate credentials"}
                }
            },
        },
        404: {
            "description": "Claim not found or access denied.",
            "content": {
                "application/json": {
                    "example": {"detail": "Claim with ID 101 not found"}
                }
            },
        },
        422: {
            "description": "Invalid claim ID.",
        },
    },
)
def get_claim_details(
    claim_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    claim = (
        get_claims_query(db, current_user).filter(Claim.claim_id == claim_id).first()
    )

    if not claim:
        raise HTTPException(
            status_code=404,
            detail=f"Claim with ID {claim_id} not found",
        )

    return {
        "message": "Claim retrieved successfully",
        "data": claim,
    }


@router.get("/test/blocking")
async def blocking_endpoint():
    logger.info("BLOCKING endpoint request started")

    time.sleep(5)  # noqa: ASYNC251

    logger.info("BLOCKING endpoint request completed")

    return {"message": "Blocking completed"}


@router.get("/test/non-blocking")
async def non_blocking_endpoint():
    logger.info("BLOCKING endpoint request started")

    await asyncio.sleep(5)

    logger.info("NON-BLOCKING endpoint request completed")

    return {"message": "Non-blocking completed"}
