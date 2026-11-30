import time

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from jwt import InvalidTokenError
from redis.exceptions import RedisError
from sqlalchemy.orm import Session

from database import get_db
from models.db_models import User
from models.schemas import (
    APIResponse,
    RefreshTokenRequest,
    Token,
    UserSignup,
    UserSignupResponse,
)
from utils.dependencies import get_current_user, oauth2_scheme, require_role
from utils.notifications import send_welcome_notification
from utils.rate_limiter import check_login_rate_limit
from utils.security import (
    create_access_token,
    create_refresh_token,
    decode_access_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from utils.token_blocklist import block_token

router = APIRouter()


# Admin dashboard view
@router.get(
    "/admin",
    response_model=APIResponse[dict],
    summary="Access the admin dashboard",
    description="""
    Provides a dashboard welcome response for authenticated administrators.

    - Requires a valid Bearer access token.
    - Enforces the admin role using role-based access control.
    - Returns the administrator's name and role.
    - Claimants and other non-admin users are denied access.
    """,
    responses={
        200: {
            "description": "Admin dashboard accessed successfully.",
            "content": {
                "application/json": {
                    "example": {
                        "message": "Admin dashboard accessed successfully",
                        "data": {
                            "user": "Admin User",
                            "role": "admin",
                        },
                    }
                }
            },
        },
        401: {
            "description": "Missing or invalid authentication token.",
        },
        403: {
            "description": "Access denied. Admin role required.",
        },
    },
)
def admin_dashboard(current_user: User = Depends(require_role("admin"))):
    return {
        "message": "Admin dashboard accessed successfully",
        "data": {
            "user": current_user.name,
            "role": current_user.role,
        },
    }


# User Signup
@router.post(
    "/signup",
    response_model=APIResponse[UserSignupResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Register a new claimant",
    description="""
    Registers a new claimant in the Insurance Claims system.

    - Requires name, email, phone number, and password.
    - Email addresses must be unique.
    - Passwords are securely hashed before storage.
    - New users are assigned the claimant role by default.
    - A welcome notification is sent through a Celery background task.
    - Returns the newly registered user's details.
    """,
    responses={
        201: {
            "description": "Claimant registered successfully.",
            "content": {
                "application/json": {
                    "example": {
                        "message": "Claimant registered successfully",
                        "data": {
                            "user_id": 10,
                            "name": "John Doe",
                            "email": "john@example.com",
                            "phone_number": "9876543210",
                            "role": "claimant",
                        },
                    },
                }
            },
        },
        409: {
            "description": "Email address is already registered.",
            "content": {
                "application/json": {"example": {"detail": "Email already registered"}}
            },
        },
        422: {"description": "Invalid registration data."},
    },
)
def signup(
    user_data: UserSignup,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    existing_user = db.query(User).filter(User.email == user_data.email).first()

    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        )

    hashed_password = hash_password(user_data.password)

    new_user = User(
        name=user_data.name,
        email=user_data.email,
        phone_number=user_data.phone_number,
        password_hash=hashed_password,
        role="claimant",
    )

    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    # Schedule welcome notification after successful signup.
    # background_tasks.add_task(
    #     send_welcome_notification,
    #     new_user.email,
    #     new_user.name,
    # )

    # Send welcome notification through celery
    send_welcome_notification.delay(
        new_user.email,
        new_user.name,
    )

    return {
        "message": "Claimant registered successfully",
        "data": new_user,
    }


# User Login
# @router.post("/login", response_model=Token)
@router.post(
    "/login",
    response_model=Token,
    summary="Authenticate a user and generate tokens",
    description="""
    Authenticates a user using email and password.

    - Accepts credentials as form data (`application/x-www-form-urlencoded`).
    - Applies rate limiting based on the client's IP address.
    - Returns HTTP 429 when too many login attempts are detected.
    - Returns HTTP 503 if the Redis login rate-limiting service is unavailable.
    - Validates the user's credentials.
    - Generates access and refresh JWT tokens.
    - Stores only the hashed refresh token in the database.
    """,
    responses={
        200: {
            "description": "Login successful. Returns access and refresh tokens.",
            "content": {
                "application/json": {
                    "example": {
                        "access_token": "eyJhbGciOiJIUzI1NiIs...",
                        "refresh_token": "eyJhbGciOiJIUzI1NiIs...",
                        "token_type": "bearer",
                    }
                }
            },
        },
        401: {
            "description": "Invalid email or password.",
            "content": {
                "application/json": {"example": {"detail": "Invalid email or password"}}
            },
        },
        429: {
            "description": "Too many login attempts.",
            "content": {
                "application/json": {
                    "example": {"detail": "Too many login attempts. Try again later."}
                }
            },
        },
        503: {
            "description": "Login service temporarily unavailable.",
            "content": {
                "application/json": {
                    "example": {"detail": "Login service temporarily unavailable"}
                }
            },
        },
        422: {
            "description": "Invalid or missing login form data.",
        },
    },
)
def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):

    # Apply rate limiting based on client IP
    client_ip = request.client.host if request.client else "unknown"

    try:
        allowed, retry_after = check_login_rate_limit(client_ip)

    except RedisError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Login service temporarily unavailable",
        )

    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    user = db.query(User).filter(User.email == form_data.username).first()

    if (
        not user
        or not user.password_hash
        or not verify_password(form_data.password, user.password_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token_data = {
        "sub": str(user.user_id),
        "role": user.role,
    }

    access_token = create_access_token(token_data)
    refresh_token = create_refresh_token(token_data)

    # Store only the refresh token hash
    user.refresh_token_hash = hash_refresh_token(refresh_token)

    db.commit()

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
    }


# Refresh Access Token
@router.post(
    "/refresh",
    response_model=Token,
    summary="Refresh access and refresh tokens",
    description="""
    Generates a new pair of JWT tokens using a valid refresh token.

    - Accepts the refresh token in the request body.
    - Validates the token signature, expiration, and token type.
    - Verifies the token against the user's stored refresh token hash.
    - Rotates the refresh token by storing the hash of the newly generated token.
    - Returns a new access token and refresh token.
    """,
    responses={
        200: {
            "description": "Tokens refreshed successfully.",
            "content": {
                "application/json": {
                    "example": {
                        "access_token": "eyJhbGciOiJIUzI1NiIs...",
                        "refresh_token": "eyJhbGciOiJIUzI1NiIs...",
                        "token_type": "bearer",
                    }
                }
            },
        },
        401: {
            "description": "Refresh token is invalid, expired, or no longer valid.",
            "content": {
                "application/json": {
                    "examples": {
                        "invalid_token": {
                            "summary": "Invalid or expired token",
                            "value": {"detail": "Invalid or expired refresh token"},
                        },
                        "revoked_token": {
                            "summary": "Refresh token no longer valid",
                            "value": {"detail": "Refresh token is no longer valid"},
                        },
                    }
                }
            },
        },
        422: {
            "description": "Invalid or missing refresh token request data.",
        },
    },
)
def refresh_access_token(
    payload: RefreshTokenRequest,
    db: Session = Depends(get_db),
):
    try:
        token_data = decode_access_token(payload.refresh_token)

        if token_data.get("type") != "refresh":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid refresh token",
            )

        user_id = int(token_data.get("sub"))

    except (InvalidTokenError, ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        )

    user = db.query(User).filter(User.user_id == user_id).first()

    if not user or not user.refresh_token_hash:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token is no longer valid",
        )

    # Verify refresh token against stored hash
    if user.refresh_token_hash != hash_refresh_token(payload.refresh_token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token is no longer valid",
        )

    token_data = {
        "sub": str(user.user_id),
        "role": user.role,
    }

    # Generate new tokens
    new_access_token = create_access_token(token_data)
    new_refresh_token = create_refresh_token(token_data)

    # Rotate stored refresh token hash
    user.refresh_token_hash = hash_refresh_token(new_refresh_token)

    db.commit()

    return {
        "access_token": new_access_token,
        "refresh_token": new_refresh_token,
        "token_type": "bearer",
    }


# User Logout
@router.post(
    "/logout",
    response_model=APIResponse[None],
    summary="Log out the authenticated user",
    description="""
    Logs out the currently authenticated user.

    - Requires a valid access token.
    - Adds the access token to the Redis blocklist until it expires.
    - Invalidates the user's stored refresh token hash.
    - Prevents the invalidated access and refresh tokens from being reused.
    """,
    responses={
        200: {
            "description": "User logged out successfully.",
            "content": {
                "application/json": {
                    "example": {
                        "message": "Successfully logged out",
                        "data": None,
                    }
                }
            },
        },
        401: {
            "description": "Missing, invalid, or expired access token.",
            "content": {
                "application/json": {"example": {"detail": "Not authenticated"}}
            },
        },
        503: {
            "description": "Redis is unavailable; logout could not be completed.",
            "content": {
                "application/json": {
                    "example": {"detail": "Could not complete logout. Try again later."}
                }
            },
        },
    },
)
def logout(
    token: str = Depends(oauth2_scheme),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Decode the current access token
    payload = decode_access_token(token)

    jti = payload["jti"]
    expiration = payload["exp"]

    # Calculate remaining token lifetime
    ttl = int(expiration - time.time())

    try:
        # Blocklist the access token in Redis
        if ttl > 0:
            block_token(jti, ttl)

    except RedisError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not complete logout. Try again later.",
        )

    # Invalidate the refresh token
    current_user.refresh_token_hash = None

    db.commit()

    return {
        "message": "Successfully logged out",
        "data": None,
    }


# Get Logged-in User
@router.get(
    "/me",
    response_model=APIResponse[UserSignupResponse],
    summary="Get the authenticated user's profile",
    description="""
    Retrieves the profile details of the currently authenticated user.

    - Requires a valid Bearer access token.
    - Returns the authenticated user's profile information.
    - Does not expose sensitive fields such as the password hash or refresh token hash.
    """,
    responses={
        200: {
            "description": "User profile retrieved successfully.",
            "content": {
                "application/json": {
                    "example": {
                        "message": "User profile retrieved successfully",
                        "data": {
                            "user_id": 10,
                            "name": "John Doe",
                            "email": "john@example.com",
                            "phone_number": "9876543210",
                            "role": "claimant",
                        },
                    }
                },
            },
        },
        401: {
            "description": "Missing, invalid, or expired access token.",
            "content": {
                "application/json": {"example": {"detail": "Not authenticated"}}
            },
        },
    },
)
def get_logged_in_user(current_user: User = Depends(get_current_user)):
    return {
        "message": "User profile retrieved successfully",
        "data": current_user,
    }
