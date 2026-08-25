"""
Extension worker tools and dashboard endpoints
Compliance checking, farm monitoring, assessment recording
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import and_, func
from datetime import datetime, timedelta
import logging

from database.connection import get_db
from routers.farmers import compute_growth_stage

router = APIRouter(prefix="/extension", tags=["extension"])
logger = logging.getLogger(__name__)


@router.get("/dashboard/{cluster_id}")
async def get_extension_dashboard(
    cluster_id: str,
    db: Session = Depends(get_db),
):
    """
    Get extension worker dashboard for their assigned cluster
    
    Returns:
    - farmer_count: total farmers in cluster
    - farms_pending_compliance: farms with recommendations not acknowledged in 14 days
    - drought_alerts_active: unresolved drought alerts
    - compliance_rate: % of active recommendations acknowledged
    - recommendations_unacknowledged: count needing follow-up
    
    Used for daily work prioritization
    """
    try:
        from database import models

        # Get cluster farmers
        farmers = (
            db.query(models.Farmer)
            .filter(models.Farmer.cluster_id == cluster_id)
            .all()
        )

        farmer_count = len(farmers)

        # Find farms with pending compliance (no acknowledgements in 14 days)
        cutoff = datetime.utcnow() - timedelta(days=14)

        pending_compliance_farms = []
        for farmer in farmers:
            recs = (
                db.query(models.Recommendation)
                .filter(
                    and_(
                        models.Recommendation.farm_id == farmer.id,
                        models.Recommendation.created_at > cutoff,
                    )
                )
                .all()
            )

            if recs:
                acks = sum(
                    1
                    for r in recs
                    if db.query(models.RecommendationAcknowledgement)
                    .filter(
                        models.RecommendationAcknowledgement.recommendation_id == r.id
                    )
                    .first()
                )

                if acks == 0:
                    pending_compliance_farms.append(
                        {
                            "farmer_id": farmer.id,
                            "farmer_name": farmer.farmer_name,
                            "phone_number": farmer.phone_number,
                            "recommendation_count": len(recs),
                        }
                    )

        # Get active drought alerts
        drought_alerts = (
            db.query(models.DroughtAlert)
            .filter(
                and_(
                    models.DroughtAlert.cluster_id == cluster_id,
                    models.DroughtAlert.resolved_at == None,
                )
            )
            .all()
        )

        # Compute compliance rate
        all_recs = (
            db.query(models.Recommendation)
            .filter(
                models.Recommendation.cluster_id == cluster_id,
                models.Recommendation.created_at > cutoff,
            )
            .all()
        )

        if all_recs:
            acks_count = sum(
                1
                for r in all_recs
                if db.query(models.RecommendationAcknowledgement)
                .filter(models.RecommendationAcknowledgement.recommendation_id == r.id)
                .first()
            )
            compliance_rate = acks_count / len(all_recs) * 100
        else:
            compliance_rate = 0

        logger.info(
            f"[EXTENSION] Generated dashboard for cluster {cluster_id}: "
            f"{farmer_count} farmers, {len(pending_compliance_farms)} pending compliance"
        )

        return {
            "cluster_id": cluster_id,
            "farmer_count": farmer_count,
            "farms_pending_compliance": pending_compliance_farms,
            "farms_pending_compliance_count": len(pending_compliance_farms),
            "drought_alerts_active": len(drought_alerts),
            "compliance_rate_percent": compliance_rate,
            "recommendations_unacknowledged": len(all_recs)
            - (acks_count if all_recs else 0),
        }

    except Exception as e:
        logger.error(f"Failed to generate extension dashboard: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )


@router.post("/compliance-check/{farm_id}")
async def record_compliance_check(
    farm_id: int,
    check_data: dict,
    db: Session = Depends(get_db),
):
    """
    Record extension worker compliance check visit
    
    Records:
    - farm_id: which farm was visited
    - recommendation_ids: which recommendations were discussed
    - farmer_understanding: did farmer understand recommendation? (yes/no/partial)
    - implementation_status: not_started/in_progress/completed
    - barriers: any implementation barriers encountered
    - follow_up_needed: bool
    
    Creates acknowledgement records for verified recommendations
    """
    try:
        from database import models

        farmer = (
            db.query(models.Farmer).filter(models.Farmer.id == farm_id).first()
        )

        if not farmer:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Farmer not found",
            )

        # Process each recommendation discussed
        acknowledged_count = 0

        for rec_id in check_data.get("recommendation_ids", []):
            rec = (
                db.query(models.Recommendation)
                .filter(models.Recommendation.id == rec_id)
                .first()
            )

            if not rec:
                continue

            # Check if already acknowledged
            existing = (
                db.query(models.RecommendationAcknowledgement)
                .filter(
                    models.RecommendationAcknowledgement.recommendation_id == rec_id
                )
                .first()
            )

            if not existing and check_data.get("farmer_understanding") != "no":
                # Create acknowledgement if farmer understands
                ack = models.RecommendationAcknowledgement(
                    recommendation_id=rec_id,
                    farm_id=farm_id,
                    acknowledged_at=datetime.utcnow(),
                    compliance_status=check_data.get("implementation_status", "acknowledged"),
                )

                db.add(ack)
                acknowledged_count += 1

        db.commit()

        logger.info(
            f"[EXTENSION] Recorded compliance check for farm {farm_id}: "
            f"{acknowledged_count} recommendations acknowledged"
        )

        return {
            "success": True,
            "farm_id": farm_id,
            "recommendations_acknowledged": acknowledged_count,
            "follow_up_needed": check_data.get("follow_up_needed", False),
            "timestamp": datetime.utcnow().isoformat(),
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Failed to record compliance check: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )


@router.get("/farmers/{cluster_id}/growth-stage")
async def get_farmers_growth_stages(
    cluster_id: str,
    db: Session = Depends(get_db),
) -> list:
    """
    Get growth stage status for all farmers in cluster
    
    Useful for extension worker planning interventions by growth stage
    Returns farmers grouped by crop and growth stage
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
                {
                    "farmer_id": farmer.id,
                    "farmer_name": farmer.farmer_name,
                    "primary_crop": farmer.primary_crop,
                    "growth_stage": growth_stage,
                    "days_in_stage": days_in_stage,
                    "farm_size_hectares": farmer.farm_size_hectares,
                    "latitude": farmer.latitude,
                    "longitude": farmer.longitude,
                }
            )

        # Sort by growth stage for prioritization
        stage_order = {
            "dormant": 0,
            "germination": 1,
            "vegetative": 2,
            "flowering": 3,
            "fruiting": 4,
            "maturation": 5,
            "harvest_ready": 6,
        }

        result.sort(
            key=lambda x: (stage_order.get(x["growth_stage"], 999), -x["days_in_stage"])
        )

        logger.info(
            f"[EXTENSION] Retrieved growth stages for {len(result)} farmers "
            f"in cluster {cluster_id}"
        )

        return result

    except Exception as e:
        logger.error(f"Failed to retrieve growth stages: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )
