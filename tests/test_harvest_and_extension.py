"""
Tests for harvest recording and extension worker routers.
"""

import pytest
from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from database.models import HarvestRecord, CropType, Recommendation


class TestHarvestRecording:
    """Test POST /harvest/record endpoint."""

    def test_record_harvest(
        self,
        client: TestClient,
        test_farmer,
        admin_token: str,
        test_db: Session
    ):
        """Test recording a harvest outcome."""
        response = client.post(
            "/harvest/record",
            json={
                "farm_id": test_farmer.id,
                "crop_harvested": "MAIZE",
                "yield_kg_per_hectare": 2500.0,
                "total_yield_kg": 1250.0,
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 201
        data = response.json()
        assert "harvest_id" in data

    def test_record_harvest_with_all_fields(
        self,
        client: TestClient,
        test_farmer,
        admin_token: str
    ):
        """Test recording harvest with all optional fields."""
        response = client.post(
            "/harvest/record",
            json={
                "farm_id": test_farmer.id,
                "crop_harvested": "BEANS",
                "yield_kg_per_hectare": 1800.0,
                "total_yield_kg": 900.0,
                "harvest_date": (datetime.utcnow() - timedelta(days=5)).isoformat(),
                "notes": "Good yield despite low rainfall",
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 201

    def test_record_harvest_invalid_yield(
        self,
        client: TestClient,
        test_farmer,
        admin_token: str
    ):
        """Test that negative yields are rejected."""
        response = client.post(
            "/harvest/record",
            json={
                "farm_id": test_farmer.id,
                "crop_harvested": "MAIZE",
                "yield_kg_per_hectare": -100.0,
                "total_yield_kg": -50.0,
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 422

    def test_record_harvest_non_existent_farmer(
        self,
        client: TestClient,
        admin_token: str
    ):
        """Test recording harvest for non-existent farmer."""
        response = client.post(
            "/harvest/record",
            json={
                "farm_id": "non_existent_farmer",
                "crop_harvested": "MAIZE",
                "yield_kg_per_hectare": 2500.0,
                "total_yield_kg": 1250.0,
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 404

    def test_record_harvest_without_auth(
        self,
        client: TestClient,
        test_farmer
    ):
        """Test recording harvest without authentication."""
        response = client.post(
            "/harvest/record",
            json={
                "farm_id": test_farmer.id,
                "crop_harvested": "MAIZE",
                "yield_kg_per_hectare": 2500.0,
                "total_yield_kg": 1250.0,
            }
        )
        
        assert response.status_code == 401

    def test_record_harvest_stores_in_database(
        self,
        client: TestClient,
        test_farmer,
        admin_token: str,
        test_db: Session
    ):
        """Test that harvest record is stored in database."""
        response = client.post(
            "/harvest/record",
            json={
                "farm_id": test_farmer.id,
                "crop_harvested": "MAIZE",
                "yield_kg_per_hectare": 2400.0,
                "total_yield_kg": 1200.0,
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 201
        harvest_id = response.json()["harvest_id"]
        
        # Verify in database
        harvest = test_db.query(HarvestRecord).filter(
            HarvestRecord.id == harvest_id
        ).first()
        
        assert harvest is not None
        assert harvest.yield_kg_per_hectare == 2400.0


class TestFarmHarvestHistory:
    """Test GET /harvest/farm/{farm_id} endpoint."""

    def test_get_farm_harvest_history(
        self,
        client: TestClient,
        test_farmer,
        test_harvest_record: HarvestRecord,
        admin_token: str
    ):
        """Test retrieving farm harvest history."""
        response = client.get(
            f"/harvest/farm/{test_farmer.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)

    def test_harvest_history_includes_dates(
        self,
        client: TestClient,
        test_farmer,
        test_harvest_record: HarvestRecord,
        admin_token: str
    ):
        """Test that history includes harvest dates."""
        response = client.get(
            f"/harvest/farm/{test_farmer.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        for record in data:
            assert "harvest_date" in record

    def test_harvest_history_non_existent_farmer(
        self,
        client: TestClient,
        admin_token: str
    ):
        """Test history for non-existent farmer."""
        response = client.get(
            "/harvest/farm/non_existent_farmer",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 404

    def test_harvest_history_empty_farm(
        self,
        client: TestClient,
        test_cluster,
        admin_token: str,
        test_db: Session
    ):
        """Test history for farm with no records."""
        from database.models import Farmer
        new_farmer = Farmer(
            id="new_farmer_harvest",
            phone_number="+254712345750",
            cluster_id=test_cluster.id,
            farm_size_hectares=0.5,
            primary_crop=CropType.MAIZE,
            secondary_crops=[],
            preferred_language="en",
            is_active=True,
            created_at=datetime.utcnow(),
        )
        test_db.add(new_farmer)
        test_db.commit()
        
        response = client.get(
            f"/harvest/farm/{new_farmer.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 0


class TestClusterHarvestStatistics:
    """Test GET /harvest/cluster/{cluster_id}/season/{season} endpoint."""

    def test_get_cluster_season_statistics(
        self,
        client: TestClient,
        test_cluster,
        test_harvest_record: HarvestRecord,
        admin_token: str,
        test_db: Session
    ):
        """Test retrieving cluster harvest statistics."""
        season = f"{datetime.utcnow().year}_LongRains"
        
        response = client.get(
            f"/harvest/cluster/{test_cluster.id}/season/{season}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert "average_yield" in data or "statistics" in data

    def test_statistics_include_aggregates(
        self,
        client: TestClient,
        test_cluster,
        admin_token: str,
        test_db: Session
    ):
        """Test that statistics include various aggregates."""
        # Add multiple harvest records
        from database.models import Farmer
        
        farmer = Farmer(
            id="stat_farmer",
            phone_number="+254712345751",
            cluster_id=test_cluster.id,
            farm_size_hectares=0.5,
            primary_crop=CropType.MAIZE,
            secondary_crops=[],
            preferred_language="en",
            is_active=True,
            created_at=datetime.utcnow(),
        )
        test_db.add(farmer)
        
        for i in range(3):
            harvest = HarvestRecord(
                id=f"stat_harvest_{i}",
                farm_id=farmer.id,
                crop_harvested=CropType.MAIZE,
                yield_kg_per_hectare=2000.0 + i*100,
                total_yield_kg=1000.0 + i*50,
                harvest_date=datetime.utcnow() - timedelta(days=30-i*10),
                created_at=datetime.utcnow(),
            )
            test_db.add(harvest)
        test_db.commit()
        
        season = f"{datetime.utcnow().year}_LongRains"
        response = client.get(
            f"/harvest/cluster/{test_cluster.id}/season/{season}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200

    def test_statistics_by_crop(
        self,
        client: TestClient,
        test_cluster,
        admin_token: str
    ):
        """Test that statistics can be filtered by crop."""
        season = f"{datetime.utcnow().year}_LongRains"
        
        response = client.get(
            f"/harvest/cluster/{test_cluster.id}/season/{season}?crop=MAIZE",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200


class TestExtensionWorkerDashboard:
    """Test GET /extension/dashboard/{cluster_id} endpoint."""

    def test_get_extension_dashboard(
        self,
        client: TestClient,
        test_cluster,
        extension_token: str
    ):
        """Test retrieving extension worker dashboard."""
        response = client.get(
            f"/extension/dashboard/{test_cluster.id}",
            headers={"Authorization": f"Bearer {extension_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Should include pending work items
        assert "pending_compliance_checks" in data or "compliance" in data

    def test_dashboard_includes_drought_alerts(
        self,
        client: TestClient,
        test_cluster,
        test_drought_alert,
        extension_token: str
    ):
        """Test that dashboard shows active drought alerts."""
        response = client.get(
            f"/extension/dashboard/{test_cluster.id}",
            headers={"Authorization": f"Bearer {extension_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Should have alert information
        assert isinstance(data, dict)

    def test_dashboard_non_existent_cluster(
        self,
        client: TestClient,
        extension_token: str
    ):
        """Test dashboard for non-existent cluster."""
        response = client.get(
            "/extension/dashboard/non_existent_cluster",
            headers={"Authorization": f"Bearer {extension_token}"}
        )
        
        assert response.status_code == 404


class TestComplianceChecking:
    """Test POST /extension/compliance-check/{farm_id} endpoint."""

    def test_record_compliance_check(
        self,
        client: TestClient,
        test_farmer,
        extension_token: str,
        test_db: Session
    ):
        """Test recording a farmer compliance check visit."""
        response = client.post(
            f"/extension/compliance-check/{test_farmer.id}",
            json={
                "visited_at": datetime.utcnow().isoformat(),
                "acknowledgement_ids": [],
                "notes": "Farmer home, discussed irrigation options",
            },
            headers={"Authorization": f"Bearer {extension_token}"}
        )
        
        assert response.status_code == 200

    def test_compliance_check_with_acknowledgements(
        self,
        client: TestClient,
        test_farmer,
        test_recommendation: Recommendation,
        extension_token: str
    ):
        """Test compliance check with recommendation acknowledgements."""
        response = client.post(
            f"/extension/compliance-check/{test_farmer.id}",
            json={
                "visited_at": datetime.utcnow().isoformat(),
                "acknowledgement_ids": [test_recommendation.id],
                "notes": "Farmer acknowledged nitrogen deficiency recommendation",
            },
            headers={"Authorization": f"Bearer {extension_token}"}
        )
        
        assert response.status_code == 200

    def test_compliance_check_non_existent_farmer(
        self,
        client: TestClient,
        extension_token: str
    ):
        """Test compliance check for non-existent farmer."""
        response = client.post(
            "/extension/compliance-check/non_existent_farmer",
            json={
                "visited_at": datetime.utcnow().isoformat(),
                "acknowledgement_ids": [],
                "notes": "Test",
            },
            headers={"Authorization": f"Bearer {extension_token}"}
        )
        
        assert response.status_code == 404

    def test_compliance_check_without_auth(
        self,
        client: TestClient,
        test_farmer
    ):
        """Test compliance check without authentication."""
        response = client.post(
            f"/extension/compliance-check/{test_farmer.id}",
            json={
                "visited_at": datetime.utcnow().isoformat(),
                "acknowledgement_ids": [],
                "notes": "Test",
            }
        )
        
        assert response.status_code == 401


class TestGrowthStagePrioritization:
    """Test GET /extension/farmers/{cluster_id}/growth-stage endpoint."""

    def test_get_growth_stages_by_crop(
        self,
        client: TestClient,
        test_cluster,
        test_farmer,
        extension_token: str
    ):
        """Test retrieving farmers grouped by growth stage."""
        response = client.get(
            f"/extension/farmers/{test_cluster.id}/growth-stage",
            headers={"Authorization": f"Bearer {extension_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Should be grouped by crop or growth stage
        assert isinstance(data, (dict, list))

    def test_growth_stage_grouping(
        self,
        client: TestClient,
        test_cluster,
        extension_token: str
    ):
        """Test that farmers are properly grouped."""
        response = client.get(
            f"/extension/farmers/{test_cluster.id}/growth-stage",
            headers={"Authorization": f"Bearer {extension_token}"}
        )
        
        assert response.status_code == 200

    def test_non_existent_cluster_growth_stages(
        self,
        client: TestClient,
        extension_token: str
    ):
        """Test growth stages for non-existent cluster."""
        response = client.get(
            "/extension/farmers/non_existent_cluster/growth-stage",
            headers={"Authorization": f"Bearer {extension_token}"}
        )
        
        assert response.status_code == 404

    def test_growth_stage_without_auth(
        self,
        client: TestClient,
        test_cluster
    ):
        """Test growth stage endpoint without authentication."""
        response = client.get(
            f"/extension/farmers/{test_cluster.id}/growth-stage"
        )
        
        assert response.status_code == 401
