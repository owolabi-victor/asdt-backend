"""
Weather forecast agent
Integrates with Open-Meteo API for weather forecasts
Caches forecasts in database for Tier 3/4 offline access
"""

from typing import Any, Dict, Optional
from datetime import datetime, timedelta
import logging
import asyncio
import aiohttp

from agents.base_agent import BaseAgent, Bid, ContractResult
from config import AGRO_ECOLOGICAL_ZONES

logger = logging.getLogger(__name__)


class WeatherAgent(BaseAgent):
    """
    Weather forecast agent
    
    Fetches 14-day forecasts from Open-Meteo API
    Caches in database for offline access
    
    Bid value based on:
    - Forecast availability (has valid forecast → high bid)
    - Cache freshness (recent cache → higher bid)
    - API accessibility (API available → higher bid)
    """

    def __init__(self):
        super().__init__(name="weather_agent", timeout_seconds=15.0)
        self.open_meteo_api = "https://api.open-meteo.com/v1/forecast"

    async def prepare_bid(self, task_context: Dict[str, Any]) -> Optional[Bid]:
        """
        Prepare bid for weather forecast
        
        task_context should contain:
        - cluster_id: cluster to forecast for
        - latitude, longitude: location
        """
        try:
            cluster_id = task_context.get("cluster_id")
            latitude = task_context.get("latitude")
            longitude = task_context.get("longitude")

            if not all([cluster_id, latitude, longitude]):
                logger.warning(
                    "[WeatherAgent] Missing required context: "
                    f"cluster={cluster_id}, lat={latitude}, lon={longitude}"
                )
                return None

            # Check if recent forecast exists in database
            from database import models
            from database.connection import SessionLocal

            db = SessionLocal()

            try:
                # Check cache (max age 72 hours)
                cutoff = datetime.utcnow() - timedelta(hours=72)
                cached_forecast = (
                    db.query(models.WeatherForecast)
                    .filter(
                        models.WeatherForecast.cluster_id == cluster_id,
                        models.WeatherForecast.created_at > cutoff,
                    )
                    .first()
                )

                if cached_forecast:
                    cache_age_hours = (
                        datetime.utcnow() - cached_forecast.created_at
                    ).total_seconds() / 3600

                    # Fresh cache → higher bid
                    if cache_age_hours <= 24:
                        cache_score = 1.0
                    elif cache_age_hours <= 72:
                        cache_score = 1.0 - (cache_age_hours - 24) / 48
                    else:
                        cache_score = 0.5

                    bid_value = self.adjust_bid_value(0.9 * cache_score)

                    logger.info(
                        f"[WeatherAgent] Bid from cache: "
                        f"age={cache_age_hours:.1f}h, bid={bid_value:.3f}"
                    )

                    return Bid(
                        agent_name=self.name,
                        bid_value=bid_value,
                        recommendation={
                            "agent": "weather_agent",
                            "action": "fetch_forecast",
                            "cluster_id": cluster_id,
                            "use_cache": True,
                        },
                        metadata={
                            "cache_age_hours": cache_age_hours,
                            "forecast_available": True,
                        },
                        timestamp=datetime.utcnow(),
                        reliability_score=self.get_current_reliability(),
                    )

                # No cache - try API
                api_available = await self._check_api_availability()
                api_score = 0.8 if api_available else 0.0

                bid_value = self.adjust_bid_value(api_score)

                logger.info(
                    f"[WeatherAgent] Bid from API: api_available={api_available}, "
                    f"bid={bid_value:.3f}"
                )

                return Bid(
                    agent_name=self.name,
                    bid_value=bid_value,
                    recommendation={
                        "agent": "weather_agent",
                        "action": "fetch_forecast",
                        "cluster_id": cluster_id,
                        "use_cache": False,
                    },
                    metadata={
                        "cache_age_hours": None,
                        "forecast_available": api_available,
                        "latitude": latitude,
                        "longitude": longitude,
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
            logger.error(f"[WeatherAgent] Bid preparation failed: {e}")
            return None

    async def execute_action(self, bid: Bid) -> ContractResult:
        """
        Execute weather forecast retrieval
        
        Either uses cached forecast or fetches from Open-Meteo API
        Caches result in database for future offline access
        """
        try:
            import time

            start_time = time.time()

            cluster_id = bid.recommendation.get("cluster_id")
            use_cache = bid.recommendation.get("use_cache", True)

            from database import models
            from database.connection import SessionLocal

            db = SessionLocal()

            try:
                if use_cache:
                    # Retrieve from cache
                    cutoff = datetime.utcnow() - timedelta(hours=72)
                    forecast = (
                        db.query(models.WeatherForecast)
                        .filter(
                            models.WeatherForecast.cluster_id == cluster_id,
                            models.WeatherForecast.created_at > cutoff,
                        )
                        .order_by(models.WeatherForecast.forecast_date.asc())
                        .all()
                    )

                    forecasts = [
                        {
                            "date": f.forecast_date.isoformat(),
                            "temperature_max_c": f.temperature_max_c,
                            "temperature_min_c": f.temperature_min_c,
                            "precipitation_mm": f.precipitation_mm,
                        }
                        for f in forecast
                    ]

                    outcome_quality = 0.9 if forecast else 0.3
                else:
                    # Fetch from API
                    latitude = bid.metadata.get("latitude")
                    longitude = bid.metadata.get("longitude")

                    forecasts = await self._fetch_from_api(latitude, longitude)

                    if forecasts:
                        # Cache results
                        for forecast_dict in forecasts:
                            forecast_date = datetime.fromisoformat(forecast_dict["date"])
                            weather_record = models.WeatherForecast(
                                cluster_id=cluster_id,
                                forecast_date=forecast_date,
                                temperature_max_c=forecast_dict.get("temperature_max_c"),
                                temperature_min_c=forecast_dict.get("temperature_min_c"),
                                precipitation_mm=forecast_dict.get("precipitation_mm"),
                                source="open_meteo",
                            )
                            db.add(weather_record)

                        db.commit()
                        outcome_quality = 1.0
                    else:
                        outcome_quality = 0.0

                self.update_reliability_score(outcome_quality)

                execution_time_ms = (time.time() - start_time) * 1000

                logger.info(
                    f"[WeatherAgent] Executed forecast retrieval: "
                    f"{len(forecasts)} days, quality={outcome_quality:.2f}, "
                    f"time={execution_time_ms:.0f}ms"
                )

                return ContractResult(
                    success=len(forecasts) > 0,
                    agent_name=self.name,
                    output={
                        "cluster_id": cluster_id,
                        "forecast_days": len(forecasts),
                        "forecasts": forecasts,
                    },
                    execution_time_ms=execution_time_ms,
                )

            finally:
                db.close()

        except Exception as e:
            logger.error(f"[WeatherAgent] Execution failed: {e}")
            self.update_reliability_score(0.0)

            return ContractResult(
                success=False,
                agent_name=self.name,
                output={},
                error=str(e),
                execution_time_ms=0.0,
            )

    async def _check_api_availability(self) -> bool:
        """Check if Open-Meteo API is reachable"""
        try:
            async with aiohttp.ClientSession() as session:
                async with session.head(self.open_meteo_api, timeout=5) as resp:
                    return resp.status == 200
        except Exception as e:
            logger.warning(f"[WeatherAgent] API availability check failed: {e}")
            return False

    async def _fetch_from_api(
        self, latitude: float, longitude: float
    ) -> list:
        """Fetch weather forecast from Open-Meteo API"""
        try:
            params = {
                "latitude": latitude,
                "longitude": longitude,
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum",
                "forecast_days": 14,
                "timezone": "auto",
            }

            async with aiohttp.ClientSession() as session:
                async with session.get(
                    self.open_meteo_api, params=params, timeout=10
                ) as resp:
                    if resp.status != 200:
                        logger.error(
                            f"[WeatherAgent] API error: {resp.status}"
                        )
                        return []

                    data = await resp.json()

                    # Parse response
                    forecasts = []
                    daily = data.get("daily", {})

                    for i, date_str in enumerate(daily.get("time", [])):
                        forecast = {
                            "date": date_str,
                            "temperature_max_c": daily["temperature_2m_max"][i],
                            "temperature_min_c": daily["temperature_2m_min"][i],
                            "precipitation_mm": daily["precipitation_sum"][i],
                        }
                        forecasts.append(forecast)

                    logger.info(
                        f"[WeatherAgent] Fetched {len(forecasts)} days "
                        f"for lat={latitude}, lon={longitude}"
                    )

                    return forecasts

        except asyncio.TimeoutError:
            logger.warning("[WeatherAgent] API timeout")
            return []
        except Exception as e:
            logger.error(f"[WeatherAgent] API fetch failed: {e}")
            return []
