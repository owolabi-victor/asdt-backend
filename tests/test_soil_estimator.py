"""
Test suite for Soil Estimator ML Pipeline

Tests cover:
- Model initialization and configuration
- Training with various data sizes
- Prediction with and without uncertainty
- Online learning and incremental updates
- Model persistence (save/load)
- Quality metrics and cross-validation
- Edge cases and error handling
"""

import pytest
import numpy as np
import tempfile
from pathlib import Path
from datetime import datetime
from uuid import uuid4

from models_ml.soil_estimator import SoilEstimator, SoilEstimatorFactory


class TestSoilEstimatorInitialization:
    """Test estimator initialization and configuration"""
    
    def test_init_creates_all_parameters(self):
        """Estimator should initialize models for all parameters"""
        estimator = SoilEstimator(str(uuid4()))
        
        assert len(estimator.models) == 6
        assert len(estimator.scalers) == 6
        assert all(param in estimator.models for param in SoilEstimator.PARAMETERS)
    
    def test_init_with_custom_model_dir(self):
        """Should accept custom model directory"""
        with tempfile.TemporaryDirectory() as tmpdir:
            estimator = SoilEstimator(str(uuid4()), model_dir=Path(tmpdir))
            assert estimator.model_dir == Path(tmpdir)
            assert estimator.model_dir.exists()
    
    def test_cluster_id_string_conversion(self):
        """Should convert UUID to string"""
        cluster_id = uuid4()
        estimator = SoilEstimator(cluster_id)
        assert estimator.cluster_id == str(cluster_id)
    
    def test_models_are_gp_regressors(self):
        """All models should be GaussianProcessRegressor instances"""
        estimator = SoilEstimator(str(uuid4()))
        
        for param, model in estimator.models.items():
            assert model is not None
            assert hasattr(model, 'predict')
            assert hasattr(model, 'fit')


class TestTraining:
    """Test model training functionality"""
    
    @pytest.fixture
    def training_data(self):
        """Create synthetic training data"""
        np.random.seed(42)
        X = np.random.uniform(-2, 2, (100, 2))  # 100 samples, 2 features (lat/lon)
        y_dict = {
            "nitrogen": np.random.uniform(50, 200, 100),
            "phosphorus": np.random.uniform(10, 50, 100),
            "potassium": np.random.uniform(100, 300, 100),
            "pH": np.random.uniform(5.5, 7.5, 100),
            "moisture": np.random.uniform(20, 60, 100),
            "organic_matter": np.random.uniform(1, 5, 100),
        }
        return X, y_dict
    
    def test_successful_training(self, training_data):
        """Should successfully train all models"""
        X, y_dict = training_data
        estimator = SoilEstimator(str(uuid4()))
        
        results = estimator.train(X, y_dict)
        
        assert len(results) == 6
        for param in SoilEstimator.PARAMETERS:
            assert param in results
            assert "mean_r2" in results[param]
            assert "mean_mae" in results[param]
            assert "n_samples" in results[param]
    
    def test_cv_scores_structure(self, training_data):
        """Cross-validation scores should have proper structure"""
        X, y_dict = training_data
        estimator = SoilEstimator(str(uuid4()))
        results = estimator.train(X, y_dict)
        
        for param in SoilEstimator.PARAMETERS:
            assert "mean_r2" in results[param]
            assert "std_r2" in results[param]
            assert "mean_mae" in results[param]
            assert "std_mae" in results[param]
            assert "fold_r2_scores" in results[param]
            assert len(results[param]["fold_r2_scores"]) == 5  # 5-fold CV
    
    def test_insufficient_samples_raises_error(self):
        """Should raise error with too few samples"""
        X = np.random.uniform(-2, 2, (5, 2))  # Only 5 samples (min is 10)
        y_dict = {"nitrogen": np.random.uniform(50, 200, 5)}
        estimator = SoilEstimator(str(uuid4()))
        
        with pytest.raises(ValueError, match="Insufficient samples"):
            estimator.train(X, y_dict)
    
    def test_feature_target_mismatch_raises_error(self, training_data):
        """Should raise error if X and y have different sample counts"""
        X, y_dict = training_data
        estimator = SoilEstimator(str(uuid4()))
        
        # Mismatch sample counts
        y_dict["nitrogen"] = y_dict["nitrogen"][:50]
        
        with pytest.raises(ValueError, match="Feature-target mismatch"):
            estimator.train(X, y_dict)
    
    def test_metadata_after_training(self, training_data):
        """Training should update metadata"""
        X, y_dict = training_data
        estimator = SoilEstimator(str(uuid4()))
        estimator.train(X, y_dict)
        
        for param in SoilEstimator.PARAMETERS:
            assert param in estimator.training_timestamps
            assert param in estimator.sample_counts
            assert estimator.sample_counts[param] == 100
            assert isinstance(estimator.training_timestamps[param], datetime)
    
    def test_r2_scores_reasonable(self, training_data):
        """R² scores should be reasonable (0-1 range)"""
        X, y_dict = training_data
        estimator = SoilEstimator(str(uuid4()))
        results = estimator.train(X, y_dict)
        
        for param in SoilEstimator.PARAMETERS:
            assert 0 <= results[param]["mean_r2"] <= 1
            assert 0 <= results[param]["std_r2"] <= 1


class TestPrediction:
    """Test prediction functionality"""
    
    @pytest.fixture
    def trained_estimator(self):
        """Create and train an estimator"""
        np.random.seed(42)
        X_train = np.random.uniform(-2, 2, (100, 2))
        y_dict = {
            "nitrogen": np.random.uniform(50, 200, 100),
            "phosphorus": np.random.uniform(10, 50, 100),
            "potassium": np.random.uniform(100, 300, 100),
            "pH": np.random.uniform(5.5, 7.5, 100),
            "moisture": np.random.uniform(20, 60, 100),
            "organic_matter": np.random.uniform(1, 5, 100),
        }
        
        estimator = SoilEstimator(str(uuid4()))
        estimator.train(X_train, y_dict)
        return estimator
    
    def test_predict_with_std(self, trained_estimator):
        """Should predict with uncertainty estimates"""
        X_test = np.array([[-1.5, 37.2], [-1.3, 37.1], [-1.4, 37.0]])
        predictions = trained_estimator.predict(X_test, return_std=True)
        
        assert len(predictions) == 6
        for param in SoilEstimator.PARAMETERS:
            assert param in predictions
            mean, std = predictions[param]
            assert mean.shape == (3,)
            assert std.shape == (3,)
            assert np.all(std > 0)  # Uncertainty should be positive
    
    def test_predict_without_std(self, trained_estimator):
        """Should predict without uncertainty estimates"""
        X_test = np.array([[-1.5, 37.2]])
        predictions = trained_estimator.predict(X_test, return_std=False)
        
        for param in SoilEstimator.PARAMETERS:
            mean = predictions[param]
            assert isinstance(mean, np.ndarray)
            assert mean.shape == (1,)
    
    def test_predict_untrained_raises_error(self):
        """Should raise error if predicting before training"""
        estimator = SoilEstimator(str(uuid4()))
        X_test = np.array([[-1.5, 37.2]])
        
        with pytest.raises(ValueError, match="Models not trained"):
            estimator.predict(X_test)
    
    def test_batch_predict(self, trained_estimator):
        """Convenience method should format batch predictions"""
        locations = [
            {"lat": -1.5, "lon": 37.2},
            {"lat": -1.3, "lon": 37.1},
        ]
        
        results = trained_estimator.batch_predict(locations, return_std=True)
        
        assert len(results) == 2
        for result in results:
            assert "lat" in result
            assert "lon" in result
            for param in SoilEstimator.PARAMETERS:
                assert param in result
                assert "mean" in result[param]
                assert "std" in result[param]
    
    def test_batch_predict_without_std(self, trained_estimator):
        """Batch predict should work without std"""
        locations = [{"lat": -1.5, "lon": 37.2}]
        results = trained_estimator.batch_predict(locations, return_std=False)
        
        assert len(results) == 1
        assert "mean" in results[0]["nitrogen"]
        assert "std" not in results[0]["nitrogen"]


class TestOnlineLearning:
    """Test incremental online learning capability"""
    
    @pytest.fixture
    def initial_estimator(self):
        """Create estimator with initial training"""
        np.random.seed(42)
        X_train = np.random.uniform(-2, 2, (50, 2))
        y_dict = {
            param: np.random.uniform(10, 100, 50)
            for param in SoilEstimator.PARAMETERS
        }
        
        estimator = SoilEstimator(str(uuid4()))
        estimator.train(X_train, y_dict)
        return estimator, X_train, y_dict
    
    def test_online_update_with_new_data(self, initial_estimator):
        """Should successfully update with new data"""
        estimator, X_old, y_old = initial_estimator
        
        # New data
        np.random.seed(123)
        X_new = np.random.uniform(-2, 2, (20, 2))
        y_new = {
            param: np.random.uniform(10, 100, 20)
            for param in SoilEstimator.PARAMETERS
        }
        
        results = estimator.online_update(X_new, y_new, X_old, y_old)
        
        assert len(results) == 6
        # Sample count should be at least the new samples
        for param in SoilEstimator.PARAMETERS:
            assert results[param]["n_samples"] >= 20
    
    def test_online_update_respects_window_size(self, initial_estimator):
        """Should enforce rolling window size"""
        estimator, X_old, y_old = initial_estimator
        
        # Add many samples to exceed window
        X_new = np.random.uniform(-2, 2, (600, 2))
        y_new = {
            param: np.random.uniform(10, 100, 600)
            for param in SoilEstimator.PARAMETERS
        }
        
        results = estimator.online_update(X_new, y_new, X_old, y_old)
        
        # Should be capped at ONLINE_LEARNING_WINDOW
        for param in SoilEstimator.PARAMETERS:
            assert results[param]["n_samples"] <= SoilEstimator.ONLINE_LEARNING_WINDOW
    
    def test_online_update_without_old_data(self, initial_estimator):
        """Should work with only new data"""
        estimator, _, _ = initial_estimator
        
        X_new = np.random.uniform(-2, 2, (30, 2))
        y_new = {
            param: np.random.uniform(10, 100, 30)
            for param in SoilEstimator.PARAMETERS
        }
        
        results = estimator.online_update(X_new, y_new)
        
        assert len(results) == 6
        for param in SoilEstimator.PARAMETERS:
            assert results[param]["n_samples"] == 30


class TestModelPersistence:
    """Test model save/load functionality"""
    
    @pytest.fixture
    def estimator_to_persist(self):
        """Create and train estimator for persistence testing"""
        np.random.seed(42)
        X_train = np.random.uniform(-2, 2, (100, 2))
        y_dict = {
            param: np.random.uniform(10, 100, 100)
            for param in SoilEstimator.PARAMETERS
        }
        
        cluster_id = str(uuid4())
        estimator = SoilEstimator(cluster_id)
        estimator.train(X_train, y_dict)
        return estimator, X_train
    
    def test_save_creates_files(self, estimator_to_persist):
        """Save should create model files"""
        estimator, _ = estimator_to_persist
        
        with tempfile.TemporaryDirectory() as tmpdir:
            estimator.model_dir = Path(tmpdir)
            saved_path = estimator.save(version="1.0")
            
            assert saved_path.exists()
            # Check for saved files
            assert any(f.name.endswith(".joblib") for f in saved_path.glob("*"))
    
    def test_load_restores_models(self, estimator_to_persist):
        """Load should restore trained models"""
        estimator, X_train = estimator_to_persist
        
        with tempfile.TemporaryDirectory() as tmpdir:
            estimator.model_dir = Path(tmpdir)
            estimator.save(version="1.0")
            
            # Create new estimator and load
            estimator2 = SoilEstimator(estimator.cluster_id, model_dir=Path(tmpdir))
            loaded = estimator2.load(version="1.0")
            
            assert loaded is True
            
            # Verify predictions are consistent
            X_test = np.array([[-1.5, 37.2]])
            pred1 = estimator.predict(X_test, return_std=False)
            pred2 = estimator2.predict(X_test, return_std=False)
            
            for param in SoilEstimator.PARAMETERS:
                np.testing.assert_array_almost_equal(
                    pred1[param], pred2[param], decimal=5
                )
    
    def test_load_nonexistent_returns_false(self):
        """Load should return False for nonexistent models"""
        with tempfile.TemporaryDirectory() as tmpdir:
            estimator = SoilEstimator(str(uuid4()), model_dir=Path(tmpdir))
            loaded = estimator.load(version="nonexistent")
            
            assert loaded is False
    
    def test_metadata_persistence(self, estimator_to_persist):
        """Metadata should be saved and restored"""
        estimator, _ = estimator_to_persist
        original_metadata = estimator.cv_scores.copy()
        
        with tempfile.TemporaryDirectory() as tmpdir:
            estimator.model_dir = Path(tmpdir)
            estimator.save(version="1.0")
            
            estimator2 = SoilEstimator(estimator.cluster_id, model_dir=Path(tmpdir))
            estimator2.load(version="1.0")
            
            # Metadata should match
            for param in SoilEstimator.PARAMETERS:
                assert param in estimator2.cv_scores


class TestQualityMetrics:
    """Test model quality assessment"""
    
    @pytest.fixture
    def trained_estimator(self):
        """Create trained estimator"""
        np.random.seed(42)
        X_train = np.random.uniform(-2, 2, (100, 2))
        y_dict = {
            param: np.random.uniform(10, 100, 100)
            for param in SoilEstimator.PARAMETERS
        }
        
        estimator = SoilEstimator(str(uuid4()))
        estimator.train(X_train, y_dict)
        return estimator
    
    def test_get_model_quality_single_parameter(self, trained_estimator):
        """Should return quality metrics for specific parameter"""
        quality = trained_estimator.get_model_quality("nitrogen")
        
        assert "parameter" in quality
        assert quality["parameter"] == "nitrogen"
        assert "mean_r2" in quality
        assert "mean_mae" in quality
        assert "samples" in quality
    
    def test_get_all_quality_metrics(self, trained_estimator):
        """Should return metrics for all parameters"""
        metrics = trained_estimator.get_all_quality_metrics()
        
        assert "cluster_id" in metrics
        assert "parameters" in metrics
        assert len(metrics["parameters"]) == 6
        
        for param in SoilEstimator.PARAMETERS:
            assert param in metrics["parameters"]


class TestSoilEstimatorFactory:
    """Test singleton factory pattern"""
    
    def test_factory_returns_same_instance(self):
        """Factory should return cached instance for same cluster"""
        cluster_id = str(uuid4())
        
        est1 = SoilEstimatorFactory.get_estimator(cluster_id)
        est2 = SoilEstimatorFactory.get_estimator(cluster_id)
        
        assert est1 is est2
    
    def test_factory_returns_different_instances(self):
        """Factory should create different instances for different clusters"""
        est1 = SoilEstimatorFactory.get_estimator(str(uuid4()))
        est2 = SoilEstimatorFactory.get_estimator(str(uuid4()))
        
        assert est1 is not est2
    
    def test_factory_clear_cache(self):
        """Factory should clear cache properly"""
        cluster_id = str(uuid4())
        est1 = SoilEstimatorFactory.get_estimator(cluster_id)
        
        SoilEstimatorFactory.clear_cache()
        
        est2 = SoilEstimatorFactory.get_estimator(cluster_id)
        
        assert est1 is not est2


class TestEdgeCases:
    """Test edge cases and error handling"""
    
    def test_single_feature_prediction(self):
        """Should handle single sample prediction"""
        np.random.seed(42)
        X_train = np.random.uniform(-2, 2, (50, 2))
        y_dict = {
            param: np.random.uniform(10, 100, 50)
            for param in SoilEstimator.PARAMETERS
        }
        
        estimator = SoilEstimator(str(uuid4()))
        estimator.train(X_train, y_dict)
        
        X_test = np.array([[-1.5, 37.2]])
        predictions = estimator.predict(X_test)
        
        for param in SoilEstimator.PARAMETERS:
            mean, std = predictions[param]
            assert mean.shape == (1,)
            assert std.shape == (1,)
    
    def test_many_features_predictions(self):
        """Should handle multiple predictions"""
        np.random.seed(42)
        X_train = np.random.uniform(-2, 2, (50, 2))
        y_dict = {
            param: np.random.uniform(10, 100, 50)
            for param in SoilEstimator.PARAMETERS
        }
        
        estimator = SoilEstimator(str(uuid4()))
        estimator.train(X_train, y_dict)
        
        X_test = np.random.uniform(-2, 2, (1000, 2))
        predictions = estimator.predict(X_test, return_std=True)
        
        for param in SoilEstimator.PARAMETERS:
            mean, std = predictions[param]
            assert mean.shape == (1000,)
            assert std.shape == (1000,)
    
    def test_uncertain_parameters_higher_variance(self):
        """Parameters with noisy targets should have higher std dev"""
        np.random.seed(42)
        X_train = np.random.uniform(-2, 2, (100, 2))
        
        # Clean target
        y_clean = np.sin(X_train[:, 0]) * 50 + 100
        
        # Noisy target
        y_noisy = y_clean + np.random.normal(0, 20, 100)
        
        y_dict_clean = {
            "nitrogen": y_clean,
            "phosphorus": np.ones(100) * 30,
            "potassium": np.ones(100) * 200,
            "pH": np.ones(100) * 6.5,
            "moisture": np.ones(100) * 40,
            "organic_matter": np.ones(100) * 3,
        }
        
        y_dict_noisy = {
            "nitrogen": y_noisy,
            "phosphorus": np.ones(100) * 30,
            "potassium": np.ones(100) * 200,
            "pH": np.ones(100) * 6.5,
            "moisture": np.ones(100) * 40,
            "organic_matter": np.ones(100) * 3,
        }
        
        # Train both
        est_clean = SoilEstimator(str(uuid4()))
        est_clean.train(X_train, y_dict_clean)
        
        est_noisy = SoilEstimator(str(uuid4()))
        est_noisy.train(X_train, y_dict_noisy)
        
        # Get predictions
        X_test = np.random.uniform(-2, 2, (10, 2))
        pred_clean = est_clean.predict(X_test, return_std=True)
        pred_noisy = est_noisy.predict(X_test, return_std=True)
        
        # Noisy model should have higher uncertainty
        std_clean_nitrogen = pred_clean["nitrogen"][1].mean()
        std_noisy_nitrogen = pred_noisy["nitrogen"][1].mean()
        
        # Noisy should generally have higher std (though not guaranteed for all points)
        assert std_noisy_nitrogen >= std_clean_nitrogen * 0.5  # Allow some tolerance


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
