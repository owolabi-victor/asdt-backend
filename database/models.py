"""
SQLAlchemy ORM models for all database tables
Maps to schema defined in migrations
"""

from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    Boolean,
    DateTime,
    Text,
    Enum,
    ForeignKey,
    JSON,
    DECIMAL,
    Index,
)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from datetime import datetime
import enum

Base = declarative_base()


# ============================================================================
# ENUMS
# ============================================================================


class UserRole(enum.Enum):
    FARMER = "farmer"
    EXTENSION_WORKER = "extension_worker"
    DISTRICT_OFFICER = "district_officer"
    SYSTEM_ADMIN = "system_admin"


class DeliveryChannel(enum.Enum):
    SMS = "sms"
    USSD = "ussd"
    PUSH_NOTIFICATION = "push_notification"
    EMAIL = "email"
    MQTT = "mqtt"


class SyncStatus(enum.Enum):
    SYNCED = "synced"
    PENDING = "pending"
    FAILED = "failed"


class ExportFormat(enum.Enum):
    CSV = "csv"
    JSON = "json"
    SHAPEFILE = "shapefile"


class SoilHealthTrend(enum.Enum):
    IMPROVING = "improving"
    STABLE = "stable"
    DECLINING = "declining"


class ConnectivityStatus(enum.Enum):
    TIER_1_FULL = "tier_1_full"
    TIER_2_GPRS_ONLY = "tier_2_gprs_only"
    TIER_3_LOCAL_WIFI = "tier_3_local_wifi"
    TIER_4_FULLY_OFFLINE = "tier_4_fully_offline"


class IPCPhase(enum.Enum):
    PHASE_1_NONE = "phase_1_none"
    PHASE_2_STRESSED = "phase_2_stressed"
    PHASE_3_CRISIS = "phase_3_crisis"
    PHASE_4_EMERGENCY = "phase_4_emergency"
    PHASE_5_FAMINE = "phase_5_famine"


class ModelStatus(enum.Enum):
    ACTIVE = "active"
    CANDIDATE = "candidate"
    DEPRECATED = "deprecated"


class ConsentEventType(enum.Enum):
    GRANT = "grant"
    WITHDRAWAL = "withdrawal"


class CropType(enum.Enum):
    """Supported crop types"""
    MAIZE = "maize"
    BEANS = "beans"
    CASSAVA = "cassava"
    GROUNDNUTS = "groundnuts"
    SORGHUM = "sorghum"
    MILLET = "millet"
    WHEAT = "wheat"
    RICE = "rice"


class LanguageCode(enum.Enum):
    """Supported languages"""
    EN = "en"
    SW = "sw"
    HA = "ha"
    AM = "am"
    FR = "fr"


class AlertSeverity(enum.Enum):
    """Alert severity levels"""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ConsentStatus(enum.Enum):
    """Consent status"""
    ACTIVE = "active"
    WITHDRAWN = "withdrawn"
    EXPIRED = "expired"


class GrowthStage(enum.Enum):
    DORMANT = "dormant"
    GERMINATION = "germination"
    VEGETATIVE = "vegetative"
    FLOWERING = "flowering"
    FRUITING = "fruiting"
    MATURATION = "maturation"
    HARVEST_READY = "harvest_ready"


# ============================================================================
# CORE TABLES
# ============================================================================


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    username = Column(String(255), unique=True, nullable=False)
    email = Column(String(255), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(Enum(UserRole), nullable=False, default=UserRole.FARMER)
    phone_number = Column(String(20), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (Index("idx_users_username", "username"),)


class Cluster(Base):
    __tablename__ = "clusters"

    id = Column(String(50), primary_key=True)
    name = Column(String(255), nullable=False)
    district = Column(String(255), nullable=False)
    region = Column(String(255), nullable=False)
    country = Column(String(255), nullable=False, default="Kenya")
    agro_ecological_zone = Column(String(50), nullable=False)
    coordinator_node_id = Column(String(50), nullable=True)
    sensor_node_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (Index("idx_clusters_district", "district"),)


class Farmer(Base):
    __tablename__ = "farmers"

    id = Column(Integer, primary_key=True)
    cluster_id = Column(String(50), ForeignKey("clusters.id"), nullable=False)
    phone_number = Column(String(20), nullable=False)
    farmer_name = Column(String(255), nullable=False)
    language = Column(String(10), nullable=False, default="en")
    primary_crop = Column(String(50), nullable=False)
    secondary_crop = Column(String(50), nullable=True)
    farm_size_hectares = Column(Float, nullable=False)
    agro_ecological_zone = Column(String(50), nullable=False)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    planting_date = Column(DateTime, nullable=True)
    growth_stage = Column(Enum(GrowthStage), nullable=False, default=GrowthStage.DORMANT)
    growth_stage_override = Column(Boolean, nullable=False, default=False)
    growth_stage_override_at = Column(DateTime, nullable=True)
    growth_stage_override_reason = Column(String(255), nullable=True)
    consent_data_collection = Column(Boolean, nullable=False, default=False)
    consent_financial_export = Column(Boolean, nullable=False, default=False)
    consent_location_tracking = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        Index("idx_farmers_cluster", "cluster_id"),
        Index("idx_farmers_phone", "phone_number"),
    )


class ConsentEvent(Base):
    __tablename__ = "consent_events"

    id = Column(Integer, primary_key=True)
    farmer_id = Column(Integer, ForeignKey("farmers.id"), nullable=False)
    event_type = Column(Enum(ConsentEventType), nullable=False)
    service = Column(String(50), nullable=False)
    details = Column(JSON, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (Index("idx_consent_events_farmer", "farmer_id"),)


class SensorNode(Base):
    __tablename__ = "sensor_nodes"

    id = Column(Integer, primary_key=True)
    cluster_id = Column(String(50), ForeignKey("clusters.id"), nullable=False)
    node_id = Column(String(50), nullable=False, unique=True)
    mac_address = Column(String(20), nullable=False, unique=True)
    location_name = Column(String(255), nullable=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    battery_voltage = Column(Float, nullable=True)
    last_sync = Column(DateTime, nullable=True)
    status = Column(String(50), nullable=False, default="active")
    firmware_version = Column(String(50), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (Index("idx_sensor_nodes_cluster", "cluster_id"),)


class SensorReading(Base):
    __tablename__ = "sensor_readings"

    id = Column(Integer, primary_key=True)
    cluster_id = Column(String(50), ForeignKey("clusters.id"), nullable=False)
    node_id = Column(String(50), ForeignKey("sensor_nodes.node_id"), nullable=False)
    timestamp = Column(DateTime, nullable=False)
    moisture = Column(Float, nullable=True)
    nitrogen = Column(Integer, nullable=True)
    phosphorus = Column(Integer, nullable=True)
    potassium = Column(Integer, nullable=True)
    pH = Column(Float, nullable=True)
    temperature = Column(Float, nullable=True)
    battery_voltage = Column(Float, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        Index("idx_sensor_readings_cluster_time", "cluster_id", "timestamp"),
        Index("idx_sensor_readings_node", "node_id"),
    )


class SoilStateEstimate(Base):
    __tablename__ = "soil_state_estimates"

    id = Column(Integer, primary_key=True)
    cluster_id = Column(String(50), ForeignKey("clusters.id"), nullable=False)
    timestamp = Column(DateTime, nullable=False)
    nitrogen_ppm = Column(Float, nullable=False)
    phosphorus_ppm = Column(Float, nullable=False)
    potassium_ppm = Column(Float, nullable=False)
    pH = Column(Float, nullable=False)
    soil_moisture_pct = Column(Float, nullable=False)
    organic_matter_pct = Column(Float, nullable=False)
    confidence_score = Column(Float, nullable=False)
    confidence_components = Column(JSON, nullable=True)
    model_version = Column(String(50), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (Index("idx_soil_estimates_cluster_time", "cluster_id", "timestamp"),)


class Recommendation(Base):
    __tablename__ = "recommendations"

    id = Column(Integer, primary_key=True)
    farm_id = Column(Integer, ForeignKey("farmers.id"), nullable=False)
    cluster_id = Column(String(50), ForeignKey("clusters.id"), nullable=False)
    recommendation_text = Column(Text, nullable=False)
    template_type = Column(String(50), nullable=False)
    priority = Column(Integer, nullable=False)  # 1=critical, 2=high, 3=medium, 4=low
    language = Column(String(10), nullable=False, default="en")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        Index("idx_recommendations_farm", "farm_id"),
        Index("idx_recommendations_cluster", "cluster_id"),
    )


class RecommendationAcknowledgement(Base):
    __tablename__ = "recommendation_acknowledgements"

    id = Column(Integer, primary_key=True)
    recommendation_id = Column(Integer, ForeignKey("recommendations.id"), nullable=False)
    farm_id = Column(Integer, ForeignKey("farmers.id"), nullable=False)
    acknowledged_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    compliance_status = Column(String(50), nullable=False, default="acknowledged")

    __table_args__ = (
        Index("idx_rec_ack_recommendation", "recommendation_id"),
        Index("idx_rec_ack_farm", "farm_id"),
    )


class DroughtAlert(Base):
    __tablename__ = "drought_alerts"

    id = Column(Integer, primary_key=True)
    cluster_id = Column(String(50), ForeignKey("clusters.id"), nullable=False)
    risk_score = Column(Float, nullable=False)
    days_to_critical_deficit = Column(Integer, nullable=False)
    rainfall_forecast_14d_mm = Column(Float, nullable=True)
    soil_water_deficit_mm = Column(Float, nullable=True)
    suggested_interventions = Column(JSON, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    resolved_at = Column(DateTime, nullable=True)
    resolution_notes = Column(Text, nullable=True)

    __table_args__ = (
        Index("idx_drought_alerts_cluster", "cluster_id"),
        Index("idx_drought_alerts_resolved", "resolved_at"),
    )


class FinancialExport(Base):
    __tablename__ = "financial_exports"

    id = Column(Integer, primary_key=True)
    cluster_id = Column(String(50), ForeignKey("clusters.id"), nullable=False)
    season = Column(String(50), nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=False)
    farmer_count = Column(Integer, nullable=False)
    status = Column(String(50), nullable=False, default="active")

    __table_args__ = (Index("idx_financial_exports_cluster", "cluster_id"),)


class CalibrationSample(Base):
    __tablename__ = "calibration_samples"

    id = Column(Integer, primary_key=True)
    cluster_id = Column(String(50), ForeignKey("clusters.id"), nullable=False)
    farm_id = Column(Integer, ForeignKey("farmers.id"), nullable=True)
    node_id = Column(String(50), ForeignKey("sensor_nodes.node_id"), nullable=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    lab_analysis_date = Column(DateTime, nullable=False)
    nitrogen_ppm = Column(Float, nullable=True)
    phosphorus_ppm = Column(Float, nullable=True)
    potassium_ppm = Column(Float, nullable=True)
    pH = Column(Float, nullable=True)
    organic_matter_pct = Column(Float, nullable=True)
    soil_texture = Column(String(50), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (Index("idx_calibration_samples_cluster", "cluster_id"),)


class HarvestRecord(Base):
    __tablename__ = "harvest_records"

    id = Column(Integer, primary_key=True)
    farm_id = Column(Integer, ForeignKey("farmers.id"), nullable=False)
    cluster_id = Column(String(50), ForeignKey("clusters.id"), nullable=False)
    crop = Column(String(50), nullable=False)
    harvest_date = Column(DateTime, nullable=False)
    season = Column(String(50), nullable=False)
    yield_kg_per_hectare = Column(Float, nullable=False)
    area_harvested_hectares = Column(Float, nullable=True)
    rainfall_during_season_mm = Column(Float, nullable=True)
    notes = Column(Text, nullable=True)
    recorded_by = Column(String(50), nullable=False, default="mobile_app")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        Index("idx_harvest_records_farm", "farm_id"),
        Index("idx_harvest_records_cluster_season", "cluster_id", "season"),
    )


class ModelVersion(Base):
    __tablename__ = "model_versions"

    id = Column(Integer, primary_key=True)
    cluster_id = Column(String(50), ForeignKey("clusters.id"), nullable=False)
    version = Column(String(50), nullable=False)
    status = Column(Enum(ModelStatus), nullable=False, default=ModelStatus.CANDIDATE)
    cross_validation_r2 = Column(Float, nullable=False)
    mean_absolute_error = Column(Float, nullable=False)
    parameters = Column(Integer, nullable=False)
    sample_count = Column(Integer, nullable=False)
    deployed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (Index("idx_model_versions_cluster", "cluster_id"),)


class Sentinel2Observation(Base):
    __tablename__ = "sentinel2_observations"

    id = Column(Integer, primary_key=True)
    cluster_id = Column(String(50), ForeignKey("clusters.id"), nullable=False)
    observation_date = Column(DateTime, nullable=False)
    b4_red_mean = Column(Float, nullable=True)
    b8_nir_mean = Column(Float, nullable=True)
    b11_swir1_mean = Column(Float, nullable=True)
    b12_swir2_mean = Column(Float, nullable=True)
    ndvi = Column(Float, nullable=True)
    cloud_cover_percent = Column(Float, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (Index("idx_sentinel2_cluster_date", "cluster_id", "observation_date"),)


class WeatherForecast(Base):
    __tablename__ = "weather_forecasts"

    id = Column(Integer, primary_key=True)
    cluster_id = Column(String(50), ForeignKey("clusters.id"), nullable=False)
    forecast_date = Column(DateTime, nullable=False)
    temperature_max_c = Column(Float, nullable=True)
    temperature_min_c = Column(Float, nullable=True)
    precipitation_mm = Column(Float, nullable=True)
    wind_speed_ms = Column(Float, nullable=True)
    relative_humidity_percent = Column(Float, nullable=True)
    source = Column(String(50), nullable=False, default="open_meteo")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (Index("idx_weather_forecasts_cluster", "cluster_id"),)


class DistrictFoodSecurityStatus(Base):
    __tablename__ = "district_food_security_status"

    id = Column(Integer, primary_key=True)
    district = Column(String(255), nullable=False, unique=True)
    ipc_phase = Column(Enum(IPCPhase), nullable=False)
    affected_population = Column(Integer, nullable=True)
    last_updated = Column(DateTime, nullable=False, default=datetime.utcnow)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (Index("idx_food_security_district", "district"),)


class NodeEvent(Base):
    __tablename__ = "node_events"

    id = Column(Integer, primary_key=True)
    cluster_id = Column(String(50), ForeignKey("clusters.id"), nullable=False)
    node_id = Column(String(50), ForeignKey("sensor_nodes.node_id"), nullable=False)
    event_type = Column(String(50), nullable=False)  # "boot", "fail", "recover"
    timestamp = Column(DateTime, nullable=False)
    battery_voltage = Column(Float, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        Index("idx_node_events_cluster", "cluster_id"),
        Index("idx_node_events_node", "node_id"),
    )
