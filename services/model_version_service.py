"""
Model versioning and GP model management
Handles model deployment, validation, and rollback
"""

from datetime import datetime, timedelta
from typing import Optional, Dict, Any
import logging
import joblib
import os

from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


class ModelVersionService:
    """
    Manages soil estimation model versions
    
    Handles:
    - Registering candidate models from training
    - Validating new models (MAE threshold check)
    - Deploying validated models
    - Rolling back to previous models
    - Loading active model for inference
    """

    def __init__(self, model_storage_path: str = "/tmp/asdt_models"):
        self.model_storage_path = model_storage_path
        os.makedirs(model_storage_path, exist_ok=True)

    def register_candidate_model(
        self,
        db: Session,
        cluster_id: str,
        model_version: str,
        cross_validation_r2: float,
        mean_absolute_error: float,
        parameters: int,
        sample_count: int,
        model_object: Any,  # Actual scikit-learn model
    ):
        """
        Register a candidate model from training
        
        Args:
        - db: database session
        - cluster_id: which cluster model is for
        - model_version: version identifier (e.g., "2024-01-15-v2")
        - cross_validation_r2: 5-fold CV R² score
        - mean_absolute_error: MAE on validation set
        - parameters: number of parameters trained
        - sample_count: training sample count
        - model_object: actual sklearn model object
        """
        from database import models

        try:
            # Save model to disk
            model_path = os.path.join(self.model_storage_path, f"{model_version}.pkl")
            joblib.dump(model_object, model_path)

            # Create database record
            model_record = models.ModelVersion(
                cluster_id=cluster_id,
                version=model_version,
                status="candidate",
                cross_validation_r2=cross_validation_r2,
                mean_absolute_error=mean_absolute_error,
                parameters=parameters,
                sample_count=sample_count,
            )

            db.add(model_record)
            db.commit()

            logger.info(
                f"[ModelVersion] Registered candidate model: {model_version}, "
                f"R²={cross_validation_r2:.3f}, MAE={mean_absolute_error:.2f}"
            )

            return model_record.id

        except Exception as e:
            db.rollback()
            logger.error(f"[ModelVersion] Failed to register candidate: {e}")
            raise

    def validate_and_deploy(
        self,
        db: Session,
        cluster_id: str,
        model_version: str,
        mae_improvement_threshold: float = 0.15,
    ) -> bool:
        """
        Validate candidate model and deploy if it meets threshold
        
        Validation criteria:
        - 15% MAE improvement over current active model
        - Minimum sample count >= 100
        - R² >= 0.3 (avoid negative models)
        
        If validation passes:
        - Set candidate status to "active"
        - Mark previous active model as "deprecated"
        
        Args:
        - db: database session
        - cluster_id: cluster identifier
        - model_version: version to validate
        - mae_improvement_threshold: 0.15 = 15% improvement required
        
        Returns:
        - True if deployed, False if rejected
        """
        from database import models

        try:
            # Get candidate model
            candidate = (
                db.query(models.ModelVersion)
                .filter_by(cluster_id=cluster_id, version=model_version, status="candidate")
                .first()
            )

            if not candidate:
                logger.warning(
                    f"[ModelVersion] Candidate model not found: {model_version}"
                )
                return False

            # Get active model for comparison
            active = (
                db.query(models.ModelVersion)
                .filter_by(cluster_id=cluster_id, status="active")
                .first()
            )

            # Validation checks
            if candidate.sample_count < 100:
                logger.warning(
                    f"[ModelVersion] Insufficient samples: {candidate.sample_count} < 100"
                )
                return False

            if candidate.cross_validation_r2 < 0.3:
                logger.warning(
                    f"[ModelVersion] Poor R²: {candidate.cross_validation_r2:.3f} < 0.3"
                )
                return False

            if active:
                mae_improvement = (
                    active.mean_absolute_error - candidate.mean_absolute_error
                ) / active.mean_absolute_error

                if mae_improvement < mae_improvement_threshold:
                    logger.warning(
                        f"[ModelVersion] Insufficient improvement: {mae_improvement:.1%} "
                        f"< {mae_improvement_threshold:.1%}"
                    )
                    return False

            # Deployment: update status
            candidate.status = "active"
            candidate.deployed_at = datetime.utcnow()

            # Deprecate previous active model
            if active:
                active.status = "deprecated"

            db.commit()

            logger.info(
                f"[ModelVersion] Deployed model {model_version}: "
                f"R²={candidate.cross_validation_r2:.3f}, "
                f"MAE={candidate.mean_absolute_error:.2f}"
            )

            return True

        except Exception as e:
            db.rollback()
            logger.error(f"[ModelVersion] Deployment failed: {e}")
            return False

    def get_active_model_path(self, db: Session, cluster_id: str) -> Optional[str]:
        """
        Get file path to active model for cluster
        
        Returns:
        - Full path to .pkl model file
        - None if no active model
        """
        from database import models

        try:
            active = (
                db.query(models.ModelVersion)
                .filter_by(cluster_id=cluster_id, status="active")
                .first()
            )

            if not active:
                logger.warning(
                    f"[ModelVersion] No active model for cluster {cluster_id}"
                )
                return None

            model_path = os.path.join(
                self.model_storage_path, f"{active.version}.pkl"
            )

            if not os.path.exists(model_path):
                logger.error(
                    f"[ModelVersion] Model file not found: {model_path}"
                )
                return None

            return model_path

        except Exception as e:
            logger.error(f"[ModelVersion] Failed to get active model: {e}")
            return None

    def rollback_to_previous(self, db: Session, cluster_id: str) -> bool:
        """
        Rollback to previous model version
        
        Used if deployed model performs poorly in production
        Marks current active as deprecated, restores previous
        """
        from database import models

        try:
            # Get all models for cluster, ordered by deployment time
            all_models = (
                db.query(models.ModelVersion)
                .filter_by(cluster_id=cluster_id)
                .order_by(models.ModelVersion.deployed_at.desc())
                .all()
            )

            if len(all_models) < 2:
                logger.warning(
                    "[ModelVersion] Cannot rollback: fewer than 2 models available"
                )
                return False

            current_active = all_models[0]
            previous = all_models[1]

            # Rollback
            current_active.status = "deprecated"
            previous.status = "active"
            previous.deployed_at = datetime.utcnow()

            db.commit()

            logger.info(
                f"[ModelVersion] Rolled back to {previous.version}: "
                f"R²={previous.cross_validation_r2:.3f}"
            )

            return True

        except Exception as e:
            db.rollback()
            logger.error(f"[ModelVersion] Rollback failed: {e}")
            return False

    def load_model(self, model_path: str) -> Optional[Any]:
        """Load scikit-learn model from disk"""
        try:
            return joblib.load(model_path)
        except Exception as e:
            logger.error(f"[ModelVersion] Failed to load model: {e}")
            return None

    def save_model(self, model_path: str, model_object: Any) -> bool:
        """Save scikit-learn model to disk"""
        try:
            joblib.dump(model_object, model_path)
            logger.info(f"[ModelVersion] Saved model to {model_path}")
            return True
        except Exception as e:
            logger.error(f"[ModelVersion] Failed to save model: {e}")
            return False

    def derive_linear_regression_coefficients(
        self, model_object: Any
    ) -> Dict[str, float]:
        """
        Extract linear regression coefficients from trained model
        
        Used by coordinator for local soil estimation
        Provides simpler computation than full GP for Tier 3/4
        
        Returns dict of parameter → coefficient mapping
        """
        try:
            # For sklearn models
            if hasattr(model_object, "kernel_"):
                # GP model - extract from alpha if available
                coefficients = {}
                if hasattr(model_object, "alpha_"):
                    # alpha_ is the dual coefficients
                    coefficients["gp_alpha"] = model_object.alpha_.tolist()
                return coefficients
            else:
                # Other models
                return {}

        except Exception as e:
            logger.error(f"[ModelVersion] Failed to extract coefficients: {e}")
            return {}
