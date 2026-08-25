"""
Authentication Router - JWT token generation and device validation
Handles both farmer/admin user authentication and coordinator device key validation
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from datetime import datetime, timedelta
from jose import jwt, JWTError
import hmac
import hashlib
import os

from config import JWT_ALGORITHM, JWT_EXPIRATION_HOURS, SECRET_KEY
from database.connection import get_db
from models.schemas import TokenResponse, LoginRequest

router = APIRouter(prefix="/api/auth", tags=["auth"])


def create_jwt_token(data: dict, expires_delta: timedelta = None) -> str:
    """
    Create a JWT token for user/coordinator authentication
    
    Tier-dependent: All tiers use JWT tokens for secure API communication.
    - Tier 1: Full JWT with 24-hour expiration
    - Tier 2: Full JWT with 24-hour expiration
    - Tier 3: Local tokens (coordinator device key)
    - Tier 4: No online tokens needed
    """
    to_encode = data.copy()
    
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(hours=JWT_EXPIRATION_HOURS)
    
    to_encode.update({"exp": expire})
    
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=JWT_ALGORITHM)
    return encoded_jwt


def verify_jwt_token(token: str) -> dict:
    """
    Verify and decode JWT token
    
    Returns token payload if valid, raises HTTPException if invalid/expired.
    Tier-dependent: Coordinator uses this to validate farmer session tokens.
    """
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[JWT_ALGORITHM])
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired"
        )
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token"
        )


def generate_device_key_hash(device_id: str, secret: str) -> str:
    """
    Generate HMAC-SHA256 hash for coordinator device key validation
    
    Tier-dependent:
    - Tier 3: Coordinator uses device_key_hash in local HTTP requests
    - Tier 4: Device key stored in EEPROM for offline verification
    """
    return hmac.new(
        secret.encode(),
        device_id.encode(),
        hashlib.sha256
    ).hexdigest()


@router.post("/login", response_model=TokenResponse)
async def login(request: LoginRequest, db: Session = Depends(get_db)):
    """
    Farmer/Admin login endpoint
    
    Validates credentials and returns JWT token.
    Tier-dependent: Tier 1/2 only (coordinators don't use this endpoint).
    
    Args:
        request: Login credentials (phone_number or username + password)
    
    Returns:
        TokenResponse: JWT access token with 24-hour expiration
    """
    # Query farmer or admin by phone/username
    from sqlalchemy import select
    from models.schemas import User
    
    user = None
    if request.phone_number:
        # Farmers authenticate by phone number
        stmt = select(User).where(User.phone_number == request.phone_number)
        user = db.scalar(stmt)
    else:
        # Admins authenticate by username
        stmt = select(User).where(User.username == request.username)
        user = db.scalar(stmt)
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials"
        )
    
    # Verify password (placeholder - in production use bcrypt)
    if not verify_password(request.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials"
        )
    
    # Generate JWT token
    token_data = {
        "sub": str(user.id),
        "phone": user.phone_number if user.phone_number else None,
        "role": user.role,
    }
    token = create_jwt_token(token_data)
    
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=JWT_EXPIRATION_HOURS * 3600
    )


@router.post("/coordinator-auth")
async def coordinator_auth(device_id: str, device_key: str, db: Session = Depends(get_db)):
    """
    Coordinator device authentication endpoint
    
    Validates coordinator device key and returns JWT token for API access.
    Tier-dependent: Tier 1/2 only (Tier 3 uses local device_key_hash, Tier 4 offline).
    
    Args:
        device_id: Unique coordinator identifier (MAC address or serial)
        device_key: Device key from coordinator configuration
    
    Returns:
        TokenResponse: JWT access token with 12-hour expiration (shorter than farmer)
    """
    # Query coordinator registration
    from sqlalchemy import select
    
    # In production, this would query a coordinator_devices table
    # For now, we validate against SECRET_KEY
    expected_hash = generate_device_key_hash(device_id, SECRET_KEY)
    
    if not hmac.compare_digest(device_key, expected_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid device credentials"
        )
    
    # Generate shorter-lived JWT token for coordinator
    token_data = {
        "sub": device_id,
        "type": "coordinator",
        "device_id": device_id,
    }
    token = create_jwt_token(
        token_data,
        expires_delta=timedelta(hours=12)
    )
    
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=12 * 3600
    )


def verify_password(plain_password: str, password_hash: str) -> bool:
    """
    Verify plain password against bcrypt hash
    
    In production, use bcrypt.verify() instead of this placeholder.
    """
    # TODO: Implement bcrypt verification
    # from passlib.context import CryptContext
    # pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
    # return pwd_context.verify(plain_password, password_hash)
    
    # Placeholder for development
    return hashlib.sha256(plain_password.encode()).hexdigest() == password_hash


def get_current_user(token: str, db: Session = Depends(get_db)):
    """
    Extract and validate current user from JWT token
    
    Dependency function for protected endpoints.
    Tier-dependent: Tier 1/2 API endpoints require valid JWT.
    """
    payload = verify_jwt_token(token)
    user_id = payload.get("sub")
    
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload"
        )
    
    # Query user from database
    from sqlalchemy import select
    from models.schemas import User
    
    stmt = select(User).where(User.id == int(user_id))
    user = db.scalar(stmt)
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found"
        )
    
    return user


def get_current_coordinator(token: str, db: Session = Depends(get_db)):
    """
    Extract and validate current coordinator from JWT token
    
    Dependency function for coordinator-only endpoints.
    Tier-dependent: Tier 1/2 coordinator API access requires valid device JWT.
    """
    payload = verify_jwt_token(token)
    
    if payload.get("type") != "coordinator":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Coordinator token required"
        )
    
    device_id = payload.get("device_id")
    
    if not device_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid coordinator token"
        )
    
    return {"device_id": device_id, "type": "coordinator"}


@router.get("/verify")
async def verify_token(token: str):
    """
    Verify if a token is valid
    
    Utility endpoint for clients to check token validity.
    Tier-dependent: Tier 1/2 API.
    """
    try:
        payload = verify_jwt_token(token)
        return {
            "valid": True,
            "expires_at": payload.get("exp"),
            "user_type": payload.get("type", "farmer"),
        }
    except HTTPException:
        return {"valid": False}


@router.post("/refresh-token")
async def refresh_token(token: str, db: Session = Depends(get_db)):
    """
    Refresh JWT token before expiration
    
    Allows users to get new token without re-authenticating.
    Tier-dependent: Tier 1/2 API.
    """
    try:
        payload = verify_jwt_token(token)
    except HTTPException:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Cannot refresh expired token"
        )
    
    # Create new token with updated expiration
    token_data = {
        "sub": payload.get("sub"),
        "phone": payload.get("phone"),
        "role": payload.get("role"),
        "type": payload.get("type"),
    }
    
    new_token = create_jwt_token(token_data)
    
    return TokenResponse(
        access_token=new_token,
        token_type="bearer",
        expires_in=JWT_EXPIRATION_HOURS * 3600
    )
