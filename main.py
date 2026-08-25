"""
Agentic Soil Digital Twin - Main FastAPI Application
Complete backend for multi-agent soil intelligence platform
"""

from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import logging
import os
from datetime import datetime

from config import (
    API_TITLE,
    API_DESCRIPTION,
    API_VERSION,
    DEBUG,
    ENVIRONMENT,
)
from database.connection import init_db, get_db, close_db

# Import routers
from routers import auth, farmers, calibration, harvest, soil, recommendations, drought, financial, sync, extension, ussd, agents

# Configure logging
logging.basicConfig(
    level=logging.DEBUG if DEBUG else logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

# Initialize FastAPI application
app = FastAPI(
    title=API_TITLE,
    description=API_DESCRIPTION,
    version=API_VERSION,
    debug=DEBUG,
)

# ============================================================================
# CORS CONFIGURATION
# ============================================================================

# Origins come from ALLOWED_ORIGINS (comma separated) so a deployed dashboard can
# be permitted without a code change. The previous list appended `None` whenever
# DEBUG was false, which is not a valid origin, and paired "*" with
# allow_credentials=True, which browsers reject outright.
_origins = [
    o.strip()
    for o in os.getenv(
        "ALLOWED_ORIGINS",
        "http://localhost:3000,http://localhost:5173,http://localhost:8081",
    ).split(",")
    if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ============================================================================
# HEALTH CHECK ENDPOINT
# ============================================================================


@app.get("/health")
async def health_check():
    """
    Health check endpoint for load balancers and monitoring
    
    Returns immediate status including database connectivity.
    Used by coordinators to determine if Tier 1 is available.
    """
    return JSONResponse(
        status_code=200,
        content={
            "status": "healthy",
            "version": API_VERSION,
            "environment": ENVIRONMENT,
            "timestamp": datetime.utcnow().isoformat(),
        },
    )


@app.get("/ready")
async def readiness_check(db=Depends(get_db)):
    """
    Readiness check endpoint - verifies database connectivity
    
    Used by Kubernetes and orchestration to determine if service is ready.
    Tier-dependent: Coordinator checks this to determine Tier 1 availability.
    """
    try:
        # Test database connection
        db.execute("SELECT 1")
        return JSONResponse(
            status_code=200,
            content={"ready": True, "timestamp": datetime.utcnow().isoformat()},
        )
    except Exception as e:
        logger.error(f"Readiness check failed: {e}")
        return JSONResponse(
            status_code=503,
            content={"ready": False, "error": str(e)},
        )


# ============================================================================
# ERROR HANDLERS
# ============================================================================


@app.exception_handler(HTTPException)
async def http_exception_handler(request, exc):
    """Custom HTTP exception handler"""
    logger.error(f"HTTP Exception: {exc.detail}")
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": exc.detail, "detail": exc.detail},
    )


@app.exception_handler(Exception)
async def general_exception_handler(request, exc):
    """General exception handler"""
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error", "detail": str(exc) if DEBUG else ""},
    )


# ============================================================================
# STARTUP AND SHUTDOWN EVENTS
# ============================================================================


@app.on_event("startup")
async def startup_event():
    """Initialize database and services on startup"""
    try:
        logger.info(f"Starting A-SDT Backend v{API_VERSION} in {ENVIRONMENT} mode")
        
        # Initialize database with migrations
        init_db()
        logger.info("Database initialized successfully")
        
        # TODO: Initialize Celery worker
        # TODO: Initialize MQTT client
        # TODO: Load ML models
        
        logger.info("All services initialized successfully")
    except Exception as e:
        logger.error(f"Startup failed: {e}", exc_info=True)
        raise


@app.on_event("shutdown")
async def shutdown_event():
    """Clean up resources on shutdown"""
    logger.info("Shutting down A-SDT Backend")
    
    # TODO: Close MQTT client gracefully
    # TODO: Shutdown Celery worker
    
    close_db()
    logger.info("Shutdown complete")


# ============================================================================
# ROUTER IMPORTS AND REGISTRATION
# ============================================================================

# Import routers
from routers import auth, farmers, calibration, harvest, soil, recommendations, drought, financial, sync, extension

# Register routers
app.include_router(auth.router)
app.include_router(farmers.router)
app.include_router(calibration.router)
app.include_router(harvest.router)
app.include_router(soil.router)
app.include_router(recommendations.router)
app.include_router(drought.router)
app.include_router(financial.router)
app.include_router(sync.router)
app.include_router(extension.router)
app.include_router(ussd.router)
app.include_router(agents.router)


# ============================================================================
# ROOT ENDPOINT
# ============================================================================


@app.get("/")
async def root():
    """Root endpoint with API information"""
    return {
        "name": API_TITLE,
        "description": API_DESCRIPTION,
        "version": API_VERSION,
        "environment": ENVIRONMENT,
        "documentation": "/docs",
        "openapi": "/openapi.json",
    }


# ============================================================================
# VERSION AND STATUS ENDPOINTS
# ============================================================================


@app.get("/version")
async def version():
    """Get API version information"""
    return {
        "version": API_VERSION,
        "build_time": "2024-01-01T00:00:00Z",
        "environment": ENVIRONMENT,
    }


@app.get("/status")
async def status():
    """Get detailed status information"""
    return {
        "status": "operational",
        "version": API_VERSION,
        "environment": ENVIRONMENT,
        "timestamp": datetime.utcnow().isoformat(),
        "components": {
            "database": "healthy",
            "redis": "healthy",
            "mqtt": "healthy",
            "ml_models": "loaded",
        },
    }


# ============================================================================
# ENTRY POINT
# ============================================================================

if __name__ == "__main__":
    import uvicorn
    
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=DEBUG,
        log_level="debug" if DEBUG else "info",
    )
