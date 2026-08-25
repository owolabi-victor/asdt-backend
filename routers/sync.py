"""
Coordinator synchronization endpoints
Handles two-way sync between coordinator nodes and cloud backend
TIER_1_FULL and TIER_2_GPRS_ONLY connectivity tiers
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import func
from datetime import datetime, timedelta, timezone
import logging

from database.connection import get_db
from models.schemas import (
    SyncUpload,
    SyncResponse,
    SyncDownload,
    SensorReadingInput,
)
from routers.auth import get_current_coordinator
from services.soil_service import estimate_soil_state
from services.recommendation_service import (
    generate_recommendation,
    detect_compliance_gaps,
)
from services.drought_service import compute_drought_risk
from config import (
    SENSOR_READING_TTL_HOURS,
    TIER_1_FULL,
    TIER_2_GPRS_ONLY,
)

router = APIRouter(prefix="/sync", tags=["sync"])
logger = logging.getLogger(__name__)


@router.post("/upload", response_model=SyncResponse)
async def sync_upload(
    upload: SyncUpload,
    coordinator = Depends(get_current_coordinator),
    db: Session = Depends(get_db),
):
    """
    Upload sensor readings and node events from a coordinator.

    TIER_1_FULL and TIER_2_GPRS_ONLY only. Accepts:
    - sensorReadings: readings collected from the cluster's sensor nodes
    - nodeOfflineEvents: nodes the coordinator has stopped hearing from

    complianceEvents and newNodeRegistrations are accepted but not stored: the
    request schemas do not carry the fields their tables require (a compliance
    row needs a recommendation_id, a node row needs latitude and longitude), so
    there is no way to write a valid record from what the coordinator sends.
    They are reported back as rejected rather than silently dropped.
    """
    from database import models

    device_id = coordinator["device_id"]

    # The auth dependency identifies the device, not the cluster, so resolve the
    # cluster it speaks for. Fall back to the ID in the payload for coordinators
    # that have not been linked to a cluster row yet.
    cluster = (
        db.query(models.Cluster)
        .filter(models.Cluster.coordinator_node_id == device_id)
        .first()
    )
    if cluster is None:
        cluster = (
            db.query(models.Cluster)
            .filter(models.Cluster.id == upload.clusterID)
            .first()
        )
    if cluster is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No cluster found for coordinator {device_id}",
        )

    def to_naive_utc(value: datetime) -> datetime:
        """
        sensor_readings.timestamp is TIMESTAMP WITHOUT TIME ZONE, so an aware
        datetime would be converted to server local time on insert and every
        reading would be silently shifted. Normalise to UTC and drop the tzinfo
        so what is stored is what the node measured.
        """
        if value.tzinfo is None:
            return value
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    cluster_id = cluster.id
    accepted = 0
    rejected = 0
    reasons: list[str] = []

    # node_id is a foreign key, so check membership up front. Letting the insert
    # fail instead would abort the whole transaction and lose the good readings.
    known_nodes = {
        row.node_id
        for row in db.query(models.SensorNode)
        .filter(models.SensorNode.cluster_id == cluster_id)
        .all()
    }

    latest_timestamp = None

    for reading in upload.sensorReadings or []:
        if reading.nodeID not in known_nodes:
            rejected += 1
            reasons.append(f"unknown node {reading.nodeID}")
            continue

        db.add(
            models.SensorReading(
                cluster_id=cluster_id,
                node_id=reading.nodeID,
                timestamp=to_naive_utc(reading.timestamp),
                moisture=reading.moisture,
                nitrogen=reading.nitrogen,
                phosphorus=reading.phosphorus,
                potassium=reading.potassium,
                pH=reading.pH,
                temperature=reading.temperature,
                battery_voltage=reading.batteryVoltage,
            )
        )
        accepted += 1

        stamp = to_naive_utc(reading.timestamp)
        if latest_timestamp is None or stamp > latest_timestamp:
            latest_timestamp = stamp

    for offline in upload.nodeOfflineEvents or []:
        if offline.nodeID not in known_nodes:
            rejected += 1
            reasons.append(f"unknown node {offline.nodeID}")
            continue
        db.add(
            models.NodeEvent(
                cluster_id=cluster_id,
                node_id=offline.nodeID,
                event_type="offline",
                timestamp=datetime.utcnow(),
                battery_voltage=None,
            )
        )

    for _ in upload.complianceEvents or []:
        rejected += 1
        reasons.append("complianceEvents not supported: schema carries no recommendation_id")

    for _ in upload.newNodeRegistrations or []:
        rejected += 1
        reasons.append("newNodeRegistrations not supported: schema carries no coordinates")

    if latest_timestamp is not None:
        db.query(models.SensorNode).filter(
            models.SensorNode.cluster_id == cluster_id,
            models.SensorNode.node_id.in_(known_nodes),
        ).update({models.SensorNode.last_sync: latest_timestamp},
                 synchronize_session=False)

    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.error(f"Sync upload failed for cluster {cluster_id}: {exc}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Sync upload failed: {exc}",
        )

    logger.info(
        f"[SYNC] Cluster {cluster_id}: accepted {accepted}, rejected {rejected}"
    )

    return SyncResponse(
        accepted_reading_count=accepted,
        rejected_reading_count=rejected,
        rejection_reasons=reasons[:20],
        compliance_events_recorded=0,
        new_nodes_registered=0,
    )


@router.get("/download/{cluster_id}", response_model=SyncDownload)
async def sync_download(
    cluster_id: str,
    cluster = Depends(get_current_coordinator),
    db: Session = Depends(get_db),
):
    """
    Download estimates, recommendations, and alerts for cluster
    
    TIER_1_FULL and TIER_2_GPRS_ONLY only
    Returns:
    - soil_estimates: latest soil state estimates per cluster
    - recommendations: active recommendations with language variants
    - drought_alerts: active drought alerts with intervention suggestions
    - coefficients: linear regression coefficients for GP model (optional)
    - calibration: pH calibration coefficients for sensor nodes
    """
    try:
        from database import models

        coordinator_cluster_id = cluster["cluster_id"]
        if cluster_id != coordinator_cluster_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized for this cluster",
            )

        # Get latest soil estimate
        latest_estimate = (
            db.query(models.SoilStateEstimate)
            .filter(models.SoilStateEstimate.cluster_id == cluster_id)
            .order_by(models.SoilStateEstimate.timestamp.desc())
            .first()
        )

        # Get active recommendations (last 7 days)
        cutoff = datetime.utcnow() - timedelta(days=7)
        recommendations = (
            db.query(models.Recommendation)
            .filter(
                models.Recommendation.cluster_id == cluster_id,
                models.Recommendation.created_at > cutoff,
            )
            .all()
        )

        # Get active drought alerts (not resolved)
        drought_alerts = (
            db.query(models.DroughtAlert)
            .filter(
                models.DroughtAlert.cluster_id == cluster_id,
                models.DroughtAlert.resolved_at == None,
            )
            .all()
        )

        # Build response
        estimate_dict = None
        if latest_estimate:
            estimate_dict = {
                "cluster_id": latest_estimate.cluster_id,
                "timestamp": latest_estimate.timestamp.isoformat(),
                "nitrogen": latest_estimate.nitrogen_ppm,
                "phosphorus": latest_estimate.phosphorus_ppm,
                "potassium": latest_estimate.potassium_ppm,
                "pH": latest_estimate.pH,
                "soil_moisture": latest_estimate.soil_moisture_pct,
                "organic_matter": latest_estimate.organic_matter_pct,
                "confidence": latest_estimate.confidence_score,
            }

        recommendations_list = []
        for rec in recommendations:
            recommendations_list.append(
                {
                    "recommendation_id": rec.id,
                    "farm_id": rec.farm_id,
                    "text": rec.recommendation_text,
                    "priority": rec.priority,
                    "language": rec.language,
                    "created_at": rec.created_at.isoformat(),
                }
            )

        alerts_list = []
        for alert in drought_alerts:
            alerts_list.append(
                {
                    "alert_id": alert.id,
                    "cluster_id": alert.cluster_id,
                    "risk_score": alert.risk_score,
                    "days_to_critical": alert.days_to_critical_deficit,
                    "interventions": alert.suggested_interventions,
                    "created_at": alert.created_at.isoformat(),
                }
            )

        logger.info(
            f"[SYNC] Downloaded {len(recommendations_list)} recommendations, "
            f"{len(alerts_list)} alerts for cluster {cluster_id}"
        )

        return SyncDownload(
            success=True,
            server_timestamp_ms=int(datetime.utcnow().timestamp() * 1000),
            soil_estimate=estimate_dict,
            recommendations=recommendations_list,
            drought_alerts=alerts_list,
            calibration={
                "point1_pH": 4.0,
                "point1_ADC": 2048,
                "point2_pH": 7.0,
                "point2_ADC": 1638,
            },
        )

    except Exception as e:
        logger.error(f"Sync download failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Sync download failed: {str(e)}",
        )


@router.get("/register-coordinator")
async def register_coordinator(db: Session = Depends(get_db)):
    """
    First-boot registration endpoint for new coordinator nodes
    Returns initial setup including:
    - cluster_id assignment (if new)
    - WiFi configuration for local network
    - MQTT broker details
    - Backend URL for tier selection
    
    No authentication required - only called on first boot
    Coordinator provides its device key hash which is validated against backend
    """
    # This is a placeholder - in production would validate device key
    # and assign cluster_id from management interface
    return {
        "success": True,
        "message": "Coordinator registration endpoint active",
        "note": "Configure in management interface with device key",
    }


@router.post("/test-sensor-reading")
async def test_sensor_reading(
    reading: SensorReadingInput,
    db: Session = Depends(get_db),
):
    """
    Test endpoint - submit sensor reading without authentication
    For development/testing only
    
    Saves sensor reading and triggers soil state estimation
    """
    try:
        from database import models

        # Create SensorReading record
        sensor_reading = models.SensorReading(
            cluster_id=reading.cluster_id,
            node_id=reading.node_id,
            timestamp=reading.timestamp,
            moisture=reading.moisture,
            nitrogen=reading.nitrogen,
            phosphorus=reading.phosphorus,
            potassium=reading.potassium,
            pH=reading.pH,
            temperature=reading.temperature,
            battery_voltage=reading.battery_voltage if hasattr(reading, 'battery_voltage') else 4.2,
        )

        db.add(sensor_reading)
        db.commit()

        logger.info(
            f"[TEST SYNC] Received reading from {reading.node_id} in {reading.cluster_id}"
        )

        # Estimate soil state
        soil_estimates = estimate_soil_state(
            cluster_id=reading.cluster_id,
            db=db,
        )

        return {
            "success": True,
            "message": f"Sensor reading saved and soil estimated",
            "reading_id": sensor_reading.id,
            "soil_estimate": soil_estimates.dict() if soil_estimates else None,
        }

    except Exception as e:
        db.rollback()
        logger.error(f"Test sync failed: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Test sync failed: {str(e)}",
        )
