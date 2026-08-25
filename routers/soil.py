"""
Soil state estimate endpoints
Retrieves soil parameter estimates from GP model
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import and_, desc
from datetime import datetime, timedelta
import logging
from typing import List

from database.connection import get_db

router = APIRouter(prefix="/soil", tags=["soil"])
logger = logging.getLogger(__name__)


@router.get("/estimate/{cluster_id}")
async def get_latest_soil_estimate(
    cluster_id: str,
    db: Session = Depends(get_db),
) -> dict:
    """
    Get latest soil state estimate for cluster
    
    Returns:
    - nitrogen_ppm, phosphorus_ppm, potassium_ppm
    - pH, soil_moisture_pct, organic_matter_pct
    - confidence_score (harmonic mean of freshness, satellite, calibration)
    - model_version
    - timestamp
    """
    try:
        from database import models

        estimate = (
            db.query(models.SoilStateEstimate)
            .filter(models.SoilStateEstimate.cluster_id == cluster_id)
            .order_by(models.SoilStateEstimate.timestamp.desc())
            .first()
        )

        if not estimate:
            return {
                "cluster_id": cluster_id,
                "note": "No soil estimates available",
                "recommendation": "Submit calibration samples to generate estimates",
            }

        logger.info(
            f"[SOIL] Retrieved estimate for cluster {cluster_id}: "
            f"confidence {estimate.confidence_score:.2f}"
        )

        return {
            "cluster_id": cluster_id,
            "timestamp": estimate.timestamp.isoformat(),
            "nitrogen_ppm": estimate.nitrogen_ppm,
            "phosphorus_ppm": estimate.phosphorus_ppm,
            "potassium_ppm": estimate.potassium_ppm,
            "pH": estimate.pH,
            "soil_moisture_pct": estimate.soil_moisture_pct,
            "organic_matter_pct": estimate.organic_matter_pct,
            "confidence_score": estimate.confidence_score,
            "model_version": estimate.model_version,
            "confidence_components": {
                "sensor_freshness": estimate.confidence_components.get("sensor_freshness", 0)
                if estimate.confidence_components
                else 0,
                "satellite_availability": estimate.confidence_components.get(
                    "satellite_availability", 0
                )
                if estimate.confidence_components
                else 0,
                "model_calibration": estimate.confidence_components.get(
                    "model_calibration", 0
                )
                if estimate.confidence_components
                else 0,
            },
        }

    except Exception as e:
        logger.error(f"Failed to retrieve soil estimate: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )


@router.get("/history/{cluster_id}")
async def get_soil_estimate_history(
    cluster_id: str,
    days: int = 90,
    db: Session = Depends(get_db),
) -> List[dict]:
    """
    Get historical soil estimates for cluster
    
    Returns estimates from last N days
    Useful for trend analysis and model performance validation
    """
    try:
        from database import models

        cutoff = datetime.utcnow() - timedelta(days=days)

        estimates = (
            db.query(models.SoilStateEstimate)
            .filter(
                and_(
                    models.SoilStateEstimate.cluster_id == cluster_id,
                    models.SoilStateEstimate.timestamp > cutoff,
                )
            )
            .order_by(models.SoilStateEstimate.timestamp.desc())
            .all()
        )

        result = []
        for est in estimates:
            result.append(
                {
                    "timestamp": est.timestamp.isoformat(),
                    "nitrogen_ppm": est.nitrogen_ppm,
                    "phosphorus_ppm": est.phosphorus_ppm,
                    "potassium_ppm": est.potassium_ppm,
                    "pH": est.pH,
                    "soil_moisture_pct": est.soil_moisture_pct,
                    "organic_matter_pct": est.organic_matter_pct,
                    "confidence_score": est.confidence_score,
                }
            )

        logger.info(
            f"[SOIL] Retrieved {len(result)} historical estimates for cluster {cluster_id}"
        )

        return result

    except Exception as e:
        logger.error(f"Failed to retrieve soil history: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )

@router.get("/readings/{cluster_id}")
async def get_sensor_readings(
    cluster_id: str,
    limit: int = 500,
    db: Session = Depends(get_db),
) -> List[dict]:
    """
    Raw sensor readings for a cluster, newest first.

    Distinct from /history, which serves saved twin estimates. This is the
    measured series - what the node actually reported - and is what a monitoring
    dashboard should plot.
    """
    try:
        from database import models

        readings = (
            db.query(models.SensorReading)
            .filter(models.SensorReading.cluster_id == cluster_id)
            .order_by(models.SensorReading.timestamp.desc())
            .limit(min(limit, 5000))
            .all()
        )

        # Oldest first so a chart reads left to right without the client sorting.
        return [
            {
                "timestamp": r.timestamp.isoformat(),
                "nodeID": r.node_id,
                "moisture": r.moisture,
                "temperature": r.temperature,
                "nitrogen": r.nitrogen,
                "phosphorus": r.phosphorus,
                "potassium": r.potassium,
                "pH": r.pH,
            }
            for r in reversed(readings)
        ]

    except Exception as e:
        logger.error(f"Failed to fetch readings for {cluster_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Could not fetch readings: {e}",
        )

@router.get("/twin/{cluster_id}")
async def get_live_twin_state(
    cluster_id: str,
    db: Session = Depends(get_db),
) -> dict:
    """
    Compute a twin state estimate now, from the readings currently in the
    database.

    Distinct from /estimate/{cluster_id}, which serves previously persisted
    SoilStateEstimate rows. Nothing writes that table yet, so it reports
    "no estimates available" even when the twin is perfectly capable of
    producing one. This endpoint runs the Gaussian Process on demand.
    """
    from services.soil_service import SoilEstimationService

    try:
        return SoilEstimationService(db).estimate_soil_state(
            cluster_id, datetime.utcnow()
        )
    except Exception as e:
        logger.error(f"Live twin estimate failed for {cluster_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Twin estimate failed: {e}",
        )
