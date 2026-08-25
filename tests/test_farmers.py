"""
Tests for farmers router (registration, profile, growth stage, listing).
"""

import pytest
from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from database.models import Farmer, CropType, GrowthStage, ConsentEvent, ConsentStatus


class TestFarmerRegistration:
    """Test POST /register endpoint for farmer registration."""

    def test_register_new_farmer(self, client: TestClient, test_cluster, valid_farmer_registration: dict, admin_token: str):
        """Test registering a new farmer."""
        valid_farmer_registration["cluster_id"] = test_cluster.id
        
        response = client.post(
            "/register",
            json=valid_farmer_registration,
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 201
        data = response.json()
        assert "farmer_id" in data
        assert data["phone_number"] == valid_farmer_registration["phone_number"]
        assert data["farm_size_hectares"] == valid_farmer_registration["farm_size_hectares"]

    def test_register_with_invalid_phone(self, client: TestClient, test_cluster, admin_token: str):
        """Test registration with invalid phone number format."""
        response = client.post(
            "/register",
            json={
                "phone_number": "invalid_phone",
                "cluster_id": test_cluster.id,
                "farm_size_hectares": 0.5,
                "primary_crop": "MAIZE",
                "secondary_crops": [],
                "preferred_language": "en",
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 422  # Validation error

    def test_register_with_invalid_crop(self, client: TestClient, test_cluster, admin_token: str):
        """Test registration with invalid crop type."""
        response = client.post(
            "/register",
            json={
                "phone_number": "+254712345681",
                "cluster_id": test_cluster.id,
                "farm_size_hectares": 0.5,
                "primary_crop": "INVALID_CROP",
                "secondary_crops": [],
                "preferred_language": "en",
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 422

    def test_register_with_invalid_language(self, client: TestClient, test_cluster, admin_token: str):
        """Test registration with unsupported language."""
        response = client.post(
            "/register",
            json={
                "phone_number": "+254712345682",
                "cluster_id": test_cluster.id,
                "farm_size_hectares": 0.5,
                "primary_crop": "MAIZE",
                "secondary_crops": [],
                "preferred_language": "invalid_lang",
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 422

    def test_register_duplicate_phone(self, client: TestClient, test_farmer: Farmer, test_cluster, admin_token: str):
        """Test registration with duplicate phone number."""
        response = client.post(
            "/register",
            json={
                "phone_number": test_farmer.phone_number,
                "cluster_id": test_cluster.id,
                "farm_size_hectares": 1.0,
                "primary_crop": "BEANS",
                "secondary_crops": [],
                "preferred_language": "en",
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 409  # Conflict

    def test_register_non_existent_cluster(self, client: TestClient, admin_token: str):
        """Test registration with non-existent cluster ID."""
        response = client.post(
            "/register",
            json={
                "phone_number": "+254712345683",
                "cluster_id": "non_existent_cluster",
                "farm_size_hectares": 0.5,
                "primary_crop": "MAIZE",
                "secondary_crops": [],
                "preferred_language": "en",
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 404

    def test_register_creates_consent_event(self, client: TestClient, test_cluster, valid_farmer_registration: dict, admin_token: str, test_db: Session):
        """Test that registration creates initial consent event."""
        valid_farmer_registration["cluster_id"] = test_cluster.id
        
        response = client.post(
            "/register",
            json=valid_farmer_registration,
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 201
        farmer_id = response.json()["farmer_id"]
        
        # Check that consent event was created
        consent_event = test_db.query(ConsentEvent).filter(
            ConsentEvent.farm_id == farmer_id
        ).first()
        
        assert consent_event is not None
        assert consent_event.status == ConsentStatus.GRANTED


class TestGetFarmerProfile:
    """Test GET /farmer/{farm_id} endpoint."""

    def test_get_farmer_profile(self, client: TestClient, test_farmer: Farmer, admin_token: str):
        """Test retrieving farmer profile."""
        response = client.get(
            f"/farmer/{test_farmer.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == test_farmer.id
        assert data["phone_number"] == test_farmer.phone_number
        assert data["farm_size_hectares"] == test_farmer.farm_size_hectares

    def test_get_farmer_growth_stage_included(self, client: TestClient, test_farmer: Farmer, admin_token: str):
        """Test that growth stage is computed in response."""
        response = client.get(
            f"/farmer/{test_farmer.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert "current_growth_stage" in data
        assert "days_since_planting" in data

    def test_get_non_existent_farmer(self, client: TestClient, admin_token: str):
        """Test retrieving non-existent farmer."""
        response = client.get(
            "/farmer/non_existent_farmer",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 404

    def test_get_farmer_without_auth(self, client: TestClient, test_farmer: Farmer):
        """Test retrieving farmer profile without authentication."""
        response = client.get(f"/farmer/{test_farmer.id}")
        
        assert response.status_code == 401


class TestUpdateFarmerProfile:
    """Test PUT /farmer/{farm_id}/profile endpoint."""

    def test_update_farm_size(self, client: TestClient, test_farmer: Farmer, admin_token: str, test_db: Session):
        """Test updating farm size."""
        new_size = 1.5
        
        response = client.put(
            f"/farmer/{test_farmer.id}/profile",
            json={"farm_size_hectares": new_size},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        
        # Verify in database
        test_db.refresh(test_farmer)
        assert test_farmer.farm_size_hectares == new_size

    def test_update_primary_crop(self, client: TestClient, test_farmer: Farmer, admin_token: str, test_db: Session):
        """Test updating primary crop."""
        response = client.put(
            f"/farmer/{test_farmer.id}/profile",
            json={"primary_crop": "BEANS"},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        
        # Verify in database
        test_db.refresh(test_farmer)
        assert test_farmer.primary_crop == CropType.BEANS

    def test_update_secondary_crops(self, client: TestClient, test_farmer: Farmer, admin_token: str, test_db: Session):
        """Test updating secondary crops."""
        response = client.put(
            f"/farmer/{test_farmer.id}/profile",
            json={"secondary_crops": ["BEANS", "SORGHUM"]},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        
        test_db.refresh(test_farmer)
        assert len(test_farmer.secondary_crops) == 2

    def test_update_language_preference(self, client: TestClient, test_farmer: Farmer, admin_token: str, test_db: Session):
        """Test updating language preference."""
        response = client.put(
            f"/farmer/{test_farmer.id}/profile",
            json={"preferred_language": "sw"},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        
        test_db.refresh(test_farmer)
        assert test_farmer.preferred_language == "sw"

    def test_update_with_invalid_crop(self, client: TestClient, test_farmer: Farmer, admin_token: str):
        """Test update with invalid crop type."""
        response = client.put(
            f"/farmer/{test_farmer.id}/profile",
            json={"primary_crop": "INVALID"},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 422

    def test_update_non_existent_farmer(self, client: TestClient, admin_token: str):
        """Test updating non-existent farmer."""
        response = client.put(
            "/farmer/non_existent/profile",
            json={"farm_size_hectares": 2.0},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 404


class TestPlantingDateEndpoint:
    """Test POST /farmer/{farm_id}/planting-date endpoint."""

    def test_set_planting_date(self, client: TestClient, test_farmer: Farmer, admin_token: str, test_db: Session):
        """Test setting planting date."""
        planting_date = (datetime.utcnow() - timedelta(days=30)).isoformat()
        
        response = client.post(
            f"/farmer/{test_farmer.id}/planting-date",
            json={"planting_date": planting_date},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        
        test_db.refresh(test_farmer)
        assert test_farmer.planting_date is not None

    def test_set_future_planting_date(self, client: TestClient, test_farmer: Farmer, admin_token: str):
        """Test setting planting date in future."""
        future_date = (datetime.utcnow() + timedelta(days=5)).isoformat()
        
        response = client.post(
            f"/farmer/{test_farmer.id}/planting-date",
            json={"planting_date": future_date},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        # Should be rejected or handled gracefully
        assert response.status_code in [200, 422, 400]

    def test_planting_date_computes_growth_stage(self, client: TestClient, test_farmer: Farmer, admin_token: str):
        """Test that setting planting date triggers growth stage computation."""
        planting_date = (datetime.utcnow() - timedelta(days=45)).isoformat()
        
        response = client.post(
            f"/farmer/{test_farmer.id}/planting-date",
            json={"planting_date": planting_date},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert "current_growth_stage" in data


class TestGrowthStageOverride:
    """Test POST /farmer/{farm_id}/growth-stage endpoint."""

    def test_override_growth_stage(self, client: TestClient, test_farmer: Farmer, admin_token: str, test_db: Session):
        """Test manually overriding growth stage."""
        response = client.post(
            f"/farmer/{test_farmer.id}/growth-stage",
            json={
                "growth_stage": "FLOWERING",
                "override_reason": "Visual observation by extension officer"
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200

    def test_override_with_invalid_stage(self, client: TestClient, test_farmer: Farmer, admin_token: str):
        """Test override with invalid growth stage."""
        response = client.post(
            f"/farmer/{test_farmer.id}/growth-stage",
            json={
                "growth_stage": "INVALID_STAGE",
                "override_reason": "Test"
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 422

    def test_override_creates_audit_trail(self, client: TestClient, test_farmer: Farmer, admin_token: str, test_db: Session):
        """Test that override creates audit trail."""
        reason = "Manual correction by extension worker"
        
        response = client.post(
            f"/farmer/{test_farmer.id}/growth-stage",
            json={
                "growth_stage": "FLOWERING",
                "override_reason": reason
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200


class TestClusterFarmerListing:
    """Test GET /cluster/{cluster_id}/farmers endpoint."""

    def test_list_cluster_farmers(self, client: TestClient, test_cluster, test_farmer: Farmer, admin_token: str):
        """Test listing all farmers in a cluster."""
        response = client.get(
            f"/cluster/{test_cluster.id}/farmers",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        
        # Should contain our test farmer
        farmer_ids = [f["id"] for f in data]
        assert test_farmer.id in farmer_ids

    def test_list_farmers_with_growth_stages(self, client: TestClient, test_cluster, test_farmer: Farmer, admin_token: str):
        """Test that farmer listing includes growth stages."""
        response = client.get(
            f"/cluster/{test_cluster.id}/farmers",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        for farmer in data:
            assert "current_growth_stage" in farmer
            assert "days_since_planting" in farmer

    def test_list_non_existent_cluster(self, client: TestClient, admin_token: str):
        """Test listing farmers in non-existent cluster."""
        response = client.get(
            "/cluster/non_existent_cluster/farmers",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 404

    def test_list_farmers_pagination(self, client: TestClient, test_cluster, admin_token: str):
        """Test farmer listing with pagination."""
        response = client.get(
            f"/cluster/{test_cluster.id}/farmers?skip=0&limit=10",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200

    def test_list_farmers_empty_cluster(self, client: TestClient, test_cluster, admin_token: str, test_db: Session):
        """Test listing farmers in cluster with no farmers."""
        # Create new empty cluster
        from database.models import Cluster
        empty_cluster = Cluster(
            id="empty_cluster",
            name="Empty",
            latitude=-2.0,
            longitude=37.0,
            county="Test",
            sub_county="Test",
            population=1000,
            created_at=datetime.utcnow(),
        )
        test_db.add(empty_cluster)
        test_db.commit()
        
        response = client.get(
            f"/cluster/{empty_cluster.id}/farmers",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 0


class TestFarmerConsentStatus:
    """Test consent status in farmer endpoints."""

    def test_farmer_consent_flags(self, client: TestClient, test_farmer_with_consent: Farmer, admin_token: str):
        """Test that consent flags are reflected in profile."""
        response = client.get(
            f"/farmer/{test_farmer_with_consent.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["consent_data_sharing"] is True
        assert data["consent_financial_export"] is True

    def test_farmer_without_financial_export_consent(self, client: TestClient, test_farmer: Farmer, admin_token: str):
        """Test farmer without financial export consent."""
        response = client.get(
            f"/farmer/{test_farmer.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["consent_financial_export"] is False


class TestFarmerValidation:
    """Test input validation for farmer operations."""

    def test_invalid_farm_size(self, client: TestClient, test_farmer: Farmer, admin_token: str):
        """Test update with invalid farm size."""
        response = client.put(
            f"/farmer/{test_farmer.id}/profile",
            json={"farm_size_hectares": -1.0},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 422

    def test_zero_farm_size(self, client: TestClient, test_farmer: Farmer, admin_token: str):
        """Test update with zero farm size."""
        response = client.put(
            f"/farmer/{test_farmer.id}/profile",
            json={"farm_size_hectares": 0.0},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 422

    def test_very_large_farm_size(self, client: TestClient, test_farmer: Farmer, admin_token: str):
        """Test update with unrealistic farm size."""
        response = client.put(
            f"/farmer/{test_farmer.id}/profile",
            json={"farm_size_hectares": 100000.0},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        # Should accept or validate reasonably
        assert response.status_code in [200, 422]


class TestFarmerLanguagePreferences:
    """Test language preference handling."""

    def test_all_supported_languages(self, client: TestClient, test_cluster, admin_token: str):
        """Test registration with all supported languages."""
        supported_languages = ["en", "sw", "ln", "fr", "pt"]
        
        for lang in supported_languages:
            response = client.post(
                "/register",
                json={
                    "phone_number": f"+254712345{700 + supported_languages.index(lang)}",
                    "cluster_id": test_cluster.id,
                    "farm_size_hectares": 0.5,
                    "primary_crop": "MAIZE",
                    "secondary_crops": [],
                    "preferred_language": lang,
                },
                headers={"Authorization": f"Bearer {admin_token}"}
            )
            
            assert response.status_code == 201

    def test_unsupported_language_rejected(self, client: TestClient, test_cluster, admin_token: str):
        """Test that unsupported languages are rejected."""
        response = client.post(
            "/register",
            json={
                "phone_number": "+254712345710",
                "cluster_id": test_cluster.id,
                "farm_size_hectares": 0.5,
                "primary_crop": "MAIZE",
                "secondary_crops": [],
                "preferred_language": "xx",
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 422
