-- Agentic Soil Digital Twin - Database Schema
-- Migration: 002_add_calibration_and_harvest.sql
-- This migration is idempotent and safe to run after 001_initial_schema.sql

-- Note: calibration_samples, harvest_records, and sensor_nodes were already
-- created in 001_initial_schema.sql. This file is a placeholder for future
-- enhancements and ensures idempotency if run multiple times.

-- ============================================================================
-- VERIFY REQUIRED TABLES EXIST (using CREATE TABLE IF NOT EXISTS for safety)
-- ============================================================================

-- sensor_nodes is required for calibration samples
CREATE TABLE IF NOT EXISTS sensor_nodes (
  "nodeID" VARCHAR(50) PRIMARY KEY,
  "clusterID" UUID NOT NULL,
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

-- calibration_samples table (already in 001, but explicit here)
CREATE TABLE IF NOT EXISTS calibration_samples (
  "sampleID" UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  "nodeID" VARCHAR(50) REFERENCES sensor_nodes("nodeID") NOT NULL,
  "farmID" UUID NOT NULL,
  "collectionTimestamp" TIMESTAMPTZ NOT NULL,
  "labNitrogenMgKg" DECIMAL(8,3),
  "labPhosphorusMgKg" DECIMAL(8,3),
  "labPotassiumMgKg" DECIMAL(8,3),
  "labPH" DECIMAL(4,2),
  "labOrganicCarbonPercent" DECIMAL(5,3),
  "labMoisturePercent" DECIMAL(5,2),
  "correspondingSensorReadingID" UUID,
  "enteredByWorkerID" UUID NOT NULL,
  "labName" VARCHAR(100),
  "createdAt" TIMESTAMPTZ DEFAULT NOW(),
  "updatedAt" TIMESTAMPTZ DEFAULT NOW()
);

-- harvest_records table (already in 001, but explicit here)
CREATE TABLE IF NOT EXISTS harvest_records (
  "harvestID" UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  "farmID" UUID NOT NULL,
  "season" VARCHAR(20) NOT NULL,
  "cropType" VARCHAR(50) NOT NULL,
  "harvestDate" DATE NOT NULL,
  "yieldKg" DECIMAL(10,2) NOT NULL,
  "yieldKgPerHectare" DECIMAL(8,2) NOT NULL,
  "qualityNotes" TEXT,
  "inputCostLocalCurrency" DECIMAL(12,2),
  "inputCostUSD" DECIMAL(10,2),
  "enteredByWorkerID" UUID NOT NULL,
  "createdAt" TIMESTAMPTZ DEFAULT NOW(),
  "updatedAt" TIMESTAMPTZ DEFAULT NOW()
);

-- ============================================================================
-- CREATE INDEXES IF NOT EXISTS (PostgreSQL 9.5+)
-- ============================================================================

CREATE INDEX IF NOT EXISTS idx_calibration_samples_node ON calibration_samples("nodeID");
CREATE INDEX IF NOT EXISTS idx_calibration_samples_farm ON calibration_samples("farmID");
CREATE INDEX IF NOT EXISTS idx_calibration_samples_timestamp ON calibration_samples("collectionTimestamp");

CREATE INDEX IF NOT EXISTS idx_harvest_records_farm ON harvest_records("farmID");
CREATE INDEX IF NOT EXISTS idx_harvest_records_season ON harvest_records("season");

CREATE INDEX IF NOT EXISTS idx_sensor_nodes_cluster ON sensor_nodes("clusterID");
CREATE INDEX IF NOT EXISTS idx_sensor_nodes_online ON sensor_nodes("isOnline");

-- ============================================================================
-- VERIFICATION
-- ============================================================================

SELECT 'MIGRATION 002 COMPLETE' AS status;
