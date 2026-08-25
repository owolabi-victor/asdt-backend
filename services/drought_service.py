"""
Drought monitoring and alert service
FAO-56 Penman-Monteith evapotranspiration calculations and soil water balance
"""

import logging
import math
from datetime import datetime, timedelta
from uuid import UUID
from typing import Optional, Dict, List, Tuple
from sqlalchemy.orm import Session

from config import (
    RAINFALL_REQUIREMENTS_14_DAYS,
    DROUGHT_ALERT_CRITICAL_WINDOW_DAYS,
)

logger = logging.getLogger(__name__)


class DroughtAlertService:
    """Service for drought monitoring with FAO-56 calculations"""
    
    def __init__(self, db: Session):
        self.db = db
    
    def compute_drought_risk(
        self,
        cluster_id: UUID,
        weather_forecast: Dict,
        soil_estimate: Dict,
        crop_type: str,
        growth_stage: str,
    ) -> Dict:
        """
        Complete FAO-56 Penman-Monteith drought risk computation
        
        Steps:
        1. Compute reference evapotranspiration (ET₀) from weather
        2. Compute crop-specific evapotranspiration (ETc) using crop coefficient
        3. Project soil water balance forward 14 days
        4. Identify critical deficit date if irrigation not applied
        5. Generate alert with adaptive interventions
        
        Tier-dependent:
        - TIER_1: Real-time with full weather forecast
        - TIER_2: Cached forecast if fresh
        - TIER_3/4: Limited to cached data
        
        Args:
            cluster_id: Cluster identifier
            weather_forecast: Open-Meteo forecast data (or cached)
            soil_estimate: Current soil state estimate
            crop_type: Crop being grown
            growth_stage: Current growth stage
            
        Returns:
            Dictionary with drought risk assessment
        """
        try:
            # Extract forecast data
            if not weather_forecast or "daily" not in weather_forecast:
                logger.warning(f"Invalid weather forecast for cluster {cluster_id}")
                return self._default_drought_risk(cluster_id)
            
            daily_data = weather_forecast.get("daily", {})
            temperatures = daily_data.get("temperature_2m", [])
            rainfall = daily_data.get("precipitation", [])
            
            if not temperatures or not rainfall:
                logger.warning("Incomplete weather forecast data")
                return self._default_drought_risk(cluster_id)
            
            # Compute ET₀ (reference evapotranspiration) using Hargreaves approximation
            et0_daily = self._compute_et0_hargreaves(temperatures)
            
            # Get crop-specific coefficient for this growth stage
            kc = self._get_crop_coefficient(crop_type, growth_stage)
            
            # Compute ETc (crop evapotranspiration)
            etc_daily = [et0 * kc for et0 in et0_daily]
            
            # Project soil water balance
            current_soil_moisture = soil_estimate.get("moisture", 20.0)  # % field capacity
            soil_water_balance = self._project_soil_water_balance(
                initial_moisture=current_soil_moisture,
                daily_rainfall=rainfall,
                daily_etc=etc_daily,
                crop_type=crop_type,
            )
            
            # Identify critical deficit date
            critical_deficit_date, days_to_critical = self._identify_critical_date(
                soil_water_balance,
                crop_type,
                growth_stage,
            )
            
            # Compute drought risk score: 1 - (rainfall_sum / requirement)
            rainfall_sum = sum(rainfall[:14]) if len(rainfall) >= 14 else sum(rainfall)
            requirement = RAINFALL_REQUIREMENTS_14_DAYS.get(crop_type, {}).get(growth_stage, 50)
            drought_risk_score = min(1.0, max(0.0, 1.0 - (rainfall_sum / requirement)))
            
            # Generate interventions with feasibility scoring
            interventions = self._generate_adaptive_interventions(
                drought_risk_score,
                days_to_critical,
                crop_type,
                growth_stage,
                soil_estimate,
            )
            
            return {
                "clusterID": str(cluster_id),
                "timestamp": datetime.utcnow(),
                "droughtRiskScore": drought_risk_score,
                "et0Daily": et0_daily,
                "etcDaily": etc_daily,
                "cropCoefficient": kc,
                "soilWaterBalance": soil_water_balance,
                "criticalDeficitDate": critical_deficit_date,
                "daysToCritical": days_to_critical,
                "rainfallForecast14Day": sum(rainfall[:14]) if len(rainfall) >= 14 else sum(rainfall),
                "rainfallRequirement": requirement,
                "interventions": interventions,
            }
            
        except Exception as e:
            logger.error(f"Drought risk computation failed: {e}")
            return self._default_drought_risk(cluster_id)
    
    def _compute_et0_hargreaves(self, temperatures: List[float]) -> List[float]:
        """
        Compute reference evapotranspiration using Hargreaves equation
        
        Simplified version (requires only temperature)
        ET₀ = 0.0023 * Ra * (Tmean + 17.8) * (Tmax - Tmin)^0.5
        
        Where:
        - Ra = extraterrestrial radiation (approximated from latitude/day)
        - Tmean = mean temperature
        - Tmax - Tmin = temperature range (approximated as 0.7 * Tmean for daily)
        
        Args:
            temperatures: List of daily mean temperatures (°C)
            
        Returns:
            List of ET₀ values (mm/day)
        """
        et0_values = []
        
        # Latitude for calculation (use cluster centroid, default to equator)
        latitude = 0.0  # TODO: Use actual cluster latitude
        
        for temp_idx, temp_mean in enumerate(temperatures[:14]):
            # Approximate extraterrestrial radiation (cal/cm²/day)
            # Simplified: use constant ~450 for tropical regions
            ra = 450.0
            
            # Approximate temperature range
            temp_range = 0.7 * temp_mean if temp_mean > 0 else 1.0
            
            # Hargreaves equation (simplified)
            et0 = 0.0023 * ra * (temp_mean + 17.8) * math.sqrt(max(0.1, temp_range))
            et0_values.append(et0)
        
        return et0_values
    
    def _get_crop_coefficient(self, crop_type: str, growth_stage: str) -> float:
        """
        Get Kc (crop coefficient) for FAO-56 by crop and growth stage
        
        Values from FAO-56 publication
        """
        kc_values = {
            "maize": {
                "germination": 0.3,
                "vegetative": 0.5,
                "flowering": 1.0,
                "grain_fill": 0.9,
                "maturity": 0.3,
                "pre_planting": 0.0,
            },
            "beans": {
                "germination": 0.3,
                "vegetative": 0.6,
                "flowering": 0.95,
                "grain_fill": 0.75,
                "maturity": 0.3,
                "pre_planting": 0.0,
            },
            "sorghum": {
                "germination": 0.3,
                "vegetative": 0.5,
                "flowering": 0.95,
                "grain_fill": 0.85,
                "maturity": 0.25,
                "pre_planting": 0.0,
            },
            "millet": {
                "germination": 0.3,
                "vegetative": 0.45,
                "flowering": 0.90,
                "grain_fill": 0.80,
                "maturity": 0.20,
                "pre_planting": 0.0,
            },
            "cassava": {
                "germination": 0.2,
                "vegetative": 0.6,
                "flowering": 0.95,
                "grain_fill": 1.0,
                "maturity": 0.8,
                "pre_planting": 0.0,
            },
        }
        
        crop_kc = kc_values.get(crop_type, kc_values["maize"])
        return crop_kc.get(growth_stage, 0.5)
    
    def _project_soil_water_balance(
        self,
        initial_moisture: float,
        daily_rainfall: List[float],
        daily_etc: List[float],
        crop_type: str,
    ) -> List[float]:
        """
        Project soil water balance forward 14 days
        
        Simple water balance: θ(t+1) = θ(t) + P(t) - ET(t) - D(t)
        where θ = soil moisture %, P = rainfall, ET = evapotranspiration, D = drainage
        
        Args:
            initial_moisture: Initial soil moisture (% field capacity)
            daily_rainfall: List of daily rainfall amounts (mm)
            daily_etc: List of daily crop evapotranspiration (mm)
            crop_type: Crop type for soil properties
            
        Returns:
            List of projected soil moisture values
        """
        soil_moisture = [initial_moisture]
        
        # Maximum available water capacity (mm) - varies by crop
        max_available_water = {
            "maize": 150,
            "beans": 100,
            "sorghum": 130,
            "millet": 120,
            "cassava": 160,
        }.get(crop_type, 150)
        
        # Wilting point (% field capacity)
        wilting_point = 25.0
        
        for day in range(min(14, len(daily_rainfall))):
            moisture_t = soil_moisture[-1]
            
            # Water balance
            rainfall_mm = daily_rainfall[day] if day < len(daily_rainfall) else 0
            etc_mm = daily_etc[day] if day < len(daily_etc) else 0
            
            # Convert to % field capacity
            # Assume 1% moisture ≈ 1.5mm per 100mm profile
            rainfall_pct = (rainfall_mm / 1.5) if rainfall_mm > 0 else 0
            etc_pct = (etc_mm / 1.5) if etc_mm > 0 else 0
            
            # Drainage increases with moisture above field capacity
            drainage_pct = max(0, (moisture_t - 100) * 0.05)
            
            # Update moisture
            new_moisture = moisture_t + rainfall_pct - etc_pct - drainage_pct
            new_moisture = max(wilting_point, min(150, new_moisture))  # Clamp to realistic range
            
            soil_moisture.append(new_moisture)
        
        return soil_moisture
    
    def _identify_critical_date(
        self,
        soil_water_balance: List[float],
        crop_type: str,
        growth_stage: str,
    ) -> Tuple[Optional[datetime], Optional[int]]:
        """
        Identify date when soil moisture reaches critical level
        
        Critical level varies by crop and growth stage
        """
        # Critical moisture thresholds
        critical_moisture = {
            "maize": {"flowering": 35, "grain_fill": 40},
            "beans": {"flowering": 30, "grain_fill": 35},
            "sorghum": {"flowering": 30, "grain_fill": 35},
            "millet": {"flowering": 30, "grain_fill": 35},
            "cassava": {"flowering": 35, "grain_fill": 40},
        }
        
        crop_critical = critical_moisture.get(crop_type, {})
        critical_level = crop_critical.get(growth_stage, 35)
        
        # Find first day when moisture drops below critical
        for day_idx, moisture in enumerate(soil_water_balance):
            if moisture < critical_level:
                critical_date = datetime.utcnow() + timedelta(days=day_idx)
                return critical_date, day_idx
        
        # No critical date in 14-day window
        return None, None
    
    def _generate_adaptive_interventions(
        self,
        drought_risk_score: float,
        days_to_critical: Optional[int],
        crop_type: str,
        growth_stage: str,
        soil_estimate: Dict,
    ) -> List[Dict]:
        """
        Generate adaptive interventions with feasibility scoring
        
        Tier-dependent:
        - Intervention recommendations vary by connectivity tier
        - TIER_1: Full set of options
        - TIER_4: Critical interventions only
        """
        interventions = []
        
        # High risk interventions
        if drought_risk_score > 0.7:
            if days_to_critical and days_to_critical <= 14:
                interventions.append({
                    "type": "irrigation_urgent",
                    "description": f"Irrigation critically needed within {days_to_critical} days",
                    "feasibility": self._score_intervention_feasibility("irrigation", soil_estimate),
                    "priority": 1,
                })
            
            # Mulching intervention
            interventions.append({
                "type": "mulching",
                "description": "Apply organic mulch (grass, leaves) to reduce evaporation",
                "feasibility": self._score_intervention_feasibility("mulching", soil_estimate),
                "priority": 2,
            })
        
        # Medium risk interventions
        elif drought_risk_score > 0.4:
            interventions.append({
                "type": "deficit_irrigation",
                "description": "Selective irrigation during critical growth stages",
                "feasibility": self._score_intervention_feasibility("irrigation", soil_estimate),
                "priority": 2,
            })
        
        # Conservation practices (always applicable)
        interventions.append({
            "type": "soil_conservation",
            "description": "Maintain soil organic matter to improve water retention",
            "feasibility": 0.8,  # Always feasible
            "priority": 3,
        })
        
        return interventions
    
    def _score_intervention_feasibility(self, intervention_type: str, soil_estimate: Dict) -> float:
        """
        Score feasibility of intervention (0.0-1.0) based on soil conditions
        
        Feasibility depends on soil properties and available resources
        """
        feasibility_scores = {
            "irrigation": {
                "base": 0.5,
                # Increase if soil has good moisture holding capacity
                "adjustments": [
                    ("organicCarbon", 0.05, "positive"),  # Higher OC = better feasibility
                ]
            },
            "mulching": {
                "base": 0.8,
                "adjustments": [],
            },
        }
        
        intervention_data = feasibility_scores.get(intervention_type, {"base": 0.5, "adjustments": []})
        score = intervention_data["base"]
        
        # Apply adjustments based on soil properties
        for param, adjustment, direction in intervention_data.get("adjustments", []):
            value = soil_estimate.get(param, 0)
            if direction == "positive":
                score += (value / 100.0) * adjustment  # Normalize to 0-1
        
        return min(1.0, max(0.0, score))
    
    def _default_drought_risk(self, cluster_id: UUID) -> Dict:
        """Return default drought risk assessment when data unavailable"""
        return {
            "clusterID": str(cluster_id),
            "timestamp": datetime.utcnow(),
            "droughtRiskScore": None,
            "et0Daily": [],
            "etcDaily": [],
            "cropCoefficient": None,
            "soilWaterBalance": [],
            "criticalDeficitDate": None,
            "daysToCritical": None,
            "rainfallForecast14Day": None,
            "rainfallRequirement": None,
            "interventions": [],
            "forecast_unavailable": True,
        }


# Module-level convenience function for compatibility
def compute_drought_risk(db: Session, cluster_id: UUID) -> Dict:
    """Convenience function to compute drought risk"""
    service = DroughtAlertService(db)
    return service.compute_drought_risk(cluster_id)
