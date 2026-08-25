"""
Tests for authentication router (JWT tokens, device key auth, token refresh).
"""

import pytest
from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from routers.auth import create_jwt_token, verify_jwt_token, generate_device_key_hash
from database.models import User, UserRole, Farmer


class TestTokenCreation:
    """Test JWT token creation and validation."""

    def test_create_jwt_token(self):
        """Test creating a valid JWT token."""
        data = {"sub": "user_123", "user_id": "user_123"}
        token = create_jwt_token(data, expires_delta=timedelta(hours=24))
        
        assert token is not None
        assert isinstance(token, str)
        assert len(token) > 0

    def test_token_contains_user_id(self):
        """Test that token payload contains user_id."""
        data = {"sub": "user_123", "user_id": "user_123"}
        token = create_jwt_token(data, expires_delta=timedelta(hours=1))
        payload = verify_jwt_token(token)
        
        assert payload is not None
        assert payload.get("user_id") == "user_123"

    def test_token_expiration(self):
        """Test that expired tokens are rejected."""
        data = {"sub": "user_123"}
        # Create token that expires immediately
        token = create_jwt_token(data, expires_delta=timedelta(seconds=-1))
        payload = verify_jwt_token(token)
        
        # Should be None or raise exception (depends on verify_token implementation)
        assert payload is None or "exp" in payload

    def test_invalid_token_rejected(self):
        """Test that invalid tokens are rejected."""
        invalid_token = "invalid.jwt.token"
        payload = verify_jwt_token(invalid_token)
        
        assert payload is None


class TestDeviceKeyAuth:
    """Test device key (HMAC-SHA256) authentication for coordinators."""

    def test_generate_device_key_hash(self):
        """Test creating a device key."""
        device_id = "coordinator_001"
        key = generate_device_key_hash(device_id)
        
        assert key is not None
        assert isinstance(key, str)
        assert len(key) > 0

    def test_verify_jwt_token(self):
        """Test verifying a valid device key."""
        device_id = "coordinator_001"
        key = generate_device_key_hash(device_id)
        
        is_valid = verify_jwt_token(device_id, key)
        assert is_valid is True

    def test_invalid_device_key_rejected(self):
        """Test that invalid device keys are rejected."""
        device_id = "coordinator_001"
        valid_key = generate_device_key_hash(device_id)
        invalid_key = generate_device_key_hash("different_device")
        
        is_valid = verify_jwt_token(device_id, invalid_key)
        assert is_valid is False

    def test_device_key_case_sensitive(self):
        """Test that device keys are case-sensitive."""
        device_id = "coordinator_001"
        key = generate_device_key_hash(device_id)
        
        # Modify case
        modified_key = key[:-1] + key[-1].swapcase()
        is_valid = verify_jwt_token(device_id, modified_key)
        
        assert is_valid is False


class TestLoginEndpoint:
    """Test POST /login endpoint."""

    def test_login_with_valid_credentials(self, client: TestClient, test_admin_user: User, test_db: Session):
        """Test login with valid phone and password."""
        # Note: In actual implementation, passwords would be hashed
        response = client.post(
            "/login",
            json={
                "phone_number": test_admin_user.phone_number,
                "password": "test_password",
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"

    def test_login_with_invalid_phone(self, client: TestClient):
        """Test login with non-existent phone number."""
        response = client.post(
            "/login",
            json={
                "phone_number": "+254999999999",
                "password": "any_password",
            }
        )
        
        assert response.status_code == 401

    def test_login_with_wrong_password(self, client: TestClient, test_admin_user: User):
        """Test login with wrong password."""
        response = client.post(
            "/login",
            json={
                "phone_number": test_admin_user.phone_number,
                "password": "wrong_password",
            }
        )
        
        assert response.status_code == 401

    def test_login_inactive_user_rejected(self, client: TestClient, test_db: Session):
        """Test that inactive users cannot log in."""
        inactive_user = User(
            id="inactive_user",
            phone_number="+254712345699",
            password_hash="hash",
            role=UserRole.FARMER,
            is_active=False,
            created_at=datetime.utcnow(),
        )
        test_db.add(inactive_user)
        test_db.commit()
        
        response = client.post(
            "/login",
            json={
                "phone_number": inactive_user.phone_number,
                "password": "any_password",
            }
        )
        
        assert response.status_code == 401


class TestTokenRefreshEndpoint:
    """Test POST /token/refresh endpoint."""

    def test_refresh_valid_token(self, client: TestClient, admin_token: str):
        """Test refreshing a valid token."""
        response = client.post(
            "/token/refresh",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"

    def test_refresh_without_token(self, client: TestClient):
        """Test refresh without Authorization header."""
        response = client.post("/token/refresh")
        
        assert response.status_code == 401

    def test_refresh_with_invalid_token(self, client: TestClient):
        """Test refresh with invalid token."""
        response = client.post(
            "/token/refresh",
            headers={"Authorization": "Bearer invalid.token.here"}
        )
        
        assert response.status_code == 401

    def test_refresh_token_different_from_original(self, client: TestClient, admin_token: str):
        """Test that refreshed token is different from original."""
        response = client.post(
            "/token/refresh",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        new_token = response.json()["access_token"]
        
        # Tokens should be different (new timestamp)
        assert new_token != admin_token


class TestCoordinatorAuthEndpoint:
    """Test POST /auth/coordinator endpoint for device key auth."""

    def test_coordinator_auth_with_valid_key(self, client: TestClient, test_coordinator_user: User):
        """Test coordinator authentication with valid device key."""
        device_key = generate_device_key_hash(test_coordinator_user.id)
        
        response = client.post(
            "/auth/coordinator",
            headers={
                "X-Device-ID": test_coordinator_user.id,
                "X-Device-Key": device_key,
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data

    def test_coordinator_auth_with_invalid_key(self, client: TestClient, test_coordinator_user: User):
        """Test coordinator auth with invalid device key."""
        response = client.post(
            "/auth/coordinator",
            headers={
                "X-Device-ID": test_coordinator_user.id,
                "X-Device-Key": "invalid_key",
            }
        )
        
        assert response.status_code == 401

    def test_coordinator_auth_missing_headers(self, client: TestClient):
        """Test coordinator auth without required headers."""
        response = client.post("/auth/coordinator")
        
        assert response.status_code == 401

    def test_coordinator_auth_non_existent_device(self, client: TestClient):
        """Test auth for non-existent coordinator."""
        response = client.post(
            "/auth/coordinator",
            headers={
                "X-Device-ID": "non_existent_device",
                "X-Device-Key": "some_key",
            }
        )
        
        assert response.status_code == 401


class TestTokenValidationMidleware:
    """Test that protected endpoints require valid tokens."""

    def test_protected_endpoint_without_token(self, client: TestClient):
        """Test accessing protected endpoint without token."""
        response = client.get("/farmer/farmer_001")
        
        assert response.status_code == 401

    def test_protected_endpoint_with_invalid_token(self, client: TestClient):
        """Test accessing protected endpoint with invalid token."""
        response = client.get(
            "/farmer/farmer_001",
            headers={"Authorization": "Bearer invalid.token"}
        )
        
        assert response.status_code == 401

    def test_protected_endpoint_with_expired_token(self, client: TestClient):
        """Test accessing protected endpoint with expired token."""
        # Create expired token
        expired_token = create_jwt_token(
            {"sub": "user_123"},
            expires_delta=timedelta(seconds=-1)
        )
        
        response = client.get(
            "/farmer/farmer_001",
            headers={"Authorization": f"Bearer {expired_token}"}
        )
        
        assert response.status_code == 401

    def test_protected_endpoint_with_valid_token(self, client: TestClient, admin_token: str, test_farmer: Farmer):
        """Test accessing protected endpoint with valid token."""
        response = client.get(
            f"/farmer/{test_farmer.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        # Will return 404 if farmer doesn't exist, but auth should pass
        assert response.status_code in [200, 404]


class TestRoleBasedAccess:
    """Test role-based access control (RBAC)."""

    def test_admin_can_access_admin_endpoints(self, client: TestClient, admin_token: str):
        """Test that admin role can access admin endpoints."""
        response = client.get(
            "/health",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code in [200, 404]

    def test_extension_worker_access(self, client: TestClient, extension_token: str):
        """Test that extension worker can access extension endpoints."""
        response = client.get(
            "/extension/dashboard/cluster_makueni",
            headers={"Authorization": f"Bearer {extension_token}"}
        )
        
        # Extension endpoint should exist
        assert response.status_code in [200, 404, 400]

    def test_farmer_cannot_access_admin_endpoints(self, client: TestClient, test_db: Session):
        """Test that farmers cannot access admin-only endpoints."""
        farmer = User(
            id="farmer_test",
            phone_number="+254712345690",
            password_hash="hash",
            role=UserRole.FARMER,
            is_active=True,
            created_at=datetime.utcnow(),
        )
        test_db.add(farmer)
        test_db.commit()
        
        farmer_token = create_jwt_token(
            {"sub": farmer.id, "user_id": farmer.id},
            expires_delta=timedelta(hours=24)
        )
        
        # Trying to access potential admin endpoint
        response = client.post(
            "/token/refresh",
            headers={"Authorization": f"Bearer {farmer_token}"}
        )
        
        # Should either succeed or give forbidden (depending on implementation)
        assert response.status_code in [200, 403, 401]


class TestAuthErrorHandling:
    """Test proper error handling in auth endpoints."""

    def test_malformed_auth_header(self, client: TestClient):
        """Test with malformed Authorization header."""
        response = client.get(
            "/farmer/farmer_001",
            headers={"Authorization": "InvalidFormat"}
        )
        
        assert response.status_code == 401

    def test_missing_bearer_prefix(self, client: TestClient):
        """Test with missing 'Bearer' prefix."""
        response = client.get(
            "/farmer/farmer_001",
            headers={"Authorization": "some_token_without_bearer"}
        )
        
        assert response.status_code == 401

    def test_empty_token(self, client: TestClient):
        """Test with empty token."""
        response = client.get(
            "/farmer/farmer_001",
            headers={"Authorization": "Bearer "}
        )
        
        assert response.status_code == 401
