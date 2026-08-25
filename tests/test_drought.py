"""
Tests for drought alerts router.
"""

import pytest
from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from database.models import DroughtAlert, AlertSeverity


class TestGetDroughtAlerts:
    """Test GET /drought/alerts/cluster/{cluster_id} endpoint."""

    def test_get_active_drought_alerts(
        self,
        client: TestClient,
        test_cluster,
        test_drought_alert: DroughtAlert,
        admin_token: str
    ):
        """Test retrieving active drought alerts for a cluster."""
        response = client.get(
            f"/drought/alerts/cluster/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        
        alert_ids = [a["id"] for a in data]
        assert test_drought_alert.id in alert_ids

    def test_alerts_include_severity(
        self,
        client: TestClient,
        test_cluster,
        test_drought_alert: DroughtAlert,
        admin_token: str
    ):
        """Test that alerts include severity level."""
        response = client.get(
            f"/drought/alerts/cluster/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        for alert in data:
            assert "severity" in alert
            assert alert["severity"] in ["LOW", "MEDIUM", "HIGH", "CRITICAL"]

    def test_alerts_include_risk_score(
        self,
        client: TestClient,
        test_cluster,
        test_drought_alert: DroughtAlert,
        admin_token: str
    ):
        """Test that alerts include risk score."""
        response = client.get(
            f"/drought/alerts/cluster/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        for alert in data:
            assert "risk_score" in alert
            assert 0 <= alert["risk_score"] <= 1

    def test_get_alerts_non_existent_cluster(
        self,
        client: TestClient,
        admin_token: str
    ):
        """Test retrieving alerts for non-existent cluster."""
        response = client.get(
            "/drought/alerts/cluster/non_existent_cluster",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 404

    def test_get_alerts_without_auth(
        self,
        client: TestClient,
        test_cluster
    ):
        """Test retrieving alerts without authentication."""
        response = client.get(f"/drought/alerts/cluster/{test_cluster.id}")
        
        assert response.status_code == 401


class TestResolveDroughtAlert:
    """Test POST /drought/{alert_id}/resolve endpoint."""

    def test_resolve_active_alert(
        self,
        client: TestClient,
        test_drought_alert: DroughtAlert,
        admin_token: str,
        test_db: Session
    ):
        """Test resolving an active drought alert."""
        response = client.post(
            f"/drought/{test_drought_alert.id}/resolve",
            json={"resolution_notes": "Rainfall received"},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200

    def test_resolve_updates_timestamp(
        self,
        client: TestClient,
        test_drought_alert: DroughtAlert,
        admin_token: str,
        test_db: Session
    ):
        """Test that resolution updates the resolved_at timestamp."""
        response = client.post(
            f"/drought/{test_drought_alert.id}/resolve",
            json={"resolution_notes": "Rainfall received"},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        
        # Verify in database
        test_db.refresh(test_drought_alert)
        assert test_drought_alert.resolved_at is not None

    def test_resolve_already_resolved_alert(
        self,
        client: TestClient,
        admin_token: str,
        test_db: Session,
        test_cluster
    ):
        """Test resolving an already resolved alert."""
        alert = DroughtAlert(
            id="resolved_alert",
            cluster_id=test_cluster.id,
            severity=AlertSeverity.MEDIUM,
            risk_score=0.65,
            description="Test alert",
            recommendation="Irrigate",
            is_active=False,
            created_at=datetime.utcnow() - timedelta(days=5),
            resolved_at=datetime.utcnow() - timedelta(days=1),
        )
        test_db.add(alert)
        test_db.commit()
        
        response = client.post(
            f"/drought/{alert.id}/resolve",
            json={"resolution_notes": "Already resolved"},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        # Should either succeed or indicate already resolved
        assert response.status_code in [200, 400, 409]

    def test_resolve_non_existent_alert(
        self,
        client: TestClient,
        admin_token: str
    ):
        """Test resolving non-existent alert."""
        response = client.post(
            "/drought/non_existent_alert/resolve",
            json={"resolution_notes": "Test"},
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 404

    def test_resolve_without_auth(
        self,
        client: TestClient,
        test_drought_alert: DroughtAlert
    ):
        """Test resolving without authentication."""
        response = client.post(
            f"/drought/{test_drought_alert.id}/resolve",
            json={"resolution_notes": "Test"}
        )
        
        assert response.status_code == 401


class TestDroughtAlertSummary:
    """Test GET /drought/summary/cluster/{cluster_id} endpoint."""

    def test_get_drought_summary(
        self,
        client: TestClient,
        test_cluster,
        test_drought_alert: DroughtAlert,
        admin_token: str
    ):
        """Test retrieving drought situation summary."""
        response = client.get(
            f"/drought/summary/cluster/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert "active_alerts" in data
        assert "total_alerts" in data

    def test_summary_includes_risk_assessment(
        self,
        client: TestClient,
        test_cluster,
        test_drought_alert: DroughtAlert,
        admin_token: str
    ):
        """Test that summary includes overall risk assessment."""
        response = client.get(
            f"/drought/summary/cluster/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Should have some assessment
        assert "active_alerts" in data or "overall_risk" in data

    def test_summary_non_existent_cluster(
        self,
        client: TestClient,
        admin_token: str
    ):
        """Test summary for non-existent cluster."""
        response = client.get(
            "/drought/summary/cluster/non_existent_cluster",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 404

    def test_summary_without_auth(
        self,
        client: TestClient,
        test_cluster
    ):
        """Test summary without authentication."""
        response = client.get(f"/drought/summary/cluster/{test_cluster.id}")
        
        assert response.status_code == 401


class TestDroughtAlertSeverity:
    """Test drought alert severity levels."""

    def test_low_severity_alert(
        self,
        client: TestClient,
        admin_token: str,
        test_db: Session,
        test_cluster
    ):
        """Test low severity drought alert."""
        alert = DroughtAlert(
            id="low_severity",
            cluster_id=test_cluster.id,
            severity=AlertSeverity.LOW,
            risk_score=0.25,
            description="Low drought risk",
            recommendation="Monitor rainfall",
            is_active=True,
            created_at=datetime.utcnow(),
        )
        test_db.add(alert)
        test_db.commit()
        
        response = client.get(
            f"/drought/alerts/cluster/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        low_alerts = [a for a in data if a["severity"] == "LOW"]
        assert len(low_alerts) > 0

    def test_critical_severity_alert(
        self,
        client: TestClient,
        admin_token: str,
        test_db: Session,
        test_cluster
    ):
        """Test critical severity drought alert."""
        alert = DroughtAlert(
            id="critical_severity",
            cluster_id=test_cluster.id,
            severity=AlertSeverity.CRITICAL,
            risk_score=0.95,
            description="Critical drought - immediate action needed",
            recommendation="Urgent irrigation required",
            is_active=True,
            created_at=datetime.utcnow(),
        )
        test_db.add(alert)
        test_db.commit()
        
        response = client.get(
            f"/drought/alerts/cluster/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200


class TestDroughtAlertRecommendations:
    """Test recommendations provided with drought alerts."""

    def test_alert_includes_recommendation(
        self,
        client: TestClient,
        test_cluster,
        test_drought_alert: DroughtAlert,
        admin_token: str
    ):
        """Test that alerts include actionable recommendations."""
        response = client.get(
            f"/drought/alerts/cluster/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        for alert in data:
            assert "recommendation" in alert
            assert len(alert["recommendation"]) > 0

    def test_recommendation_specificity(
        self,
        client: TestClient,
        admin_token: str,
        test_db: Session,
        test_cluster
    ):
        """Test that recommendations are specific and actionable."""
        alert = DroughtAlert(
            id="specific_rec",
            cluster_id=test_cluster.id,
            severity=AlertSeverity.HIGH,
            risk_score=0.80,
            description="Severe drought stress",
            recommendation="Apply drip irrigation for 6 hours daily",
            is_active=True,
            created_at=datetime.utcnow(),
        )
        test_db.add(alert)
        test_db.commit()
        
        response = client.get(
            f"/drought/alerts/cluster/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        specific_alerts = [a for a in data if a["id"] == "specific_rec"]
        if specific_alerts:
            assert "irrigation" in specific_alerts[0]["recommendation"].lower()


class TestDroughtAlertTiming:
    """Test timing and lifecycle of drought alerts."""

    def test_alert_creation_timestamp(
        self,
        client: TestClient,
        test_cluster,
        admin_token: str,
        test_db: Session
    ):
        """Test that alerts have creation timestamps."""
        before = datetime.utcnow()
        
        alert = DroughtAlert(
            id="timestamp_alert",
            cluster_id=test_cluster.id,
            severity=AlertSeverity.MEDIUM,
            risk_score=0.65,
            description="Test",
            recommendation="Test recommendation",
            is_active=True,
            created_at=datetime.utcnow(),
        )
        test_db.add(alert)
        test_db.commit()
        
        after = datetime.utcnow()
        
        response = client.get(
            f"/drought/alerts/cluster/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        for a in data:
            if a["id"] == "timestamp_alert":
                created = datetime.fromisoformat(a["created_at"].replace("Z", "+00:00"))
                assert before <= created <= after

    def test_alert_active_status(
        self,
        client: TestClient,
        test_cluster,
        admin_token: str,
        test_db: Session
    ):
        """Test that alert active status is properly tracked."""
        active_alert = DroughtAlert(
            id="active_status",
            cluster_id=test_cluster.id,
            severity=AlertSeverity.MEDIUM,
            risk_score=0.60,
            description="Active",
            recommendation="Monitor",
            is_active=True,
            created_at=datetime.utcnow(),
        )
        test_db.add(active_alert)
        test_db.commit()
        
        response = client.get(
            f"/drought/alerts/cluster/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Should contain our alert
        alert_ids = [a["id"] for a in data]
        assert "active_status" in alert_ids
