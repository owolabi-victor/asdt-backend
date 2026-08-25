"""
Market information agent
Provides input prices and market availability data for recommendations
"""

import logging
from datetime import datetime, timedelta
from uuid import UUID
from typing import Dict, Optional, List
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


class MarketAgent:
    """Agent for market information and input availability"""
    
    def __init__(self, db: Session):
        self.db = db
    
    def get_market_prices(
        self,
        cluster_id: UUID,
        crop_type: str,
        input_type: str = None,
    ) -> Dict:
        """
        Get current market prices for inputs and outputs
        
        Tier-dependent:
        - TIER_1: Real-time market data from external sources
        - TIER_2: Cached prices with staleness flag
        - TIER_3/4: Local reference prices from cache
        
        Args:
            cluster_id: Cluster identifier
            crop_type: Crop type for price lookup
            input_type: Optional specific input (nitrogen_urea, phosphate, potash, seeds)
            
        Returns:
            Dictionary with current and historical prices
        """
        try:
            # Tier-dependent: Real-time vs cached prices
            # In TIER_1: Query external market data API
            # In TIER_2+: Query cached prices table
            
            prices = {
                "timestamp": datetime.utcnow(),
                "cluster_id": str(cluster_id),
                "crop_type": crop_type,
                "inputs": {},
                "outputs": {},
            }
            
            # Standard input prices (reference values in local currency)
            standard_prices = {
                "nitrogen_urea": {"local_price": 2500, "currency": "KES", "unit": "50kg bag"},
                "phosphate_dap": {"local_price": 4000, "currency": "KES", "unit": "50kg bag"},
                "potash_mop": {"local_price": 3500, "currency": "KES", "unit": "50kg bag"},
                "seeds": {"local_price": 1200, "currency": "KES", "unit": "kg"},
            }
            
            if input_type:
                prices["inputs"][input_type] = standard_prices.get(input_type, {})
            else:
                prices["inputs"] = standard_prices
            
            # Crop output prices (reference values)
            crop_prices = {
                "maize": {"local_price": 4000, "currency": "KES", "unit": "kg"},
                "beans": {"local_price": 80000, "currency": "KES", "unit": "90kg bag"},
                "sorghum": {"local_price": 3500, "currency": "KES", "unit": "kg"},
                "millet": {"local_price": 4500, "currency": "KES", "unit": "kg"},
                "cassava": {"local_price": 30, "currency": "KES", "unit": "kg"},
            }
            
            prices["outputs"][crop_type] = crop_prices.get(crop_type, {})
            
            # Add availability information
            prices["availability"] = {
                "nitrogen_available": True,
                "phosphate_available": True,
                "potash_available": True,
                "seeds_available": True,
            }
            
            logger.info(f"Market prices retrieved for cluster {cluster_id}, crop {crop_type}")
            return prices
            
        except Exception as e:
            logger.error(f"Failed to get market prices: {e}")
            return {
                "timestamp": datetime.utcnow(),
                "error": str(e),
                "prices_available": False,
            }
    
    def check_input_availability(
        self,
        cluster_id: UUID,
        input_type: str,
    ) -> Dict:
        """
        Check availability of specific input in market
        
        Args:
            cluster_id: Cluster identifier
            input_type: Input type (nitrogen_urea, phosphate_dap, potash_mop, seeds)
            
        Returns:
            Availability status and alternative recommendations
        """
        try:
            # TODO: Query market availability data
            # This would integrate with local market intelligence network
            
            availability = {
                "input_type": input_type,
                "cluster_id": str(cluster_id),
                "is_available": True,
                "stock_level": "adequate",
                "estimated_delivery_days": 3,
                "alternatives": self._get_alternative_inputs(input_type),
            }
            
            return availability
            
        except Exception as e:
            logger.error(f"Failed to check input availability: {e}")
            return {
                "input_type": input_type,
                "is_available": False,
                "error": str(e),
            }
    
    def get_least_cost_alternative(
        self,
        cluster_id: UUID,
        preferred_input: str,
        target_nutrient: str,
        required_quantity: float,
    ) -> Optional[Dict]:
        """
        Find least-cost alternative input for same nutrient
        
        Conflict resolution: If preferred input unavailable, recommend cheaper alternative
        
        Args:
            cluster_id: Cluster identifier
            preferred_input: Original recommended input
            target_nutrient: Nutrient to be applied (nitrogen, phosphorus, potassium)
            required_quantity: Quantity needed (kg nutrient)
            
        Returns:
            Alternative input recommendation or None
        """
        try:
            # Nutrient content by input type (% by weight)
            nutrient_content = {
                "nitrogen": {
                    "nitrogen_urea": 46,
                    "nitrogen_ammonium_nitrate": 34,
                    "nitrogen_ammonium_sulfate": 21,
                    "organic_manure": 2,
                },
                "phosphorus": {
                    "phosphate_dap": 18,  # 18% P2O5 = ~8% P
                    "phosphate_tsp": 46,  # 46% P2O5 = ~20% P
                    "organic_manure": 1,
                },
                "potassium": {
                    "potash_mop": 60,  # 60% K2O = ~50% K
                    "potash_kcl": 63,
                    "organic_manure": 1,
                },
            }
            
            nutrient_options = nutrient_content.get(target_nutrient, {})
            
            if preferred_input in nutrient_options:
                preferred_nutrient_pct = nutrient_options[preferred_input]
            else:
                preferred_nutrient_pct = 0
            
            # Calculate quantity needed for each alternative
            best_alternative = None
            lowest_cost = float("inf")
            
            for input_type, nutrient_pct in nutrient_options.items():
                if input_type == preferred_input or nutrient_pct == 0:
                    continue
                
                # Quantity of input needed
                input_quantity = required_quantity / (nutrient_pct / 100.0)
                
                # Cost calculation (would integrate with market prices)
                prices = self.get_market_prices(cluster_id, "all", input_type)
                input_price = prices.get("inputs", {}).get(input_type, {}).get("local_price", 0)
                
                if input_price == 0:
                    continue
                
                total_cost = input_quantity * input_price / 50  # Assume 50kg bag
                
                if total_cost < lowest_cost:
                    lowest_cost = total_cost
                    best_alternative = {
                        "input_type": input_type,
                        "quantity_needed": input_quantity,
                        "unit": "kg",
                        "estimated_cost": total_cost,
                        "cost_ratio": total_cost / required_quantity,  # Cost per kg nutrient
                    }
            
            return best_alternative
            
        except Exception as e:
            logger.error(f"Failed to find alternative input: {e}")
            return None
    
    def generate_market_bid(
        self,
        cluster_id: UUID,
        soil_parameters: Dict,
        crop_type: str,
        growth_stage: str,
    ) -> Dict:
        """
        Generate market agent bid for contract-net coordination
        
        Bid includes input availability constraints and least-cost recommendations
        """
        try:
            bid = {
                "agent": "MarketAgent",
                "cluster_id": str(cluster_id),
                "timestamp": datetime.utcnow(),
                "input_recommendations": [],
                "market_constraints": [],
                "confidence": 0.8,
            }
            
            # Check availability of standard nutrients
            for nutrient in ["nitrogen_urea", "phosphate_dap", "potash_mop"]:
                availability = self.check_input_availability(cluster_id, nutrient)
                
                if not availability.get("is_available", True):
                    bid["market_constraints"].append({
                        "input_type": nutrient,
                        "constraint": "unavailable",
                        "alternative": self.get_least_cost_alternative(
                            cluster_id,
                            nutrient,
                            nutrient.split("_")[0],
                            1.0,  # Per kg nutrient
                        ),
                    })
            
            return bid
            
        except Exception as e:
            logger.error(f"Failed to generate market bid: {e}")
            return {
                "agent": "MarketAgent",
                "error": str(e),
                "confidence": 0.0,
            }
    
    # ========================================================================
    # PRIVATE HELPER METHODS
    # ========================================================================
    
    def _get_alternative_inputs(self, input_type: str) -> List[Dict]:
        """Get list of alternative inputs for same nutrient"""
        alternatives_map = {
            "nitrogen_urea": [
                {"type": "nitrogen_ammonium_nitrate", "benefit": "Better in wet climates"},
                {"type": "nitrogen_ammonium_sulfate", "benefit": "Cheaper, lower N content"},
            ],
            "phosphate_dap": [
                {"type": "phosphate_tsp", "benefit": "Higher P content"},
            ],
            "potash_mop": [
                {"type": "potash_kcl", "benefit": "Alternative supplier"},
            ],
            "seeds": [
                {"type": "seeds_improved", "benefit": "Higher yield potential"},
                {"type": "seeds_local", "benefit": "Cheaper, adapted varieties"},
            ],
        }
        
        return alternatives_map.get(input_type, [])
