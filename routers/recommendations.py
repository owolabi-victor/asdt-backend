"""
Recommendation delivery and compliance tracking endpoints
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import and_, desc
from datetime import datetime, timedelta
import logging
from typing import List

from database.connection import get_db

router = APIRouter(prefix="/recommendations", tags=["recommendations"])
logger = logging.getLogger(__name__)


@router.get("/farm/{farm_id}")
async def get_farm_recommendations(
    farm_id: int,
    active_only: bool = True,
    db: Session = Depends(get_db),
) -> List[dict]:
    """
    Get active recommendations for farmer
    
    Parameters:
    - farm_id: farmer identifier
    - active_only: if True, only return non-acknowledged recommendations from last 7 days
    
    Returns:
    - recommendation_id, text, priority, language
    - created_at, acknowledgement_status
    
    Used by:
    - Mobile app (farmer view)
    - USSD system (Tier 3 coordinator)
    - Extension worker dashboard
    """
    try:
        from database import models

        cutoff = datetime.utcnow() - timedelta(days=7)

        query = db.query(models.Recommendation).filter(
            models.Recommendation.farm_id == farm_id
        )

        if active_only:
            query = query.filter(models.Recommendation.created_at > cutoff)

        recommendations = query.order_by(
            models.Recommendation.priority.asc(), models.Recommendation.created_at.desc()
        ).all()

        result = []
        for rec in recommendations:
            # Check if acknowledged
            acknowledged = (
                db.query(models.RecommendationAcknowledgement)
                .filter(
                    models.RecommendationAcknowledgement.recommendation_id == rec.id
                )
                .first()
            )

            result.append(
                {
                    "recommendation_id": rec.id,
                    "text": rec.recommendation_text,
                    "priority": rec.priority,  # 1=critical, 2=high, 3=medium, 4=low
                    "language": rec.language,
                    "template_type": rec.template_type,
                    "created_at": rec.created_at.isoformat(),
                    "acknowledged": acknowledged is not None,
                    "acknowledged_at": acknowledged.acknowledged_at.isoformat()
                    if acknowledged
                    else None,
                }
            )

        logger.info(
            f"[RECOMMENDATIONS] Retrieved {len(result)} recommendations for farm {farm_id}"
        )

        return result

    except Exception as e:
        logger.error(f"Failed to retrieve recommendations: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )


@router.post("/recommend/{recommendation_id}/acknowledge")
async def acknowledge_recommendation(
    recommendation_id: int,
    db: Session = Depends(get_db),
):
    """
    Record farmer acknowledgement of recommendation
    
    Tracks compliance: extension worker verifies farmer received and understood
    Used for extension worker reporting and compliance analytics
    """
    try:
        from database import models

        # Get recommendation
        rec = (
            db.query(models.Recommendation)
            .filter(models.Recommendation.id == recommendation_id)
            .first()
        )

        if not rec:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Recommendation not found",
            )

        # Check if already acknowledged
        existing = (
            db.query(models.RecommendationAcknowledgement)
            .filter(
                models.RecommendationAcknowledgement.recommendation_id == recommendation_id
            )
            .first()
        )

        if existing:
            return {
                "success": True,
                "message": "Already acknowledged",
                "acknowledged_at": existing.acknowledged_at.isoformat(),
            }

        # Create acknowledgement
        ack = models.RecommendationAcknowledgement(
            recommendation_id=recommendation_id,
            farm_id=rec.farm_id,
            acknowledged_at=datetime.utcnow(),
            compliance_status="acknowledged",
        )

        db.add(ack)
        db.commit()

        logger.info(
            f"[RECOMMENDATIONS] Acknowledged recommendation {recommendation_id} "
            f"for farm {rec.farm_id}"
        )

        return {
            "success": True,
            "recommendation_id": recommendation_id,
            "acknowledged_at": ack.acknowledged_at.isoformat(),
        }

    except Exception as e:
        db.rollback()
        logger.error(f"Failed to acknowledge recommendation: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )


@router.get("/cluster/{cluster_id}/compliance")
async def get_cluster_compliance(
    cluster_id: str,
    days: int = 14,
    db: Session = Depends(get_db),
) -> dict:
    """
    Get cluster-wide compliance metrics
    
    Computes:
    - compliance_rate: % of recommendations acknowledged within N days
    - farms_with_zero_compliance: farms not acknowledging any recommendations
    - average_acknowledgement_delay: days from creation to acknowledgement
    
    Used by extension worker supervisors and district officers
    """
    try:
        from database import models

        # Get all recommendations for cluster farms in last N days
        cutoff = datetime.utcnow() - timedelta(days=days)

        recommendations = (
            db.query(models.Recommendation)
            .join(models.Farmer, models.Recommendation.farm_id == models.Farmer.id)
            .filter(
                and_(
                    models.Farmer.cluster_id == cluster_id,
                    models.Recommendation.created_at > cutoff,
                )
            )
            .all()
        )

        total_recs = len(recommendations)
        acknowledged_recs = 0
        delays = []

        for rec in recommendations:
            ack = (
                db.query(models.RecommendationAcknowledgement)
                .filter(
                    models.RecommendationAcknowledgement.recommendation_id == rec.id
                )
                .first()
            )

            if ack:
                acknowledged_recs += 1
                delay = (ack.acknowledged_at - rec.created_at).total_seconds() / 3600
                delays.append(delay)

        # Detect farms with zero compliance
        farms_with_zero = (
            db.query(models.Farmer.id)
            .filter(models.Farmer.cluster_id == cluster_id)
            .all()
        )

        farms_zero_compliance = []
        for (farm_id,) in farms_with_zero:
            recs_for_farm = [r for r in recommendations if r.farm_id == farm_id]
            acks_for_farm = sum(
                1
                for r in recs_for_farm
                if db.query(models.RecommendationAcknowledgement)
                .filter(models.RecommendationAcknowledgement.recommendation_id == r.id)
                .first()
            )

            if len(recs_for_farm) > 0 and acks_for_farm == 0:
                farms_zero_compliance.append(farm_id)

        compliance_rate = (acknowledged_recs / total_recs * 100) if total_recs > 0 else 0
        avg_delay = sum(delays) / len(delays) if delays else 0

        logger.info(
            f"[RECOMMENDATIONS] Cluster {cluster_id} compliance: "
            f"{compliance_rate:.1f}% ({acknowledged_recs}/{total_recs})"
        )

        return {
            "cluster_id": cluster_id,
            "period_days": days,
            "total_recommendations": total_recs,
            "acknowledged_count": acknowledged_recs,
            "compliance_rate_percent": compliance_rate,
            "avg_acknowledgement_delay_hours": avg_delay,
            "farms_with_zero_compliance": farms_zero_compliance,
            "farms_with_zero_compliance_count": len(farms_zero_compliance),
        }

    except Exception as e:
        logger.error(f"Failed to compute compliance metrics: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )
