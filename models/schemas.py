"""
Agentic Soil Digital Twin - Pydantic Schemas
Request and response data models for API validation and documentation
"""

from pydantic import BaseModel, Field, validator, root_validator
from typing import Optional, List, Dict, Any
from datetime import datetime, date
from enum import Enum
import re

from config import (
    SUPPORTED_CROPS,
    SUPPORTED_LANGUAGES,
    LanguageCode,
    CropType,
    SUPPORTED_ZONES,
    CONSENT_TEXT_VERSION,
)

# ============================================================================
# ENUMS
# ============================================================================


class DeliveryChannel(str, Enum):
    USSD = "USSD"
    SMS = "SMS"
    APP = "APP"
    EMAIL = "EMAIL"


class GrowthStage(str, Enum):
    PRE_PLANTING = "pre_planting"
    GERMINATION = "germination"
    VEGETATIVE = "vegetative"
    FLOWERING = "flowering"
    GRAIN_FILL = "grain_fill"
    MATURITY = "maturity"


class ModelStatus(str, Enum):
    ACTIVE = "active"
    CANDIDATE = "candidate"
    ROLLED_BACK = "rolled_back"


class ConsentEventType(str, Enum):
    GRANTED = "granted"
    WITHDRAWN = "withdrawn"


class UserRole(str, Enum):
    EXTENSION_WORKER = "extension_worker"
    DISTRICT_OFFICER = "district_officer"
    FINANCIAL_INSTITUTION = "financial_institution"
    SYSTEM_ADMIN = "system_admin"


class IPCPhase(str, Enum):
    IPC_1_STABLE = "IPC_1_STABLE"
    IPC_2_STRESSED = "IPC_2_STRESSED"
    IPC_3_CRISIS = "IPC_3_CRISIS"
    IPC_4_EMERGENCY = "IPC_4_EMERGENCY"
    IPC_5_CATASTROPHE = "IPC_5_CATASTROPHE"


# ============================================================================
# BASE SCHEMAS
# ============================================================================


class BaseSchema(BaseModel):
    """Base schema with common configuration"""

    class Config:
        from_attributes = True
        use_enum_values = True


# ============================================================================
# AUTH SCHEMAS
# ============================================================================


class LoginRequest(BaseSchema):
    """Login request"""

    phone_number: str = Field(..., description="Phone number in E.164 format")
    pin: str = Field(..., description="PIN code")


class TokenResponse(BaseSchema):
    """Token response"""

    access_token: str = Field(..., description="JWT access token")
    token_type: str = Field(default="bearer", description="Token type")
    expires_in: int = Field(..., description="Token expiration in seconds")


class DeviceKeyRequest(BaseSchema):
    """Device key authentication request"""

    device_id: str = Field(..., description="Device identifier")
    device_key: str = Field(..., description="Device API key")


# ============================================================================
# USER SCHEMAS
# ============================================================================


class UserCreate(BaseSchema):
    """User creation request"""

    phone_number: str = Field(..., description="Phone number in E.164 format")
    pin_hash: str = Field(..., description="Hashed PIN (SHA-256)")
    role: UserRole

    @validator("phone_number")
    def validate_phone(cls, v):
        # E.164 format: +1-15551234567
        if not re.match(r"^\+?[1-9]\d{1,14}$", v.replace("-", "").replace(" ", "")):
            raise ValueError("Phone number must be in E.164 format")
        return v


class UserResponse(BaseSchema):
    """User response"""

    userID: str
    phoneNumber: str
    role: UserRole
    isActive: bool
    createdAt: datetime


class User(BaseSchema):
    """User model (alias for UserResponse)"""

    userID: str
    phoneNumber: str
    role: str
    isActive: bool
    createdAt: datetime


# ============================================================================
# FARMER SCHEMAS
# ============================================================================


class FarmerRegistrationRequest(BaseSchema):
    """Farmer registration request"""

    phoneNumber: str = Field(..., description="Farmer phone number in E.164 format")
    cropType: str = Field(..., description="Primary crop type")
    secondaryCropType: Optional[str] = Field(None, description="Secondary crop (optional)")
    farmSizeHectares: float = Field(..., gt=0, description="Farm size in hectares")
    plantingDate: Optional[date] = Field(None, description="Date of planting")
    preferredLanguage: str = Field(default="en", description="Language code")
    preferredChannel: DeliveryChannel = Field(default="USSD", description="Delivery channel")

    @validator("phoneNumber")
    def validate_phone(cls, v):
        if not re.match(r"^\+?[1-9]\d{1,14}$", v.replace("-", "").replace(" ", "")):
            raise ValueError("Phone number must be in E.164 format")
        return v

    @validator("cropType")
    def validate_crop(cls, v):
        if v not in [c.value for c in CropType]:
            raise ValueError(f"Unsupported crop type: {v}")
        return v

    @validator("preferredLanguage")
    def validate_language(cls, v):
        if v not in [l.value for l in LanguageCode]:
            raise ValueError(f"Unsupported language: {v}")
        return v


class FarmerProfileUpdate(BaseSchema):
    """Farmer profile update request"""

    cropType: Optional[str] = None
    secondaryCropType: Optional[str] = None
    farmSizeHectares: Optional[float] = Field(None, gt=0)
    preferredLanguage: Optional[str] = None

    @validator("cropType")
    def validate_crop(cls, v):
        if v is not None and v not in [c.value for c in CropType]:
            raise ValueError(f"Unsupported crop type: {v}")
        return v


class FarmerUpdateRequest(BaseSchema):
    """Farmer update request (alias for FarmerProfileUpdate)"""

    cropType: Optional[str] = None
    secondaryCropType: Optional[str] = None
    farmSizeHectares: Optional[float] = Field(None, gt=0)
    preferredLanguage: Optional[str] = None


class PlantingDateUpdate(BaseSchema):
    """Planting date update request"""

    plantingDate: date = Field(..., description="Date of planting")


class GrowthStageUpdate(BaseSchema):
    """Growth stage manual override request"""

    growthStage: GrowthStage


# Aliases for compatibility
class GrowthStageOverride(GrowthStageUpdate):
    """Growth stage override (alias for GrowthStageUpdate)"""
    pass


class FarmerResponse(BaseSchema):
    """Complete farmer profile"""

    farmID: str
    clusterID: str
    cropType: str
    secondaryCropType: Optional[str]
    farmSizeHectares: float
    plantingDate: Optional[date]
    growthStage: Optional[GrowthStage]
    preferredLanguage: str
    preferredChannel: DeliveryChannel
    phoneNumber: str
    consentFinancialDataSharing: bool
    consentResearchDataSharing: bool
    isActive: bool
    daysSincePlanting: Optional[int]
    registrationTimestamp: datetime


class FarmerProfile(BaseSchema):
    """Farmer profile"""

    farmer_id: int = Field(..., alias="farmID")
    phone_number: str = Field(..., alias="phoneNumber")
    farmer_name: str
    language: str = Field(..., alias="preferredLanguage")
    cluster_id: str
    primary_crop: str = Field(..., alias="cropType")
    secondary_crop: Optional[str] = Field(default=None, alias="secondaryCropType")
    farm_size_hectares: float = Field(..., alias="farmSizeHectares")
    agro_ecological_zone: str
    latitude: float
    longitude: float
    growth_stage: Optional[str] = None
    days_in_stage: Optional[int] = None
    consent_data_collection: bool
    consent_financial_export: bool
    created_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True
        populate_by_name = True


class FarmerListResponse(BaseSchema):
    """Farmer list item"""

    farmID: str
    phoneNumber: str
    cropType: str
    secondaryCropType: Optional[str]
    farmSizeHectares: float
    growthStage: Optional[GrowthStage]
    daysSincePlanting: Optional[int]
    consentFinancialDataSharing: bool
    lastRecommendationTimestamp: Optional[datetime]


# ============================================================================
# CALIBRATION SCHEMAS
# ============================================================================


class CalibrationSampleRequest(BaseSchema):
    """Calibration sample submission"""

    nodeID: str = Field(..., description="Sensor node ID")
    farmID: str = Field(..., description="Farm ID")
    collectionTimestamp: datetime = Field(..., description="Sample collection time")
    labNitrogenMgKg: Optional[float] = Field(None, ge=0, description="Lab nitrogen result")
    labPhosphorusMgKg: Optional[float] = Field(None, ge=0, description="Lab phosphorus result")
    labPotassiumMgKg: Optional[float] = Field(None, ge=0, description="Lab potassium result")
    labPH: Optional[float] = Field(None, ge=3.5, le=9.0, description="Lab pH result")
    labOrganicCarbonPercent: Optional[float] = Field(None, ge=0, description="Lab organic carbon")
    labMoisturePercent: Optional[float] = Field(None, ge=0, le=100, description="Lab moisture")
    labName: str = Field(..., description="Laboratory name")

    @validator("labNitrogenMgKg", "labPhosphorusMgKg", "labPotassiumMgKg",
               "labPH", "labOrganicCarbonPercent", "labMoisturePercent",
               pre=True, always=True)
    def at_least_two_parameters(cls, v, values):
        # This is a root validator, implementing per-field
        non_null_params = sum([
            values.get("labNitrogenMgKg") is not None,
            values.get("labPhosphorusMgKg") is not None,
            values.get("labPotassiumMgKg") is not None,
            values.get("labPH") is not None,
            values.get("labOrganicCarbonPercent") is not None,
            values.get("labMoisturePercent") is not None,
        ])
        if non_null_params < 2:
            raise ValueError("At least 2 lab parameters must be provided")
        return v

    class Config:
        from_attributes = True


class CalibrationSampleResponse(BaseSchema):
    """Calibration sample response"""

    sampleID: str
    nodeID: str
    farmID: str
    collectionTimestamp: datetime
    labName: str
    createdAt: datetime


class PHCalibrationCommand(BaseSchema):
    """pH calibration command for LoRa"""

    nodeID: str
    point1_pH: float
    point1_ADC: int
    point2_pH: float
    point2_ADC: int


# ============================================================================
# HARVEST SCHEMAS
# ============================================================================


class HarvestRecordRequest(BaseSchema):
    """Harvest record submission"""

    farmID: str = Field(..., description="Farm ID")
    season: str = Field(..., description="Season (e.g., 'season_2024_a')")
    cropType: str = Field(..., description="Crop type harvested")
    harvestDate: date = Field(..., description="Date of harvest")
    yieldKg: float = Field(..., gt=0, description="Total yield in kg")
    inputCostLocalCurrency: Optional[float] = Field(None, ge=0, description="Input cost")
    qualityNotes: Optional[str] = None

    @validator("yieldKg")
    def validate_yield(cls, v):
        if v <= 0:
            raise ValueError("Yield must be positive")
        return v


class HarvestRecordResponse(BaseSchema):
    """Harvest record response"""

    harvestID: str
    farmID: str
    season: str
    cropType: str
    harvestDate: date
    yieldKg: float
    yieldKgPerHectare: float
    inputCostLocalCurrency: Optional[float]
    createdAt: datetime


class HarvestClusterStats(BaseSchema):
    """Cluster harvest statistics"""

    season: str
    cropType: str
    recordCount: int
    meanYieldKgPerHectare: float
    stdDevYieldKgPerHectare: float
    inputCostToYieldRatio: Optional[float]


# ============================================================================
# CONSENT SCHEMAS
# ============================================================================


class ConsentUpdateRequest(BaseSchema):
    """Consent update request"""

    consentFinancialDataSharing: bool
    consentResearchDataSharing: bool
    languageCode: str = Field(..., description="Language code for consent presentation")

    @validator("languageCode")
    def validate_language(cls, v):
        if v not in [l.value for l in LanguageCode]:
            raise ValueError(f"Unsupported language: {v}")
        return v


class ConsentTextResponse(BaseSchema):
    """Consent text response"""

    languageCode: str
    textVersion: str
    financialDataText: str
    researchDataText: str
    acceptanceText: str


class ConsentStatusResponse(BaseSchema):
    """Consent status for a farmer"""

    farmID: str
    consentFinancialDataSharing: bool
    consentResearchDataSharing: bool
    consentLastUpdatedTimestamp: Optional[datetime]
    lastConsentLanguage: str
    canWithdraw: bool = True


# ============================================================================
# SOIL ESTIMATION SCHEMAS
# ============================================================================


class SensorReadingRequest(BaseSchema):
    """Sensor reading submission"""

    nodeID: str
    timestamp: datetime
    moisture: Optional[float]
    nitrogen: Optional[int]
    phosphorus: Optional[int]
    potassium: Optional[int]
    pH: Optional[float]
    temperature: Optional[float]
    batteryVoltage: Optional[float]


class SensorReadingInput(BaseSchema):
    """Sensor reading input"""

    sensorID: str = Field(..., description="Sensor device ID")
    readingTimestamp: datetime = Field(..., description="Reading timestamp")
    soilMoisture: Optional[float] = Field(None, ge=0, le=100)
    nitrogenPPM: Optional[float] = Field(None, ge=0)
    phosphorusPPM: Optional[float] = Field(None, ge=0)
    potassiumPPM: Optional[float] = Field(None, ge=0)
    soilpH: Optional[float] = Field(None, ge=0, le=14)
    soilTemperature: Optional[float] = Field(None)
    organicMatter: Optional[float] = Field(None, ge=0)
    batteryLevel: Optional[int] = Field(None, ge=0, le=100)


class SoilStateEstimate(BaseSchema):
    """Soil state estimate"""

    estimateID: str
    clusterID: str
    timestamp: datetime
    moisture: Optional[float]
    moistureStdDev: Optional[float]
    nitrogen: Optional[float]
    nitrogenStdDev: Optional[float]
    phosphorus: Optional[float]
    phosphorusStdDev: Optional[float]
    potassium: Optional[float]
    potassiumStdDev: Optional[float]
    pH: Optional[float]
    pHStdDev: Optional[float]
    organicCarbonPercent: Optional[float]
    confidenceScore: float
    sensorFreshness: Optional[float]
    satelliteAvailability: Optional[float]
    modelCalibrationQuality: Optional[float]


# ============================================================================
# RECOMMENDATION SCHEMAS
# ============================================================================


class RecommendationResponse(BaseSchema):
    """Recommendation response"""

    recommendationID: str
    farmID: str
    timestamp: datetime
    recommendationType: str
    recommendationText: str
    languageCode: str
    growthStageAtTime: Optional[GrowthStage]
    priority: int
    complianceAcknowledged: bool


# ============================================================================
# DROUGHT ALERT SCHEMAS
# ============================================================================


class DroughtAlertResponse(BaseSchema):
    """Drought alert response"""

    alertID: str
    farmID: str
    timestamp: datetime
    severity: str
    predictedCriticalDeficitDate: Optional[date]
    deficitMagnitude: Optional[float]
    interventionRecommended: Optional[str]
    isActive: bool


# ============================================================================
# FINANCIAL EXPORT SCHEMAS
# ============================================================================


class FinancialExportRequest(BaseSchema):
    """Financial export request"""

    clusterID: str = Field(..., description="Cluster ID for aggregation")
    exportFormat: str = Field(default="CSV", description="Export format")


class FinancialExportResponse(BaseSchema):
    """Financial export response"""

    exportID: str
    farmID: str
    clusterID: str
    yieldKgPerHectare: Optional[float]
    inputCostPerHectare: Optional[float]
    inputCostToYieldRatio: Optional[float]
    estimatedMarketValue: Optional[float]
    consentVerified: bool


# ============================================================================
# MODEL VERSIONING SCHEMAS
# ============================================================================


class ModelVersionRequest(BaseSchema):
    """Model version registration"""

    clusterID: str
    parameter: str
    versionNumber: int
    trainingDatapoints: int
    crossValidationR2: float
    validationMAE: float


class ModelVersionResponse(BaseSchema):
    """Model version response"""

    versionID: str
    clusterID: str
    parameter: str
    versionNumber: int
    crossValidationR2: float
    validationMAE: float
    status: ModelStatus
    deployedTimestamp: Optional[datetime]
    accepted: Optional[bool]

    @property
    def accepted_computed(self) -> bool:
        """Computed field for acceptance status"""
        return self.status == ModelStatus.ACTIVE


# ============================================================================
# SYNC SCHEMAS (Coordinator ↔ Backend)
# ============================================================================


class SyncSensorReading(BaseSchema):
    """Sensor reading in sync upload"""

    nodeID: str
    timestamp: datetime
    moisture: Optional[float]
    nitrogen: Optional[int]
    phosphorus: Optional[int]
    potassium: Optional[int]
    pH: Optional[float]
    temperature: Optional[float]
    batteryVoltage: Optional[float]


class SyncComplianceEvent(BaseSchema):
    """Compliance event in sync"""

    farmID: str
    timestamp: datetime
    notes: str


class SyncNodeRegistration(BaseSchema):
    """New node registration in sync"""

    nodeID: str
    macAddress: str
    firmwareVersion: str


class SyncNodeOffline(BaseSchema):
    """Node offline report in sync"""

    nodeID: str
    consecutiveMissedCycles: int


class SyncUpload(BaseSchema):
    """Sync upload request from coordinator"""

    coordinatorDeviceID: str
    clusterID: str
    sensorReadings: Optional[List[SyncSensorReading]] = []
    complianceEvents: Optional[List[SyncComplianceEvent]] = []
    newNodeRegistrations: Optional[List[SyncNodeRegistration]] = []
    nodeOfflineEvents: Optional[List[SyncNodeOffline]] = []

    @validator("sensorReadings")
    def limit_readings(cls, v):
        if len(v) > 500:
            raise ValueError("Maximum 500 sensor readings per batch")
        return v


class SyncResponse(BaseSchema):
    """Sync upload response"""

    accepted_reading_count: int
    rejected_reading_count: int
    rejection_reasons: List[str]
    compliance_events_recorded: int
    new_nodes_registered: int


class SyncDownload(BaseSchema):
    """Sync download response to coordinator"""

    soilStateEstimates: List[SoilStateEstimate]
    recommendations: List[RecommendationResponse]
    droughtAlerts: List[DroughtAlertResponse]
    linearRegressionCoefficients: Optional[Dict[str, Any]]
    marketPrices: Optional[Dict[str, float]]
    timestamp: datetime


# ============================================================================
# FOOD SECURITY SCHEMAS
# ============================================================================


class DistrictFoodSecurityStatus(BaseSchema):
    """District food security status"""

    statusID: str
    districtID: str
    computedTimestamp: datetime
    ipcPhase: IPCPhase
    weightedDroughtScore: float
    weightedSoilHealthScore: float
    soilDroughtResilienceScore: Optional[float]
    activeDroughtAlertCount: int
    clusterCount: int
