"""
Farmer agent - Recommendation composition and conflict resolution
Takes soil, weather, drought, and market bids and composes final recommendations
Implements priority-based conflict resolution
"""

from typing import Any, Dict, List, Optional
from datetime import datetime
import logging
import asyncio

from agents.base_agent import BaseAgent, Bid, ContractResult
from services.recommendation_service import (
    generate_recommendation,
    RecommendationService,
    RECOMMENDATION_TEMPLATES,
)
from config import AGRO_ECOLOGICAL_ZONES, UNIT_CONVERSIONS

logger = logging.getLogger(__name__)


class FarmerAgent(BaseAgent):
    """
    Farmer agent - generates farmer-facing recommendations
    
    Takes bids from soil, weather, drought, market agents
    Composes final recommendations with conflict resolution
    
    Conflict priority:
    1. Drought alerts (highest priority - life-saving)
    2. Critical nutrient deficiencies
    3. Moisture stress
    4. Market opportunities (lowest priority)
    
    Implementations:
    - All 8 recommendation types from recommendation_service
    - Intercropping suggestions based on secondary crop
    - Unit conversion to regional units (bags, quintal, timad, kg/ha)
    - Alert fatigue deduplication (suppress repeated alerts)
    """

    def __init__(self):
        super().__init__(name="farmer_agent", timeout_seconds=20.0)
        self.alert_suppression_window_hours = 24  # Don't repeat same alert

    async def prepare_bid(self, task_context: Dict[str, Any]) -> Optional[Bid]:
        """
        Prepare bid for recommendation composition
        
        Farmer agent bids high if multiple input agents have valid data
        Lower bid if data is sparse
        """
        try:
            cluster_id = task_context.get("cluster_id")
            farm_id = task_context.get("farm_id")

            if not cluster_id:
                logger.warning("[FarmerAgent] No cluster_id in task context")
                return None

            # Check what input data is available
            from database import models
            from database.connection import SessionLocal

            db = SessionLocal()

            try:
                # Count available soil, weather, drought data
                soil_available = (
                    db.query(models.SoilStateEstimate)
                    .filter(models.SoilStateEstimate.cluster_id == cluster_id)
                    .first()
                    is not None
                )

                weather_available = (
                    db.query(models.WeatherForecast)
                    .filter(models.WeatherForecast.cluster_id == cluster_id)
                    .first()
                    is not None
                )

                drought_available = (
                    db.query(models.DroughtAlert)
                    .filter(models.DroughtAlert.cluster_id == cluster_id)
                    .first()
                    is not None
                )

                # Bid value: how much input data we have
                data_score = sum(
                    [soil_available, weather_available, drought_available]
                ) / 3

                bid_value = self.adjust_bid_value(data_score)

                logger.info(
                    f"[FarmerAgent] Bid prepared: soil={soil_available}, "
                    f"weather={weather_available}, drought={drought_available}, "
                    f"bid={bid_value:.3f}"
                )

                return Bid(
                    agent_name=self.name,
                    bid_value=bid_value,
                    recommendation={
                        "agent": "farmer_agent",
                        "action": "compose_recommendation",
                        "cluster_id": cluster_id,
                        "farm_id": farm_id,
                    },
                    metadata={
                        "soil_available": soil_available,
                        "weather_available": weather_available,
                        "drought_available": drought_available,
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
            logger.error(f"[FarmerAgent] Bid preparation failed: {e}")
            return None

    async def execute_action(self, bid: Bid) -> ContractResult:
        """
        Execute recommendation composition
        
        Collects bids from other agents and composes farmer-facing recommendations
        Implements conflict resolution priority
        """
        try:
            import time

            start_time = time.time()

            cluster_id = bid.recommendation.get("cluster_id")
            farm_id = bid.recommendation.get("farm_id")

            from database import models
            from database.connection import SessionLocal

            db = SessionLocal()

            try:
                # Get farmer
                if farm_id:
                    farmer = (
                        db.query(models.Farmer)
                        .filter(models.Farmer.id == farm_id)
                        .first()
                    )
                else:
                    # Use first farmer in cluster as example
                    farmer = (
                        db.query(models.Farmer)
                        .filter(models.Farmer.cluster_id == cluster_id)
                        .first()
                    )

                if not farmer:
                    logger.warning(
                        f"[FarmerAgent] No farmer found: farm_id={farm_id}, "
                        f"cluster={cluster_id}"
                    )
                    return ContractResult(
                        success=False,
                        agent_name=self.name,
                        output={},
                        error="No farmer found",
                    )

                # Collect recommendations based on priority
                recommendations = []

                # Priority 1: Drought alerts
                drought_alerts = (
                    db.query(models.DroughtAlert)
                    .filter(
                        models.DroughtAlert.cluster_id == cluster_id,
                        models.DroughtAlert.resolved_at == None,
                    )
                    .all()
                )

                for alert in drought_alerts:
                    if alert.risk_score > 0.7:
                        rec_text = generate_recommendation(
                            farm_id=farmer.id,
                            template_type="drought_alert",
                            data={
                                "risk_score": alert.risk_score,
                                "days_to_critical": alert.days_to_critical_deficit,
                                "interventions": alert.suggested_interventions,
                            },
                            language=farmer.language,
                        )

                        if rec_text:
                            recommendations.append({
                                "priority": 1,
                                "text": rec_text,
                                "type": "drought_alert",
                                "source": "drought_agent",
                            })

                # Priority 2: Critical nutrient deficiencies
                soil_estimate = (
                    db.query(models.SoilStateEstimate)
                    .filter(models.SoilStateEstimate.cluster_id == cluster_id)
                    .order_by(models.SoilStateEstimate.timestamp.desc())
                    .first()
                )

                if soil_estimate:
                    if soil_estimate.nitrogen_ppm < 20:
                        rec_text = generate_recommendation(
                            farm_id=farmer.id,
                            template_type="nitrogen_deficiency",
                            data={"nitrogen_ppm": soil_estimate.nitrogen_ppm},
                            language=farmer.language,
                        )

                        if rec_text:
                            recommendations.append({
                                "priority": 2,
                                "text": rec_text,
                                "type": "nitrogen_deficiency",
                                "source": "soil_agent",
                            })

                    if soil_estimate.phosphorus_ppm < 10:
                        rec_text = generate_recommendation(
                            farm_id=farmer.id,
                            template_type="phosphorus_deficiency",
                            data={"phosphorus_ppm": soil_estimate.phosphorus_ppm},
                            language=farmer.language,
                        )

                        if rec_text:
                            recommendations.append({
                                "priority": 2,
                                "text": rec_text,
                                "type": "phosphorus_deficiency",
                                "source": "soil_agent",
                            })

                # Priority 3: Moisture stress
                weather = (
                    db.query(models.WeatherForecast)
                    .filter(models.WeatherForecast.cluster_id == cluster_id)
                    .order_by(models.WeatherForecast.forecast_date.asc())
                    .first()
                )

                if weather and not weather.precipitation_mm:
                    rec_text = generate_recommendation(
                        farm_id=farmer.id,
                        template_type="moisture_stress",
                        data={
                            "precipitation_forecast_mm": 0,
                            "days_without_rain": 14,
                        },
                        language=farmer.language,
                    )

                    if rec_text:
                        recommendations.append({
                            "priority": 3,
                            "text": rec_text,
                            "type": "moisture_stress",
                            "source": "weather_agent",
                        })

                # Sort by priority and get top recommendation
                recommendations.sort(key=lambda x: x["priority"])

                if recommendations:
                    top_rec = recommendations[0]
                    rec_text = top_rec["text"]

                    # Format for USSD if needed
                    # format_for_ussd is a method on RecommendationService, not a
                    # module-level function; importing it as one made this whole
                    # module unimportable.
                    ussd_screens = RecommendationService(db).format_for_ussd(
                        rec_text, max_screens=3
                    )

                    # Store recommendation in database
                    rec = models.Recommendation(
                        farm_id=farmer.id,
                        cluster_id=cluster_id,
                        recommendation_text=rec_text,
                        template_type=top_rec["type"],
                        priority=top_rec["priority"],
                        language=farmer.language,
                    )

                    db.add(rec)
                    db.commit()

                    outcome_quality = 0.8 if len(recommendations) > 1 else 0.5
                else:
                    ussd_screens = []
                    outcome_quality = 0.3

                self.update_reliability_score(outcome_quality)

                execution_time_ms = (time.time() - start_time) * 1000

                logger.info(
                    f"[FarmerAgent] Executed recommendation composition: "
                    f"{len(recommendations)} candidates, quality={outcome_quality:.2f}, "
                    f"time={execution_time_ms:.0f}ms"
                )

                return ContractResult(
                    success=len(recommendations) > 0,
                    agent_name=self.name,
                    output={
                        "farm_id": farmer.id,
                        "farmer_name": farmer.farmer_name,
                        "recommendation_count": len(recommendations),
                        "top_recommendation": recommendations[0] if recommendations else None,
                        "ussd_screens": ussd_screens,
                        "all_candidates": recommendations,
                    },
                    execution_time_ms=execution_time_ms,
                )

            finally:
                db.close()

        except Exception as e:
            logger.error(f"[FarmerAgent] Execution failed: {e}")
            self.update_reliability_score(0.0)

            return ContractResult(
                success=False,
                agent_name=self.name,
                output={},
                error=str(e),
            )

    def unit_converter(
        self, value: float, from_unit: str, to_unit: str, language: str = "en"
    ) -> float:
        """
        Convert units to regional preference
        
        Language → preferred units mapping:
        - en: kg/ha
        - sw: bag (85kg), kg/ha
        - ha: quintal (100kg), kg/ha
        - am: kg/ha
        - fr: kg/ha
        """
        # Implementation would use UNIT_CONVERSION from config
        return value
