"""
Drought alert management endpoints
Active drought alerts, risk scores, suggested interventions
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import and_, desc
from datetime import datetime, timedelta
import logging
from typing import List

from database.connection import get_db

router = APIRouter(prefix="/drought", tags=["drought"])
logger = logging.getLogger(__name__)


@router.get("/alerts/cluster/{cluster_id}")
async def get_cluster_drought_alerts(
    cluster_id: str,
    active_only: bool = True,
    db: Session = Depends(get_db),
) -> List[dict]:
    """
    Get drought alerts for cluster
    
    Parameters:
    - cluster_id: cluster identifier
    - active_only: if True, only return unresolved alerts
    
    Returns:
    - alert_id, cluster_id, risk_score (0-1)
    - days_to_critical_deficit
    - suggested_interventions (irrigation, mulching, etc.)
    - created_at, resolved_at
    
    Risk score interpretation:
    - 0.0-0.3: low risk (no action)
    - 0.3-0.7: medium risk (monitor, prepare)
    - 0.7-1.0: high risk (intervene immediately)
    """
    try:
        from database import models

        query = db.query(models.DroughtAlert).filter(
            models.DroughtAlert.cluster_id == cluster_id
        )

        if active_only:
            query = query.filter(models.DroughtAlert.resolved_at == None)

        alerts = query.order_by(
            models.DroughtAlert.risk_score.desc(), models.DroughtAlert.created_at.desc()
        ).all()

        result = []
        for alert in alerts:
            result.append(
                {
                    "alert_id": alert.id,
                    "cluster_id": alert.cluster_id,
                    "risk_score": alert.risk_score,
                    "risk_category": "high"
                    if alert.risk_score > 0.7
                    else "medium"
                    if alert.risk_score > 0.3
                    else "low",
                    "days_to_critical_deficit": alert.days_to_critical_deficit,
                    "suggested_interventions": alert.suggested_interventions,
                    "rainfall_forecast_14d_mm": alert.rainfall_forecast_14d_mm,
                    "soil_water_deficit_mm": alert.soil_water_deficit_mm,
                    "created_at": alert.created_at.isoformat(),
                    "resolved_at": alert.resolved_at.isoformat()
                    if alert.resolved_at
                    else None,
                }
            )

        logger.info(
            f"[DROUGHT] Retrieved {len(result)} drought alerts for cluster {cluster_id}"
        )

        return result

    except Exception as e:
        logger.error(f"Failed to retrieve drought alerts: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )


@router.post("/alerts/{alert_id}/resolve")
async def resolve_drought_alert(
    alert_id: int,
    resolution_notes: str = None,
    db: Session = Depends(get_db),
):
    """
    Mark drought alert as resolved
    
    Extension worker marks alert resolved after:
    - Rainfall received (sufficient to restore soil water)
    - Intervention implemented and verified
    - Seasonal transition (end of drought season)
    
    Records resolution timestamp and notes for audit trail
    """
    try:
        from database import models

        alert = (
            db.query(models.DroughtAlert)
            .filter(models.DroughtAlert.id == alert_id)
            .first()
        )

        if not alert:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Alert not found",
            )

        if alert.resolved_at:
            return {
                "success": True,
                "message": "Already resolved",
                "resolved_at": alert.resolved_at.isoformat(),
            }

        alert.resolved_at = datetime.utcnow()
        alert.resolution_notes = resolution_notes or "Resolved by extension worker"

        db.commit()

        logger.info(
            f"[DROUGHT] Resolved alert {alert_id} for cluster {alert.cluster_id}"
        )

        return {
            "success": True,
            "alert_id": alert_id,
            "resolved_at": alert.resolved_at.isoformat(),
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Failed to resolve drought alert: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )


@router.get("/summary/cluster/{cluster_id}")
async def get_drought_summary(
    cluster_id: str,
    db: Session = Depends(get_db),
) -> dict:
    """
    Get drought situation summary for cluster
    
    Returns:
    - active_alerts_count: number of unresolved alerts
    - high_risk_count: alerts with risk_score > 0.7
    - average_risk_score: mean risk across active alerts
    - days_until_critical_average: mean days to critical condition
    - cluster_drought_resilience_score: computed from soil properties
    
    Used for district food security assessment
    """
    try:
        from database import models

        active_alerts = (
            db.query(models.DroughtAlert)
            .filter(
                and_(
                    models.DroughtAlert.cluster_id == cluster_id,
                    models.DroughtAlert.resolved_at == None,
                )
            )
            .all()
        )

        if not active_alerts:
            return {
                "cluster_id": cluster_id,
                "active_alerts_count": 0,
                "high_risk_count": 0,
                "average_risk_score": 0.0,
                "status": "no_active_drought_alerts",
            }

        high_risk = sum(1 for a in active_alerts if a.risk_score > 0.7)
        avg_risk = sum(a.risk_score for a in active_alerts) / len(active_alerts)
        avg_days = (
            sum(a.days_to_critical_deficit for a in active_alerts)
            / len(active_alerts)
        )

        logger.info(
            f"[DROUGHT] Summary for cluster {cluster_id}: "
            f"{len(active_alerts)} active alerts, {avg_risk:.2f} avg risk"
        )

        return {
            "cluster_id": cluster_id,
            "active_alerts_count": len(active_alerts),
            "high_risk_count": high_risk,
            "average_risk_score": avg_risk,
            "days_until_critical_average": avg_days,
            "status": "high_drought_risk"
            if avg_risk > 0.7
            else "moderate_drought_risk"
            if avg_risk > 0.3
            else "low_drought_risk",
        }

    except Exception as e:
        logger.error(f"Failed to compute drought summary: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )
