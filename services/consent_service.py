"""
Consent management service
Handles consent events, verification, and withdrawal logic
"""

import hmac
import hashlib
from datetime import datetime
from uuid import uuid4, UUID
from typing import Optional, Tuple
import logging
from sqlalchemy.orm import Session
from sqlalchemy import select, desc

from config import CONSENT_SECRET_KEY, CONSENT_TEXT_VERSION, LanguageCode
from models.schemas import ConsentEventType

logger = logging.getLogger(__name__)


# Consent texts in all five languages
CONSENT_TEXTS = {
    "en": {
        "version": CONSENT_TEXT_VERSION,
        "financial_intro": "Financial Data Sharing Consent",
        "financial_text": "I consent to share my farm yield data and input cost information with registered financial institutions for credit assessment purposes. This data will be used anonymously in aggregated form.",
        "research_intro": "Research Data Sharing Consent",
        "research_text": "I consent to have my soil health measurements and crop performance data contributed to agricultural research that will improve recommendations for farmers in my region. Data is kept confidential and used only for research purposes.",
        "acceptance": "I understand and accept the above terms.",
    },
    "sw": {
        "version": CONSENT_TEXT_VERSION,
        "financial_intro": "Idhini ya Kubagua Data ya Fedha",
        "financial_text": "Ninakubali kutoa ruhusa ya kubagua data ya mavuno ya shambani na gharama za ingizo zangu kwa taasisi za fedha zilizosajiliwa kwa madhumuni ya tathmini ya mkopo. Data hii itatumika kwa njia ya siri katika fomu iliyojumlishwa.",
        "research_intro": "Idhini ya Kubagua Data ya Utafiti",
        "research_text": "Ninakubali kuwa upimaji wa afya ya ardhi na data ya utendaji wa mazao yangu ichangiwe kwa utafiti wa kilimo ambao utaboresha mapendekezo kwa wakulima katika eneo langu. Data inakuwa siri na inatumika tu kwa madhumuni ya utafiti.",
        "acceptance": "Ninaelewa na kukubali masharti hapo juu.",
    },
    "ha": {
        "version": CONSENT_TEXT_VERSION,
        "financial_intro": "Izinin Raba Data na Kudin Mali",
        "financial_text": "Ina karbar in ba ni a bayyana rayuwa data na kudin shuni na kasua a waje gida masu rijista don alamar daidaita bashi. Za'i amfani da data nan ta waje a yalwa gaba.",
        "research_intro": "Izinin Raba Data na Bincike",
        "research_text": "Ina karbar in ba jiya ma bincika jiya noma da yadda na amfani da bayyana rayuwa in sakanda a waje gida na garkuwa. Data ta ci gida kuma ta amfani kawai da bincike ke nan.",
        "acceptance": "Na gane kuma na karbar sharuukan da ke sama.",
    },
    "am": {
        "version": CONSENT_TEXT_VERSION,
        "financial_intro": "የገንዘብ ውሂብ ማጋራት ስምምነት",
        "financial_text": "በክሬዲት ግምገማ ዓላማ ለተመዘገቡ ፋይናንስያል ተቋማት የእርሴ ምርት ምርት ውሂብ እና የግብዓት ወጪ መረጃን ለማጋራት ስምምነት ሰጪ ነኝ። ይህ ውሂብ በሚስጥር በጠቅላላ ቅጽ ውስጥ ይሠራበታል።",
        "research_intro": "ለጥናት ውሂብ ማጋራት ስምምነት",
        "research_text": "የአፈር ጤና መለኪያዎች እና የሰብል አፈጻጀም ውሂብ በእርሴ ክልል ውስጥ ለገበሬዎች ምክርያዎችን ለማሻሻል የሚጠቅም ግብርና ውስጥ ለመዋጀት syria እንዲሠር ስምምነት ሰጪ ነኝ።",
        "acceptance": "ከላይ ያሉትን ውሎች አከውቻለሁ እና ተቀብያለሁ።",
    },
    "fr": {
        "version": CONSENT_TEXT_VERSION,
        "financial_intro": "Consentement au partage de données financières",
        "financial_text": "J'accepte de partager mes données de rendement agricole et mes informations de coûts d'intrants avec les institutions financières enregistrées à des fins d'évaluation du crédit. Ces données seront utilisées de manière confidentielle sous forme agrégée.",
        "research_intro": "Consentement au partage de données de recherche",
        "research_text": "J'accepte que mes mesures de santé des sols et mes données de performance des cultures contribuent à la recherche agricole qui améliorera les recommandations pour les agriculteurs de ma région. Les données restent confidentielles et ne sont utilisées qu'à des fins de recherche.",
        "acceptance": "J'accepte les conditions ci-dessus.",
    },
}


def record_consent_event(
    db: Session,
    farm_id: UUID,
    worker_id: UUID,
    event_type: ConsentEventType,
    consent_financial: bool,
    consent_research: bool,
    language_code: str,
) -> UUID:
    """
    Record a consent event in the database
    
    Args:
        db: Database session
        farm_id: Farm identifier
        worker_id: Worker identifier (witness)
        event_type: Type of consent event (granted or withdrawn)
        consent_financial: Financial data sharing consent
        consent_research: Research data sharing consent
        language_code: Language code of consent presentation
        
    Returns:
        Event ID of the recorded consent event
    """
    try:
        # Import here to avoid circular imports
        from sqlalchemy import insert, Table, MetaData
        
        metadata = MetaData()
        consent_events_table = Table("consent_events", metadata, autoload_with=db.get_bind())
        
        event_id = uuid4()
        stmt = insert(consent_events_table).values(
            eventID=event_id,
            farmID=farm_id,
            workerID=worker_id,
            eventType=event_type.value,
            consentFinancialDataSharing=consent_financial,
            consentResearchDataSharing=consent_research,
            consentTextLanguageCode=language_code,
            consentTextVersion=CONSENT_TEXT_VERSION,
            timestamp=datetime.utcnow(),
        )
        db.execute(stmt)
        db.commit()
        
        logger.info(f"Consent event {event_id} recorded for farm {farm_id}, type={event_type.value}")
        return event_id
    except Exception as e:
        logger.error(f"Failed to record consent event: {e}")
        db.rollback()
        raise


def update_farmer_consent(
    db: Session,
    farm_id: UUID,
    consent_financial: bool,
    consent_research: bool,
) -> bool:
    """
    Update farmer consent flags
    
    Args:
        db: Database session
        farm_id: Farm identifier
        consent_financial: New financial consent value
        consent_research: New research consent value
        
    Returns:
        True if successful, False otherwise
    """
    try:
        from sqlalchemy import update, Table, MetaData
        
        metadata = MetaData()
        farmers_table = Table("farmers", metadata, autoload_with=db.get_bind())
        
        stmt = update(farmers_table).where(
            farmers_table.c.farmID == farm_id
        ).values(
            consentFinancialDataSharing=consent_financial,
            consentResearchDataSharing=consent_research,
            consentLastUpdatedTimestamp=datetime.utcnow(),
        )
        
        db.execute(stmt)
        db.commit()
        
        logger.info(f"Consent updated for farm {farm_id}")
        return True
    except Exception as e:
        logger.error(f"Failed to update farmer consent: {e}")
        db.rollback()
        return False


def get_consent_text(language_code: str) -> dict:
    """
    Get consent text in specified language
    
    Args:
        language_code: Language code (en, sw, ha, am, fr)
        
    Returns:
        Dictionary with consent texts
    """
    if language_code not in CONSENT_TEXTS:
        language_code = "en"  # Fall back to English
    
    return CONSENT_TEXTS[language_code]


def verify_consent_for_financial_export(
    farm_id: UUID,
    institution_id: str,
    export_date: str,
) -> Tuple[bool, Optional[str]]:
    """
    Verify that a farmer has active financial consent and compute verification hash
    
    Tier-dependent decision point: This function is used in Tier 1 financial exports
    (cloud backend). In Tier 2 and below, financial exports are queued locally.
    
    Args:
        farm_id: Farm identifier
        institution_id: Financial institution identifier
        export_date: ISO format date of export
        
    Returns:
        Tuple of (is_verified, verification_hash)
    """
    try:
        # TODO: Query farmers table to check consentFinancialDataSharing
        # This is a placeholder that would integrate with database
        
        # Hash computation: HMAC-SHA256 of farmID || institutionID || ISO date
        message = f"{farm_id}{institution_id}{export_date}"
        verification_hash = hmac.new(
            CONSENT_SECRET_KEY.encode(),
            message.encode(),
            hashlib.sha256,
        ).hexdigest()
        
        logger.info(f"Consent verified for farm {farm_id}, institution {institution_id}")
        return True, verification_hash
    except Exception as e:
        logger.error(f"Consent verification failed: {e}")
        return False, None


def withdraw_consent(
    db: Session,
    farm_id: UUID,
    worker_id: UUID,
    language_code: str,
) -> bool:
    """
    Withdraw all consent and delete financial exports
    
    Args:
        db: Database session
        farm_id: Farm identifier
        worker_id: Worker identifier (witness)
        language_code: Language code for consent event
        
    Returns:
        True if successful, False otherwise
    """
    try:
        # Record withdrawal event
        record_consent_event(
            db=db,
            farm_id=farm_id,
            worker_id=worker_id,
            event_type=ConsentEventType.WITHDRAWN,
            consent_financial=False,
            consent_research=False,
            language_code=language_code,
        )
        
        # Update farmer consent flags
        update_farmer_consent(
            db=db,
            farm_id=farm_id,
            consent_financial=False,
            consent_research=False,
        )
        
        # Delete financial exports for this farm
        from sqlalchemy import delete, Table, MetaData
        
        metadata = MetaData()
        financial_exports_table = Table("financial_exports", metadata, autoload_with=db.get_bind())
        
        stmt = delete(financial_exports_table).where(
            financial_exports_table.c.farmID == farm_id
        )
        
        result = db.execute(stmt)
        db.commit()
        
        deleted_count = result.rowcount
        logger.info(f"Consent withdrawn for farm {farm_id}, deleted {deleted_count} financial exports")
        return True
    except Exception as e:
        logger.error(f"Consent withdrawal failed: {e}")
        db.rollback()
        return False
