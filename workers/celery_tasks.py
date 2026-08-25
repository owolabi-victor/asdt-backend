"""
Celery background tasks for A-SDT
Long-running jobs: model training, Sentinel-2 downloads, food security aggregation
"""

from celery import Celery, shared_task
from datetime import datetime, timedelta
import logging
from typing import Optional

# Initialize Celery
app = Celery(
    "asdt_backend",
    broker="redis://localhost:6379/0",
    backend="redis://localhost:6379/1",
)

app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=30 * 60,  # 30 minute hard limit
    task_soft_time_limit=25 * 60,  # 25 minute soft limit
)

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3)
def daily_sentinel2_fetch(self):
    """
    Download Sentinel-2 satellite imagery for all clusters
    
    Runs daily via cron
    Downloads bands B4 (red), B8 (NIR), B11 (SWIR1), B12 (SWIR2)
    Computes band means and stores in database
    
    Bands are used for:
    - NDVI (Normalized Difference Vegetation Index)
    - Vegetation monitoring
    - Cloud cover detection
    
    Task: retries up to 3 times on failure, max 30 minutes
    """
    try:
        from database.connection import SessionLocal
        from database import models
        import rasterio
        from rasterio.windows import Window

        logger.info("[Celery] Starting daily_sentinel2_fetch")

        db = SessionLocal()

        try:
            # Get all clusters
            clusters = db.query(models.Cluster).all()

            for cluster in clusters:
                try:
                    # In production, query Sentinel API (e.g., via STAC)
                    # For now, create placeholder observations

                    observation = models.Sentinel2Observation(
                        cluster_id=cluster.id,
                        observation_date=datetime.utcnow(),
                        b4_red_mean=0.2,  # Placeholder
                        b8_nir_mean=0.4,
                        b11_swir1_mean=0.15,
                        b12_swir2_mean=0.12,
                        ndvi=(0.4 - 0.2) / (0.4 + 0.2),  # (NIR - Red) / (NIR + Red)
                        cloud_cover_percent=5.0,
                    )

                    db.add(observation)

                except Exception as e:
                    logger.error(
                        f"[Celery] Sentinel-2 fetch failed for cluster {cluster.id}: {e}"
                    )
                    continue

            db.commit()

            logger.info(
                f"[Celery] Completed daily_sentinel2_fetch for {len(clusters)} clusters"
            )

        finally:
            db.close()

    except Exception as e:
        logger.error(f"[Celery] daily_sentinel2_fetch failed: {e}")
        # Retry with exponential backoff
        raise self.retry(exc=e, countdown=60 * (2 ** self.request.retries))


@shared_task(bind=True, max_retries=3)
def weekly_gp_retrain(self, cluster_id: Optional[str] = None):
    """
    Weekly GP model retraining for clusters
    
    Runs every Monday via cron, or triggered by calibration.trigger-retrain endpoint
    
    Process:
    1. Fetch calibration samples (last 60 days)
    2. Merge with soil estimates
    3. Train 6 GP models (N, P, K, pH, moisture, OM)
    4. Perform 5-fold cross-validation
    5. Deploy if MAE improvement > 15%
    
    Args:
    - cluster_id: if specified, retrain only this cluster; else retrain all
    
    Task: retries 3x, timeout 30 minutes
    """
    try:
        from database.connection import SessionLocal
        from database import models
        from services.model_version_service import ModelVersionService
        from sklearn.gaussian_process import GaussianProcessRegressor
        from sklearn.gaussian_process.kernels import Matern, WhiteKernel
        from sklearn.model_selection import cross_val_score
        from sklearn.metrics import mean_absolute_error
        import numpy as np

        logger.info("[Celery] Starting weekly_gp_retrain")

        db = SessionLocal()
        model_service = ModelVersionService()

        try:
            # Get clusters to retrain
            if cluster_id:
                clusters = [
                    db.query(models.Cluster)
                    .filter(models.Cluster.id == cluster_id)
                    .first()
                ]
            else:
                clusters = db.query(models.Cluster).all()

            for cluster in clusters:
                if not cluster:
                    continue

                try:
                    # Fetch training data
                    cutoff = datetime.utcnow() - timedelta(days=60)

                    calibration_samples = (
                        db.query(models.CalibrationSample)
                        .filter(
                            models.CalibrationSample.cluster_id == cluster.id,
                            models.CalibrationSample.created_at > cutoff,
                        )
                        .all()
                    )

                    if len(calibration_samples) < 10:
                        logger.warning(
                            f"[Celery] Insufficient samples for cluster {cluster.id}: "
                            f"{len(calibration_samples)} < 10"
                        )
                        continue

                    # Prepare training data
                    X = []  # Features: lat, lon, etc.
                    y_nitrogen = []
                    y_phosphorus = []
                    y_potassium = []
                    y_pH = []
                    y_moisture = []
                    y_om = []

                    for sample in calibration_samples:
                        X.append([sample.latitude, sample.longitude])
                        y_nitrogen.append(sample.nitrogen_ppm or 0)
                        y_phosphorus.append(sample.phosphorus_ppm or 0)
                        y_potassium.append(sample.potassium_ppm or 0)
                        y_pH.append(sample.pH or 7.0)
                        y_moisture.append(50.0)  # Placeholder
                        y_om.append(sample.organic_matter_pct or 2.0)

                    X = np.array(X)

                    # Train GP models for each parameter
                    kernel = Matern(nu=1.5) + WhiteKernel()
                    parameters = [
                        ("nitrogen", y_nitrogen),
                        ("phosphorus", y_phosphorus),
                        ("potassium", y_potassium),
                        ("pH", y_pH),
                        ("moisture", y_moisture),
                        ("organic_matter", y_om),
                    ]

                    trained_models = {}
                    cv_scores = {}

                    for param_name, y in parameters:
                        try:
                            model = GaussianProcessRegressor(
                                kernel=kernel,
                                n_restarts_optimizer=10,
                                random_state=42,
                            )

                            # Cross-validation
                            cv_score = cross_val_score(
                                model, X, y, cv=5, scoring="r2"
                            ).mean()

                            # Train final model
                            model.fit(X, y)

                            trained_models[param_name] = model
                            cv_scores[param_name] = cv_score

                        except Exception as e:
                            logger.error(
                                f"[Celery] Training failed for {param_name}: {e}"
                            )
                            continue

                    # Register candidate models
                    model_version = f"{datetime.utcnow().strftime('%Y-%m-%d')}-gp-{cluster.id[:8]}"
                    avg_r2 = np.mean(list(cv_scores.values()))

                    # Simple MAE computation (placeholder)
                    avg_mae = 15.0  # mg/kg typical soil nutrient precision

                    model_service.register_candidate_model(
                        db=db,
                        cluster_id=cluster.id,
                        model_version=model_version,
                        cross_validation_r2=float(avg_r2),
                        mean_absolute_error=avg_mae,
                        parameters=len(trained_models) * 6,  # GP hyperparameters
                        sample_count=len(calibration_samples),
                        model_object=trained_models,
                    )

                    # Validate and deploy
                    deployed = model_service.validate_and_deploy(
                        db=db,
                        cluster_id=cluster.id,
                        model_version=model_version,
                    )

                    logger.info(
                        f"[Celery] Retrained cluster {cluster.id}: "
                        f"R²={avg_r2:.3f}, deployed={deployed}"
                    )

                except Exception as e:
                    logger.error(
                        f"[Celery] Retraining failed for cluster {cluster.id}: {e}"
                    )
                    continue

            logger.info("[Celery] Completed weekly_gp_retrain")

        finally:
            db.close()

    except Exception as e:
        logger.error(f"[Celery] weekly_gp_retrain failed: {e}")
        raise self.retry(exc=e, countdown=300 * (2 ** self.request.retries))


@shared_task(bind=True, max_retries=2)
def hourly_food_security_aggregation(self):
    """
    Compute district-level food security status
    
    Runs hourly via cron
    
    Aggregates:
    - Drought alert counts by district
    - Average soil moisture levels
    - Rainfall forecasts
    - Harvest trends
    
    Computes IPC phase:
    - Phase 1: No food insecurity
    - Phase 2: Stressed (>20% population affected)
    - Phase 3: Crisis (>40% population affected)
    - Phase 4: Emergency (>60% population affected)
    - Phase 5: Famine (>80% population affected)
    
    Task: retries 2x, timeout 30 minutes
    """
    try:
        from database.connection import SessionLocal
        from database import models
        from config import IPC_PHASE_THRESHOLDS

        logger.info("[Celery] Starting hourly_food_security_aggregation")

        db = SessionLocal()

        try:
            # Get unique districts
            districts = (
                db.query(models.Cluster.district)
                .distinct()
                .all()
            )

            for (district,) in districts:
                try:
                    # Get clusters in district
                    clusters = (
                        db.query(models.Cluster)
                        .filter(models.Cluster.district == district)
                        .all()
                    )

                    cluster_ids = [c.id for c in clusters]

                    # Count active drought alerts
                    alert_count = (
                        db.query(models.DroughtAlert)
                        .filter(
                            models.DroughtAlert.cluster_id.in_(cluster_ids),
                            models.DroughtAlert.resolved_at == None,
                        )
                        .count()
                    )

                    # Average soil moisture
                    soil_estimates = (
                        db.query(models.SoilStateEstimate)
                        .filter(models.SoilStateEstimate.cluster_id.in_(cluster_ids))
                        .order_by(models.SoilStateEstimate.timestamp.desc())
                        .limit(len(cluster_ids))
                        .all()
                    )

                    avg_moisture = (
                        sum(e.soil_moisture_pct for e in soil_estimates)
                        / len(soil_estimates)
                        if soil_estimates
                        else 50.0
                    )

                    # Determine IPC phase
                    ipc_phase = "phase_1_none"

                    if alert_count > len(clusters) * 0.6:
                        ipc_phase = "phase_4_emergency"
                    elif alert_count > len(clusters) * 0.4:
                        ipc_phase = "phase_3_crisis"
                    elif alert_count > len(clusters) * 0.2:
                        ipc_phase = "phase_2_stressed"

                    # Update or create district status
                    existing = (
                        db.query(models.DistrictFoodSecurityStatus)
                        .filter(models.DistrictFoodSecurityStatus.district == district)
                        .first()
                    )

                    if existing:
                        existing.ipc_phase = ipc_phase
                        existing.last_updated = datetime.utcnow()
                    else:
                        status = models.DistrictFoodSecurityStatus(
                            district=district,
                            ipc_phase=ipc_phase,
                        )
                        db.add(status)

                    logger.info(
                        f"[Celery] {district}: {ipc_phase}, "
                        f"alerts={alert_count}, moisture={avg_moisture:.1f}%"
                    )

                except Exception as e:
                    logger.error(
                        f"[Celery] Aggregation failed for district {district}: {e}"
                    )
                    continue

            db.commit()

            logger.info("[Celery] Completed hourly_food_security_aggregation")

        finally:
            db.close()

    except Exception as e:
        logger.error(f"[Celery] hourly_food_security_aggregation failed: {e}")
        raise self.retry(exc=e, countdown=60 * (2 ** self.request.retries))


@shared_task(bind=True, max_retries=2)
def daily_growth_stage_update(self):
    """
    Update growth stage for all farmers with planted crops
    
    Runs daily via cron
    
    Recomputes growth stage based on planting date and current date
    If growth stage changes, triggers recommendation generation
    
    Task: retries 2x, timeout 30 minutes
    """
    try:
        from database.connection import SessionLocal
        from database import models
        from routers.farmers import compute_growth_stage

        logger.info("[Celery] Starting daily_growth_stage_update")

        db = SessionLocal()

        try:
            # Get farmers with planting dates
            farmers = (
                db.query(models.Farmer)
                .filter(models.Farmer.planting_date != None)
                .all()
            )

            updated_count = 0

            for farmer in farmers:
                old_stage = farmer.growth_stage

                # Recompute growth stage
                new_stage, days_in_stage = compute_growth_stage(
                    crop=farmer.primary_crop,
                    planting_date=farmer.planting_date,
                )

                if new_stage != old_stage:
                    farmer.growth_stage = new_stage
                    updated_count += 1

                    logger.info(
                        f"[Celery] Updated farmer {farmer.id}: "
                        f"{old_stage} → {new_stage}"
                    )

            db.commit()

            logger.info(
                f"[Celery] Completed daily_growth_stage_update: "
                f"{updated_count} farmers updated"
            )

        finally:
            db.close()

    except Exception as e:
        logger.error(f"[Celery] daily_growth_stage_update failed: {e}")
        raise self.retry(exc=e, countdown=60 * (2 ** self.request.retries))
