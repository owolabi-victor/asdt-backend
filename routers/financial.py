"""
Financial data export endpoints
Consent-protected cluster-level data exports for financing institutions
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import and_, func
from datetime import datetime, timedelta
import logging
import hmac
import hashlib
import csv
import io

from database.connection import get_db
from services.consent_service import verify_consent_for_financial_export

router = APIRouter(prefix="/financial", tags=["financial"])
logger = logging.getLogger(__name__)


@router.post("/export")
async def generate_financial_export(
    cluster_id: str,
    season: str,
    consent_verification_hash: str,
    db: Session = Depends(get_db),
):
    """
    Generate financial export for cluster
    
    Requires:
    - All farmers in cluster must have granted consent_financial_export
    - Verification hash must match HMAC-SHA256(cluster_id + season + secret)
    
    Exports include:
    - Farm production data (harvest records)
    - Soil health metrics (estimates)
    - Compliance with recommendations
    - Input costs (from market data)
    
    Data format: CSV with one row per farmer
    File expires after 48 hours (for security)
    """
    try:
        from database import models

        # Verify consent for all farmers in cluster
        farmers = (
            db.query(models.Farmer)
            .filter(models.Farmer.cluster_id == cluster_id)
            .all()
        )

        if not farmers:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No farmers in cluster",
            )

        # Check all have financial export consent
        for farmer in farmers:
            if not farmer.consent_financial_export:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Farmer {farmer.id} has not consented to financial export",
                )

        # Verify consent hash
        verify_consent_for_financial_export(
            cluster_id=cluster_id,
            season=season,
            provided_hash=consent_verification_hash,
        )

        # Gather export data
        export_rows = []

        for farmer in farmers:
            # Get latest harvest for season
            harvest = (
                db.query(models.HarvestRecord)
                .filter(
                    and_(
                        models.HarvestRecord.farm_id == farmer.id,
                        models.HarvestRecord.season == season,
                    )
                )
                .order_by(models.HarvestRecord.harvest_date.desc())
                .first()
            )

            # Get latest soil estimate
            soil = (
                db.query(models.SoilStateEstimate)
                .filter(models.SoilStateEstimate.cluster_id == cluster_id)
                .order_by(models.SoilStateEstimate.timestamp.desc())
                .first()
            )

            # Count recommendations acknowledged
            recs = (
                db.query(models.Recommendation)
                .filter(models.Recommendation.farm_id == farmer.id)
                .all()
            )

            acks = sum(
                1
                for r in recs
                if db.query(models.RecommendationAcknowledgement)
                .filter(models.RecommendationAcknowledgement.recommendation_id == r.id)
                .first()
            )

            export_rows.append(
                {
                    "farmer_id": farmer.id,
                    "farmer_name": farmer.farmer_name,
                    "phone_number": farmer.phone_number,
                    "cluster_id": farmer.cluster_id,
                    "primary_crop": farmer.primary_crop,
                    "farm_size_hectares": farmer.farm_size_hectares,
                    "season": season,
                    "yield_kg_per_hectare": harvest.yield_kg_per_hectare if harvest else "",
                    "harvest_date": harvest.harvest_date.isoformat() if harvest else "",
                    "soil_nitrogen_ppm": soil.nitrogen_ppm if soil else "",
                    "soil_phosphorus_ppm": soil.phosphorus_ppm if soil else "",
                    "soil_potassium_ppm": soil.potassium_ppm if soil else "",
                    "soil_pH": soil.pH if soil else "",
                    "recommendations_received": len(recs),
                    "recommendations_acknowledged": acks,
                    "compliance_rate_percent": (acks / len(recs) * 100) if recs else 0,
                }
            )

        # Create financial export record
        export = models.FinancialExport(
            cluster_id=cluster_id,
            season=season,
            created_at=datetime.utcnow(),
            expires_at=datetime.utcnow() + timedelta(hours=48),
            farmer_count=len(farmers),
            status="active",
        )

        db.add(export)
        db.flush()

        # Generate CSV
        csv_buffer = io.StringIO()
        if export_rows:
            writer = csv.DictWriter(csv_buffer, fieldnames=export_rows[0].keys())
            writer.writeheader()
            writer.writerows(export_rows)

        logger.info(
            f"[FINANCIAL] Generated export {export.id} for cluster {cluster_id}, "
            f"season {season} ({len(export_rows)} farmers)"
        )

        return {
            "success": True,
            "export_id": export.id,
            "cluster_id": cluster_id,
            "season": season,
            "farmer_count": len(farmers),
            "created_at": export.created_at.isoformat(),
            "expires_at": export.expires_at.isoformat(),
            "csv_preview": csv_buffer.getvalue()[:500] + "..." if csv_buffer.getvalue() else "",
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Financial export generation failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Export failed: {str(e)}",
        )


@router.get("/export/{export_id}/csv")
async def download_financial_export(
    export_id: int,
    db: Session = Depends(get_db),
):
    """
    Download generated financial export as CSV file
    
    Requires valid export_id and export must not have expired
    Returns complete CSV data for import into financing systems
    """
    try:
        from database import models

        export = (
            db.query(models.FinancialExport)
            .filter(models.FinancialExport.id == export_id)
            .first()
        )

        if not export:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Export not found",
            )

        if export.expires_at < datetime.utcnow():
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="Export has expired",
            )

        # Regenerate export data
        farmers = (
            db.query(models.Farmer)
            .filter(models.Farmer.cluster_id == export.cluster_id)
            .all()
        )

        export_rows = []

        for farmer in farmers:
            harvest = (
                db.query(models.HarvestRecord)
                .filter(
                    and_(
                        models.HarvestRecord.farm_id == farmer.id,
                        models.HarvestRecord.season == export.season,
                    )
                )
                .order_by(models.HarvestRecord.harvest_date.desc())
                .first()
            )

            soil = (
                db.query(models.SoilStateEstimate)
                .filter(models.SoilStateEstimate.cluster_id == export.cluster_id)
                .order_by(models.SoilStateEstimate.timestamp.desc())
                .first()
            )

            recs = (
                db.query(models.Recommendation)
                .filter(models.Recommendation.farm_id == farmer.id)
                .all()
            )

            acks = sum(
                1
                for r in recs
                if db.query(models.RecommendationAcknowledgement)
                .filter(models.RecommendationAcknowledgement.recommendation_id == r.id)
                .first()
            )

            export_rows.append(
                {
                    "farmer_id": farmer.id,
                    "farmer_name": farmer.farmer_name,
                    "phone_number": farmer.phone_number,
                    "cluster_id": farmer.cluster_id,
                    "primary_crop": farmer.primary_crop,
                    "farm_size_hectares": farmer.farm_size_hectares,
                    "season": export.season,
                    "yield_kg_per_hectare": harvest.yield_kg_per_hectare if harvest else "",
                    "harvest_date": harvest.harvest_date.isoformat() if harvest else "",
                    "soil_nitrogen_ppm": soil.nitrogen_ppm if soil else "",
                    "soil_phosphorus_ppm": soil.phosphorus_ppm if soil else "",
                    "soil_potassium_ppm": soil.potassium_ppm if soil else "",
                    "soil_pH": soil.pH if soil else "",
                    "recommendations_received": len(recs),
                    "recommendations_acknowledged": acks,
                    "compliance_rate_percent": (acks / len(recs) * 100) if recs else 0,
                }
            )

        # Generate CSV
        csv_buffer = io.StringIO()
        if export_rows:
            writer = csv.DictWriter(csv_buffer, fieldnames=export_rows[0].keys())
            writer.writeheader()
            writer.writerows(export_rows)

        csv_content = csv_buffer.getvalue()

        logger.info(
            f"[FINANCIAL] Downloaded export {export_id} for cluster {export.cluster_id}"
        )

        return {
            "success": True,
            "export_id": export_id,
            "cluster_id": export.cluster_id,
            "season": export.season,
            "farmer_count": len(farmers),
            "csv_data": csv_content,
            "filename": f"cluster_{export.cluster_id}_season_{export.season}.csv",
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to download export: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )
