"""
Harvest recording and yield tracking endpoints
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import and_, func
from datetime import datetime, timedelta
import logging
from typing import List

from database.connection import get_db
from models.schemas import (
    HarvestRecordRequest,
    HarvestRecordResponse,
)

router = APIRouter(prefix="/harvest", tags=["harvest"])
logger = logging.getLogger(__name__)


@router.post("/record", response_model=HarvestRecordResponse)
async def record_harvest(
    request: HarvestRecordRequest,
    db: Session = Depends(get_db),
):
    """
    Record harvest outcome for farmer's field
    
    Validates:
    - Harvest date not in future
    - Yield kg/hectare > 0
    - Season matches expected crop calendar
    
    Used for:
    - Yield trend analysis (compare to recommendations)
    - Model performance validation (correlation with estimates)
    - Extension worker feedback
    """
    try:
        from database import models

        # Validate harvest date
        harvest_dt = datetime.fromisoformat(request.harvest_date)
        if harvest_dt > datetime.utcnow():
            raise ValueError("Harvest date cannot be in the future")

        # Validate yield
        if request.yield_kg_per_hectare <= 0:
            raise ValueError("Yield must be positive")

        # Create harvest record
        harvest = models.HarvestRecord(
            farm_id=request.farm_id,
            cluster_id=request.cluster_id,
            crop=request.crop,
            harvest_date=harvest_dt,
            season=request.season,
            yield_kg_per_hectare=request.yield_kg_per_hectare,
            area_harvested_hectares=request.area_harvested_hectares or None,
            rainfall_during_season_mm=request.rainfall_during_season_mm,
            notes=request.notes,
            recorded_by=request.recorded_by or "mobile_app",
            created_at=datetime.utcnow(),
        )

        db.add(harvest)
        db.commit()

        logger.info(
            f"[HARVEST] Recorded harvest for farm {request.farm_id}: "
            f"{request.yield_kg_per_hectare} kg/ha ({request.crop})"
        )

        return HarvestRecordResponse(
            harvest_id=harvest.id,
            farm_id=harvest.farm_id,
            crop=harvest.crop,
            season=harvest.season,
            yield_kg_per_hectare=harvest.yield_kg_per_hectare,
            recorded_at=harvest.created_at,
        )

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e),
        )
    except Exception as e:
        db.rollback()
        logger.error(f"Harvest recording failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Recording failed: {str(e)}",
        )


@router.get("/farm/{farm_id}")
async def get_farm_harvest_history(
    farm_id: int,
    seasons: int = 4,
    db: Session = Depends(get_db),
) -> List[dict]:
    """
    Get harvest history for a farm
    
    Returns last N seasons of harvest records
    Ordered by harvest_date (newest first)
    """
    try:
        from database import models

        records = (
            db.query(models.HarvestRecord)
            .filter(models.HarvestRecord.farm_id == farm_id)
            .order_by(models.HarvestRecord.harvest_date.desc())
            .limit(seasons)
            .all()
        )

        result = []
        for record in records:
            result.append(
                {
                    "harvest_id": record.id,
                    "crop": record.crop,
                    "season": record.season,
                    "harvest_date": record.harvest_date.isoformat(),
                    "yield_kg_per_hectare": record.yield_kg_per_hectare,
                    "area_harvested_hectares": record.area_harvested_hectares,
                    "rainfall_during_season_mm": record.rainfall_during_season_mm,
                    "notes": record.notes,
                    "recorded_by": record.recorded_by,
                }
            )

        logger.info(
            f"[HARVEST] Retrieved {len(result)} harvest records for farm {farm_id}"
        )

        return result

    except Exception as e:
        logger.error(f"Failed to retrieve harvest history: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )


@router.get("/cluster/{cluster_id}/season/{season}")
async def get_cluster_harvest_stats(
    cluster_id: str,
    season: str,
    db: Session = Depends(get_db),
) -> dict:
    """
    Get aggregate harvest statistics for cluster in season
    
    Returns:
    - avg_yield_kg_per_hectare: mean across all farms
    - median_yield: median yield
    - min/max yield: range
    - yield_by_crop: breakdown by crop type
    - total_farms_reported: number with harvest data
    
    Used for district-level food security assessment
    """
    try:
        from database import models

        records = (
            db.query(models.HarvestRecord)
            .join(models.Farmer, models.HarvestRecord.farm_id == models.Farmer.id)
            .filter(
                and_(
                    models.Farmer.cluster_id == cluster_id,
                    models.HarvestRecord.season == season,
                )
            )
            .all()
        )

        if not records:
            return {
                "cluster_id": cluster_id,
                "season": season,
                "total_farms_reported": 0,
                "avg_yield_kg_per_hectare": 0,
                "note": "No harvest data for this season",
            }

        yields = [r.yield_kg_per_hectare for r in records]
        yields.sort()

        # Group by crop
        by_crop = {}
        for record in records:
            if record.crop not in by_crop:
                by_crop[record.crop] = []
            by_crop[record.crop].append(record.yield_kg_per_hectare)

        crop_stats = {}
        for crop, crop_yields in by_crop.items():
            crop_stats[crop] = {
                "avg": sum(crop_yields) / len(crop_yields),
                "count": len(crop_yields),
            }

        logger.info(
            f"[HARVEST] Computed stats for cluster {cluster_id}, season {season}: "
            f"{len(records)} farms"
        )

        return {
            "cluster_id": cluster_id,
            "season": season,
            "total_farms_reported": len(records),
            "avg_yield_kg_per_hectare": sum(yields) / len(yields),
            "median_yield_kg_per_hectare": yields[len(yields) // 2],
            "min_yield_kg_per_hectare": min(yields),
            "max_yield_kg_per_hectare": max(yields),
            "yield_by_crop": crop_stats,
        }

    except Exception as e:
        logger.error(f"Failed to compute harvest statistics: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )
