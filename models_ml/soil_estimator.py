"""
Soil Parameter Estimator - Gaussian Process ML Pipeline

This module provides the core ML infrastructure for A-SDT:
- Train independent GP models for 6 soil parameters (N, P, K, pH, moisture, OM)
- Predict soil values with uncertainty quantification
- Online learning with windowed retraining
- Model persistence (save/load)
- Cross-validation for quality assessment

The estimator uses scikit-learn's GaussianProcessRegressor with Maternkernel
for smooth function approximation with uncertainty estimates (confidence intervals).

Architecture:
- Independent models per parameter (enables parallel prediction and updates)
- Matern kernel (ν=1.5) for realistic spatial correlation in soils
- WhiteKernel for measurement noise
- 5-fold cross-validation for robustness
- Rolling window online learning (newest 500 samples)
"""

import logging
import numpy as np
import joblib
from typing import Dict, Tuple, Optional, List, Union
from pathlib import Path
from datetime import datetime, timedelta
from uuid import UUID

from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import Matern, WhiteKernel, ConstantKernel
from sklearn.model_selection import cross_val_score, KFold
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.preprocessing import StandardScaler

logger = logging.getLogger(__name__)


class SoilEstimator:
    """
    Gaussian Process estimator for soil parameters
    
    Maintains independent models for 6 parameters:
    - Nitrogen (N) in ppm
    - Phosphorus (P) in ppm
    - Potassium (K) in ppm
    - pH (0-14 scale)
    - Soil Moisture (% volumetric)
    - Organic Matter (% by weight)
    
    Each parameter gets its own GP model for independent calibration and prediction.
    """
    
    PARAMETERS = ["nitrogen", "phosphorus", "potassium", "pH", "moisture", "organic_matter"]
    ONLINE_LEARNING_WINDOW = 500  # Keep newest 500 samples for online updates
    MIN_SAMPLES_FOR_TRAINING = 10  # Minimum samples to train model
    MAE_IMPROVEMENT_THRESHOLD = 0.15  # 15% improvement required for deployment
    
    def __init__(self, cluster_id: Union[str, UUID], model_dir: Optional[Path] = None):
        """
        Initialize soil estimator for a cluster
        
        Args:
            cluster_id: UUID of the cluster
            model_dir: Directory to store/load models (default: ./models_ml/trained/)
        """
        self.cluster_id = str(cluster_id)
        self.model_dir = Path(model_dir or "./models_ml/trained")
        self.model_dir.mkdir(parents=True, exist_ok=True)
        
        # Initialize models dict (one model per parameter)
        self.models: Dict[str, GaussianProcessRegressor] = {}
        self.scalers: Dict[str, StandardScaler] = {}  # Feature scalers per parameter
        
        # Metadata tracking
        self.training_timestamps: Dict[str, datetime] = {}
        self.cv_scores: Dict[str, Dict[str, float]] = {}  # Cross-validation metrics
        self.sample_counts: Dict[str, int] = {}  # Training sample count per parameter
        
        # Initialize models and scalers
        for param in self.PARAMETERS:
            self.models[param] = self._create_gp_model()
            self.scalers[param] = StandardScaler()
    
    def _create_gp_model(self) -> GaussianProcessRegressor:
        """
        Create a Gaussian Process regression model with optimal kernel
        
        Kernel: ConstantKernel * (Matern(nu=1.5) + WhiteKernel)
        - ConstantKernel: Handles signal strength
        - Matern(nu=1.5): Smooth spatial correlation (between RBF and squared-exponential)
        - WhiteKernel: Measurement noise
        
        Returns:
            Configured GaussianProcessRegressor
        """
        kernel = ConstantKernel(1.0, (1e-3, 1e3)) * (
            Matern(length_scale=1.0, nu=1.5) + WhiteKernel(noise_level=0.1)
        )
        
        return GaussianProcessRegressor(
            kernel=kernel,
            alpha=1e-6,  # Additional noise for numerical stability
            optimizer='fmin_l_bfgs_b',
            n_restarts_optimizer=10,
            normalize_y=True,
            copy_X_train=True,
            random_state=42,
        )
    
    def train(
        self,
        X: np.ndarray,
        y_dict: Dict[str, np.ndarray],
        sample_ids: Optional[List[str]] = None,
        force_retrain: bool = False,
    ) -> Dict[str, float]:
        """
        Train GP models for all soil parameters
        
        Uses 5-fold cross-validation to assess quality before deployment.
        Models are trained independently on the same feature set (X).
        
        Args:
            X: Feature matrix of shape (n_samples, n_features)
               Typically: [latitude, longitude, ...other spatial/temporal features]
            y_dict: Dictionary mapping parameter names to target arrays
                    {"nitrogen": [100, 150, ...], "phosphorus": [...], ...}
            sample_ids: Optional list of sample IDs for tracking (for online learning)
            force_retrain: If True, retrain even if models exist
            
        Returns:
            Dictionary with validation metrics for each parameter:
            {
                "nitrogen": {
                    "mean_cv_r2": 0.85,
                    "std_cv_r2": 0.05,
                    "mean_cv_mae": 15.3,
                    "n_samples": 150
                },
                ...
            }
            
        Raises:
            ValueError: If sample count < MIN_SAMPLES_FOR_TRAINING
        """
        if X.shape[0] < self.MIN_SAMPLES_FOR_TRAINING:
            raise ValueError(
                f"Insufficient samples for training: {X.shape[0]} < {self.MIN_SAMPLES_FOR_TRAINING}"
            )
        
        logger.info(f"[SoilEstimator] Training models for cluster {self.cluster_id} "
                   f"with {X.shape[0]} samples and {X.shape[1]} features")
        
        results = {}
        cv = KFold(n_splits=5, shuffle=True, random_state=42)
        
        for param in self.PARAMETERS:
            if param not in y_dict or len(y_dict[param]) == 0:
                logger.warning(f"[SoilEstimator] No target values for parameter {param}")
                continue
            
            try:
                y = np.array(y_dict[param])
                
                # Validate matching dimensions
                if X.shape[0] != len(y):
                    raise ValueError(
                        f"Feature-target mismatch for {param}: "
                        f"X.shape[0]={X.shape[0]}, len(y)={len(y)}"
                    )
                
                # Scale features for this parameter
                X_scaled = self.scalers[param].fit_transform(X)
                
                # Train model
                self.models[param].fit(X_scaled, y)
                
                # 5-fold cross-validation
                cv_scores_r2 = cross_val_score(
                    self.models[param],
                    X_scaled,
                    y,
                    cv=cv,
                    scoring='r2'
                )
                
                cv_scores_mae = cross_val_score(
                    self.models[param],
                    X_scaled,
                    y,
                    cv=cv,
                    scoring='neg_mean_absolute_error'
                )
                
                # Store metadata
                self.training_timestamps[param] = datetime.utcnow()
                self.sample_counts[param] = X.shape[0]
                
                self.cv_scores[param] = {
                    "mean_r2": float(cv_scores_r2.mean()),
                    "std_r2": float(cv_scores_r2.std()),
                    "mean_mae": float(-cv_scores_mae.mean()),  # Negate back
                    "std_mae": float(cv_scores_mae.std()),
                    "fold_r2_scores": [float(s) for s in cv_scores_r2],
                }
                
                results[param] = {
                    **self.cv_scores[param],
                    "n_samples": X.shape[0],
                    "trained_at": self.training_timestamps[param].isoformat(),
                }
                
                logger.info(
                    f"[SoilEstimator] {param:15s} | "
                    f"R²: {cv_scores_r2.mean():.3f}±{cv_scores_r2.std():.3f} | "
                    f"MAE: {-cv_scores_mae.mean():.3f}±{cv_scores_mae.std():.3f}"
                )
                
            except Exception as e:
                logger.error(f"[SoilEstimator] Training failed for {param}: {e}")
                raise
        
        return results
    
    def predict(
        self,
        X: np.ndarray,
        return_std: bool = True,
    ) -> Dict[str, Union[np.ndarray, Tuple[np.ndarray, np.ndarray]]]:
        """
        Predict soil parameters for new locations
        
        Args:
            X: Feature matrix of shape (n_samples, n_features)
               Should match training feature shape
            return_std: If True, return uncertainty (std dev) estimates
            
        Returns:
            If return_std=True:
            {
                "nitrogen": (mean_array, std_array),
                "phosphorus": (mean_array, std_array),
                ...
            }
            
            If return_std=False:
            {
                "nitrogen": mean_array,
                "phosphorus": mean_array,
                ...
            }
            
        Raises:
            ValueError: If model not trained or features don't match
        """
        # An unfitted GaussianProcessRegressor has no X_train_ attribute at all,
        # so getattr is required: a plain m.X_train_ raises AttributeError and
        # takes down prediction for the parameters that ARE trained.
        if not self.models or all(
            getattr(m, "X_train_", None) is None for m in self.models.values()
        ):
            raise ValueError(
                f"Models not trained for cluster {self.cluster_id}. "
                "Call train() first."
            )
        
        predictions = {}
        
        for param in self.PARAMETERS:
            if param not in self.models:
                continue
            if getattr(self.models[param], "X_train_", None) is None:
                # Model object exists but was never fitted - this cluster has no
                # ground truth for that parameter. Skip rather than guess.
                continue
            
            try:
                model = self.models[param]
                scaler = self.scalers[param]
                
                # Scale features
                X_scaled = scaler.transform(X)
                
                if return_std:
                    mean, std = model.predict(X_scaled, return_std=True)
                    predictions[param] = (mean, std)
                else:
                    mean = model.predict(X_scaled)
                    predictions[param] = mean
                    
            except Exception as e:
                logger.error(f"[SoilEstimator] Prediction failed for {param}: {e}")
                raise
        
        return predictions
    
    def batch_predict(
        self,
        locations: List[Dict],
        return_std: bool = True,
    ) -> List[Dict]:
        """
        Convenience method for batch prediction from location dictionaries
        
        Args:
            locations: List of location dicts, each with required features
                       Example: [{"lat": -1.5, "lon": 37.2}, ...]
            return_std: If True, include uncertainty estimates
            
        Returns:
            List of prediction dicts:
            [
                {
                    "lat": -1.5,
                    "lon": 37.2,
                    "nitrogen": {"mean": 120.5, "std": 15.3},
                    "phosphorus": {"mean": 45.2, "std": 8.1},
                    ...
                },
                ...
            ]
        """
        # Extract features from location dicts
        X = np.array([[loc.get("lat", 0), loc.get("lon", 0)] for loc in locations])
        
        # Get predictions
        predictions_raw = self.predict(X, return_std=return_std)
        
        # Format output
        results = []
        for i, loc in enumerate(locations):
            result = {"lat": loc.get("lat"), "lon": loc.get("lon")}
            
            for param in self.PARAMETERS:
                if param in predictions_raw:
                    if return_std:
                        mean, std = predictions_raw[param]
                        result[param] = {
                            "mean": float(mean[i]),
                            "std": float(std[i]),
                        }
                    else:
                        mean = predictions_raw[param]
                        result[param] = {"mean": float(mean[i])}
            
            results.append(result)
        
        return results
    
    def online_update(
        self,
        X_new: np.ndarray,
        y_dict_new: Dict[str, np.ndarray],
        X_old: Optional[np.ndarray] = None,
        y_dict_old: Optional[Dict[str, np.ndarray]] = None,
    ) -> Dict[str, float]:
        """
        Online learning: incrementally update models with new samples
        
        Maintains a rolling window of ONLINE_LEARNING_WINDOW samples.
        Combines new data with existing training data (if available),
        keeps only newest samples, and retrains.
        
        Args:
            X_new: New feature matrix
            y_dict_new: New target values
            X_old: Existing training features (optional, from last training)
            y_dict_old: Existing training targets (optional)
            
        Returns:
            Updated cross-validation metrics
        """
        logger.info(
            f"[SoilEstimator] Online update for cluster {self.cluster_id}: "
            f"Adding {X_new.shape[0]} new samples"
        )
        
        # Combine old and new data
        if X_old is not None and X_old.shape[0] > 0:
            X_combined = np.vstack([X_old, X_new])
            y_dict_combined = {}
            for param in self.PARAMETERS:
                if param in y_dict_new:
                    y_old = y_dict_old.get(param, np.array([])) if y_dict_old else np.array([])
                    y_new = np.array(y_dict_new[param])
                    if len(y_old) > 0:
                        y_dict_combined[param] = np.concatenate([y_old, y_new])
                    else:
                        y_dict_combined[param] = y_new
        else:
            X_combined = X_new
            y_dict_combined = y_dict_new
        
        # Keep only newest samples (rolling window)
        if X_combined.shape[0] > self.ONLINE_LEARNING_WINDOW:
            X_combined = X_combined[-self.ONLINE_LEARNING_WINDOW:]
            for param in y_dict_combined:
                y_dict_combined[param] = y_dict_combined[param][-self.ONLINE_LEARNING_WINDOW:]
        
        # Retrain models
        return self.train(X_combined, y_dict_combined, force_retrain=True)
    
    def save(self, version: str = "latest") -> Path:
        """
        Persist models and scalers to disk
        
        Files created:
        - {cluster_id}_model_{param}_{version}.joblib
        - {cluster_id}_scaler_{param}_{version}.joblib
        - {cluster_id}_metadata_{version}.joblib
        
        Args:
            version: Version string (e.g., "1.0", "latest", timestamp)
            
        Returns:
            Path to saved model directory
        """
        try:
            model_subdir = self.model_dir / self.cluster_id / version
            model_subdir.mkdir(parents=True, exist_ok=True)
            
            # Save models and scalers
            for param in self.PARAMETERS:
                model_path = model_subdir / f"model_{param}.joblib"
                scaler_path = model_subdir / f"scaler_{param}.joblib"
                
                joblib.dump(self.models[param], model_path)
                joblib.dump(self.scalers[param], scaler_path)
            
            # Save metadata
            metadata = {
                "cluster_id": self.cluster_id,
                "version": version,
                "created_at": datetime.utcnow().isoformat(),
                "training_timestamps": {
                    k: v.isoformat() if isinstance(v, datetime) else v
                    for k, v in self.training_timestamps.items()
                },
                "cv_scores": self.cv_scores,
                "sample_counts": self.sample_counts,
                "parameters": self.PARAMETERS,
            }
            
            metadata_path = model_subdir / "metadata.joblib"
            joblib.dump(metadata, metadata_path)
            
            logger.info(f"[SoilEstimator] Models saved to {model_subdir}")
            return model_subdir
            
        except Exception as e:
            logger.error(f"[SoilEstimator] Failed to save models: {e}")
            raise
    
    def load(self, version: str = "latest") -> bool:
        """
        Load persisted models and scalers from disk
        
        Args:
            version: Version string to load
            
        Returns:
            True if successful, False otherwise
        """
        try:
            model_subdir = self.model_dir / self.cluster_id / version
            
            if not model_subdir.exists():
                logger.warning(f"[SoilEstimator] Model directory not found: {model_subdir}")
                return False
            
            # Load models and scalers
            for param in self.PARAMETERS:
                model_path = model_subdir / f"model_{param}.joblib"
                scaler_path = model_subdir / f"scaler_{param}.joblib"
                
                if model_path.exists() and scaler_path.exists():
                    self.models[param] = joblib.load(model_path)
                    self.scalers[param] = joblib.load(scaler_path)
            
            # Load metadata
            metadata_path = model_subdir / "metadata.joblib"
            if metadata_path.exists():
                metadata = joblib.load(metadata_path)
                self.cv_scores = metadata.get("cv_scores", {})
                self.sample_counts = metadata.get("sample_counts", {})
                # Parse ISO timestamps back to datetime
                for param, ts in metadata.get("training_timestamps", {}).items():
                    if isinstance(ts, str):
                        self.training_timestamps[param] = datetime.fromisoformat(ts)
            
            logger.info(f"[SoilEstimator] Models loaded from {model_subdir}")
            return True
            
        except Exception as e:
            logger.error(f"[SoilEstimator] Failed to load models: {e}")
            return False
    
    def get_model_quality(self, parameter: str) -> Dict[str, float]:
        """
        Get quality metrics for a specific parameter's model
        
        Args:
            parameter: Parameter name (e.g., "nitrogen")
            
        Returns:
            Dictionary with CV scores and sample count
        """
        if parameter not in self.cv_scores:
            return {"error": f"No metrics available for {parameter}"}
        
        return {
            "parameter": parameter,
            **self.cv_scores[parameter],
            "samples": self.sample_counts.get(parameter, 0),
        }
    
    def get_all_quality_metrics(self) -> Dict:
        """
        Get quality metrics for all parameters
        
        Returns:
            Dictionary organized by parameter with CV scores
        """
        metrics = {
            "cluster_id": self.cluster_id,
            "parameters": {}
        }
        
        for param in self.PARAMETERS:
            metrics["parameters"][param] = self.get_model_quality(param)
        
        return metrics


class SoilEstimatorFactory:
    """
    Factory for creating and managing SoilEstimator instances
    
    Provides singleton pattern and caching for cluster estimators
    """
    
    _instances: Dict[str, SoilEstimator] = {}
    
    @classmethod
    def get_estimator(cls, cluster_id: Union[str, UUID]) -> SoilEstimator:
        """
        Get or create a SoilEstimator for a cluster
        
        Args:
            cluster_id: Cluster UUID
            
        Returns:
            SoilEstimator instance (cached if previously created)
        """
        cluster_id_str = str(cluster_id)
        
        if cluster_id_str not in cls._instances:
            cls._instances[cluster_id_str] = SoilEstimator(cluster_id_str)
        
        return cls._instances[cluster_id_str]
    
    @classmethod
    def clear_cache(cls):
        """Clear all cached estimator instances"""
        cls._instances.clear()
        logger.info("[SoilEstimatorFactory] Cleared estimator cache")


if __name__ == "__main__":
    # Example usage and testing
    logging.basicConfig(level=logging.INFO)
    
    # Create synthetic training data
    np.random.seed(42)
    X_train = np.random.uniform(-2, 2, (100, 2))  # Lat/Lon features
    y_train = {
        "nitrogen": np.random.uniform(50, 200, 100),
        "phosphorus": np.random.uniform(10, 50, 100),
        "potassium": np.random.uniform(100, 300, 100),
        "pH": np.random.uniform(5.5, 7.5, 100),
        "moisture": np.random.uniform(20, 60, 100),
        "organic_matter": np.random.uniform(1, 5, 100),
    }
    
    # Initialize and train
    estimator = SoilEstimator("test-cluster-001")
    print("Training models...")
    results = estimator.train(X_train, y_train)
    print(f"Training results:\n{results}\n")
    
    # Make predictions
    X_test = np.array([[-1.5, 37.2], [-1.3, 37.1]])
    print("Making predictions...")
    predictions = estimator.predict(X_test, return_std=True)
    for param, (mean, std) in predictions.items():
        print(f"{param:15s}: mean={mean}, std={std}")
    
    # Save models
    print("\nSaving models...")
    estimator.save(version="1.0")
    
    # Load models
    print("Loading models...")
    estimator2 = SoilEstimator("test-cluster-001")
    estimator2.load(version="1.0")
    print("Models loaded successfully!")
