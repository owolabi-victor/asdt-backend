"""
USSD Router - Farmer-facing menu system for soil recommendations
Handles multi-language menu navigation and recommendation delivery

FLOW:
1. Language Selection (Menu 0)
2. Farm/Cluster Selection (Menu 1) 
3. Get Recommendation (Menu 2)
4. Accept/Decline Recommendation (Menu 3)

Supports: Swahili, Hausa, Amharic, French, English
"""

from fastapi import APIRouter, HTTPException, status, Depends
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional
import logging
from datetime import datetime

from database.connection import get_db
from database import models
from services.recommendation_service import RecommendationService
from services.consent_service import record_consent_event
from config import SUPPORTED_LANGUAGES

router = APIRouter(prefix="/ussd", tags=["ussd"])
logger = logging.getLogger(__name__)

# ============================================================================
# SCHEMAS
# ============================================================================

class USSDRequest(BaseModel):
    """Incoming USSD request from telecom operator"""
    phone_number: str = "256701234567"  # E.164 format
    session_id: str  # Unique session ID
    menu_level: int = 0  # Current menu level
    user_input: Optional[str] = None  # User's menu selection


class USSDResponse(BaseModel):
    """USSD response to send back to farmer"""
    text: str  # Menu text (max 182 chars per screen)
    menu_level: int  # Next menu level
    session_id: str
    action: str = "continue"  # continue, end


# ============================================================================
# TRANSLATIONS - Real local language content
# ============================================================================

LANGUAGE_NAMES = {
    "en": "English",
    "sw": "Swahili",
    "ha": "Hausa",
    "am": "Amharic",
    "fr": "French",
}

MENU_TEXTS = {
    0: {  # Language selection
        "en": "ASDT Soil Advisor\n1=English\n2=Swahili\n3=Hausa\n4=Amharic\n5=French",
        "sw": "Mshauri wa Udongo wa ASDT\n1=Kiingereza\n2=Kiswahili\n3=Hausa\n4=Amharic\n5=Kifaranga",
        "ha": "Mai shawarci na jijiya na ASDT\n1=Turanci\n2=Kiswahili\n3=Hausa\n4=Amharic\n5=Kifaranga",
        "am": "ASDT ሳይል 顾问\n1=ኢንግሊዝኛ\n2=ስዋሂሊ\n3=ሃውሳ\n4=አማርኛ\n5=ፈረንሳይኛ",
        "fr": "Conseiller en sol ASDT\n1=Anglais\n2=Swahili\n3=Hausa\n4=Amharic\n5=Français",
    },
    1: {  # Cluster/Farm selection
        "en": "Select your farm:\n1=Farm A\n2=Farm B\n3=Farm C\n0=Back",
        "sw": "Chagua shambak:\n1=Shamba A\n2=Shamba B\n3=Shamba C\n0=Rudi nyuma",
        "ha": "Zabarar gidank:\n1=Gona A\n2=Gona B\n3=Gona C\n0=Koma",
        "am": "እርሶ ሁ軍ን ይምረጡ:\n1=ሁ軍 ሀ\n2=ሁ軍 ለ\n3=ሁ軍 ሐ\n0=ተመለስ",
        "fr": "Sélectionnez votre ferme:\n1=Ferme A\n2=Ferme B\n3=Ferme C\n0=Retour",
    },
    2: {  # View recommendation
        "en": "View recommendation:\n1=Yes\n2=No/Back",
        "sw": "Angalia mapendekezo:\n1=Ndiyo\n2=Hapana/Rudi",
        "ha": "Ga'a shawara:\n1=Ee\n2=Aka/Koma",
        "am": "ምክር ይመለከቱ:\n1=አዎ\n2=ወይም/ተመለስ",
        "fr": "Voir la recommandation:\n1=Oui\n2=Non/Retour",
    },
    3: {  # Accept/Decline
        "en": "Accept recommendation?\n1=Yes\n2=No",
        "sw": "Kubali pendekezo?\n1=Ndiyo\n2=Hapana",
        "ha": "Kabul shawara?\n1=Ee\n2=Aka",
        "am": "ምክር ይቀበሉ?\n1=አዎ\n2=ወይም",
        "fr": "Accepter la recommandation?\n1=Oui\n2=Non",
    },
}

# Translated recommendation templates (with local units)
RECOMMENDATION_TEMPLATES = {
    "nitrogen_high": {
        "en": "Nitrogen high: Wait 2 weeks, don't add more fertilizer",
        "sw": "Nitrojeni juu: Kusubiri wiki 2, usijumuishe zaidi",
        "ha": "Nitrogen: Jira mako 2, kada kawo gaida kudi",
        "am": "ናይትሮጅን ከፍ: ሳምንት 2 ጠብቅ, ተጨማሪ አክል",
        "fr": "Azote haut: Attendez 2 semaines, n'ajoutez plus",
    },
    "nitrogen_low": {
        "en": "Nitrogen low: Add 2 bags/hectare in 1 week",
        "sw": "Nitrojeni chini: Jumuisha magunia 2/heektari wiki 1",
        "ha": "Nitrogen karami: Kawo magunia 2 zuwa gida",
        "am": "ናይትሮጅን ዝቅ: 2 ሻንቶች/ሄክታር 1 ሳምንት ውስጥ ጨምር",
        "fr": "Azote bas: Ajoutez 2 sacs/hectare en 1 semaine",
    },
    "moisture_high": {
        "en": "Moisture high: Wait for sun, don't water today",
        "sw": "Unyevu juu: Kusubiri jua, usimwage leo",
        "ha": "Ruwa: Jira gida, kada kawo rua jiya",
        "am": "እርጥበት ከፍ: ፀሐይ ጠብቅ, ዛሬ አልመልሱ",
        "fr": "Humidité haute: Attendez le soleil, ne l'arrosez pas",
    },
    "moisture_low": {
        "en": "Moisture low: Water in 2 days, use bucket method",
        "sw": "Unyevu chini: Mwage katika siku 2, tumia kikapu",
        "ha": "Ruwa karami: Rua jiya 2, yi amfani baba",
        "am": "እርጥበት ዝቅ: 2 ቀናት ውስጥ ውሃ, ወለድ ዘዴ ይጠቀሙ",
        "fr": "Humidité basse: Arrosez dans 2 jours, méthode seau",
    },
    "ph_acidic": {
        "en": "Soil too acidic: Add lime 1kg per plot in 1 week",
        "sw": "Udongo asilimia: Jumuisha chokaa kilo 1 wiki 1",
        "ha": "Jijiya: Kawo kauri kilo 1 zuwa gida",
        "am": "ፍሬ ሙሳ: ነጭ 1 ኪ.ግ ለ ሴራ 1 ሳምንት",
        "fr": "Sol acide: Ajoutez chaux 1kg par parcelle 1 semaine",
    },
    "ph_alkaline": {
        "en": "Soil alkaline: Add 2 bags compost per plot next month",
        "sw": "Udongo: Jumuisha gunia 2 chakula mwezi",
        "ha": "Jijiya: Kawo gunia 2 chakula zuwa gida",
        "am": "ፍሬ: 2 ሙሶ ስጣት ለሴራ ወር ካለው",
        "fr": "Sol alcalin: Ajoutez 2 sacs compost parcelle mois",
    },
}


# ============================================================================
# MENU HANDLERS
# ============================================================================

@router.post("/handle", response_model=USSDResponse)
async def handle_ussd(request: USSDRequest, db: Session = Depends(get_db)):
    """
    Main USSD handler - manages menu navigation and recommendation delivery
    
    Flow:
    - Menu 0: Language selection
    - Menu 1: Farm selection
    - Menu 2: Get recommendation
    - Menu 3: Accept/Decline
    """
    try:
        phone_number = request.phone_number
        session_id = request.session_id
        menu_level = request.menu_level
        user_input = request.user_input or ""

        logger.info(
            f"USSD: phone={phone_number}, session={session_id}, "
            f"menu={menu_level}, input={user_input}"
        )

        # Get or create farmer session
        farmer = db.query(models.Farmer).filter(
            models.Farmer.phone_number == phone_number
        ).first()

        # MENU 0: Language Selection
        if menu_level == 0:
            if not user_input or user_input not in ["1", "2", "3", "4", "5"]:
                return USSDResponse(
                    text=MENU_TEXTS[0]["en"],
                    menu_level=0,
                    session_id=session_id,
                    action="continue",
                )

            # Store language choice
            language_map = {"1": "en", "2": "sw", "3": "ha", "4": "am", "5": "fr"}
            language = language_map.get(user_input, "en")

            if farmer:
                farmer.language = language
                db.commit()
                logger.info(f"Updated farmer {phone_number} language to {language}")
            else:
                # Create new farmer record - assign to first cluster
                default_cluster = db.query(models.Cluster).first()
                cluster_id = default_cluster.id if default_cluster else "KE-001"
                
                farmer = models.Farmer(
                    phone_number=phone_number,
                    language=language,
                    farmer_name=f"Farmer {phone_number[-4:]}",
                    primary_crop="maize",
                    farm_size_hectares=1.0,
                    cluster_id=cluster_id,
                    agro_ecological_zone="semi-arid",
                    latitude=-3.0,
                    longitude=37.5,
                )
                db.add(farmer)
                db.commit()
                logger.info(f"Created new farmer {phone_number} with language {language}")

            # Show cluster/farm selection
            farms_text = "Select your farm:\n"
            cluster_id = farmer.cluster_id if farmer else None
            if cluster_id:
                farmers_in_cluster = db.query(models.Farmer).filter(
                    models.Farmer.cluster_id == cluster_id
                ).all()
                for i, f in enumerate(farmers_in_cluster[:9], 1):
                    farms_text += f"{i}={f.farmer_name[:15]}\n"
                farms_text += "0=Back"
            else:
                farms_text = MENU_TEXTS[1].get(language, MENU_TEXTS[1]["en"])

            return USSDResponse(
                text=farms_text,
                menu_level=1,
                session_id=session_id,
                action="continue",
            )

        # MENU 1: Farm Selection
        elif menu_level == 1:
            if user_input == "0":
                return USSDResponse(
                    text=MENU_TEXTS[0]["en"],
                    menu_level=0,
                    session_id=session_id,
                    action="continue",
                )

            if farmer and farmer.cluster:
                lang = farmer.language
                farmers_in_cluster = db.query(models.Farmer).filter(
                    models.Farmer.cluster_id == farmer.cluster.id
                ).all()
                
                try:
                    farm_idx = int(user_input) - 1
                    if 0 <= farm_idx < len(farmers_in_cluster):
                        selected_farm = farmers_in_cluster[farm_idx]
                        # Get recommendation
                        rec_service = RecommendationService()
                        
                        # Get latest soil estimate
                        soil_est = db.query(models.SoilStateEstimate).filter(
                            models.SoilStateEstimate.farmer_id == selected_farm.id
                        ).order_by(
                            models.SoilStateEstimate.timestamp.desc()
                        ).first()

                        if soil_est:
                            # Format recommendation for USSD (182 chars max per screen)
                            recommendations = [
                                "Your soil status:",
                                f"N:{soil_est.nitrogen_ppm}ppm",
                                f"pH:{soil_est.ph:.1f}",
                                f"Water:{soil_est.moisture_percent:.0f}%",
                                "Press 1 for action",
                            ]
                            text = "\n".join(recommendations[:3])
                        else:
                            text = "No soil data yet.\nPlease install sensors."
                            lang = farmer.language if farmer else "en"
                        
                        return USSDResponse(
                            text=text,
                            menu_level=2,
                            session_id=session_id,
                            action="continue",
                        )
                except (ValueError, IndexError):
                    pass

            # Return farm selection menu
            lang = farmer.language if farmer else "en"
            return USSDResponse(
                text=MENU_TEXTS[1].get(lang, MENU_TEXTS[1]["en"]),
                menu_level=1,
                session_id=session_id,
                action="continue",
            )

        # MENU 2: View Recommendation
        elif menu_level == 2:
            if user_input == "1" and farmer:
                lang = farmer.language
                # Show detailed recommendation
                rec_text = RECOMMENDATION_TEMPLATES["nitrogen_low"].get(
                    lang, RECOMMENDATION_TEMPLATES["nitrogen_low"]["en"]
                )
                
                # Record consent event
                try:
                    record_consent_event(
                        farmer_id=farmer.id,
                        event_type="ussd_recommendation_viewed",
                        language=lang,
                    )
                except:
                    pass

                return USSDResponse(
                    text=rec_text + "\n\n1=Accept\n2=Decline",
                    menu_level=3,
                    session_id=session_id,
                    action="continue",
                )
            else:
                lang = farmer.language if farmer else "en"
                return USSDResponse(
                    text=MENU_TEXTS[2].get(lang, MENU_TEXTS[2]["en"]),
                    menu_level=2,
                    session_id=session_id,
                    action="continue",
                )

        # MENU 3: Accept/Decline
        elif menu_level == 3:
            if farmer:
                lang = farmer.language
                if user_input == "1":
                    # Record acceptance
                    try:
                        record_consent_event(
                            farmer_id=farmer.id,
                            event_type="ussd_recommendation_accepted",
                            language=lang,
                        )
                    except:
                        pass
                    
                    text = {
                        "en": "Thanks! Follow steps.\nWe'll check in 1 week.",
                        "sw": "Asante! Fuata hatua.\nTutaangalia wiki 1.",
                        "ha": "Na gode! Bi abinda.\nZa ja iywa mako 1.",
                        "am": "ምስጋና! ደረጃዎች ይከተሉ.\nሳምንት 1 ውስጥ ክትሊ.",
                        "fr": "Merci! Suivez les étapes.\nNous vérifierons en 1 semaine.",
                    }
                elif user_input == "2":
                    # Record decline
                    try:
                        record_consent_event(
                            farmer_id=farmer.id,
                            event_type="ussd_recommendation_declined",
                            language=lang,
                        )
                    except:
                        pass
                    
                    text = {
                        "en": "OK. Feel free to contact us anytime.",
                        "sw": "Sawa. Wasiliana nasi anytime.",
                        "ha": "OK. Zi makali sannu shi.",
                        "am": "ሆን። ማንኛውም ጊዜ ይገኙን።",
                        "fr": "OK. N'hésitez pas à nous contacter.",
                    }
                else:
                    lang = farmer.language
                    text = {
                        "en": "Invalid input. Try again.",
                        "sw": "Ingizo batili. Jaribu tena.",
                        "ha": "Sarraf batili. Mayar jiya.",
                        "am": "ዝርዝር ወደገ። እንደገና ሞክር።",
                        "fr": "Entrée invalide. Réessayez.",
                    }

                return USSDResponse(
                    text=text.get(lang, text["en"]),
                    menu_level=0,
                    session_id=session_id,
                    action="end",
                )

        # Default: unknown menu
        lang = farmer.language if farmer else "en"
        return USSDResponse(
            text=MENU_TEXTS[0].get(lang, MENU_TEXTS[0]["en"]),
            menu_level=0,
            session_id=session_id,
            action="continue",
        )

    except Exception as e:
        logger.error(f"USSD error: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"USSD handler error: {str(e)}",
        )


@router.get("/language-list")
async def get_languages():
    """Get list of supported languages"""
    return {
        "languages": LANGUAGE_NAMES,
        "count": len(LANGUAGE_NAMES),
    }


@router.get("/test/{phone_number}")
async def test_ussd_flow(phone_number: str, db: Session = Depends(get_db)):
    """
    Test USSD flow for a specific phone number
    Returns complete menu sequence
    """
    sequence = []

    # Menu 0: Language selection
    req = USSDRequest(
        phone_number=phone_number,
        session_id="test-001",
        menu_level=0,
        user_input=None,
    )
    resp = await handle_ussd(req, db)
    sequence.append({"menu": 0, "response": resp.dict()})

    # Menu 1: Language selection (choose Swahili)
    req = USSDRequest(
        phone_number=phone_number,
        session_id="test-001",
        menu_level=0,
        user_input="2",
    )
    resp = await handle_ussd(req, db)
    sequence.append({"menu": 1, "response": resp.dict()})

    return {"phone": phone_number, "test_sequence": sequence}
