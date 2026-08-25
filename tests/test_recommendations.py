"""
Tests for recommendations router.
"""

import pytest
from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from database.models import Recommendation, RecommendationAcknowledgement


class TestGetFarmerRecommendations:
    """Test GET /recommendations/farm/{farm_id} endpoint."""

    def test_get_active_recommendations(
        self,
        client: TestClient,
        test_farmer,
        test_recommendation: Recommendation,
        admin_token: str
    ):
        """Test retrieving active recommendations for a farmer."""
        response = client.get(
            f"/recommendations/farm/{test_farmer.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        
        rec_ids = [r["id"] for r in data]
        assert test_recommendation.id in rec_ids

    def test_recommendations_include_status(
        self,
        client: TestClient,
        test_farmer,
        test_recommendation: Recommendation,
        admin_token: str
    ):
        """Test that recommendations include compliance status."""
        response = client.get(
            f"/recommendations/farm/{test_farmer.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        for rec in data:
            assert "id" in rec
            assert "title" in rec
            assert "is_active" in rec

    def test_get_recommendations_non_existent_farmer(
        self,
        client: TestClient,
        admin_token: str
    ):
        """Test retrieving recommendations for non-existent farmer."""
        response = client.get(
            "/recommendations/farm/non_existent_farmer",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 404

    def test_get_recommendations_no_auth(
        self,
        client: TestClient,
        test_farmer
    ):
        """Test retrieving recommendations without authentication."""
        response = client.get(f"/recommendations/farm/{test_farmer.id}")
        
        assert response.status_code == 401

    def test_recommendations_only_active(
        self,
        client: TestClient,
        test_farmer,
        admin_token: str,
        test_db: Session
    ):
        """Test that only active recommendations are returned."""
        # Create inactive recommendation
        inactive_rec = Recommendation(
            id="inactive_rec",
            farm_id=test_farmer.id,
            title="Old Recommendation",
            description="This is inactive",
            recommendation_type="nutrient_deficiency",
            priority=2,
            confidence_score=0.85,
            is_active=False,
            created_at=datetime.utcnow() - timedelta(days=30),
        )
        test_db.add(inactive_rec)
        test_db.commit()
        
        response = client.get(
            f"/recommendations/farm/{test_farmer.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # All should be active
        for rec in data:
            assert rec["is_active"] is True


class TestAcknowledgeRecommendation:
    """Test POST /recommendations/{rec_id}/acknowledge endpoint."""

    def test_acknowledge_recommendation(
        self,
        client: TestClient,
        test_recommendation: Recommendation,
        admin_token: str,
        test_db: Session
    ):
        """Test acknowledging a recommendation."""
        response = client.post(
            f"/recommendations/{test_recommendation.id}/acknowledge",
            json={"acknowledged_by": test_recommendation.farm_id},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200

    def test_acknowledge_creates_record(
        self,
        client: TestClient,
        test_recommendation: Recommendation,
        admin_token: str,
        test_db: Session
    ):
        """Test that acknowledgement creates database record."""
        farmer_id = test_recommendation.farm_id
        
        response = client.post(
            f"/recommendations/{test_recommendation.id}/acknowledge",
            json={"acknowledged_by": farmer_id},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        
        # Check database
        ack = test_db.query(RecommendationAcknowledgement).filter(
            RecommendationAcknowledgement.recommendation_id == test_recommendation.id
        ).first()
        
        assert ack is not None

    def test_acknowledge_non_existent_recommendation(
        self,
        client: TestClient,
        test_farmer,
        admin_token: str
    ):
        """Test acknowledging non-existent recommendation."""
        response = client.post(
            "/recommendations/non_existent_rec/acknowledge",
            json={"acknowledged_by": test_farmer.id},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 404

    def test_acknowledge_without_auth(
        self,
        client: TestClient,
        test_recommendation: Recommendation,
        test_farmer
    ):
        """Test acknowledging without authentication."""
        response = client.post(
            f"/recommendations/{test_recommendation.id}/acknowledge",
            json={"acknowledged_by": test_farmer.id}
        )
        
        assert response.status_code == 401

    def test_acknowledge_multiple_times(
        self,
        client: TestClient,
        test_recommendation: Recommendation,
        admin_token: str,
        test_db: Session
    ):
        """Test acknowledging the same recommendation multiple times."""
        farmer_id = test_recommendation.farm_id
        
        # First acknowledgement
        response1 = client.post(
            f"/recommendations/{test_recommendation.id}/acknowledge",
            json={"acknowledged_by": farmer_id},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        assert response1.status_code == 200
        
        # Second acknowledgement
        response2 = client.post(
            f"/recommendations/{test_recommendation.id}/acknowledge",
            json={"acknowledged_by": farmer_id},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        # Should either create new record or handle idempotently
        assert response2.status_code in [200, 201]


class TestClusterComplianceMetrics:
    """Test GET /recommendations/cluster/{cluster_id}/compliance endpoint."""

    def test_get_compliance_metrics(
        self,
        client: TestClient,
        test_cluster,
        test_recommendation: Recommendation,
        admin_token: str
    ):
        """Test retrieving cluster compliance metrics."""
        response = client.get(
            f"/recommendations/cluster/{test_cluster.id}/compliance",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert "compliance_rate" in data
        assert "total_recommendations" in data
        assert "acknowledged_count" in data

    def test_compliance_rate_percentage(
        self,
        client: TestClient,
        test_cluster,
        admin_token: str
    ):
        """Test that compliance rate is a percentage (0-100 or 0-1)."""
        response = client.get(
            f"/recommendations/cluster/{test_cluster.id}/compliance",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        compliance = data["compliance_rate"]
        assert 0 <= compliance <= 100 or 0 <= compliance <= 1

    def test_compliance_metrics_non_existent_cluster(
        self,
        client: TestClient,
        admin_token: str
    ):
        """Test compliance metrics for non-existent cluster."""
        response = client.get(
            "/recommendations/cluster/non_existent_cluster/compliance",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 404

    def test_compliance_without_auth(
        self,
        client: TestClient,
        test_cluster
    ):
        """Test compliance metrics without authentication."""
        response = client.get(
            f"/recommendations/cluster/{test_cluster.id}/compliance"
        )
        
        assert response.status_code == 401

    def test_compliance_metrics_empty_cluster(
        self,
        client: TestClient,
        admin_token: str,
        test_db: Session
    ):
        """Test compliance metrics for cluster with no recommendations."""
        from database.models import Cluster
        empty_cluster = Cluster(
            id="empty_rec_cluster",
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
            f"/recommendations/cluster/{empty_cluster.id}/compliance",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["total_recommendations"] == 0


class TestRecommendationTypes:
    """Test different types of recommendations."""

    def test_nutrient_deficiency_recommendation(
        self,
        client: TestClient,
        test_farmer,
        admin_token: str,
        test_db: Session
    ):
        """Test nutrient deficiency recommendations."""
        rec = Recommendation(
            id="nutrient_rec",
            farm_id=test_farmer.id,
            title="Nitrogen Deficiency",
            description="Apply 50kg of DAP",
            recommendation_type="nutrient_deficiency",
            priority=1,
            confidence_score=0.95,
            is_active=True,
            created_at=datetime.utcnow(),
        )
        test_db.add(rec)
        test_db.commit()
        
        response = client.get(
            f"/recommendations/farm/{test_farmer.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        nutrient_recs = [r for r in data if r.get("recommendation_type") == "nutrient_deficiency"]
        assert len(nutrient_recs) > 0

    def test_drought_alert_recommendation(
        self,
        client: TestClient,
        test_farmer,
        admin_token: str,
        test_db: Session
    ):
        """Test drought alert recommendations."""
        rec = Recommendation(
            id="drought_rec",
            farm_id=test_farmer.id,
            title="Drought Alert",
            description="Irrigate immediately",
            recommendation_type="drought_alert",
            priority=1,
            confidence_score=0.98,
            is_active=True,
            created_at=datetime.utcnow(),
        )
        test_db.add(rec)
        test_db.commit()
        
        response = client.get(
            f"/recommendations/farm/{test_farmer.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200

    def test_irrigation_recommendation(
        self,
        client: TestClient,
        test_farmer,
        admin_token: str,
        test_db: Session
    ):
        """Test irrigation recommendations."""
        rec = Recommendation(
            id="irrigation_rec",
            farm_id=test_farmer.id,
            title="Irrigation Needed",
            description="Soil moisture below 40%",
            recommendation_type="irrigation",
            priority=2,
            confidence_score=0.92,
            is_active=True,
            created_at=datetime.utcnow(),
        )
        test_db.add(rec)
        test_db.commit()
        
        response = client.get(
            f"/recommendations/farm/{test_farmer.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200


class TestRecommendationPriority:
    """Test recommendation priority handling."""

    def test_high_priority_recommendations_first(
        self,
        client: TestClient,
        test_farmer,
        admin_token: str,
        test_db: Session
    ):
        """Test that high priority recommendations appear first."""
        # Add recommendations with different priorities
        for priority in [3, 1, 2]:
            rec = Recommendation(
                id=f"priority_rec_{priority}",
                farm_id=test_farmer.id,
                title=f"Priority {priority}",
                description="Test",
                recommendation_type="nutrient_deficiency",
                priority=priority,
                confidence_score=0.90,
                is_active=True,
                created_at=datetime.utcnow(),
            )
            test_db.add(rec)
        test_db.commit()
        
        response = client.get(
            f"/recommendations/farm/{test_farmer.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        if len(data) > 1:
            # Check that priorities are ordered
            for i in range(len(data)-1):
                assert data[i]["priority"] <= data[i+1]["priority"]

    def test_confidence_score_validation(
        self,
        client: TestClient,
        test_farmer,
        admin_token: str,
        test_db: Session
    ):
        """Test that confidence scores are valid (0-1)."""
        rec = Recommendation(
            id="confidence_rec",
            farm_id=test_farmer.id,
            title="High Confidence Rec",
            description="Test",
            recommendation_type="nutrient_deficiency",
            priority=1,
            confidence_score=0.87,
            is_active=True,
            created_at=datetime.utcnow(),
        )
        test_db.add(rec)
        test_db.commit()
        
        response = client.get(
            f"/recommendations/farm/{test_farmer.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        for rec in data:
            confidence = rec.get("confidence_score", 0)
            assert 0 <= confidence <= 1
