"""
Pytest configuration and shared fixtures for A-SDT backend tests.
Provides database, FastAPI test client, and sample data fixtures.
"""

import pytest
import os
from datetime import datetime, timedelta
from typing import Generator
import asyncio

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool

from main import app
from config import (
    TIER_1_FULL,
    TIER_2_GPRS_ONLY,
    TIER_3_LOCAL_WIFI,
    TIER_4_FULLY_OFFLINE,
    CROP_CALENDAR,
    GROWTH_STAGE_DAYS,
    SECRET_KEY,
)
from database.connection import get_db
from database.models import (
    Base,
    User,
    Cluster,
    Farmer,
    SensorNode,
    SensorReading,
    SoilStateEstimate,
    Recommendation,
    RecommendationAcknowledgement,
    DroughtAlert,
    ConsentEvent,
    CalibrationSample,
    HarvestRecord,
    ModelVersion,
    NodeEvent,
    UserRole,
    CropType,
    GrowthStage,
    DeliveryChannel,
    AlertSeverity,
    ConsentStatus,
)
from routers.auth import create_jwt_token, generate_device_key_hash


# ============================================================================
# DATABASE SETUP
# ============================================================================

@pytest.fixture(scope="function")
def test_db() -> Generator:
    """Create in-memory SQLite database for testing."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    
    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()
    
    app.dependency_overrides[get_db] = override_get_db
    yield TestingSessionLocal()
    
    # Cleanup
    Base.metadata.drop_all(bind=engine)
    app.dependency_overrides.clear()


@pytest.fixture
def client(test_db: Session) -> TestClient:
    """Create FastAPI test client."""
    return TestClient(app)


# ============================================================================
# AUTHENTICATION FIXTURES
# ============================================================================

@pytest.fixture
def test_admin_user(test_db: Session) -> User:
    """Create test admin user."""
    user = User(
        id="admin_001",
        phone_number="+254712345670",
        password_hash="test_hash",
        role=UserRole.ADMIN,
        is_active=True,
        created_at=datetime.utcnow(),
    )
    test_db.add(user)
    test_db.commit()
    test_db.refresh(user)
    return user


@pytest.fixture
def test_extension_user(test_db: Session) -> User:
    """Create test extension worker user."""
    user = User(
        id="ext_001",
        phone_number="+254712345671",
        password_hash="test_hash",
        role=UserRole.EXTENSION_WORKER,
        is_active=True,
        created_at=datetime.utcnow(),
    )
    test_db.add(user)
    test_db.commit()
    test_db.refresh(user)
    return user


@pytest.fixture
def test_coordinator_user(test_db: Session) -> User:
    """Create test coordinator user (for device key auth)."""
    user = User(
        id="coordinator_001",
        phone_number="+254712345672",
        password_hash="test_hash",
        role=UserRole.COORDINATOR,
        is_active=True,
        created_at=datetime.utcnow(),
    )
    test_db.add(user)
    test_db.commit()
    test_db.refresh(user)
    return user


@pytest.fixture
def admin_token(test_admin_user: User) -> str:
    """Create JWT token for admin user."""
    return create_jwt_token(
        data={"sub": test_admin_user.id, "user_id": test_admin_user.id},
        expires_delta=timedelta(hours=24)
    )


@pytest.fixture
def extension_token(test_extension_user: User) -> str:
    """Create JWT token for extension worker."""
    return create_jwt_token(
        data={"sub": test_extension_user.id, "user_id": test_extension_user.id},
        expires_delta=timedelta(hours=24)
    )


@pytest.fixture
def coordinator_headers(test_coordinator_user: User) -> dict:
    """Create device key authentication headers for coordinator."""
    device_key = generate_device_key_hash(test_coordinator_user.id, SECRET_KEY)
    return {
        "X-Device-ID": test_coordinator_user.id,
        "X-Device-Key": device_key,
    }


# ============================================================================
# CLUSTER & FARMER FIXTURES
# ============================================================================

@pytest.fixture
def test_cluster(test_db: Session) -> Cluster:
    """Create test cluster."""
    cluster = Cluster(
        id="cluster_makueni",
        name="Makueni East",
        latitude=-2.8,
        longitude=37.8,
        county="Makueni",
        sub_county="East",
        population=5000,
        created_at=datetime.utcnow(),
    )
    test_db.add(cluster)
    test_db.commit()
    test_db.refresh(cluster)
    return cluster


@pytest.fixture
def test_farmer(test_db: Session, test_cluster: Cluster) -> Farmer:
    """Create test farmer."""
    farmer = Farmer(
        id="farmer_001",
        phone_number="+254712345673",
        cluster_id=test_cluster.id,
        farm_size_hectares=0.5,
        primary_crop=CropType.MAIZE,
        secondary_crops=[],
        preferred_language="en",
        is_active=True,
        consent_data_sharing=True,
        consent_financial_export=False,
        last_watering_date=None,
        planting_date=datetime.utcnow() - timedelta(days=30),
        created_at=datetime.utcnow(),
    )
    test_db.add(farmer)
    test_db.commit()
    test_db.refresh(farmer)
    return farmer


@pytest.fixture
def test_farmer_with_consent(test_db: Session, test_cluster: Cluster) -> Farmer:
    """Create test farmer with full consent."""
    farmer = Farmer(
        id="farmer_002",
        phone_number="+254712345674",
        cluster_id=test_cluster.id,
        farm_size_hectares=1.0,
        primary_crop=CropType.BEANS,
        secondary_crops=[CropType.MAIZE],
        preferred_language="sw",
        is_active=True,
        consent_data_sharing=True,
        consent_financial_export=True,
        planting_date=datetime.utcnow() - timedelta(days=60),
        created_at=datetime.utcnow(),
    )
    test_db.add(farmer)
    test_db.commit()
    test_db.refresh(farmer)
    return farmer


# ============================================================================
# SENSOR & READING FIXTURES
# ============================================================================

@pytest.fixture
def test_sensor_node(test_db: Session, test_cluster: Cluster) -> SensorNode:
    """Create test sensor node."""
    node = SensorNode(
        id="node_001",
        cluster_id=test_cluster.id,
        device_id="esp32_001",
        latitude=-2.8,
        longitude=37.8,
        is_active=True,
        last_reading_time=datetime.utcnow(),
        health_status="healthy",
        battery_percentage=85,
        signal_strength=-45,
        created_at=datetime.utcnow(),
    )
    test_db.add(node)
    test_db.commit()
    test_db.refresh(node)
    return node


@pytest.fixture
def test_sensor_readings(test_db: Session, test_sensor_node: SensorNode) -> list:
    """Create test sensor readings."""
    readings = []
    base_time = datetime.utcnow() - timedelta(days=7)
    
    for i in range(50):
        reading = SensorReading(
            id=f"reading_{i:03d}",
            sensor_node_id=test_sensor_node.id,
            timestamp=base_time + timedelta(minutes=30*i),
            soil_moisture_percent=65.5 + (i % 10),
            nitrogen_ppm=45.0 + (i % 20),
            phosphorus_ppm=15.0 + (i % 10),
            potassium_ppm=120.0 + (i % 30),
            temperature_celsius=25.5 + (i % 5),
            ph=6.8 + (i % 3) * 0.1,
            battery_percentage=100 - (i % 50),
            signal_strength=-45 - (i % 20),
            created_at=base_time + timedelta(minutes=30*i),
        )
        test_db.add(reading)
        readings.append(reading)
    
    test_db.commit()
    return readings


# ============================================================================
# RECOMMENDATION & DROUGHT FIXTURES
# ============================================================================

@pytest.fixture
def test_recommendation(test_db: Session, test_farmer: Farmer) -> Recommendation:
    """Create test recommendation."""
    rec = Recommendation(
        id="rec_001",
        farm_id=test_farmer.id,
        title="Nitrogen Deficiency",
        description="Apply 50kg of DAP fertilizer",
        recommendation_type="nutrient_deficiency",
        priority=1,
        confidence_score=0.95,
        is_active=True,
        created_at=datetime.utcnow(),
    )
    test_db.add(rec)
    test_db.commit()
    test_db.refresh(rec)
    return rec


@pytest.fixture
def test_drought_alert(test_db: Session, test_cluster: Cluster) -> DroughtAlert:
    """Create test drought alert."""
    alert = DroughtAlert(
        id="alert_001",
        cluster_id=test_cluster.id,
        severity=AlertSeverity.HIGH,
        risk_score=0.85,
        description="Severe drought risk detected",
        recommendation="Irrigate immediately",
        is_active=True,
        created_at=datetime.utcnow(),
        resolved_at=None,
    )
    test_db.add(alert)
    test_db.commit()
    test_db.refresh(alert)
    return alert


# ============================================================================
# CALIBRATION & HARVEST FIXTURES
# ============================================================================

@pytest.fixture
def test_calibration_sample(test_db: Session, test_cluster: Cluster) -> CalibrationSample:
    """Create test calibration sample."""
    sample = CalibrationSample(
        id="calib_001",
        cluster_id=test_cluster.id,
        sensor_reading_id="reading_000",
        lab_nitrogen_ppm=48.5,
        lab_phosphorus_ppm=16.2,
        lab_potassium_ppm=125.8,
        lab_ph=6.9,
        lab_organic_matter_percent=3.2,
        sampled_at=datetime.utcnow() - timedelta(days=5),
        created_at=datetime.utcnow(),
    )
    test_db.add(sample)
    test_db.commit()
    test_db.refresh(sample)
    return sample


@pytest.fixture
def test_harvest_record(test_db: Session, test_farmer: Farmer) -> HarvestRecord:
    """Create test harvest record."""
    record = HarvestRecord(
        id="harvest_001",
        farm_id=test_farmer.id,
        crop_harvested=CropType.MAIZE,
        yield_kg_per_hectare=2500.0,
        total_yield_kg=1250.0,
        harvest_date=datetime.utcnow() - timedelta(days=30),
        created_at=datetime.utcnow(),
    )
    test_db.add(record)
    test_db.commit()
    test_db.refresh(record)
    return record


# ============================================================================
# SOIL STATE & MODEL VERSION FIXTURES
# ============================================================================

@pytest.fixture
def test_soil_estimate(test_db: Session, test_cluster: Cluster) -> SoilStateEstimate:
    """Create test soil state estimate."""
    estimate = SoilStateEstimate(
        id="soil_001",
        cluster_id=test_cluster.id,
        nitrogen_ppm=45.0,
        phosphorus_ppm=15.5,
        potassium_ppm=122.0,
        ph=6.8,
        organic_matter_percent=3.1,
        confidence_score=0.92,
        sensor_count=12,
        created_at=datetime.utcnow(),
    )
    test_db.add(estimate)
    test_db.commit()
    test_db.refresh(estimate)
    return estimate


@pytest.fixture
def test_model_version(test_db: Session) -> ModelVersion:
    """Create test model version."""
    version = ModelVersion(
        id="model_v1.0",
        name="GP_Nitrogen_v1.0",
        version="1.0.0",
        model_type="gaussian_process",
        is_active=True,
        performance_r2=0.87,
        performance_mae=2.5,
        performance_rmse=3.2,
        cv_scores="[0.86, 0.88, 0.87, 0.85, 0.88]",
        deployment_date=datetime.utcnow() - timedelta(days=10),
        created_at=datetime.utcnow(),
    )
    test_db.add(version)
    test_db.commit()
    test_db.refresh(version)
    return version


# ============================================================================
# CONSENT & EVENT FIXTURES
# ============================================================================

@pytest.fixture
def test_consent_event(test_db: Session, test_farmer: Farmer) -> ConsentEvent:
    """Create test consent event."""
    event = ConsentEvent(
        id="consent_001",
        farm_id=test_farmer.id,
        consent_type="data_sharing",
        status=ConsentStatus.GRANTED,
        language="en",
        created_at=datetime.utcnow(),
    )
    test_db.add(event)
    test_db.commit()
    test_db.refresh(event)
    return event


@pytest.fixture
def test_node_event(test_db: Session, test_sensor_node: SensorNode) -> NodeEvent:
    """Create test node event."""
    event = NodeEvent(
        id="event_001",
        sensor_node_id=test_sensor_node.id,
        event_type="boot",
        description="Node powered on",
        created_at=datetime.utcnow(),
    )
    test_db.add(event)
    test_db.commit()
    test_db.refresh(event)
    return event


# ============================================================================
# UTILITY FIXTURES
# ============================================================================

@pytest.fixture
def valid_farmer_registration() -> dict:
    """Valid farmer registration request payload."""
    return {
        "phone_number": "+254712345680",
        "cluster_id": "cluster_makueni",
        "farm_size_hectares": 0.75,
        "primary_crop": "MAIZE",
        "secondary_crops": ["BEANS"],
        "preferred_language": "en",
    }


@pytest.fixture
def valid_calibration_sample() -> dict:
    """Valid calibration sample submission."""
    return {
        "cluster_id": "cluster_makueni",
        "sensor_reading_id": "reading_000",
        "lab_nitrogen_ppm": 48.5,
        "lab_phosphorus_ppm": 16.2,
        "lab_potassium_ppm": 125.8,
        "lab_ph": 6.9,
        "lab_organic_matter_percent": 3.2,
    }


@pytest.fixture
def valid_harvest_record() -> dict:
    """Valid harvest record submission."""
    return {
        "farm_id": "farmer_001",
        "crop_harvested": "MAIZE",
        "yield_kg_per_hectare": 2500.0,
        "total_yield_kg": 1250.0,
    }


@pytest.fixture
def valid_compliance_check() -> dict:
    """Valid compliance check payload."""
    return {
        "visited_at": datetime.utcnow().isoformat(),
        "acknowledgement_ids": ["rec_001"],
        "notes": "Farmer visited, acknowledged nitrogen deficiency recommendation",
    }


@pytest.fixture
def valid_sync_upload() -> dict:
    """Valid coordinator sync upload."""
    return {
        "cluster_id": "cluster_makueni",
        "sensor_readings": [
            {
                "sensor_node_id": "node_001",
                "timestamp": datetime.utcnow().isoformat(),
                "soil_moisture_percent": 65.5,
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
    }


# ============================================================================
# ASYNC SUPPORT
# ============================================================================

@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()
