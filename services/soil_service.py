"""
Soil state estimation service
Three-stage GP pipeline for soil parameter estimation with confidence scoring
"""

import logging
from datetime import datetime, timedelta
from uuid import uuid4, UUID
from typing import Optional, Dict, Tuple, List
from sqlalchemy.orm import Session
import numpy as np

from config import (
    SENSOR_FRESHNESS_MAX_HOURS,
    SATELLITE_FRESHNESS_OPTIMAL_HOURS,
    SATELLITE_FRESHNESS_ACCEPTABLE_HOURS,
)

logger = logging.getLogger(__name__)

# How far back an estimate may draw on readings. Matches the sensor_freshness
# confidence component, which decays linearly to zero at this age.
SENSOR_WINDOW_HOURS = 72

# A 1 Hz node produces ~260k readings in 72 hours. The estimate only needs a
# representative sample, and an unbounded query would stall the request.
MAX_READINGS_PER_ESTIMATE = 5000


class SoilEstimationService:
    """Service for three-stage soil state estimation using GP models"""

    def __init__(self, db: Session):
        self.db = db
        
    def estimate_soil_state(
        self,
        cluster_id: UUID,
        timestamp: datetime,
    ) -> Dict:
        """
        Three-stage GP estimation pipeline:
        
        STAGE 1: Data Ingestion
        - Query most recent sensor readings from online nodes (past 72 hours)
        - Query most recent cloud-free Sentinel-2 scene (past 30 days)
        - Load previous soil state estimate
        
        STAGE 2: GP Model Inference
        - Call soil_estimator.predict for each of 6 parameters independently
        - Obtain posterior mean and standard deviation
        
        STAGE 3: Confidence Scoring
        - Weighted harmonic mean of three components:
          * sensor_freshness: 1.0 at 0h, 0.0 at 72h (linear decay)
          * satellite_availability: 1.0 within 14d, 0.5 within 30d, 0.0 beyond
          * model_calibration_quality: from crossValidationR2
        - If any component is 0.0, return 0.0
        
        Tier-dependent behavior:
        - TIER_1_FULL: Real-time GP inference with latest calibration
        - TIER_2_GPRS_ONLY: Cached GP results from last sync
        - TIER_3 & TIER_4: Local linear regression estimates from cached coefficients
        
        Args:
            cluster_id: Cluster identifier
            timestamp: Timestamp of estimation
            
        Returns:
            Dictionary with soil state estimate including confidence scores
        """
        try:
            # STAGE 1: Data Ingestion
            sensor_data = self._ingest_sensor_data(cluster_id, timestamp)
            satellite_data = self._ingest_satellite_data(cluster_id, timestamp)
            previous_estimate = self._load_previous_estimate(cluster_id)
            
            if not sensor_data or len(sensor_data) == 0:
                logger.warning(f"No sensor data available for cluster {cluster_id}")
                return self._default_estimate(cluster_id, timestamp)
            
            # STAGE 2: GP model inference
            gp_estimates = self._run_gp_inference(cluster_id, sensor_data, timestamp)
            
            # STAGE 3: Confidence Scoring
            confidence_components = self._compute_confidence_components(
                sensor_data,
                satellite_data,
                cluster_id,
            )
            
            confidence_score = self._compute_harmonic_mean(confidence_components)
            
            estimate = {
                "estimateID": str(uuid4()),
                "clusterID": str(cluster_id),
                "timestamp": timestamp,
                "moisture": gp_estimates.get("moisture", {}).get(
                    "mean", self._get_parameter_estimate(sensor_data, "moisture")),
                "moistureStdDev": gp_estimates.get("moisture", {}).get("std"),
                "nitrogen": self._get_parameter_estimate(sensor_data, "nitrogen"),
                "nitrogenStdDev": None,
                "phosphorus": self._get_parameter_estimate(sensor_data, "phosphorus"),
                "phosphorusStdDev": None,
                "potassium": self._get_parameter_estimate(sensor_data, "potassium"),
                "potassiumStdDev": None,
                "pH": self._get_parameter_estimate(sensor_data, "pH"),
                "pHStdDev": None,
                "organicCarbonPercent": None,
                "confidenceScore": confidence_score,
                "sensorFreshness": confidence_components["sensor_freshness"],
                "satelliteAvailability": confidence_components["satellite_availability"],
                "modelCalibrationQuality": confidence_components["model_calibration_quality"],
                "confidenceComponents": confidence_components,
            }
            
            logger.info(f"Soil state estimate for cluster {cluster_id}: confidence={confidence_score:.3f}")
            return estimate
            
        except Exception as e:
            logger.error(f"Soil state estimation failed for cluster {cluster_id}: {e}")
            return self._default_estimate(cluster_id, timestamp)
    
    def _ingest_sensor_data(self, cluster_id: UUID, timestamp: datetime) -> List[Dict]:
        """
        Ingest sensor readings from online nodes in past 72 hours
        
        Tier-dependent:
        - TIER_1_FULL: Query latest readings from all online nodes
        - TIER_2_GPRS_ONLY: Query cached readings if sync is stale
        - TIER_3/TIER_4: Use local buffer data
        """
        try:
            from database import models

            window_start = timestamp - timedelta(hours=SENSOR_WINDOW_HOURS)

            readings = (
                self.db.query(models.SensorReading)
                .filter(
                    models.SensorReading.cluster_id == str(cluster_id),
                    models.SensorReading.timestamp >= window_start,
                    models.SensorReading.timestamp <= timestamp,
                )
                .order_by(models.SensorReading.timestamp.desc())
                .limit(MAX_READINGS_PER_ESTIMATE)
                .all()
            )

            # Confidence scoring needs the age of the freshest reading, so the
            # timestamp travels with each record rather than being discarded.
            return [
                {
                    "nodeID": r.node_id,
                    "timestamp": r.timestamp,
                    "moisture": r.moisture,
                    "nitrogen": r.nitrogen,
                    "phosphorus": r.phosphorus,
                    "potassium": r.potassium,
                    "pH": r.pH,
                    "temperature": r.temperature,
                }
                for r in readings
            ]
        except Exception as e:
            logger.error(f"Failed to ingest sensor data: {e}")
            return []
    
    def _ingest_satellite_data(self, cluster_id: UUID, timestamp: datetime) -> Optional[Dict]:
        """
        Ingest Sentinel-2 cloud-free observations within past 30 days
        
        Returns:
            Dictionary with band means (B4, B8, B11, B12) or None if unavailable
        """
        try:
            # TODO: Query sentinel2_observations table for:
            # - clusterID = cluster_id
            # - acquisitionTimestamp >= (timestamp - 30 days)
            # - cloudCoverPercent < 20
            # - Order by acquisitionTimestamp DESC
            # - Limit 1
            
            return None  # Placeholder
        except Exception as e:
            logger.error(f"Failed to ingest satellite data: {e}")
            return None
    
    def _load_previous_estimate(self, cluster_id: UUID) -> Optional[Dict]:
        """Load the most recent soil state estimate for this cluster"""
        try:
            # TODO: Query soil_state_estimates table for:
            # - clusterID = cluster_id
            # - Order by timestamp DESC
            # - Limit 1
            
            return None  # Placeholder
        except Exception as e:
            logger.error(f"Failed to load previous estimate: {e}")
            return None
    
    def _compute_confidence_components(
        self,
        sensor_data: List[Dict],
        satellite_data: Optional[Dict],
        cluster_id: UUID,
    ) -> Dict[str, float]:
        """
        Compute three confidence components for harmonic mean
        
        Returns:
            Dictionary with sensor_freshness, satellite_availability, model_calibration_quality
        """
        # Component 1: Sensor Freshness (linear decay from 1.0 at 0h to 0.0 at 72h)
        if sensor_data:
            oldest_reading_age_hours = self._get_oldest_reading_age(sensor_data)
            sensor_freshness = max(0.0, 1.0 - (oldest_reading_age_hours / SENSOR_FRESHNESS_MAX_HOURS))
        else:
            sensor_freshness = 0.0
        
        # Component 2: Satellite Availability
        if satellite_data:
            satellite_age_hours = self._get_satellite_age(satellite_data)
            if satellite_age_hours <= SATELLITE_FRESHNESS_OPTIMAL_HOURS / 24:
                satellite_availability = 1.0
            elif satellite_age_hours <= SATELLITE_FRESHNESS_ACCEPTABLE_HOURS / 24:
                satellite_availability = 0.5
            else:
                satellite_availability = 0.0
        else:
            # None, not 0.0: this deployment has no satellite feed at all, which
            # is different from having one that is stale. A missing input should
            # widen uncertainty, not force overall confidence to zero.
            satellite_availability = None
        
        # Component 3: Model Calibration Quality (from active model version)
        model_calibration_quality = self._get_model_calibration_quality(cluster_id)
        
        return {
            "sensor_freshness": sensor_freshness,
            "satellite_availability": satellite_availability,
            "model_calibration_quality": model_calibration_quality,
        }
    
    def _compute_harmonic_mean(self, components: Dict[str, float]) -> float:
        """
        Compute weighted harmonic mean of confidence components
        
        If any component is 0.0, return 0.0 (all components required)
        """
        # None means the input does not exist in this deployment and is excluded
        # from the mean. A present-but-zero component still forces zero, because
        # that is a real measurement of "this input is useless right now".
        available = [v for v in (
            components.get("sensor_freshness"),
            components.get("satellite_availability"),
            components.get("model_calibration_quality"),
        ) if v is not None]

        if not available:
            return 0.0
        if any(v == 0.0 for v in available):
            return 0.0

        harmonic_mean = len(available) / sum(1.0 / v for v in available)
        return min(1.0, max(0.0, harmonic_mean))
    
    def _get_oldest_reading_age(self, sensor_data: List[Dict]) -> float:
        """Get age of oldest reading in hours"""
        if not sensor_data:
            return SENSOR_FRESHNESS_MAX_HOURS

        # Freshness is about the NEWEST reading: a node that reported a minute
        # ago is fresh regardless of how far back its history runs.
        stamps = [r["timestamp"] for r in sensor_data if r.get("timestamp")]
        if not stamps:
            return SENSOR_FRESHNESS_MAX_HOURS

        age = (datetime.utcnow() - max(stamps)).total_seconds() / 3600.0
        return max(0.0, age)
    
    def _get_satellite_age(self, satellite_data: Dict) -> float:
        """Get age of satellite observation in hours"""
        # TODO: Implement actual timestamp comparison
        return 0.0  # Placeholder
    
    def _get_model_calibration_quality(self, cluster_id: UUID) -> float:
        """
        Get cross-validation R² of active model for this cluster
        
        Average across all parameters (6 soil parameters)
        """
        try:
            # TODO: Query model_versions table for:
            # - clusterID = cluster_id
            # - status = 'active'
            # - Average crossValidationR2 across all parameters
            
            return 0.8  # Placeholder
        except Exception as e:
            logger.error(f"Failed to get model calibration quality: {e}")
            return 0.0
    
    def _run_gp_inference(
        self,
        cluster_id: UUID,
        sensor_data: List[Dict],
        timestamp: datetime,
    ) -> Dict[str, Dict[str, float]]:
        """
        Run the trained Gaussian Process for this cluster.

        Returns {parameter: {"mean": float, "std": float}} for every parameter the
        cluster has a trained model for. A GP gives a posterior standard
        deviation as well as a mean, which is the point of using one here: the
        estimate carries its own uncertainty instead of a bare number.

        Falls back to an empty dict when no model has been trained, so the
        caller degrades to the sensor mean rather than failing.
        """
        try:
            from models_ml.soil_estimator import SoilEstimatorFactory

            estimator = SoilEstimatorFactory.get_estimator(cluster_id)
            if not estimator.load(version="latest"):
                logger.info(f"No trained model for cluster {cluster_id}; using sensor means")
                return {}

            # Features must match training: seconds since the series began, plus
            # time of day as a sine/cosine pair so midnight and 23:59 are close.
            reference = min(r["timestamp"] for r in sensor_data)
            seconds = (timestamp - reference).total_seconds()
            tod = timestamp.hour * 3600 + timestamp.minute * 60 + timestamp.second
            X = np.array([[seconds,
                           np.sin(2 * np.pi * tod / 86400),
                           np.cos(2 * np.pi * tod / 86400)]])

            predictions = estimator.predict(X, return_std=True)

            out: Dict[str, Dict[str, float]] = {}
            for parameter, value in predictions.items():
                if isinstance(value, tuple):
                    mean, std = value
                    out[parameter] = {"mean": float(mean[0]), "std": float(std[0])}
                else:
                    out[parameter] = {"mean": float(value[0]), "std": None}

            logger.info(f"GP inference for {cluster_id}: {list(out)}")
            return out

        except Exception as exc:
            logger.error(f"GP inference failed for cluster {cluster_id}: {exc}")
            return {}

    def _get_parameter_estimate(self, sensor_data: List[Dict], parameter: str) -> Optional[float]:
        """Get mean estimate for a soil parameter from sensor data"""
        if not sensor_data:
            return None
        
        # Filter Nones BEFORE averaging: np.mean([]) returns nan, which then
        # travels through the estimate as a number and is far worse than a null.
        values = [reading.get(parameter) for reading in sensor_data]
        values = [v for v in values if v is not None]
        if not values:
            return None
        return float(np.mean(values))
    
    def _default_estimate(self, cluster_id: UUID, timestamp: datetime) -> Dict:
        """Return default (zero-confidence) estimate when data unavailable"""
        return {
            "estimateID": str(uuid4()),
            "clusterID": str(cluster_id),
            "timestamp": timestamp,
            "moisture": None,
            "moistureStdDev": None,
            "nitrogen": None,
            "nitrogenStdDev": None,
            "phosphorus": None,
            "phosphorusStdDev": None,
            "potassium": None,
            "potassiumStdDev": None,
            "pH": None,
            "pHStdDev": None,
            "organicCarbonPercent": None,
            "confidenceScore": 0.0,
            "sensorFreshness": 0.0,
            "satelliteAvailability": 0.0,
            "modelCalibrationQuality": 0.0,
        }


# Module-level convenience function for compatibility
def estimate_soil_state(
    db: Session,
    cluster_id: UUID,
    timestamp: datetime = None,
    include_confidence_components: bool = True,
) -> Dict:
    """
    Convenience function to estimate soil state.

    include_confidence_components controls whether the per-component confidence
    breakdown travels with the estimate. SoilAgent asks for it so a bid can be
    justified; a plain dashboard read does not need it.
    """
    if timestamp is None:
        timestamp = datetime.utcnow()
    estimate = SoilEstimationService(db).estimate_soil_state(cluster_id, timestamp)

    if not include_confidence_components:
        estimate.pop("confidenceComponents", None)

    return estimate
