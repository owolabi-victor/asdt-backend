"""
Soil estimation agent
Responsible for generating soil state estimates using GP models
Prepares bids based on sensor data freshness and calibration quality
"""

from typing import Any, Dict, Optional
from datetime import datetime, timedelta
import logging
import asyncio

from agents.base_agent import BaseAgent, Bid, ContractResult
from services.soil_service import estimate_soil_state

logger = logging.getLogger(__name__)


class SoilAgent(BaseAgent):
    """
    Soil estimation agent using Gaussian Process models
    
    Bid value based on:
    - Sensor data freshness (0 hours → 1.0, 72 hours → 0.0)
    - Calibration sample recency (recent samples → higher bid)
    - Sentinel-2 satellite data availability
    
    Output: Soil state estimates with confidence scores
    """

    def __init__(self):
        super().__init__(name="soil_agent", timeout_seconds=30.0)

    async def prepare_bid(self, task_context: Dict[str, Any]) -> Optional[Bid]:
        """
        Prepare bid for soil estimation
        
        task_context should contain:
        - cluster_id: cluster to estimate
        - timestamp: current time
        
        Bid value indicates confidence in estimation based on data freshness
        """
        try:
            cluster_id = task_context.get("cluster_id")
            if not cluster_id:
                logger.warning("[SoilAgent] No cluster_id in task context")
                return None

            # Check sensor data freshness
            from database import models
            from database.connection import SessionLocal

            db = SessionLocal()

            try:
                # Get latest sensor readings
                latest_reading = (
                    db.query(models.SensorReading)
                    .filter(models.SensorReading.cluster_id == cluster_id)
                    .order_by(models.SensorReading.timestamp.desc())
                    .first()
                )

                if not latest_reading:
                    logger.warning(f"[SoilAgent] No sensor data for cluster {cluster_id}")
                    return None

                # Calculate sensor freshness score
                hours_since_reading = (
                    datetime.utcnow() - latest_reading.timestamp
                ).total_seconds() / 3600

                if hours_since_reading <= 24:
                    sensor_freshness_score = 1.0
                elif hours_since_reading <= 72:
                    sensor_freshness_score = 1.0 - (hours_since_reading - 24) / 48
                else:
                    sensor_freshness_score = 0.0

                # Check calibration sample recency
                latest_calibration = (
                    db.query(models.CalibrationSample)
                    .filter(models.CalibrationSample.cluster_id == cluster_id)
                    .order_by(models.CalibrationSample.created_at.desc())
                    .first()
                )

                calibration_score = 0.7 if latest_calibration else 0.5

                # Check Sentinel-2 availability
                sentinel_data = (
                    db.query(models.Sentinel2Observation)
                    .filter(models.Sentinel2Observation.cluster_id == cluster_id)
                    .order_by(models.Sentinel2Observation.observation_date.desc())
                    .first()
                )

                if sentinel_data:
                    days_since_sat = (
                        datetime.utcnow() - sentinel_data.observation_date
                    ).days
                    sentinel_score = 1.0 if days_since_sat <= 14 else 0.5
                else:
                    sentinel_score = 0.0

                # Compute overall bid value as weighted average
                bid_value = (
                    0.5 * sensor_freshness_score
                    + 0.3 * calibration_score
                    + 0.2 * sentinel_score
                )

                # Apply reliability adjustment
                adjusted_bid = self.adjust_bid_value(bid_value)

                logger.info(
                    f"[SoilAgent] Bid prepared for cluster {cluster_id}: "
                    f"raw={bid_value:.3f}, adjusted={adjusted_bid:.3f}"
                )

                return Bid(
                    agent_name=self.name,
                    bid_value=adjusted_bid,
                    recommendation={
                        "agent": "soil_agent",
                        "action": "estimate_soil_state",
                        "cluster_id": cluster_id,
                    },
                    metadata={
                        "sensor_freshness_hours": hours_since_reading,
                        "sensor_freshness_score": sensor_freshness_score,
                        "calibration_available": latest_calibration is not None,
                        "sentinel_available": sentinel_data is not None,
                    },
                    timestamp=datetime.utcnow(),
                    reliability_score=self.get_current_reliability(),
                )

            finally:
                db.close()

        except asyncio.TimeoutError:
            await self.timeout_handler("prepare_bid", self.timeout_seconds)
            return None
        except Exception as e:
            logger.error(f"[SoilAgent] Bid preparation failed: {e}")
            return None

    async def execute_action(self, bid: Bid) -> ContractResult:
        """
        Execute soil state estimation
        
        Calls soil_service.estimate_soil_state() with cluster data
        Returns estimated soil parameters with confidence scores
        """
        try:
            import time

            start_time = time.time()

            cluster_id = bid.recommendation.get("cluster_id")

            # estimate_soil_state is synchronous and needs a session; prepare_bid
            # opens one the same way. Awaiting it, or omitting db, made every
            # execution fail before the estimate was ever produced.
            from database.connection import SessionLocal

            db = SessionLocal()
            try:
                estimate = estimate_soil_state(
                    db,
                    cluster_id=cluster_id,
                    include_confidence_components=True,
                )
            finally:
                db.close()

            execution_time_ms = (time.time() - start_time) * 1000

            # The estimate uses camelCase keys; "confidence_score" always missed
            # and silently defaulted reliability to 0.5.
            outcome_quality = (
                estimate.get("confidenceScore", 0.5)
                if estimate
                else 0.0
            )
            self.update_reliability_score(outcome_quality)

            logger.info(
                f"[SoilAgent] Executed soil estimation: confidence={outcome_quality:.3f}, "
                f"time={execution_time_ms:.0f}ms"
            )

            return ContractResult(
                success=True,
                agent_name=self.name,
                output=estimate or {},
                execution_time_ms=execution_time_ms,
            )

        except Exception as e:
            logger.error(f"[SoilAgent] Execution failed: {e}")
            self.update_reliability_score(0.0)

            return ContractResult(
                success=False,
                agent_name=self.name,
                output={},
                error=str(e),
                execution_time_ms=0.0,
            )
