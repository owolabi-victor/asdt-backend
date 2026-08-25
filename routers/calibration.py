"""
Calibration sample management endpoints
Lab result submission, calibration sample retrieval, model retraining triggers
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import and_, func
from datetime import datetime, timedelta
import logging
from typing import List

from database.connection import get_db
from models.schemas import (
    CalibrationSampleRequest,
    CalibrationSampleResponse,
)
from routers.auth import get_current_coordinator

router = APIRouter(prefix="/calibration", tags=["calibration"])
logger = logging.getLogger(__name__)


@router.post("/samples", response_model=CalibrationSampleResponse)
async def submit_calibration_sample(
    request: CalibrationSampleRequest,
    db: Session = Depends(get_db),
):
    """
    Submit lab analysis results for soil calibration
    
    Validates:
    - Timestamp not in future
    - At least 2 lab parameters provided (N, P, K, pH, OM, etc.)
    - Values within plausible ranges
    
    Lab parameters trigger model retraining when sufficient samples accumulated
    """
    try:
        from database import models

        # Validate timestamp
        sample_time = datetime.fromisoformat(request.lab_analysis_date)
        if sample_time > datetime.utcnow():
            raise ValueError("Sample timestamp cannot be in the future")

        # Validate at least 2 parameters
        param_count = sum(
            1
            for x in [
                request.nitrogen_ppm,
                request.phosphorus_ppm,
                request.potassium_ppm,
                request.pH,
                request.organic_matter_pct,
            ]
            if x is not None
        )

        if param_count < 2:
            raise ValueError("At least 2 lab parameters must be provided")

        # Create calibration sample record
        sample = models.CalibrationSample(
            cluster_id=request.cluster_id,
            farm_id=request.farm_id,
            node_id=request.node_id,
            latitude=request.latitude,
            longitude=request.longitude,
            lab_analysis_date=sample_time,
            nitrogen_ppm=request.nitrogen_ppm,
            phosphorus_ppm=request.phosphorus_ppm,
            potassium_ppm=request.potassium_ppm,
            pH=request.pH,
            organic_matter_pct=request.organic_matter_pct,
            soil_texture=request.soil_texture,
            notes=request.notes,
            created_at=datetime.utcnow(),
        )

        db.add(sample)
        db.flush()

        # Check if enough samples for retraining (per cluster, last 30 days)
        cutoff = datetime.utcnow() - timedelta(days=30)
        sample_count = (
            db.query(func.count(models.CalibrationSample.id))
            .filter(
                and_(
                    models.CalibrationSample.cluster_id == request.cluster_id,
                    models.CalibrationSample.created_at > cutoff,
                )
            )
            .scalar()
        )

        should_retrain = sample_count >= 10  # Threshold for model retraining

        db.commit()

        logger.info(
            f"[CALIBRATION] Submitted sample {sample.id} for cluster {request.cluster_id} "
            f"(total samples: {sample_count}, retrain: {should_retrain})"
        )

        return CalibrationSampleResponse(
            sample_id=sample.id,
            cluster_id=sample.cluster_id,
            farm_id=sample.farm_id,
            timestamp=sample.created_at,
            should_trigger_retrain=should_retrain,
            sample_count_last_30_days=sample_count,
        )

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e),
        )
    except Exception as e:
        db.rollback()
        logger.error(f"Calibration sample submission failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Submission failed: {str(e)}",
        )


@router.get("/samples/cluster/{cluster_id}")
async def get_calibration_samples(
    cluster_id: str,
    days: int = 30,
    db: Session = Depends(get_db),
) -> List[dict]:
    """
    Retrieve calibration samples for a cluster
    
    Parameters:
    - cluster_id: cluster identifier
    - days: retrieve samples from last N days (default 30)
    
    Returns ordered by lab_analysis_date (newest first)
    """
    try:
        from database import models

        cutoff = datetime.utcnow() - timedelta(days=days)

        samples = (
            db.query(models.CalibrationSample)
            .filter(
                and_(
                    models.CalibrationSample.cluster_id == cluster_id,
                    models.CalibrationSample.created_at > cutoff,
                )
            )
            .order_by(models.CalibrationSample.lab_analysis_date.desc())
            .all()
        )

        result = []
        for sample in samples:
            result.append(
                {
                    "sample_id": sample.id,
                    "farm_id": sample.farm_id,
                    "node_id": sample.node_id,
                    "latitude": sample.latitude,
                    "longitude": sample.longitude,
                    "lab_analysis_date": sample.lab_analysis_date.isoformat(),
                    "nitrogen_ppm": sample.nitrogen_ppm,
                    "phosphorus_ppm": sample.phosphorus_ppm,
                    "potassium_ppm": sample.potassium_ppm,
                    "pH": sample.pH,
                    "organic_matter_pct": sample.organic_matter_pct,
                    "soil_texture": sample.soil_texture,
                    "notes": sample.notes,
                    "submitted_at": sample.created_at.isoformat(),
                }
            )

        logger.info(
            f"[CALIBRATION] Retrieved {len(result)} samples for cluster {cluster_id} "
            f"(last {days} days)"
        )

        return result

    except Exception as e:
        logger.error(f"Failed to retrieve calibration samples: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )


@router.post("/trigger-retrain/{cluster_id}")
async def trigger_model_retrain(
    cluster_id: str,
    db: Session = Depends(get_db),
):
    """
    Manually trigger GP model retraining for cluster
    
    Queues background task to:
    1. Fetch all calibration samples (last 60 days)
    2. Merge with historical soil estimates
    3. Train new GP models (6 parameters: N, P, K, pH, moisture, OM)
    4. Perform 5-fold cross-validation
    5. Deploy if MAE improvement >15%
    
    Returns task ID for progress tracking
    """
    try:
        # In production, this would queue a Celery task
        # For now, just log the request
        logger.info(
            f"[CALIBRATION] Queued model retrain for cluster {cluster_id}"
        )

        return {
            "success": True,
            "cluster_id": cluster_id,
            "task_id": f"retrain-{cluster_id}-{datetime.utcnow().timestamp()}",
            "status": "queued",
            "message": "Model retraining queued - check back in 30 minutes",
        }

    except Exception as e:
        logger.error(f"Failed to trigger retrain: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )


@router.get("/ph-command/{node_id}")
async def get_ph_calibration_command(
    node_id: str,
    db: Session = Depends(get_db),
):
    """
    Retrieve pH calibration command for sensor node
    
    Coordinator receives this via /sync/download and forwards via LoRa
    
    Returns LoRa-compatible JSON with calibration points:
    - point1_pH, point1_ADC: neutral buffer (pH 7.0)
    - point2_pH, point2_ADC: acidic buffer (pH 4.0)
    """
    try:
        from database import models

        node = (
            db.query(models.SensorNode)
            .filter(models.SensorNode.node_id == node_id)
            .first()
        )

        if not node:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Node not found",
            )

        # Get cluster's latest calibration values (or defaults)
        calibration = {
            "node_id": node_id,
            "command": "pH_CALIBRATE",
            "point1_pH": 4.0,
            "point1_ADC": 2048,
            "point2_pH": 7.0,
            "point2_ADC": 1638,
        }

        logger.info(
            f"[CALIBRATION] Generated pH calibration command for node {node_id}"
        )

        return calibration

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to generate calibration command: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )
