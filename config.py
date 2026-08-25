"""
Agentic Soil Digital Twin - Configuration
Centralized configuration for database, services, and system parameters
"""

import os
from datetime import timedelta
from enum import Enum

# ============================================================================
# ENVIRONMENT VARIABLES
# ============================================================================

DEBUG = os.getenv("DEBUG", "false").lower() == "true"
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")

# Database
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://asdt:asdt-password@localhost:5432/asdt_db").strip()
DATABASE_ECHO = DEBUG

# Redis
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
REDIS_CACHE_TTL = int(os.getenv("REDIS_CACHE_TTL", "3600"))

# JWT & Security
# .strip() because a value pasted into a hosting dashboard often carries a
# trailing newline. HS256 treats that as a different key, and every token is
# then rejected with a bare "Invalid token" that looks like a signing bug.
SECRET_KEY = os.getenv("SECRET_KEY", "your-secret-key-change-in-production").strip()
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = int(os.getenv("JWT_EXPIRATION_HOURS", "24"))
ACCESS_TOKEN_EXPIRE_MINUTES = JWT_EXPIRATION_HOURS * 60

# MQTT
MQTT_BROKER = os.getenv("MQTT_BROKER", "localhost")
MQTT_PORT = int(os.getenv("MQTT_PORT", "8883"))
MQTT_USERNAME = os.getenv("MQTT_USERNAME", "asdt")
MQTT_PASSWORD = os.getenv("MQTT_PASSWORD", "mqtt_password")
MQTT_TLS_ENABLED = os.getenv("MQTT_TLS_ENABLED", "true").lower() == "true"
MQTT_USSD_TIMEOUT_SECONDS = int(os.getenv("MQTT_USSD_TIMEOUT_SECONDS", "8"))

# Celery
CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", REDIS_URL)
CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", REDIS_URL)

# Notifications
AFRICAS_TALKING_API_KEY = os.getenv("AFRICAS_TALKING_API_KEY", "")
AFRICAS_TALKING_USERNAME = os.getenv("AFRICAS_TALKING_USERNAME", "")
SMS_RATE_LIMIT_PER_FARMER_PER_DAY = int(os.getenv("SMS_RATE_LIMIT_PER_FARMER_PER_DAY", "3"))

# Consent
CONSENT_SECRET_KEY = os.getenv("CONSENT_SECRET_KEY", "consent-secret-key-change-in-production")

# Tier Configuration
TIER_1_FULL = "TIER_1_FULL"
TIER_2_GPRS_ONLY = "TIER_2_GPRS_ONLY"
TIER_3_LOCAL_WIFI = "TIER_3_LOCAL_WIFI"
TIER_4_FULLY_OFFLINE = "TIER_4_FULLY_OFFLINE"

# Sensor Configuration
SENSOR_READING_TTL_HOURS = int(os.getenv("SENSOR_READING_TTL_HOURS", "72"))
SENSOR_FRESHNESS_MAX_HOURS = int(os.getenv("SENSOR_FRESHNESS_MAX_HOURS", "72"))
SATELLITE_FRESHNESS_OPTIMAL_HOURS = int(os.getenv("SATELLITE_FRESHNESS_OPTIMAL_HOURS", "14"))
SATELLITE_FRESHNESS_ACCEPTABLE_HOURS = int(os.getenv("SATELLITE_FRESHNESS_ACCEPTABLE_HOURS", "30"))

# Open-Meteo API
OPENMETEO_API_URL = "https://api.open-meteo.com/v1/forecast"
WEATHER_FORECAST_CACHE_AGE_HOURS = 72
WEATHER_FORECAST_CACHE_MAX_STALE_HOURS = 96

# Sentinel-2
COPERNICUS_API_URL = "https://catalogue.dataspace.copernicus.eu/api/CSC/explore/full"
COPERNICUS_AUTH_URL = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
COPERNICUS_CLIENT_ID = os.getenv("COPERNICUS_CLIENT_ID", "")
COPERNICUS_CLIENT_SECRET = os.getenv("COPERNICUS_CLIENT_SECRET", "")
SATELLITE_CLOUD_COVER_THRESHOLD = 20  # percent
SATELLITE_ACQUISITION_WINDOW_DAYS = 30

# File Storage
UPLOAD_DIR = os.getenv("UPLOAD_DIR", "/tmp/asdt_uploads")
MODEL_DIR = os.getenv("MODEL_DIR", "/tmp/asdt_models")
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(MODEL_DIR, exist_ok=True)

# ============================================================================
# SYSTEM CONSTANTS
# ============================================================================

# Sensor readings and validation ranges
SENSOR_MOISTURE_MIN = 0.0
SENSOR_MOISTURE_MAX = 100.0
SENSOR_NITROGEN_MIN = 0
SENSOR_NITROGEN_MAX = 500
SENSOR_PHOSPHORUS_MIN = 0
SENSOR_PHOSPHORUS_MAX = 200
SENSOR_POTASSIUM_MIN = 0
SENSOR_POTASSIUM_MAX = 600
SENSOR_pH_MIN = 3.5
SENSOR_pH_MAX = 9.0
SENSOR_TEMPERATURE_MIN = -10.0
SENSOR_TEMPERATURE_MAX = 60.0

# GP Model Configuration
GP_MATERN_NU = 1.5
GP_N_RESTARTS_OPTIMIZER = 5
GP_ROLLING_WINDOW_SIZE = 500
CV_FOLDS = 5
MODEL_MAE_REJECTION_THRESHOLD = 0.15  # 15% tolerance

# Confidence Scoring Components
SENSOR_FRESHNESS_MAX_HOURS = 72
SATELLITE_FRESHNESS_OPTIMAL_HOURS = 14 * 24
SATELLITE_FRESHNESS_ACCEPTABLE_HOURS = 30 * 24

# Drought Alert Configuration
DROUGHT_ALERT_ESCALATION_14_DAYS = "weekly"      # Check every 7 days
DROUGHT_ALERT_ESCALATION_7_DAYS = "daily"        # Check every 24 hours
DROUGHT_ALERT_ESCALATION_3_DAYS = "six_hourly"   # Check every 6 hours
DROUGHT_ALERT_DEDUP_WINDOW_HOURS = 48
DROUGHT_ALERT_CRITICAL_WINDOW_DAYS = 3

# Compliance & Engagement
COMPLIANCE_CHECK_WINDOW_DAYS = 14
COMPLIANCE_POSITIVE_WEIGHT = 0.9  # For agent reliability scoring

# Soil Health Thresholds (mg/kg for NPK, % for moisture and carbon)
NPK_OPTIMAL_RANGES = {
    "nitrogen": {"min": 120, "max": 240, "optimal": 180},
    "phosphorus": {"min": 15, "max": 40, "optimal": 25},
    "potassium": {"min": 150, "max": 300, "optimal": 200},
    "moisture": {"min": 20, "max": 30, "optimal": 25},
    "organicCarbon": {"min": 2.0, "max": 6.0, "optimal": 4.0},
}

EROSION_PROXY_OC_RATIO = 0.5  # Organic carbon degradation proxy

# ============================================================================
# CROP CONFIGURATION
# ============================================================================

class CropType(str, Enum):
    MAIZE = "maize"
    BEANS = "beans"
    SORGHUM = "sorghum"
    MILLET = "millet"
    CASSAVA = "cassava"


SUPPORTED_CROPS = [
    CropType.MAIZE,
    CropType.BEANS,
    CropType.SORGHUM,
    CropType.MILLET,
    CropType.CASSAVA,
]

# Crop Calendar: Days from planting to each growth stage
CROP_CALENDAR = {
    CropType.MAIZE: {
        "guinea_savanna": {  # Hot, dry savanna
            "germination": (0, 7),
            "vegetative": (8, 40),
            "flowering": (41, 60),
            "grain_fill": (61, 90),
            "maturity": (91, 120),
        },
        "guinea_savanna_transition": {
            "germination": (0, 7),
            "vegetative": (8, 45),
            "flowering": (46, 70),
            "grain_fill": (71, 100),
            "maturity": (101, 130),
        },
        "soudano_sahelian": {  # Hot, transitional
            "germination": (0, 7),
            "vegetative": (8, 45),
            "flowering": (46, 70),
            "grain_fill": (71, 100),
            "maturity": (101, 135),
        },
    },
    CropType.BEANS: {
        "guinea_savanna": {
            "germination": (0, 5),
            "vegetative": (6, 25),
            "flowering": (26, 40),
            "grain_fill": (41, 60),
            "maturity": (61, 80),
        },
        "guinea_savanna_transition": {
            "germination": (0, 5),
            "vegetative": (6, 30),
            "flowering": (31, 45),
            "grain_fill": (46, 65),
            "maturity": (66, 90),
        },
        "soudano_sahelian": {
            "germination": (0, 5),
            "vegetative": (6, 30),
            "flowering": (31, 45),
            "grain_fill": (46, 65),
            "maturity": (66, 95),
        },
    },
    CropType.SORGHUM: {
        "guinea_savanna": {
            "germination": (0, 7),
            "vegetative": (8, 45),
            "flowering": (46, 65),
            "grain_fill": (66, 95),
            "maturity": (96, 130),
        },
        "guinea_savanna_transition": {
            "germination": (0, 7),
            "vegetative": (8, 50),
            "flowering": (51, 75),
            "grain_fill": (76, 110),
            "maturity": (111, 150),
        },
        "soudano_sahelian": {
            "germination": (0, 7),
            "vegetative": (8, 50),
            "flowering": (51, 75),
            "grain_fill": (76, 110),
            "maturity": (111, 150),
        },
    },
    CropType.MILLET: {
        "guinea_savanna": {
            "germination": (0, 7),
            "vegetative": (8, 40),
            "flowering": (41, 60),
            "grain_fill": (61, 85),
            "maturity": (86, 110),
        },
        "guinea_savanna_transition": {
            "germination": (0, 7),
            "vegetative": (8, 45),
            "flowering": (46, 70),
            "grain_fill": (71, 100),
            "maturity": (101, 130),
        },
        "soudano_sahelian": {
            "germination": (0, 7),
            "vegetative": (8, 50),
            "flowering": (51, 75),
            "grain_fill": (76, 105),
            "maturity": (106, 135),
        },
    },
    CropType.CASSAVA: {
        "guinea_savanna": {
            "germination": (0, 14),
            "vegetative": (15, 90),
            "flowering": (91, 180),
            "grain_fill": (181, 270),
            "maturity": (271, 360),
        },
        "guinea_savanna_transition": {
            "germination": (0, 14),
            "vegetative": (15, 100),
            "flowering": (101, 200),
            "grain_fill": (201, 300),
            "maturity": (301, 400),
        },
        "soudano_sahelian": {
            "germination": (0, 14),
            "vegetative": (15, 100),
            "flowering": (101, 200),
            "grain_fill": (201, 300),
            "maturity": (301, 400),
        },
    },
}

# Growth stage day ranges by crop
GROWTH_STAGE_DAYS = {
    "MAIZE": {
        "germination": (0, 7),
        "vegetative": (8, 50),
        "flowering": (51, 75),
        "grain_fill": (76, 105),
        "maturity": (106, 150),
    },
    "BEANS": {
        "germination": (0, 5),
        "vegetative": (6, 30),
        "flowering": (31, 50),
        "grain_fill": (51, 70),
        "maturity": (71, 90),
    },
    "CASSAVA": {
        "germination": (0, 10),
        "vegetative": (11, 90),
        "flowering": (91, 150),
        "grain_fill": (151, 240),
        "maturity": (241, 360),
    },
}

# Minimum rainfall requirements by crop and growth stage (mm for 14 days)
RAINFALL_REQUIREMENTS_14_DAYS = {
    CropType.MAIZE: {
        "germination": 30,
        "vegetative": 50,
        "flowering": 60,
        "grain_fill": 40,
        "maturity": 20,
    },
    CropType.BEANS: {
        "germination": 25,
        "vegetative": 45,
        "flowering": 55,
        "grain_fill": 35,
        "maturity": 15,
    },
    CropType.SORGHUM: {
        "germination": 25,
        "vegetative": 40,
        "flowering": 45,
        "grain_fill": 35,
        "maturity": 20,
    },
    CropType.MILLET: {
        "germination": 20,
        "vegetative": 35,
        "flowering": 40,
        "grain_fill": 30,
        "maturity": 15,
    },
    CropType.CASSAVA: {
        "germination": 30,
        "vegetative": 60,
        "flowering": 70,
        "grain_fill": 60,
        "maturity": 40,
    },
}

# ============================================================================
# LANGUAGE CONFIGURATION
# ============================================================================

class LanguageCode(str, Enum):
    ENGLISH = "en"
    SWAHILI = "sw"
    HAUSA = "ha"
    AMHARIC = "am"
    FRENCH = "fr"


SUPPORTED_LANGUAGES = [
    LanguageCode.ENGLISH,
    LanguageCode.SWAHILI,
    LanguageCode.HAUSA,
    LanguageCode.AMHARIC,
    LanguageCode.FRENCH,
]

LANGUAGE_NAMES = {
    "en": "English",
    "sw": "Swahili",
    "ha": "Hausa",
    "am": "Amharic",
    "fr": "Français",
}

# Current consent text version (for tracking changes)
CONSENT_TEXT_VERSION = "1.0"

# ============================================================================
# AGRO-ECOLOGICAL ZONES
# ============================================================================

class AgroEcologicalZone(str, Enum):
    SOUDANO_SAHELIAN = "soudano_sahelian"
    GUINEA_SAVANNA_TRANSITION = "guinea_savanna_transition"
    GUINEA_SAVANNA = "guinea_savanna"


SUPPORTED_ZONES = [
    AgroEcologicalZone.SOUDANO_SAHELIAN,
    AgroEcologicalZone.GUINEA_SAVANNA_TRANSITION,
    AgroEcologicalZone.GUINEA_SAVANNA,
]

AGRO_ECOLOGICAL_ZONES = {
    "LVZ": {
        "name": "Low Value Zone",
        "rainfall_mm": (600, 900),
        "altitude_m": (500, 1500),
        "suitable_crops": ["maize", "sorghum", "millet"]
    },
    "HVZ": {
        "name": "High Value Zone",
        "rainfall_mm": (1200, 2000),
        "altitude_m": (1500, 2500),
        "suitable_crops": ["maize", "beans", "wheat"]
    },
    "MVZ": {
        "name": "Medium Value Zone",
        "rainfall_mm": (900, 1200),
        "altitude_m": (1000, 1800),
        "suitable_crops": ["maize", "cassava", "groundnuts"]
    }
}

# ============================================================================
# UNIT CONVERSION
# ============================================================================

# Conversion factors from kg/hectare to local units
UNIT_CONVERSIONS = {
    "Nigeria": {  # bags per plot (0.25 hectares, 50kg per bag)
        "factor": 1 / (50 * 4),  # kg/ha -> bags/plot
        "unit": "bags/plot",
        "denominator": 50,  # kg per bag
        "area": 0.25,  # hectares per plot
    },
    "Kenya": {  # kg per acre
        "factor": 1 / 2.471,  # kg/ha -> kg/acre
        "unit": "kg/acre",
    },
    "Ethiopia": {  # quintal per timad (0.25 hectares, 100kg per quintal)
        "factor": 1 / (100 * 4),  # kg/ha -> quintal/timad
        "unit": "quintal/timad",
        "denominator": 100,
        "area": 0.25,
    },
    "Sahel": {  # kg per hectare
        "factor": 1.0,
        "unit": "kg/ha",
    },
}

# ============================================================================
# FOOD SECURITY IPC PHASE THRESHOLDS
# ============================================================================

IPC_PHASE_THRESHOLDS = {
    "IPC_1_STABLE": 0.7,
    "IPC_2_STRESSED": 0.5,
    "IPC_3_CRISIS": 0.3,
    "IPC_4_EMERGENCY": 0.15,
    # IPC_5_CATASTROPHE: below 0.15
}

# Weights for district food security computation
IPC_COMPUTATION_WEIGHTS = {
    "soil_drought_resilience_score": 0.3,
    "weighted_drought_score": 0.5,
    "weighted_soil_health_score": 0.2,
}

# ============================================================================
# API DOCUMENTATION
# ============================================================================

API_TITLE = "Agentic Soil Digital Twin API"
API_DESCRIPTION = "Multi-agent soil intelligence platform for Sub-Saharan Africa"
API_VERSION = "1.0.0"

# ============================================================================
# LOGGING
# ============================================================================

LOGGING_LEVEL = "DEBUG" if DEBUG else "INFO"
LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
