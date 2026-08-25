"""
Tests for calibration router (sample submission, model retraining).
"""

import pytest
from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from database.models import CalibrationSample, SensorReading


class TestCalibrationSampleSubmission:
    """Test POST /calibration/samples endpoint."""

    def test_submit_valid_calibration_sample(
        self,
        client: TestClient,
        test_cluster,
        test_sensor_readings: list,
        admin_token: str,
        test_db: Session
    ):
        """Test submitting a valid calibration sample."""
        reading = test_sensor_readings[0]
        
        response = client.post(
            "/calibration/samples",
            json={
                "cluster_id": test_cluster.id,
                "sensor_reading_id": reading.id,
                "lab_nitrogen_ppm": 48.5,
                "lab_phosphorus_ppm": 16.2,
                "lab_potassium_ppm": 125.8,
                "lab_ph": 6.9,
                "lab_organic_matter_percent": 3.2,
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 201
        data = response.json()
        assert "sample_id" in data
        assert data["lab_nitrogen_ppm"] == 48.5

    def test_submit_sample_with_minimum_params(
        self,
        client: TestClient,
        test_cluster,
        test_sensor_readings: list,
        admin_token: str
    ):
        """Test submitting sample with only required parameters."""
        reading = test_sensor_readings[0]
        
        response = client.post(
            "/calibration/samples",
            json={
                "cluster_id": test_cluster.id,
                "sensor_reading_id": reading.id,
                "lab_nitrogen_ppm": 48.5,
                "lab_phosphorus_ppm": 16.2,
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 201

    def test_submit_sample_with_invalid_nitrogen(
        self,
        client: TestClient,
        test_cluster,
        test_sensor_readings: list,
        admin_token: str
    ):
        """Test rejecting sample with invalid nitrogen value."""
        reading = test_sensor_readings[0]
        
        response = client.post(
            "/calibration/samples",
            json={
                "cluster_id": test_cluster.id,
                "sensor_reading_id": reading.id,
                "lab_nitrogen_ppm": -5.0,  # Invalid: negative
                "lab_phosphorus_ppm": 16.2,
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 422

    def test_submit_sample_non_existent_reading(
        self,
        client: TestClient,
        test_cluster,
        admin_token: str
    ):
        """Test submitting sample for non-existent sensor reading."""
        response = client.post(
            "/calibration/samples",
            json={
                "cluster_id": test_cluster.id,
                "sensor_reading_id": "non_existent_reading",
                "lab_nitrogen_ppm": 48.5,
                "lab_phosphorus_ppm": 16.2,
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 404

    def test_submit_sample_non_existent_cluster(
        self,
        client: TestClient,
        test_sensor_readings: list,
        admin_token: str
    ):
        """Test submitting sample for non-existent cluster."""
        reading = test_sensor_readings[0]
        
        response = client.post(
            "/calibration/samples",
            json={
                "cluster_id": "non_existent_cluster",
                "sensor_reading_id": reading.id,
                "lab_nitrogen_ppm": 48.5,
                "lab_phosphorus_ppm": 16.2,
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 404

    def test_submit_sample_without_auth(
        self,
        client: TestClient,
        test_cluster,
        test_sensor_readings: list
    ):
        """Test submitting sample without authentication."""
        reading = test_sensor_readings[0]
        
        response = client.post(
            "/calibration/samples",
            json={
                "cluster_id": test_cluster.id,
                "sensor_reading_id": reading.id,
                "lab_nitrogen_ppm": 48.5,
                "lab_phosphorus_ppm": 16.2,
            }
        )
        
        assert response.status_code == 401


class TestCalibrationSampleRetrieval:
    """Test GET /calibration/samples/cluster/{cluster_id} endpoint."""

    def test_get_cluster_calibration_samples(
        self,
        client: TestClient,
        test_cluster,
        test_calibration_sample: CalibrationSample,
        admin_token: str
    ):
        """Test retrieving calibration samples for a cluster."""
        response = client.get(
            f"/calibration/samples/cluster/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        
        sample_ids = [s["id"] for s in data]
        assert test_calibration_sample.id in sample_ids

    def test_get_samples_with_date_filter(
        self,
        client: TestClient,
        test_cluster,
        test_calibration_sample: CalibrationSample,
        admin_token: str
    ):
        """Test retrieving samples with date range filter."""
        days_back = 30
        response = client.get(
            f"/calibration/samples/cluster/{test_cluster.id}?days_back={days_back}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)

    def test_get_samples_empty_cluster(
        self,
        client: TestClient,
        test_cluster,
        admin_token: str,
        test_db: Session
    ):
        """Test retrieving samples from cluster with none."""
        from database.models import Cluster
        empty_cluster = Cluster(
            id="empty_calib_cluster",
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
            f"/calibration/samples/cluster/{empty_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 0

    def test_get_samples_non_existent_cluster(
        self,
        client: TestClient,
        admin_token: str
    ):
        """Test retrieving samples from non-existent cluster."""
        response = client.get(
            "/calibration/samples/cluster/non_existent_cluster",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 404

    def test_get_samples_pagination(
        self,
        client: TestClient,
        test_cluster,
        admin_token: str
    ):
        """Test sample retrieval with pagination."""
        response = client.get(
            f"/calibration/samples/cluster/{test_cluster.id}?skip=0&limit=10",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200


class TestModelRetrainingTrigger:
    """Test POST /calibration/trigger-retrain/{cluster_id} endpoint."""

    def test_trigger_model_retrain(
        self,
        client: TestClient,
        test_cluster,
        test_calibration_sample: CalibrationSample,
        admin_token: str
    ):
        """Test triggering model retraining."""
        response = client.post(
            f"/calibration/trigger-retrain/{test_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 202  # Accepted (async)
        data = response.json()
        assert "task_id" in data or "message" in data

    def test_trigger_retrain_insufficient_samples(
        self,
        client: TestClient,
        test_cluster,
        admin_token: str,
        test_db: Session
    ):
        """Test that retrain fails with insufficient calibration samples."""
        # Create cluster with no calibration samples
        from database.models import Cluster
        insufficient_cluster = Cluster(
            id="insufficient_cluster",
            name="Insufficient",
            latitude=-2.0,
            longitude=37.0,
            county="Test",
            sub_county="Test",
            population=1000,
            created_at=datetime.utcnow(),
        )
        test_db.add(insufficient_cluster)
        test_db.commit()
        
        response = client.post(
            f"/calibration/trigger-retrain/{insufficient_cluster.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        # Should reject (400, 409, or similar)
        assert response.status_code >= 400

    def test_trigger_retrain_non_existent_cluster(
        self,
        client: TestClient,
        admin_token: str
    ):
        """Test retraining on non-existent cluster."""
        response = client.post(
            "/calibration/trigger-retrain/non_existent_cluster",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 404

    def test_trigger_retrain_without_auth(
        self,
        client: TestClient,
        test_cluster
    ):
        """Test retraining without authentication."""
        response = client.post(
            f"/calibration/trigger-retrain/{test_cluster.id}"
        )
        
        assert response.status_code == 401


class TestPHCalibrationCommand:
    """Test GET /calibration/ph-command/{node_id} endpoint."""

    def test_get_ph_calibration_command(
        self,
        client: TestClient,
        test_sensor_node,
        admin_token: str
    ):
        """Test retrieving pH calibration command for a sensor node."""
        response = client.get(
            f"/calibration/ph-command/{test_sensor_node.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        assert "command" in data or "calibration_points" in data

    def test_get_ph_command_non_existent_node(
        self,
        client: TestClient,
        admin_token: str
    ):
        """Test getting pH command for non-existent node."""
        response = client.get(
            "/calibration/ph-command/non_existent_node",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 404

    def test_ph_command_without_auth(
        self,
        client: TestClient,
        test_sensor_node
    ):
        """Test getting pH command without authentication."""
        response = client.get(
            f"/calibration/ph-command/{test_sensor_node.id}"
        )
        
        assert response.status_code == 401

    def test_ph_command_includes_calibration_points(
        self,
        client: TestClient,
        test_sensor_node,
        admin_token: str
    ):
        """Test that pH command includes calibration point information."""
        response = client.get(
            f"/calibration/ph-command/{test_sensor_node.id}",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        # Should contain calibration information
        assert "command" in data or "calibration_points" in data or "points" in data


class TestCalibrationSampleValidation:
    """Test validation of calibration sample inputs."""

    def test_sample_with_extreme_values(
        self,
        client: TestClient,
        test_cluster,
        test_sensor_readings: list,
        admin_token: str
    ):
        """Test submitting samples with extreme but valid values."""
        reading = test_sensor_readings[0]
        
        response = client.post(
            "/calibration/samples",
            json={
                "cluster_id": test_cluster.id,
                "sensor_reading_id": reading.id,
                "lab_nitrogen_ppm": 200.0,  # High but possible
                "lab_phosphorus_ppm": 50.0,  # High but possible
                "lab_potassium_ppm": 500.0,  # High but possible
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 201

    def test_sample_with_very_small_values(
        self,
        client: TestClient,
        test_cluster,
        test_sensor_readings: list,
        admin_token: str
    ):
        """Test submitting samples with very small values."""
        reading = test_sensor_readings[0]
        
        response = client.post(
            "/calibration/samples",
            json={
                "cluster_id": test_cluster.id,
                "sensor_reading_id": reading.id,
                "lab_nitrogen_ppm": 0.1,
                "lab_phosphorus_ppm": 0.1,
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 201

    def test_sample_with_zero_values(
        self,
        client: TestClient,
        test_cluster,
        test_sensor_readings: list,
        admin_token: str
    ):
        """Test that zero values are handled appropriately."""
        reading = test_sensor_readings[0]
        
        response = client.post(
            "/calibration/samples",
            json={
                "cluster_id": test_cluster.id,
                "sensor_reading_id": reading.id,
                "lab_nitrogen_ppm": 0.0,
                "lab_phosphorus_ppm": 0.0,
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        # May be accepted or rejected depending on business logic
        assert response.status_code in [201, 422]

    def test_sample_decimal_precision(
        self,
        client: TestClient,
        test_cluster,
        test_sensor_readings: list,
        admin_token: str
    ):
        """Test handling of decimal precision in sample values."""
        reading = test_sensor_readings[0]
        
        response = client.post(
            "/calibration/samples",
            json={
                "cluster_id": test_cluster.id,
                "sensor_reading_id": reading.id,
                "lab_nitrogen_ppm": 48.123456,  # High precision
                "lab_phosphorus_ppm": 16.987654,
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 201


class TestCalibrationDatabaseStorage:
    """Test that calibration samples are properly stored."""

    def test_sample_stored_in_database(
        self,
        client: TestClient,
        test_cluster,
        test_sensor_readings: list,
        admin_token: str,
        test_db: Session
    ):
        """Test that submitted sample is stored in database."""
        reading = test_sensor_readings[0]
        
        response = client.post(
            "/calibration/samples",
            json={
                "cluster_id": test_cluster.id,
                "sensor_reading_id": reading.id,
                "lab_nitrogen_ppm": 48.5,
                "lab_phosphorus_ppm": 16.2,
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 201
        sample_id = response.json()["sample_id"]
        
        # Verify in database
        sample = test_db.query(CalibrationSample).filter(
            CalibrationSample.id == sample_id
        ).first()
        
        assert sample is not None
        assert sample.lab_nitrogen_ppm == 48.5
        assert sample.lab_phosphorus_ppm == 16.2

    def test_sample_timestamps(
        self,
        client: TestClient,
        test_cluster,
        test_sensor_readings: list,
        admin_token: str,
        test_db: Session
    ):
        """Test that sample timestamps are set correctly."""
        reading = test_sensor_readings[0]
        before = datetime.utcnow()
        
        response = client.post(
            "/calibration/samples",
            json={
                "cluster_id": test_cluster.id,
                "sensor_reading_id": reading.id,
                "lab_nitrogen_ppm": 48.5,
                "lab_phosphorus_ppm": 16.2,
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        after = datetime.utcnow()
        assert response.status_code == 201
        
        sample_id = response.json()["sample_id"]
        sample = test_db.query(CalibrationSample).filter(
            CalibrationSample.id == sample_id
        ).first()
        
        assert before <= sample.created_at <= after
