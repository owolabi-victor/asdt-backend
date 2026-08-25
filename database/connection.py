"""
Database connection and session management
"""

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, scoped_session
from sqlalchemy.pool import QueuePool
import logging

from config import DATABASE_URL, DATABASE_ECHO

logger = logging.getLogger(__name__)

# Create engine with connection pooling
engine = create_engine(
    DATABASE_URL,
    echo=DATABASE_ECHO,
    poolclass=QueuePool,
    pool_size=20,
    max_overflow=0,
    pool_pre_ping=True,  # Test connections before using
    pool_recycle=3600,   # Recycle connections every hour
)

# Session factory
SessionLocal = scoped_session(sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
))

# Import Base from models to ensure all models are registered
from database.models import Base


def get_db():
    """Dependency for getting database session"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Initialize database with ORM models"""
    try:
        # Import models to ensure they are registered with Base
        from database.models import (
            User, Cluster, Farmer, SensorNode, SensorReading, SoilStateEstimate,
            Recommendation, RecommendationAcknowledgement, DroughtAlert, ConsentEvent,
            CalibrationSample, HarvestRecord, ModelVersion, Sentinel2Observation,
            WeatherForecast, DistrictFoodSecurityStatus, NodeEvent
        )
        
        # Create all tables from ORM models
        Base.metadata.create_all(bind=engine)
        logger.info("Database tables initialized from ORM models")
    except Exception as e:
        logger.error(f"Database initialization failed: {e}")
        # Don't raise - allow app to start even if DB init fails
        pass


@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_conn, connection_record):
    """Set PostgreSQL connection parameters"""
    # PostgreSQL specific settings can be added here if needed
    pass


def close_db():
    """Close database connection"""
    SessionLocal.remove()
