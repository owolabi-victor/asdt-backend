-- Agentic Soil Digital Twin - Database Schema
-- PostgreSQL 14+ with PostGIS extension
-- Migration: 001_initial_schema.sql

-- Enable UUID extension
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ============================================================================
-- ENUM TYPES
-- ============================================================================

CREATE TYPE user_role AS ENUM (
  'extension_worker',
  'district_officer',
  'financial_institution',
  'system_admin'
);

CREATE TYPE delivery_channel AS ENUM (
  'USSD',
  'SMS',
  'APP',
  'EMAIL'
);

CREATE TYPE sync_status AS ENUM (
  'pending',
  'synced',
  'failed'
);

CREATE TYPE export_format AS ENUM (
  'CSV',
  'JSON',
  'EXCEL'
);

CREATE TYPE soil_health_trend AS ENUM (
  'improving',
  'stable',
  'declining'
);

CREATE TYPE connectivity_status AS ENUM (
  'TIER_1_FULL',
  'TIER_2_GPRS_ONLY',
  'TIER_3_LOCAL_WIFI',
  'TIER_4_FULLY_OFFLINE'
);

CREATE TYPE ipc_phase AS ENUM (
  'IPC_1_STABLE',
  'IPC_2_STRESSED',
  'IPC_3_CRISIS',
  'IPC_4_EMERGENCY',
  'IPC_5_CATASTROPHE'
);

CREATE TYPE model_status AS ENUM (
  'active',
  'candidate',
  'rolled_back'
);

CREATE TYPE consent_event_type AS ENUM (
  'granted',
  'withdrawn'
);

CREATE TYPE growth_stage AS ENUM (
  'pre_planting',
  'germination',
  'vegetative',
  'flowering',
  'grain_fill',
  'maturity'
);

-- ============================================================================
-- TIMESTAMP UPDATE TRIGGER FUNCTION
-- ============================================================================

CREATE OR REPLACE FUNCTION update_updated_at()
RETURNS TRIGGER AS $$
BEGIN
  NEW."updatedAt" = NOW();
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ============================================================================
-- TABLES
-- ============================================================================

-- Users Table
CREATE TABLE users (
  "userID" UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  "phoneNumber" VARCHAR(20) UNIQUE NOT NULL,
  "pinHash" VARCHAR(60) NOT NULL,
  "role" user_role NOT NULL,
  "assignedClusterIDs" UUID[] DEFAULT ARRAY[]::UUID[],
  "isActive" BOOLEAN DEFAULT true,
  "createdAt" TIMESTAMPTZ DEFAULT NOW(),
  "updatedAt" TIMESTAMPTZ DEFAULT NOW()
);

CREATE TRIGGER users_update_timestamp BEFORE UPDATE ON users
FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE INDEX idx_users_role ON users("role");
CREATE INDEX idx_users_active ON users("isActive");

-- Clusters Table
CREATE TABLE clusters (
  "clusterID" UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  "districtID" UUID NOT NULL,
  "clusterName" VARCHAR(100) NOT NULL,
  "latitudeDecimal" DECIMAL(9,6) NOT NULL,
  "longitudeDecimal" DECIMAL(9,6) NOT NULL,
  "agroEcologicalZone" VARCHAR(50) NOT NULL,
  "coordinatorDeviceID" VARCHAR(50) UNIQUE,
  "coordinatorAPIKeyHash" VARCHAR(64),
  "lastSyncTimestamp" TIMESTAMPTZ,
  "linearRegressionCoefficients" JSONB,
  "soilDroughtResilienceScore" DECIMAL(4,3),
  "createdAt" TIMESTAMPTZ DEFAULT NOW(),
  "updatedAt" TIMESTAMPTZ DEFAULT NOW()
);

CREATE TRIGGER clusters_update_timestamp BEFORE UPDATE ON clusters
FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE INDEX idx_clusters_district ON clusters("districtID");
CREATE INDEX idx_clusters_zone ON clusters("agroEcologicalZone");
CREATE INDEX idx_clusters_device ON clusters("coordinatorDeviceID");

-- Farmers Table
CREATE TABLE farmers (
  "farmID" UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  "farmerID" UUID REFERENCES users("userID"),
  "clusterID" UUID REFERENCES clusters("clusterID") NOT NULL,
  "cropType" VARCHAR(50) NOT NULL,
  "secondaryCropType" VARCHAR(50),
  "farmSizeHectares" DECIMAL(6,2) NOT NULL,
  "plantingDate" DATE,
  "lastPlantingUpdateTimestamp" TIMESTAMPTZ,
  "growthStage" growth_stage,
  "preferredLanguage" VARCHAR(10) NOT NULL DEFAULT 'en',
  "preferredChannel" delivery_channel NOT NULL DEFAULT 'USSD',
  "phoneNumber" VARCHAR(20) NOT NULL,
  "consentFinancialDataSharing" BOOLEAN NOT NULL DEFAULT false,
  "consentResearchDataSharing" BOOLEAN NOT NULL DEFAULT true,
  "consentLastUpdatedTimestamp" TIMESTAMPTZ,
  "registrationTimestamp" TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  "registeredByWorkerID" UUID REFERENCES users("userID"),
  "isActive" BOOLEAN DEFAULT true,
  "createdAt" TIMESTAMPTZ DEFAULT NOW(),
  "updatedAt" TIMESTAMPTZ DEFAULT NOW()
);

CREATE TRIGGER farmers_update_timestamp BEFORE UPDATE ON farmers
FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE INDEX idx_farmers_cluster ON farmers("clusterID");
CREATE INDEX idx_farmers_worker ON farmers("registeredByWorkerID");
CREATE INDEX idx_farmers_active ON farmers("isActive");
CREATE INDEX idx_farmers_crop ON farmers("cropType");
CREATE INDEX idx_farmers_consent_financial ON farmers("consentFinancialDataSharing");

-- Consent Events Table
CREATE TABLE consent_events (
  "eventID" UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  "farmID" UUID REFERENCES farmers("farmID") NOT NULL,
  "workerID" UUID REFERENCES users("userID") NOT NULL,
  "eventType" consent_event_type NOT NULL,
  "consentFinancialDataSharing" BOOLEAN NOT NULL,
  "consentResearchDataSharing" BOOLEAN NOT NULL,
  "consentTextLanguageCode" VARCHAR(10) NOT NULL,
  "consentTextVersion" VARCHAR(10) NOT NULL,
  "timestamp" TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  "createdAt" TIMESTAMPTZ DEFAULT NOW(),
  "updatedAt" TIMESTAMPTZ DEFAULT NOW()
);

CREATE TRIGGER consent_events_update_timestamp BEFORE UPDATE ON consent_events
FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE INDEX idx_consent_events_farm ON consent_events("farmID");
CREATE INDEX idx_consent_events_worker ON consent_events("workerID");
CREATE INDEX idx_consent_events_type ON consent_events("eventType");

-- Sensor Nodes Table
CREATE TABLE sensor_nodes (
  "nodeID" VARCHAR(50) PRIMARY KEY,
  "clusterID" UUID REFERENCES clusters("clusterID") NOT NULL,
  "macAddress" VARCHAR(17) UNIQUE NOT NULL,
  "firmwareVersion" VARCHAR(20),
  "lastSeenTimestamp" TIMESTAMPTZ,
  "consecutiveMissedCycles" INTEGER DEFAULT 0,
  "isOnline" BOOLEAN DEFAULT true,
  "phCalibrationPoint1pH" DECIMAL(4,2) DEFAULT 4.0,
  "phCalibrationPoint1ADC" INTEGER DEFAULT 2048,
  "phCalibrationPoint2pH" DECIMAL(4,2) DEFAULT 7.0,
  "phCalibrationPoint2ADC" INTEGER DEFAULT 1638,
  "createdAt" TIMESTAMPTZ DEFAULT NOW(),
  "updatedAt" TIMESTAMPTZ DEFAULT NOW()
);

CREATE TRIGGER sensor_nodes_update_timestamp BEFORE UPDATE ON sensor_nodes
FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE INDEX idx_sensor_nodes_cluster ON sensor_nodes("clusterID");
CREATE INDEX idx_sensor_nodes_online ON sensor_nodes("isOnline");

-- Sensor Readings Table
CREATE TABLE sensor_readings (
  "readingID" UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  "nodeID" VARCHAR(50) REFERENCES sensor_nodes("nodeID") NOT NULL,
  "timestamp" TIMESTAMPTZ NOT NULL,
  "moisture" DECIMAL(6,2),
  "nitrogen" INTEGER,
  "phosphorus" INTEGER,
  "potassium" INTEGER,
  "pH" DECIMAL(4,2),
  "temperature" DECIMAL(5,2),
  "batteryVoltage" DECIMAL(4,2),
  "syncStatus" sync_status DEFAULT 'pending',
  "createdAt" TIMESTAMPTZ DEFAULT NOW(),
  "updatedAt" TIMESTAMPTZ DEFAULT NOW()
);

CREATE TRIGGER sensor_readings_update_timestamp BEFORE UPDATE ON sensor_readings
FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE INDEX idx_sensor_readings_node ON sensor_readings("nodeID");
CREATE INDEX idx_sensor_readings_timestamp ON sensor_readings("timestamp");
CREATE INDEX idx_sensor_readings_sync ON sensor_readings("syncStatus");

-- Soil State Estimates Table
CREATE TABLE soil_state_estimates (
  "estimateID" UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  "clusterID" UUID REFERENCES clusters("clusterID") NOT NULL,
  "timestamp" TIMESTAMPTZ NOT NULL,
  "moisture" DECIMAL(6,2),
  "moistureStdDev" DECIMAL(6,2),
  "nitrogen" DECIMAL(8,2),
  "nitrogenStdDev" DECIMAL(8,2),
  "phosphorus" DECIMAL(8,2),
  "phosphorusStdDev" DECIMAL(8,2),
  "potassium" DECIMAL(8,2),
  "potassiumStdDev" DECIMAL(8,2),
  "pH" DECIMAL(4,2),
  "pHStdDev" DECIMAL(4,2),
  "organicCarbonPercent" DECIMAL(5,3),
  "confidenceScore" DECIMAL(4,3),
  "confidenceComponents" JSONB,
  "sensorFreshness" DECIMAL(4,3),
  "satelliteAvailability" DECIMAL(4,3),
  "modelCalibrationQuality" DECIMAL(4,3),
  "createdAt" TIMESTAMPTZ DEFAULT NOW(),
  "updatedAt" TIMESTAMPTZ DEFAULT NOW()
);

CREATE TRIGGER soil_state_estimates_update_timestamp BEFORE UPDATE ON soil_state_estimates
FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE INDEX idx_soil_state_cluster ON soil_state_estimates("clusterID");
CREATE INDEX idx_soil_state_timestamp ON soil_state_estimates("timestamp");

-- Recommendations Table
CREATE TABLE recommendations (
  "recommendationID" UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  "farmID" UUID REFERENCES farmers("farmID") NOT NULL,
  "clusterID" UUID REFERENCES clusters("clusterID") NOT NULL,
  "timestamp" TIMESTAMPTZ NOT NULL,
  "soilEstimateID" UUID REFERENCES soil_state_estimates("estimateID"),
  "recommendationType" VARCHAR(50) NOT NULL,
  "recommendationText" TEXT NOT NULL,
  "languageCode" VARCHAR(10) NOT NULL,
  "growthStageAtTime" growth_stage,
  "priority" INTEGER,
  "complianceAcknowledged" BOOLEAN DEFAULT false,
  "complianceTimestamp" TIMESTAMPTZ,
  "createdAt" TIMESTAMPTZ DEFAULT NOW(),
  "updatedAt" TIMESTAMPTZ DEFAULT NOW()
);

CREATE TRIGGER recommendations_update_timestamp BEFORE UPDATE ON recommendations
FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE INDEX idx_recommendations_farm ON recommendations("farmID");
CREATE INDEX idx_recommendations_cluster ON recommendations("clusterID");
CREATE INDEX idx_recommendations_compliance ON recommendations("complianceAcknowledged");

-- Drought Alerts Table
CREATE TABLE drought_alerts (
  "alertID" UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  "farmID" UUID REFERENCES farmers("farmID") NOT NULL,
  "clusterID" UUID REFERENCES clusters("clusterID") NOT NULL,
  "timestamp" TIMESTAMPTZ NOT NULL,
  "severity" VARCHAR(20) NOT NULL,
  "predictedCriticalDeficitDate" DATE,
  "deficitMagnitude" DECIMAL(8,2),
  "interventionRecommended" VARCHAR(255),
  "interventionFeasibility" DECIMAL(4,3),
  "resolvedTimestamp" TIMESTAMPTZ,
  "isActive" BOOLEAN DEFAULT true,
  "createdAt" TIMESTAMPTZ DEFAULT NOW(),
  "updatedAt" TIMESTAMPTZ DEFAULT NOW()
);

CREATE TRIGGER drought_alerts_update_timestamp BEFORE UPDATE ON drought_alerts
FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE INDEX idx_drought_alerts_farm ON drought_alerts("farmID");
CREATE INDEX idx_drought_alerts_active ON drought_alerts("isActive");
CREATE INDEX idx_drought_alerts_severity ON drought_alerts("severity");

-- Financial Exports Table
CREATE TABLE financial_exports (
  "exportID" UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  "farmID" UUID REFERENCES farmers("farmID") NOT NULL,
  "clusterID" UUID REFERENCES clusters("clusterID") NOT NULL,
  "institutionID" VARCHAR(100) NOT NULL,
  "exportDate" DATE NOT NULL,
  "yieldKgPerHectare" DECIMAL(8,2),
  "inputCostPerHectare" DECIMAL(10,2),
  "inputCostToYieldRatio" DECIMAL(8,4),
  "estimatedMarketValue" DECIMAL(12,2),
  "verificationHash" VARCHAR(64),
  "consentVerified" BOOLEAN DEFAULT false,
  "createdAt" TIMESTAMPTZ DEFAULT NOW(),
  "updatedAt" TIMESTAMPTZ DEFAULT NOW()
);

CREATE TRIGGER financial_exports_update_timestamp BEFORE UPDATE ON financial_exports
FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE INDEX idx_financial_exports_farm ON financial_exports("farmID");
CREATE INDEX idx_financial_exports_institution ON financial_exports("institutionID");
CREATE INDEX idx_financial_exports_consent ON financial_exports("consentVerified");

-- Calibration Samples Table
CREATE TABLE calibration_samples (
  "sampleID" UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  "nodeID" VARCHAR(50) REFERENCES sensor_nodes("nodeID") NOT NULL,
  "farmID" UUID REFERENCES farmers("farmID") NOT NULL,
  "collectionTimestamp" TIMESTAMPTZ NOT NULL,
  "labNitrogenMgKg" DECIMAL(8,3),
  "labPhosphorusMgKg" DECIMAL(8,3),
  "labPotassiumMgKg" DECIMAL(8,3),
  "labPH" DECIMAL(4,2),
  "labOrganicCarbonPercent" DECIMAL(5,3),
  "labMoisturePercent" DECIMAL(5,2),
  "correspondingSensorReadingID" UUID REFERENCES sensor_readings("readingID"),
  "enteredByWorkerID" UUID REFERENCES users("userID") NOT NULL,
  "labName" VARCHAR(100),
  "createdAt" TIMESTAMPTZ DEFAULT NOW(),
  "updatedAt" TIMESTAMPTZ DEFAULT NOW()
);

CREATE TRIGGER calibration_samples_update_timestamp BEFORE UPDATE ON calibration_samples
FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE INDEX idx_calibration_samples_node ON calibration_samples("nodeID");
CREATE INDEX idx_calibration_samples_farm ON calibration_samples("farmID");
CREATE INDEX idx_calibration_samples_timestamp ON calibration_samples("collectionTimestamp");

-- Harvest Records Table
CREATE TABLE harvest_records (
  "harvestID" UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  "farmID" UUID REFERENCES farmers("farmID") NOT NULL,
  "season" VARCHAR(20) NOT NULL,
  "cropType" VARCHAR(50) NOT NULL,
  "harvestDate" DATE NOT NULL,
  "yieldKg" DECIMAL(10,2) NOT NULL,
  "yieldKgPerHectare" DECIMAL(8,2) NOT NULL,
  "qualityNotes" TEXT,
  "inputCostLocalCurrency" DECIMAL(12,2),
  "inputCostUSD" DECIMAL(10,2),
  "enteredByWorkerID" UUID REFERENCES users("userID") NOT NULL,
  "createdAt" TIMESTAMPTZ DEFAULT NOW(),
  "updatedAt" TIMESTAMPTZ DEFAULT NOW()
);

CREATE TRIGGER harvest_records_update_timestamp BEFORE UPDATE ON harvest_records
FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE INDEX idx_harvest_records_farm ON harvest_records("farmID");
CREATE INDEX idx_harvest_records_season ON harvest_records("season");

-- Model Versions Table
CREATE TABLE model_versions (
  "versionID" UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  "clusterID" UUID REFERENCES clusters("clusterID") NOT NULL,
  "parameter" VARCHAR(30) NOT NULL,
  "versionNumber" INTEGER NOT NULL,
  "modelFilePath" VARCHAR(255) NOT NULL,
  "trainingDatapoints" INTEGER NOT NULL,
  "crossValidationR2" DECIMAL(5,4) NOT NULL,
  "previousVersionR2" DECIMAL(5,4),
  "validationMAE" DECIMAL(8,4) NOT NULL,
  "previousVersionMAE" DECIMAL(8,4),
  "status" model_status NOT NULL DEFAULT 'candidate',
  "deployedTimestamp" TIMESTAMPTZ,
  "rolledBackTimestamp" TIMESTAMPTZ,
  "createdAt" TIMESTAMPTZ DEFAULT NOW(),
  "updatedAt" TIMESTAMPTZ DEFAULT NOW()
);

CREATE TRIGGER model_versions_update_timestamp BEFORE UPDATE ON model_versions
FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE INDEX idx_model_versions_cluster ON model_versions("clusterID");
CREATE INDEX idx_model_versions_parameter ON model_versions("parameter");
CREATE INDEX idx_model_versions_status ON model_versions("status");

-- Sentinel-2 Observations Table
CREATE TABLE sentinel2_observations (
  "observationID" UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  "clusterID" UUID REFERENCES clusters("clusterID") NOT NULL,
  "acquisitionTimestamp" TIMESTAMPTZ NOT NULL,
  "cloudCoverPercent" DECIMAL(5,2) NOT NULL,
  "band4Mean" DECIMAL(8,6),
  "band8Mean" DECIMAL(8,6),
  "band11Mean" DECIMAL(8,6),
  "band12Mean" DECIMAL(8,6),
  "processingTimestamp" TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  "createdAt" TIMESTAMPTZ DEFAULT NOW(),
  "updatedAt" TIMESTAMPTZ DEFAULT NOW()
);

CREATE TRIGGER sentinel2_observations_update_timestamp BEFORE UPDATE ON sentinel2_observations
FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE INDEX idx_sentinel2_cluster ON sentinel2_observations("clusterID");
CREATE INDEX idx_sentinel2_acquisition ON sentinel2_observations("acquisitionTimestamp");

-- Weather Forecasts Table (for caching Open-Meteo data)
CREATE TABLE weather_forecasts (
  "forecastID" UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  "clusterID" UUID REFERENCES clusters("clusterID") NOT NULL,
  "fetchTimestamp" TIMESTAMPTZ NOT NULL,
  "forecastData" JSONB NOT NULL,
  "createdAt" TIMESTAMPTZ DEFAULT NOW(),
  "updatedAt" TIMESTAMPTZ DEFAULT NOW()
);

CREATE TRIGGER weather_forecasts_update_timestamp BEFORE UPDATE ON weather_forecasts
FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE INDEX idx_weather_forecasts_cluster ON weather_forecasts("clusterID");
CREATE INDEX idx_weather_forecasts_fetch ON weather_forecasts("fetchTimestamp");

-- District Food Security Status Table
CREATE TABLE district_food_security_status (
  "statusID" UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  "districtID" UUID NOT NULL,
  "computedTimestamp" TIMESTAMPTZ NOT NULL,
  "ipcPhase" ipc_phase NOT NULL,
  "weightedDroughtScore" DECIMAL(4,3) NOT NULL,
  "weightedSoilHealthScore" DECIMAL(4,3) NOT NULL,
  "soilDroughtResilienceScore" DECIMAL(4,3),
  "activeDroughtAlertCount" INTEGER NOT NULL,
  "clusterCount" INTEGER NOT NULL,
  "createdAt" TIMESTAMPTZ DEFAULT NOW(),
  "updatedAt" TIMESTAMPTZ DEFAULT NOW()
);

CREATE TRIGGER district_food_security_update_timestamp BEFORE UPDATE ON district_food_security_status
FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE INDEX idx_district_security_district ON district_food_security_status("districtID");
CREATE INDEX idx_district_security_timestamp ON district_food_security_status("computedTimestamp");

-- ============================================================================
-- VIEWS FOR COMMON QUERIES
-- ============================================================================

CREATE VIEW cluster_node_count AS
SELECT 
  c."clusterID",
  COUNT(sn."nodeID") as node_count,
  COUNT(CASE WHEN sn."isOnline" THEN 1 END) as online_count
FROM clusters c
LEFT JOIN sensor_nodes sn ON c."clusterID" = sn."clusterID"
GROUP BY c."clusterID";

CREATE VIEW cluster_farmer_count AS
SELECT 
  c."clusterID",
  COUNT(f."farmID") as farmer_count,
  COUNT(CASE WHEN f."isActive" THEN 1 END) as active_farmer_count
FROM clusters c
LEFT JOIN farmers f ON c."clusterID" = f."clusterID"
GROUP BY c."clusterID";

CREATE VIEW recent_soil_estimates AS
SELECT DISTINCT ON (sse."clusterID")
  sse."estimateID",
  sse."clusterID",
  sse."timestamp",
  sse."moisture",
  sse."nitrogen",
  sse."phosphorus",
  sse."potassium",
  sse."pH",
  sse."confidenceScore"
FROM soil_state_estimates sse
ORDER BY sse."clusterID", sse."timestamp" DESC;

-- ============================================================================
-- SEQUENCE FOR COMPATIBILITY
-- ============================================================================

CREATE SEQUENCE IF NOT EXISTS id_seq;

GRANT USAGE ON SEQUENCE id_seq TO PUBLIC;

-- ============================================================================
-- FINAL VERIFICATION
-- ============================================================================

SELECT 'SCHEMA INITIALIZATION COMPLETE' AS status;
