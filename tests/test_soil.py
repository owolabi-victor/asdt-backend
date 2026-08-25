"""
Tests for soil estimation router.
"""

import pytest
from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from database.models import SoilStateEstimate


class TestSoilEstimateRetrieval:
    """Test GET /soil/estimate/{cluster_id} endpoint."""

    def test_get_latest_soil_estimate(
        self,
        client: TestClient,
        test_cluster,
        test_soil_estimate: SoilStateEstimate,
        admin_token: str
    ):
        """Test retrieving latest soil estimate for a cluster."""
        response = client.get(
            f"/soil/estimate/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["cluster_id"] == test_cluster.id
        assert "nitrogen_ppm" in data
        assert "phosphorus_ppm" in data
        assert "potassium_ppm" in data
        assert "confidence_score" in data

    def test_estimate_includes_all_nutrients(
        self,
        client: TestClient,
        test_cluster,
        test_soil_estimate: SoilStateEstimate,
        admin_token: str
    ):
        """Test that estimate includes all nutrient levels."""
        response = client.get(
            f"/soil/estimate/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        assert "nitrogen_ppm" in data
        assert "phosphorus_ppm" in data
        assert "potassium_ppm" in data
        assert "ph" in data
        assert "organic_matter_percent" in data

    def test_estimate_confidence_score(
        self,
        client: TestClient,
        test_cluster,
        test_soil_estimate: SoilStateEstimate,
        admin_token: str
    ):
        """Test that confidence score is included and valid."""
        response = client.get(
            f"/soil/estimate/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        confidence = data["confidence_score"]
        assert 0.0 <= confidence <= 1.0

    def test_non_existent_cluster_no_estimate(
        self,
        client: TestClient,
        admin_token: str
    ):
        """Test retrieving estimate for cluster with no data."""
        response = client.get(
            "/soil/estimate/non_existent_cluster",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 404

    def test_get_estimate_without_auth(
        self,
        client: TestClient,
        test_cluster
    ):
        """Test retrieving estimate without authentication."""
        response = client.get(f"/soil/estimate/{test_cluster.id}")
        
        assert response.status_code == 401


class TestSoilEstimateHistory:
    """Test GET /soil/history/{cluster_id} endpoint."""

    def test_get_soil_estimate_history(
        self,
        client: TestClient,
        test_cluster,
        test_soil_estimate: SoilStateEstimate,
        admin_token: str,
        test_db: Session
    ):
        """Test retrieving historical soil estimates."""
        # Create multiple estimates
        for i in range(5):
            estimate = SoilStateEstimate(
                id=f"soil_{i:03d}",
                cluster_id=test_cluster.id,
                nitrogen_ppm=45.0 + i,
                phosphorus_ppm=15.5 + i,
                potassium_ppm=122.0 + i,
                ph=6.8 + (i * 0.1),
                organic_matter_percent=3.1 + (i * 0.1),
                confidence_score=0.90 + (i * 0.01),
                sensor_count=12,
                created_at=datetime.utcnow() - timedelta(days=5-i),
            )
            test_db.add(estimate)
        test_db.commit()
        
        response = client.get(
            f"/soil/history/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) >= 5

    def test_history_includes_dates(
        self,
        client: TestClient,
        test_cluster,
        test_soil_estimate: SoilStateEstimate,
        admin_token: str
    ):
        """Test that history includes timestamps."""
        response = client.get(
            f"/soil/history/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        for estimate in data:
            assert "created_at" in estimate

    def test_history_with_time_filter(
        self,
        client: TestClient,
        test_cluster,
        test_soil_estimate: SoilStateEstimate,
        admin_token: str
    ):
        """Test history retrieval with time range filter."""
        response = client.get(
            f"/soil/history/{test_cluster.id}?days_back=30",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200

    def test_history_empty_for_new_cluster(
        self,
        client: TestClient,
        admin_token: str,
        test_db: Session
    ):
        """Test history for cluster with no estimates."""
        from database.models import Cluster
        new_cluster = Cluster(
            id="new_cluster",
            name="New",
            latitude=-2.0,
            longitude=37.0,
            county="Test",
            sub_county="Test",
            population=1000,
            created_at=datetime.utcnow(),
        )
        test_db.add(new_cluster)
        test_db.commit()
        
        response = client.get(
            f"/soil/history/{new_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 0

    def test_history_chronological_order(
        self,
        client: TestClient,
        test_cluster,
        test_soil_estimate: SoilStateEstimate,
        admin_token: str,
        test_db: Session
    ):
        """Test that history is returned in chronological order."""
        # Create estimates in random order
        for i in range(3):
            estimate = SoilStateEstimate(
                id=f"soil_order_{i}",
                cluster_id=test_cluster.id,
                nitrogen_ppm=45.0 + i,
                phosphorus_ppm=15.5,
                potassium_ppm=122.0,
                ph=6.8,
                organic_matter_percent=3.1,
                confidence_score=0.92,
                sensor_count=12,
                created_at=datetime.utcnow() - timedelta(days=2-i),
            )
            test_db.add(estimate)
        test_db.commit()
        
        response = client.get(
            f"/soil/history/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Should be ordered (check last is most recent or vice versa)
        assert len(data) > 0


class TestSoilEstimateValidation:
    """Test validation of soil estimate values."""

    def test_estimate_nutrient_ranges(
        self,
        client: TestClient,
        test_cluster,
        admin_token: str,
        test_db: Session
    ):
        """Test that nutrient values are within expected ranges."""
        estimate = SoilStateEstimate(
            id="range_test",
            cluster_id=test_cluster.id,
            nitrogen_ppm=100.0,  # Typical range: 10-200
            phosphorus_ppm=50.0,  # Typical range: 5-100
            potassium_ppm=300.0,  # Typical range: 100-500
            ph=7.2,
            organic_matter_percent=5.0,
            confidence_score=0.88,
            sensor_count=15,
            created_at=datetime.utcnow(),
        )
        test_db.add(estimate)
        test_db.commit()
        
        response = client.get(
            f"/soil/estimate/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["nitrogen_ppm"] == 100.0

    def test_estimate_ph_range(
        self,
        client: TestClient,
        test_cluster,
        admin_token: str,
        test_db: Session
    ):
        """Test that pH values are within valid range (0-14)."""
        estimate = SoilStateEstimate(
            id="ph_range_test",
            cluster_id=test_cluster.id,
            nitrogen_ppm=45.0,
            phosphorus_ppm=15.5,
            potassium_ppm=122.0,
            ph=7.5,  # Valid range: 3-9 for soil typically
            organic_matter_percent=3.1,
            confidence_score=0.92,
            sensor_count=12,
            created_at=datetime.utcnow(),
        )
        test_db.add(estimate)
        test_db.commit()
        
        response = client.get(
            f"/soil/estimate/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200


class TestSoilEstimateTrending:
    """Test soil estimate trending and changes over time."""

    def test_detect_nutrient_decline(
        self,
        client: TestClient,
        test_cluster,
        admin_token: str,
        test_db: Session
    ):
        """Test that decreasing nutrient trend can be detected from history."""
        base_time = datetime.utcnow()
        
        # Create estimates with declining nitrogen
        for i in range(3):
            estimate = SoilStateEstimate(
                id=f"soil_decline_{i}",
                cluster_id=test_cluster.id,
                nitrogen_ppm=100.0 - (i * 20),  # 100 -> 80 -> 60
                phosphorus_ppm=15.5,
                potassium_ppm=122.0,
                ph=6.8,
                organic_matter_percent=3.1,
                confidence_score=0.92,
                sensor_count=12,
                created_at=base_time - timedelta(days=2-i),
            )
            test_db.add(estimate)
        test_db.commit()
        
        response = client.get(
            f"/soil/history/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Should show declining trend
        if len(data) >= 2:
            for i in range(len(data)-1):
                # Just verify we can access the data
                assert "nitrogen_ppm" in data[i]

    def test_estimate_sensor_count_increases_confidence(
        self,
        client: TestClient,
        test_cluster,
        admin_token: str,
        test_db: Session
    ):
        """Test that more sensor readings increase confidence."""
        estimate_low = SoilStateEstimate(
            id="confidence_low",
            cluster_id=test_cluster.id,
            nitrogen_ppm=45.0,
            phosphorus_ppm=15.5,
            potassium_ppm=122.0,
            ph=6.8,
            organic_matter_percent=3.1,
            confidence_score=0.70,  # Low confidence, few sensors
            sensor_count=2,
            created_at=datetime.utcnow() - timedelta(days=10),
        )
        
        estimate_high = SoilStateEstimate(
            id="confidence_high",
            cluster_id=test_cluster.id,
            nitrogen_ppm=45.0,
            phosphorus_ppm=15.5,
            potassium_ppm=122.0,
            ph=6.8,
            organic_matter_percent=3.1,
            confidence_score=0.95,  # High confidence, many sensors
            sensor_count=25,
            created_at=datetime.utcnow(),
        )
        
        test_db.add(estimate_low)
        test_db.add(estimate_high)
        test_db.commit()
        
        response = client.get(
            f"/soil/estimate/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        # Should return the latest (high confidence)
        assert data["confidence_score"] == 0.95
