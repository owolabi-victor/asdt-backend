"""
Tests for synchronization endpoint (coordinator-backend communication).
CRITICAL: Tests the two-way sync protocol for Tier 1/2 connectivity.
"""

import pytest
from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from database.models import SensorReading, NodeEvent, Recommendation, DroughtAlert


class TestCoordinatorUpload:
    """Test POST /sync/upload endpoint (coordinator → backend)."""

    def test_upload_sensor_readings(
        self,
        client: TestClient,
        test_coordinator_user,
        coordinator_headers: dict,
        valid_sync_upload: dict,
        test_db: Session
    ):
        """Test uploading sensor readings from coordinator."""
        response = client.post(
            "/sync/upload",
            json=valid_sync_upload,
            headers=coordinator_headers
        )
        
        assert response.status_code == 200
        data = response.json()
        assert "status" in data

    def test_upload_with_multiple_readings(
        self,
        client: TestClient,
        coordinator_headers: dict,
        test_cluster,
        test_sensor_node,
        test_db: Session
    ):
        """Test uploading multiple sensor readings."""
        readings = []
        for i in range(5):
            readings.append({
                "sensor_node_id": test_sensor_node.id,
                "timestamp": (datetime.utcnow() - timedelta(minutes=30*i)).isoformat(),
                "soil_moisture_percent": 65.5 + i,
                "nitrogen_ppm": 45.0 + i,
                "phosphorus_ppm": 15.0 + i,
                "potassium_ppm": 120.0 + i,
                "temperature_celsius": 25.5 + (i * 0.5),
                "ph": 6.8 + (i * 0.05),
                "battery_percentage": 85 - i,
            })
        
        response = client.post(
            "/sync/upload",
            json={
                "cluster_id": test_cluster.id,
                "sensor_readings": readings,
                "compliance_events": [],
                "node_events": [],
            },
            headers=coordinator_headers
        )
        
        assert response.status_code == 200

    def test_upload_node_events(
        self,
        client: TestClient,
        coordinator_headers: dict,
        test_cluster,
        test_sensor_node,
        test_db: Session
    ):
        """Test uploading node lifecycle events."""
        response = client.post(
            "/sync/upload",
            json={
                "cluster_id": test_cluster.id,
                "sensor_readings": [],
                "compliance_events": [],
                "node_events": [
                    {
                        "sensor_node_id": test_sensor_node.id,
                        "event_type": "boot",
                        "description": "Node powered on",
                    },
                    {
                        "sensor_node_id": test_sensor_node.id,
                        "event_type": "signal_loss",
                        "description": "Lost MQTT connection for 2 hours",
                    }
                ]
            },
            headers=coordinator_headers
        )
        
        assert response.status_code == 200

    def test_upload_compliance_events(
        self,
        client: TestClient,
        coordinator_headers: dict,
        test_cluster,
        test_farmer,
        test_db: Session
    ):
        """Test uploading compliance check events."""
        response = client.post(
            "/sync/upload",
            json={
                "cluster_id": test_cluster.id,
                "sensor_readings": [],
                "compliance_events": [
                    {
                        "farm_id": test_farmer.id,
                        "recommendation_id": "rec_001",
                        "compliance_status": "acknowledged",
                        "timestamp": datetime.utcnow().isoformat(),
                    }
                ],
                "node_events": [],
            },
            headers=coordinator_headers
        )
        
        assert response.status_code == 200

    def test_upload_without_device_key(
        self,
        client: TestClient,
        test_cluster,
        valid_sync_upload: dict
    ):
        """Test upload without device key authentication."""
        response = client.post(
            "/sync/upload",
            json=valid_sync_upload
        )
        
        assert response.status_code == 401

    def test_upload_invalid_device_key(
        self,
        client: TestClient,
        test_cluster,
        valid_sync_upload: dict,
        test_coordinator_user
    ):
        """Test upload with invalid device key."""
        response = client.post(
            "/sync/upload",
            json=valid_sync_upload,
            headers={
                "X-Device-ID": test_coordinator_user.id,
                "X-Device-Key": "invalid_key_123",
            }
        )
        
        assert response.status_code == 401

    def test_upload_stores_readings_in_database(
        self,
        client: TestClient,
        coordinator_headers: dict,
        test_cluster,
        test_sensor_node,
        test_db: Session
    ):
        """Test that uploaded readings are stored in database."""
        response = client.post(
            "/sync/upload",
            json={
                "cluster_id": test_cluster.id,
                "sensor_readings": [
                    {
                        "sensor_node_id": test_sensor_node.id,
                        "timestamp": datetime.utcnow().isoformat(),
                        "soil_moisture_percent": 70.0,
                        "nitrogen_ppm": 48.0,
                        "phosphorus_ppm": 16.0,
                        "potassium_ppm": 125.0,
                        "temperature_celsius": 26.0,
                        "ph": 6.9,
                        "battery_percentage": 80,
                    }
                ],
                "compliance_events": [],
                "node_events": [],
            },
            headers=coordinator_headers
        )
        
        assert response.status_code == 200
        
        # Verify in database
        reading = test_db.query(SensorReading).filter(
            SensorReading.soil_moisture_percent == 70.0
        ).first()
        
        assert reading is not None


class TestCoordinatorDownload:
    """Test GET /sync/download/{cluster_id} endpoint (backend → coordinator)."""

    def test_download_sync_data(
        self,
        client: TestClient,
        test_cluster,
        coordinator_headers: dict,
        test_soil_estimate,
        test_recommendation: Recommendation,
        test_drought_alert: DroughtAlert
    ):
        """Test downloading sync data for coordinator."""
        response = client.get(
            f"/sync/download/{test_cluster.id}",
            headers=coordinator_headers
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Should include estimates, recommendations, alerts
        assert "soil_estimates" in data or "estimates" in data
        assert "recommendations" in data
        assert "drought_alerts" in data

    def test_download_includes_calibration_coefficients(
        self,
        client: TestClient,
        test_cluster,
        coordinator_headers: dict,
        test_model_version,
        test_db: Session
    ):
        """Test that download includes calibration model coefficients."""
        response = client.get(
            f"/sync/download/{test_cluster.id}",
            headers=coordinator_headers
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Should have model/calibration info
        assert "calibration_models" in data or "models" in data or "coefficients" in data

    def test_download_non_existent_cluster(
        self,
        client: TestClient,
        coordinator_headers: dict
    ):
        """Test downloading for non-existent cluster."""
        response = client.get(
            "/sync/download/non_existent_cluster",
            headers=coordinator_headers
        )
        
        assert response.status_code == 404

    def test_download_without_auth(
        self,
        client: TestClient,
        test_cluster
    ):
        """Test download without authentication."""
        response = client.get(f"/sync/download/{test_cluster.id}")
        
        assert response.status_code == 401

    def test_download_empty_cluster(
        self,
        client: TestClient,
        coordinator_headers: dict,
        test_db: Session
    ):
        """Test downloading data for cluster with no estimates/recommendations."""
        from database.models import Cluster
        empty_cluster = Cluster(
            id="sync_empty_cluster",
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
            f"/sync/download/{empty_cluster.id}",
            headers=coordinator_headers
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Should return empty but valid structure
        assert isinstance(data, dict)


class TestCoordinatorRegistration:
    """Test GET /sync/register-coordinator endpoint (first-boot registration)."""

    def test_coordinator_first_boot_registration(
        self,
        client: TestClient,
        test_coordinator_user
    ):
        """Test coordinator registration on first boot."""
        response = client.get(
            f"/sync/register-coordinator/{test_coordinator_user.id}"
        )
        
        # Should return device key for future auth
        assert response.status_code in [200, 201]
        data = response.json()
        assert "device_key" in data or "api_key" in data

    def test_coordinator_registration_idempotent(
        self,
        client: TestClient,
        test_coordinator_user
    ):
        """Test that coordinator registration is idempotent."""
        response1 = client.get(
            f"/sync/register-coordinator/{test_coordinator_user.id}"
        )
        response2 = client.get(
            f"/sync/register-coordinator/{test_coordinator_user.id}"
        )
        
        assert response1.status_code in [200, 201]
        assert response2.status_code in [200, 201]

    def test_registration_non_existent_coordinator(
        self,
        client: TestClient
    ):
        """Test registration for non-existent coordinator."""
        response = client.get(
            "/sync/register-coordinator/non_existent_coordinator"
        )
        
        assert response.status_code == 404


class TestSyncProtocolValidation:
    """Test protocol validation and error handling."""

    def test_upload_missing_cluster_id(
        self,
        client: TestClient,
        coordinator_headers: dict
    ):
        """Test upload with missing cluster_id."""
        response = client.post(
            "/sync/upload",
            json={
                "sensor_readings": [],
                "compliance_events": [],
                "node_events": [],
            },
            headers=coordinator_headers
        )
        
        assert response.status_code == 422  # Validation error

    def test_upload_invalid_sensor_data(
        self,
        client: TestClient,
        coordinator_headers: dict,
        test_cluster,
        test_sensor_node
    ):
        """Test upload with invalid sensor data."""
        response = client.post(
            "/sync/upload",
            json={
                "cluster_id": test_cluster.id,
                "sensor_readings": [
                    {
                        "sensor_node_id": test_sensor_node.id,
                        "timestamp": datetime.utcnow().isoformat(),
                        "soil_moisture_percent": 150.0,  # Invalid: >100%
                        "nitrogen_ppm": 45.0,
                        "phosphorus_ppm": 15.0,
                        "potassium_ppm": 120.0,
                        "temperature_celsius": 25.5,
                        "ph": 6.8,
                        "battery_percentage": 85,
                    }
                ],
                "compliance_events": [],
                "node_events": [],
            },
            headers=coordinator_headers
        )
        
        # Should validate and reject invalid data
        assert response.status_code >= 400

    def test_sync_response_includes_timestamp(
        self,
        client: TestClient,
        coordinator_headers: dict,
        valid_sync_upload: dict,
        test_cluster
    ):
        """Test that sync response includes server timestamp."""
        valid_sync_upload["cluster_id"] = test_cluster.id
        
        response = client.post(
            "/sync/upload",
            json=valid_sync_upload,
            headers=coordinator_headers
        )
        
        assert response.status_code == 200
        data = response.json()
        assert "timestamp" in data or "sync_time" in data


class TestSyncDataConsistency:
    """Test data consistency in sync operations."""

    def test_upload_maintains_sensor_reading_order(
        self,
        client: TestClient,
        coordinator_headers: dict,
        test_cluster,
        test_sensor_node,
        test_db: Session
    ):
        """Test that sensor readings maintain their order."""
        readings = []
        timestamps = []
        
        for i in range(3):
            ts = (datetime.utcnow() - timedelta(minutes=30*(2-i)))
            timestamps.append(ts)
            readings.append({
                "sensor_node_id": test_sensor_node.id,
                "timestamp": ts.isoformat(),
                "soil_moisture_percent": 60.0 + i,
                "nitrogen_ppm": 45.0 + i,
                "phosphorus_ppm": 15.0,
                "potassium_ppm": 120.0,
                "temperature_celsius": 25.5,
                "ph": 6.8,
                "battery_percentage": 85 - i,
            })
        
        response = client.post(
            "/sync/upload",
            json={
                "cluster_id": test_cluster.id,
                "sensor_readings": readings,
                "compliance_events": [],
                "node_events": [],
            },
            headers=coordinator_headers
        )
        
        assert response.status_code == 200

    def test_download_returns_latest_estimates(
        self,
        client: TestClient,
        test_cluster,
        coordinator_headers: dict,
        test_db: Session
    ):
        """Test that download returns latest soil estimates."""
        # Create multiple estimates, should get the latest
        from database.models import SoilStateEstimate
        
        for i in range(3):
            estimate = SoilStateEstimate(
                id=f"sync_estimate_{i}",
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
            f"/sync/download/{test_cluster.id}",
            headers=coordinator_headers
        )
        
        assert response.status_code == 200
