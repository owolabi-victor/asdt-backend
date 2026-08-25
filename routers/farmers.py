"""
Farmer lifecycle management endpoints
Registration, profile management, growth stage tracking, consent management
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import and_
from datetime import datetime, timedelta
import logging
from typing import List

from database.connection import get_db
from models.schemas import (
    FarmerRegistrationRequest,
    FarmerProfile,
    FarmerUpdateRequest,
    PlantingDateUpdate,
    GrowthStageOverride,
)
from routers.auth import get_current_user
from services.consent_service import record_consent_event
from config import CROP_CALENDAR, AGRO_ECOLOGICAL_ZONES

router = APIRouter(prefix="/farmers", tags=["farmers"])
logger = logging.getLogger(__name__)


def compute_growth_stage(
    crop: str, planting_date: datetime, current_date: datetime = None
) -> tuple[str, int]:
    """
    Compute growth stage based on crop calendar and days since planting
    
    Returns: (stage_name, days_in_stage)
    """
    if current_date is None:
        current_date = datetime.utcnow()

    days_since_planting = (current_date - planting_date).days

    if crop not in CROP_CALENDAR:
        return ("unknown", 0)

    calendar = CROP_CALENDAR[crop]
    cumulative_days = 0

    for stage_name, stage_info in calendar.items():
        stage_duration = stage_info.get("duration_days", 0)
        cumulative_days += stage_duration

        if days_since_planting < cumulative_days:
            days_in_stage = days_since_planting - (cumulative_days - stage_duration)
            return (stage_name, days_in_stage)

    # Crop cycle complete
    return ("harvest_ready", days_since_planting - cumulative_days)


@router.post("/register", response_model=FarmerProfile)
async def register_farmer(
    request: FarmerRegistrationRequest,
    db: Session = Depends(get_db),
):
    """
    Register new farmer with initial data
    
    Validates:
    - Phone number (E.164 format)
    - Language (en, sw, ha, am, fr)
    - Crop (must be in CROP_CALENDAR)
    - Farm size (>0 hectares)
    
    Auto-records initial consent event (data collection grant)
    """
    try:
        from database import models

        # Validate phone format (E.164: +<1-3 digits><1-14 digits>)
        if not request.phone_number.startswith("+"):
            raise ValueError("Phone must be in E.164 format (+2547...)")

        # Check for duplicate farmer
        existing = (
            db.query(models.Farmer)
            .filter(models.Farmer.phone_number == request.phone_number)
            .first()
        )
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Farmer already registered with this phone",
            )

        # Create farmer record
        farmer = models.Farmer(
            cluster_id=request.cluster_id,
            phone_number=request.phone_number,
            farmer_name=request.farmer_name,
            language=request.language,
            primary_crop=request.primary_crop,
            secondary_crop=request.secondary_crop,
            farm_size_hectares=request.farm_size_hectares,
            agro_ecological_zone=request.agro_ecological_zone,
            latitude=request.latitude,
            longitude=request.longitude,
            created_at=datetime.utcnow(),
        )

        db.add(farmer)
        db.flush()  # Get farmer ID

        # Record initial consent event (grant data collection)
        record_consent_event(
            db=db,
            farmer_id=farmer.id,
            event_type="grant",
            service="data_collection",
            details={"registration_method": "mobile_app"},
        )

        # Update farmer consent flag
        farmer.consent_data_collection = True
        db.commit()

        logger.info(f"[FARMERS] Registered farmer {farmer.id}: {farmer.farmer_name}")

        return FarmerProfile(
            farmer_id=farmer.id,
            phone_number=farmer.phone_number,
            farmer_name=farmer.farmer_name,
            language=farmer.language,
            cluster_id=farmer.cluster_id,
            primary_crop=farmer.primary_crop,
            secondary_crop=farmer.secondary_crop,
            farm_size_hectares=farmer.farm_size_hectares,
            agro_ecological_zone=farmer.agro_ecological_zone,
            latitude=farmer.latitude,
            longitude=farmer.longitude,
            growth_stage="dormant",
            days_in_stage=0,
            consent_data_collection=True,
            consent_financial_export=False,
            created_at=farmer.created_at,
        )

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e),
        )
    except Exception as e:
        db.rollback()
        logger.error(f"Farmer registration failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Registration failed: {str(e)}",
        )


@router.get("/farmer/{farm_id}", response_model=FarmerProfile)
async def get_farmer(
    farm_id: int,
    db: Session = Depends(get_db),
):
    """
    Get farmer profile with current growth stage
    
    Growth stage computed dynamically based on planting date
    """
    try:
        from database import models

        farmer = (
            db.query(models.Farmer)
            .filter(models.Farmer.id == farm_id)
            .first()
        )

        if not farmer:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Farmer not found",
            )

        # Compute growth stage
        growth_stage = "dormant"
        days_in_stage = 0

        if farmer.planting_date:
            growth_stage, days_in_stage = compute_growth_stage(
                crop=farmer.primary_crop,
                planting_date=farmer.planting_date,
            )

        return FarmerProfile(
            farmer_id=farmer.id,
            phone_number=farmer.phone_number,
            farmer_name=farmer.farmer_name,
            language=farmer.language,
            cluster_id=farmer.cluster_id,
            primary_crop=farmer.primary_crop,
            secondary_crop=farmer.secondary_crop,
            farm_size_hectares=farmer.farm_size_hectares,
            agro_ecological_zone=farmer.agro_ecological_zone,
            latitude=farmer.latitude,
            longitude=farmer.longitude,
            growth_stage=growth_stage,
            days_in_stage=days_in_stage,
            consent_data_collection=farmer.consent_data_collection,
            consent_financial_export=farmer.consent_financial_export,
            created_at=farmer.created_at,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get farmer {farm_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )


@router.put("/farmer/{farm_id}/profile")
async def update_farmer_profile(
    farm_id: int,
    request: FarmerUpdateRequest,
    db: Session = Depends(get_db),
):
    """
    Update farmer profile (crop, farm size, language, secondary crop)
    Does NOT update planting date (use separate endpoint)
    """
    try:
        from database import models

        farmer = (
            db.query(models.Farmer)
            .filter(models.Farmer.id == farm_id)
            .first()
        )

        if not farmer:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Farmer not found",
            )

        # Update fields if provided
        if request.language:
            farmer.language = request.language
        if request.primary_crop:
            farmer.primary_crop = request.primary_crop
        if request.secondary_crop:
            farmer.secondary_crop = request.secondary_crop
        if request.farm_size_hectares:
            farmer.farm_size_hectares = request.farm_size_hectares

        db.commit()

        logger.info(f"[FARMERS] Updated profile for farmer {farm_id}")

        return {
            "success": True,
            "message": "Profile updated",
            "farmer_id": farm_id,
        }

    except Exception as e:
        db.rollback()
        logger.error(f"Failed to update farmer {farm_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )


@router.post("/farmer/{farm_id}/planting-date")
async def update_planting_date(
    farm_id: int,
    request: PlantingDateUpdate,
    db: Session = Depends(get_db),
):
    """
    Set or update planting date for farmer's primary crop
    
    Automatically computes and stores growth stage at registration time
    Growth stage continues to be computed dynamically from this date
    """
    try:
        from database import models

        farmer = (
            db.query(models.Farmer)
            .filter(models.Farmer.id == farm_id)
            .first()
        )

        if not farmer:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Farmer not found",
            )

        # Set planting date
        planting_dt = datetime.fromisoformat(request.planting_date)
        farmer.planting_date = planting_dt

        # Compute initial growth stage
        growth_stage, days_in_stage = compute_growth_stage(
            crop=farmer.primary_crop,
            planting_date=planting_dt,
        )

        farmer.growth_stage = growth_stage
        db.commit()

        logger.info(
            f"[FARMERS] Set planting date for farmer {farm_id}: {request.planting_date} "
            f"(stage: {growth_stage})"
        )

        return {
            "success": True,
            "farmer_id": farm_id,
            "planting_date": request.planting_date,
            "growth_stage": growth_stage,
            "days_in_stage": days_in_stage,
        }

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid date format: {str(e)}",
        )
    except Exception as e:
        db.rollback()
        logger.error(f"Failed to update planting date for farmer {farm_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )


@router.post("/farmer/{farm_id}/growth-stage")
async def override_growth_stage(
    farm_id: int,
    request: GrowthStageOverride,
    db: Session = Depends(get_db),
):
    """
    Manual override of growth stage (for extension worker corrections)
    
    Records the override event in audit log
    """
    try:
        from database import models

        farmer = (
            db.query(models.Farmer)
            .filter(models.Farmer.id == farm_id)
            .first()
        )

        if not farmer:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Farmer not found",
            )

        # Store previous stage for audit
        previous_stage = farmer.growth_stage

        # Set manual override
        farmer.growth_stage = request.growth_stage
        farmer.growth_stage_override = True
        farmer.growth_stage_override_at = datetime.utcnow()
        farmer.growth_stage_override_reason = request.reason

        db.commit()

        logger.info(
            f"[FARMERS] Manual growth stage override for farmer {farm_id}: "
            f"{previous_stage} → {request.growth_stage} (reason: {request.reason})"
        )

        return {
            "success": True,
            "farmer_id": farm_id,
            "previous_stage": previous_stage,
            "new_stage": request.growth_stage,
            "override_reason": request.reason,
        }

    except Exception as e:
        db.rollback()
        logger.error(f"Failed to override growth stage for farmer {farm_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )


@router.get("/cluster/{cluster_id}/farmers")
async def get_cluster_farmers(
    cluster_id: str,
    db: Session = Depends(get_db),
) -> List[FarmerProfile]:
    """
    Get all farmers in a cluster with their current growth stages
    Used by extension workers and dashboards
    """
    try:
        from database import models

        farmers = (
            db.query(models.Farmer)
            .filter(models.Farmer.cluster_id == cluster_id)
            .all()
        )

        result = []
        for farmer in farmers:
            growth_stage = "dormant"
            days_in_stage = 0

            if farmer.planting_date:
                growth_stage, days_in_stage = compute_growth_stage(
                    crop=farmer.primary_crop,
                    planting_date=farmer.planting_date,
                )

            result.append(
                FarmerProfile(
                    farmer_id=farmer.id,
                    phone_number=farmer.phone_number,
                    farmer_name=farmer.farmer_name,
                    language=farmer.language,
                    cluster_id=farmer.cluster_id,
                    primary_crop=farmer.primary_crop,
                    secondary_crop=farmer.secondary_crop,
                    farm_size_hectares=farmer.farm_size_hectares,
                    agro_ecological_zone=farmer.agro_ecological_zone,
                    latitude=farmer.latitude,
                    longitude=farmer.longitude,
                    growth_stage=growth_stage,
                    days_in_stage=days_in_stage,
                    consent_data_collection=farmer.consent_data_collection,
                    consent_financial_export=farmer.consent_financial_export,
                    created_at=farmer.created_at,
                )
            )

        logger.info(f"[FARMERS] Retrieved {len(result)} farmers from cluster {cluster_id}")

        return result

    except Exception as e:
        logger.error(f"Failed to get cluster farmers: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )
