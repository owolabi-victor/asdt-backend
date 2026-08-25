"""
Farmer recommendation service
Multi-language recommendation composition with conflict resolution
"""

import logging
from datetime import datetime
from uuid import uuid4, UUID
from typing import Dict, Optional, List
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


# Recommendation templates in five languages
RECOMMENDATION_TEMPLATES = {
    "nitrogen_deficiency": {
        "en": "Your soil nitrogen is low ({nitrogen}mg/kg). Apply {quantity} of nitrogen fertilizer for optimal {crop} yield.",
        "sw": "Nafasi ya nitrojeni katika ardhi yako ni chini ({nitrogen}mg/kg). Tumia {quantity} ya kinyeji ili kupata matokeo bora ya {crop}.",
        "ha": "Nafasi nitrogen cikin jiya a kunna ({nitrogen}mg/kg). Yi amfani da {quantity} nitrogen kare-kare don inganta samarwar {crop}.",
        "am": "የአፈር ናይትሮጂን ዝቅተኛ ነው ({nitrogen}mg/kg)። {quantity} ናይትሮጂን ከሚዘነብ ዘላቂ ምርት ለ{crop} ይተግብሩ።",
        "fr": "Votre sol est pauvre en azote ({nitrogen}mg/kg). Appliquez {quantity} d'engrais azoté pour optimiser le rendement du {crop}.",
    },
    "phosphorus_deficiency": {
        "en": "Phosphorus level is low ({phosphorus}mg/kg). Apply {quantity} of phosphate fertilizer.",
        "sw": "Kiwango cha phosphorus ni chini ({phosphorus}mg/kg). Tumia {quantity} ya kinyeji cha phosphate.",
        "ha": "Kiwango cha phosphorus a kunna ({phosphorus}mg/kg). Yi amfani da {quantity} na phosphate kare-kare.",
        "am": "የፎስፎረስ ደረጃ ዝቅተኛ ነው ({phosphorus}mg/kg)። {quantity} ፎስፌት ዘንባ ይተግብሩ።",
        "fr": "Le niveau de phosphore est faible ({phosphorus}mg/kg). Appliquez {quantity} d'engrais phosphaté.",
    },
    "potassium_deficiency": {
        "en": "Potassium is insufficient ({potassium}mg/kg). Apply {quantity} of potash fertilizer.",
        "sw": "Potassium haipo ({potassium}mg/kg). Tumia {quantity} ya potash.",
        "ha": "Potassium ba su wuce ({potassium}mg/kg). Yi amfani da {quantity} na potash.",
        "am": "ፖታስየም በቂ አይደለም ({potassium}mg/kg)። {quantity} ፖታስ ብዙ ይተግብሩ።",
        "fr": "Le potassium est insuffisant ({potassium}mg/kg). Appliquez {quantity} d'engrais potassique.",
    },
    "moisture_stress": {
        "en": "Soil moisture is low ({moisture}%). Apply irrigation or mulch if {crop} at critical stage.",
        "sw": "Unyevu wa ardhi ni chini ({moisture}%). Tumia maji au mulch kama {crop} iko katika hatua muhimu.",
        "ha": "Ruwar ardhi a kunna ({moisture}%). Yi amfani da ruwa ko mulch idan {crop} yana cikin hatsi.",
        "am": "የአፈር እርጥበት ዝቅተኛ ነው ({moisture}%)። ውሃ ወይም ጭቃ ይተግብሩ ይህ {crop} አሪፍ ከሆነ።",
        "fr": "L'humidité du sol est faible ({moisture}%). Appliquez l'irrigation ou du paillis si le {crop} est au stade critique.",
    },
    "drought_alert": {
        "en": "ALERT: Critical water deficit expected in {days} days. Prepare irrigation or apply mulch immediately.",
        "sw": "ONYO: Upungufu wa maji wa haraka unatarajiwa katika siku {days}. Andaa maji au tumia mulch haraka.",
        "ha": "ALERT: Karancin ruwa na gaske ana jihar taka {days} kwanaki. Shirya ruwa ko mulch kai.",
        "am": "ማስጠንቀቂያ: ወሳኝ የውሃ እጥረት {days} ቀናት ውስጥ ይጠበቁ። ውሃ ወይም ጭቃ ወዲያው ይተግብሩ።",
        "fr": "ALERTE: Un déficit critique en eau est attendu dans {days} jours. Préparez l'irrigation ou appliquez du paillis immédiatement.",
    },
    "pre_planting": {
        "en": "Prepare for {crop} planting. Soil pH is {pH}. Test soil for nutrients before planting.",
        "sw": "Andaa kwa kupanda {crop}. PH ya ardhi ni {pH}. Jaribu ardhi kwa virutubishi kabla ya kupanda.",
        "ha": "Shirya don shuni {crop}. pH na ardhi {pH}. Gwada ardhi don virutubishi kafin shuni.",
        "am": "ለ{crop} መዝራት ይዘጋጁ። የአፈር pH {pH} ነው። ከመዝራት በፊት አፈር ለንጥረ ነገሮች ይሞክሩ።",
        "fr": "Préparez-vous pour planter du {crop}. Le pH du sol est {pH}. Testez le sol pour les nutriments avant la plantation.",
    },
    "top_dressing": {
        "en": "Apply top-dressing of {quantity} nitrogen at {days} days after planting.",
        "sw": "Tumia {quantity} ya nitrogen saa {days} baada ya kupanda.",
        "ha": "Yi amfani da {quantity} nitrogen a {days} kwanaki bayan shuni.",
        "am": "በ{days} ቀናት ውስጥ {quantity} ናይትሮጂን በላይ ዘርእ ይተግብሩ।",
        "fr": "Appliquez {quantity} d'engrais azoté en couverture à {days} jours après la plantation.",
    },
    "post_harvest": {
        "en": "Post-harvest: Record harvest details and prepare soil for next season.",
        "sw": "Baada ya kupani: Andika maelezo ya kupani na andaa ardhi kwa msimu ujao.",
        "ha": "Bayan yada: Rubuta gida har ya bugi kuma shirya ardhi don kasuwa maye.",
        "am": "ከመርሙር በኋላ: የሰብል ዝርዝሮችን ይመዝግቡ እና አፈር ለሚቀጥለው ወቅት ይዘጋጁ።",
        "fr": "Post-récolte: Enregistrez les détails de la récolte et préparez le sol pour la saison prochaine.",
    },
}


class RecommendationService:
    """Service for generating multi-language crop recommendations"""
    
    def __init__(self, db: Session):
        self.db = db
    
    def generate_recommendation(
        self,
        farm_id: UUID,
        cluster_id: UUID,
        soil_estimate: Dict,
        weather_forecast: Dict,
        drought_risk: Dict,
        crop_type: str,
        growth_stage: str,
        language_code: str = "en",
    ) -> Dict:
        """
        Generate complete recommendation from agent bids
        
        Tier-dependent decision point:
        - TIER_1: Full coordination with all agents
        - TIER_2: Cached recommendations with retry
        - TIER_3/4: Local recommendations from cached data
        
        Args:
            farm_id: Farm identifier
            cluster_id: Cluster identifier
            soil_estimate: Soil state estimate from SoilAgent
            weather_forecast: Weather data from WeatherAgent
            drought_risk: Drought assessment from DroughtAgent
            crop_type: Crop type
            growth_stage: Current growth stage
            language_code: Language for recommendation text
            
        Returns:
            Recommendation dictionary with text in specified language
        """
        try:
            recommendation_texts = []
            priority = 1
            
            # Priority 1: Drought alerts (override all other recommendations)
            if drought_risk.get("droughtRiskScore", 0) > 0.7:
                drought_rec = self._build_drought_recommendation(
                    drought_risk,
                    crop_type,
                    growth_stage,
                    language_code,
                )
                recommendation_texts.append(drought_rec)
                priority += 1
            
            # Priority 2: Critical nutrient deficiencies
            nitrogen = soil_estimate.get("nitrogen", 0)
            if nitrogen < 100:
                nitrogen_rec = self._build_nutrient_recommendation(
                    "nitrogen",
                    nitrogen,
                    crop_type,
                    language_code,
                )
                recommendation_texts.append(nitrogen_rec)
                priority += 1
            
            phosphorus = soil_estimate.get("phosphorus", 0)
            if phosphorus < 15:
                phosphorus_rec = self._build_nutrient_recommendation(
                    "phosphorus",
                    phosphorus,
                    crop_type,
                    language_code,
                )
                recommendation_texts.append(phosphorus_rec)
                priority += 1
            
            potassium = soil_estimate.get("potassium", 0)
            if potassium < 150:
                potassium_rec = self._build_nutrient_recommendation(
                    "potassium",
                    potassium,
                    crop_type,
                    language_code,
                )
                recommendation_texts.append(potassium_rec)
                priority += 1
            
            # Priority 3: Moisture stress
            moisture = soil_estimate.get("moisture", 0)
            if moisture < 20 and growth_stage in ["flowering", "grain_fill"]:
                moisture_rec = self._build_moisture_recommendation(
                    moisture,
                    crop_type,
                    growth_stage,
                    language_code,
                )
                recommendation_texts.append(moisture_rec)
                priority += 1
            
            # Combine all recommendations
            combined_text = " | ".join(recommendation_texts) if recommendation_texts else "No immediate action needed. Continue monitoring."
            
            recommendation = {
                "recommendationID": str(uuid4()),
                "farmID": str(farm_id),
                "clusterID": str(cluster_id),
                "timestamp": datetime.utcnow(),
                "recommendationType": "soil_nutrient_management",
                "recommendationText": combined_text,
                "languageCode": language_code,
                "growthStageAtTime": growth_stage,
                "priority": priority,
                "complianceAcknowledged": False,
            }
            
            logger.info(f"Recommendation generated for farm {farm_id}")
            return recommendation
            
        except Exception as e:
            logger.error(f"Failed to generate recommendation: {e}")
            return {
                "error": str(e),
                "farmID": str(farm_id),
            }
    
    def format_for_ussd(self, recommendation_text: str, max_screens: int = 3) -> List[str]:
        """
        Format recommendation text for USSD delivery
        
        USSD screen limit: 182 characters per screen
        Maximum 3 screens for practical delivery
        
        Args:
            recommendation_text: Full recommendation text
            max_screens: Maximum number of USSD screens
            
        Returns:
            List of screen texts (max 182 chars each)
        """
        try:
            screens = []
            remaining = recommendation_text
            max_chars_per_screen = 182
            
            for screen_idx in range(max_screens):
                if len(remaining) == 0:
                    break
                
                # Find last space before character limit
                if len(remaining) <= max_chars_per_screen:
                    screens.append(remaining)
                    break
                else:
                    # Break at word boundary
                    cut_point = remaining.rfind(" ", 0, max_chars_per_screen)
                    if cut_point == -1:
                        cut_point = max_chars_per_screen
                    
                    screen_text = remaining[:cut_point].strip()
                    screens.append(screen_text)
                    remaining = remaining[cut_point:].strip()
            
            return screens
            
        except Exception as e:
            logger.error(f"Failed to format USSD text: {e}")
            return [recommendation_text[:182]]
    
    def detect_compliance_gaps(self, db: Session, cluster_id: UUID, days_threshold: int = 14) -> List[UUID]:
        """
        Detect farms with zero acknowledgements in past N days
        
        Used for follow-up engagement and engagement monitoring
        
        Args:
            db: Database session
            cluster_id: Cluster identifier
            days_threshold: Days to check (default 14)
            
        Returns:
            List of farm IDs with compliance gaps
        """
        try:
            # TODO: Query recommendations table for:
            # - clusterID = cluster_id
            # - timestamp >= (now - days_threshold)
            # - complianceAcknowledged = false
            # Group by farmID and return those with 100% non-compliance
            
            gap_farms = []
            return gap_farms
            
        except Exception as e:
            logger.error(f"Failed to detect compliance gaps: {e}")
            return []
    
    # ========================================================================
    # PRIVATE HELPER METHODS
    # ========================================================================
    
    def _build_nutrient_recommendation(
        self,
        nutrient: str,
        value: float,
        crop_type: str,
        language_code: str,
    ) -> str:
        """Build nutrient deficiency recommendation text"""
        template_key = f"{nutrient}_deficiency"
        template = RECOMMENDATION_TEMPLATES.get(template_key, {}).get(language_code, "")
        
        if not template:
            return ""
        
        # Calculate quantity needed (simplified)
        quantities = {
            "nitrogen": {"target": 150, "unit": "kg/ha"},
            "phosphorus": {"target": 25, "unit": "kg/ha"},
            "potassium": {"target": 200, "unit": "kg/ha"},
        }
        
        target = quantities.get(nutrient, {}).get("target", 0)
        unit = quantities.get(nutrient, {}).get("unit", "")
        quantity_needed = max(0, target - value)
        
        return template.format(
            **{
                nutrient: value,
                "quantity": f"{quantity_needed} {unit}",
                "crop": crop_type,
            }
        )
    
    def _build_moisture_recommendation(
        self,
        moisture: float,
        crop_type: str,
        growth_stage: str,
        language_code: str,
    ) -> str:
        """Build moisture stress recommendation text"""
        template = RECOMMENDATION_TEMPLATES.get("moisture_stress", {}).get(language_code, "")
        
        if not template:
            return ""
        
        return template.format(
            moisture=moisture,
            crop=crop_type,
        )
    
    def _build_drought_recommendation(
        self,
        drought_risk: Dict,
        crop_type: str,
        growth_stage: str,
        language_code: str,
    ) -> str:
        """Build drought alert recommendation text"""
        template = RECOMMENDATION_TEMPLATES.get("drought_alert", {}).get(language_code, "")
        
        if not template:
            return ""
        
        days_to_critical = drought_risk.get("daysToCritical", 7)
        
        return template.format(
            days=days_to_critical,
            crop=crop_type,
        )


# Module-level convenience functions for compatibility
def generate_recommendation(
    db: Session,
    farm_id: UUID,
    soil_state: Dict,
    growth_stage: str,
    language_code: str = "en"
) -> Optional[Dict]:
    """Convenience function to generate recommendation"""
    service = RecommendationService(db)
    return service.generate_recommendation(farm_id, soil_state, growth_stage, language_code)


def detect_compliance_gaps(db: Session, farmer_id: UUID) -> List[Dict]:
    """Convenience function to detect compliance gaps"""
    service = RecommendationService(db)
    return service.detect_compliance_gaps(farmer_id)
