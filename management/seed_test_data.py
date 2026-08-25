"""
Test data generation script for A-SDT
Creates realistic test dataset for development and testing
"""

import logging
from datetime import datetime, timedelta
from random import randint, uniform, choice
import numpy as np

from database.connection import SessionLocal, init_db
from database import models

logger = logging.getLogger(__name__)

# Initialize logging
logging.basicConfig(level=logging.INFO)


def seed_database():
    """Generate complete test dataset"""
    
    logger.info("Starting database seeding...")
    
    db = SessionLocal()
    
    try:
        # Initialize database (run migrations)
        init_db()
        
        # ====================================================================
        # CREATE CLUSTERS
        # ====================================================================
        
        clusters = []
        
        cluster1 = models.Cluster(
            id="KE-001",
            name="Makueni East",
            district="Makueni",
            region="Eastern",
            country="Kenya",
            agro_ecological_zone="semi-arid",
            sensor_node_count=5,
        )
        
        cluster2 = models.Cluster(
            id="KE-002",
            name="Kajiado South",
            district="Kajiado",
            region="Central",
            country="Kenya",
            agro_ecological_zone="arid",
            sensor_node_count=5,
        )
        
        db.add_all([cluster1, cluster2])
        db.flush()
        clusters = [cluster1, cluster2]
        
        logger.info(f"Created {len(clusters)} clusters")
        
        # ====================================================================
        # CREATE SENSOR NODES (5 per cluster)
        # ====================================================================
        
        sensor_nodes = []
        mac_counter = 0
        
        for cluster in clusters:
            for i in range(5):
                node = models.SensorNode(
                    cluster_id=cluster.id,
                    node_id=f"{cluster.id}-node-{i+1}",
                    mac_address=f"AA:BB:CC:DD:{mac_counter//256:02X}:{mac_counter%256:02X}",
                    location_name=f"Field {i+1}",
                    latitude=uniform(-4.0, -3.5),
                    longitude=uniform(37.5, 38.0),
                    battery_voltage=3.8 + uniform(-0.2, 0.2),
                    status="active",
                    firmware_version="1.0.0",
                )
                
                db.add(node)
                sensor_nodes.append(node)
                mac_counter += 1
        
        db.flush()
        
        logger.info(f"Created {len(sensor_nodes)} sensor nodes")
        
        # ====================================================================
        # CREATE FARMERS (20 per cluster)
        # ====================================================================
        
        farmers = []
        crops = ["maize", "beans", "sorghum", "groundnuts", "millet"]
        languages = ["en", "sw"]
        
        for cluster in clusters:
            for i in range(20):
                farmer = models.Farmer(
                    cluster_id=cluster.id,
                    phone_number=f"+254{708000000 + i:06d}",
                    farmer_name=f"Farmer {cluster.id}-{i+1}",
                    language=choice(languages),
                    primary_crop=choice(crops),
                    secondary_crop=choice(crops) if uniform(0, 1) > 0.5 else None,
                    farm_size_hectares=uniform(0.5, 3.0),
                    agro_ecological_zone=cluster.agro_ecological_zone,
                    latitude=uniform(-4.0, -3.5),
                    longitude=uniform(37.5, 38.0),
                    planting_date=datetime.utcnow() - timedelta(days=randint(30, 90)),
                    growth_stage="VEGETATIVE",
                    consent_data_collection=True,
                    consent_financial_export=choice([True, False]),
                )
                
                db.add(farmer)
                farmers.append(farmer)
        
        db.flush()
        
        logger.info(f"Created {len(farmers)} farmers")
        
        # ====================================================================
        # CREATE SENSOR READINGS (30-min intervals, last 4 seasons)
        # ====================================================================
        
        readings_count = 0
        
        for node in sensor_nodes:
            current_time = datetime.utcnow() - timedelta(days=180)
            
            while current_time < datetime.utcnow():
                reading = models.SensorReading(
                    cluster_id=node.cluster_id,
                    node_id=node.node_id,
                    timestamp=current_time,
                    moisture=uniform(20, 60),
                    nitrogen=randint(30, 150),
                    phosphorus=randint(5, 40),
                    potassium=randint(50, 200),
                    pH=uniform(5.5, 7.5),
                    temperature=uniform(20, 32),
                    battery_voltage=3.6 + uniform(-0.3, 0.4),
                )
                
                db.add(reading)
                readings_count += 1
                current_time += timedelta(minutes=30)
        
        db.flush()
        
        logger.info(f"Created {readings_count} sensor readings")
        
        # ====================================================================
        # CREATE SOIL STATE ESTIMATES
        # ====================================================================
        
        estimates = []
        
        for cluster in clusters:
            estimate = models.SoilStateEstimate(
                cluster_id=cluster.id,
                timestamp=datetime.utcnow(),
                nitrogen_ppm=uniform(20, 100),
                phosphorus_ppm=uniform(5, 30),
                potassium_ppm=uniform(100, 300),
                pH=uniform(5.5, 7.5),
                soil_moisture_pct=uniform(25, 65),
                organic_matter_pct=uniform(1.5, 4.0),
                confidence_score=uniform(0.6, 0.95),
                confidence_components={
                    "sensor_freshness": uniform(0.7, 1.0),
                    "satellite_availability": uniform(0.5, 1.0),
                    "model_calibration": uniform(0.6, 0.9),
                },
                model_version="2024-01-15-v1",
            )
            
            db.add(estimate)
            estimates.append(estimate)
        
        db.flush()
        
        logger.info(f"Created {len(estimates)} soil estimates")
        
        # ====================================================================
        # CREATE RECOMMENDATIONS (varied compliance)
        # ====================================================================
        
        recommendations = []
        template_types = [
            "nitrogen_deficiency",
            "phosphorus_deficiency",
            "potassium_deficiency",
            "moisture_stress",
            "drought_alert",
            "pre_planting",
            "top_dressing",
            "post_harvest",
        ]
        
        for farmer in farmers[:20]:  # Create for first 20 farmers
            for _ in range(randint(2, 4)):
                rec = models.Recommendation(
                    farm_id=farmer.id,
                    cluster_id=farmer.cluster_id,
                    recommendation_text="Test recommendation text",
                    template_type=choice(template_types),
                    priority=randint(1, 4),
                    language=farmer.language,
                    created_at=datetime.utcnow() - timedelta(days=randint(1, 14)),
                )
                
                db.add(rec)
                recommendations.append(rec)
        
        db.flush()
        
        # Create acknowledgements for some recommendations
        for rec in recommendations[:len(recommendations) // 2]:
            ack = models.RecommendationAcknowledgement(
                recommendation_id=rec.id,
                farm_id=rec.farm_id,
                acknowledged_at=datetime.utcnow() - timedelta(days=randint(0, 10)),
                compliance_status="acknowledged",
            )
            
            db.add(ack)
        
        db.flush()
        
        logger.info(f"Created {len(recommendations)} recommendations with partial compliance")
        
        # ====================================================================
        # CREATE DROUGHT ALERTS
        # ====================================================================
        
        alerts = []
        
        for cluster in clusters:
            # Active alert
            alert_active = models.DroughtAlert(
                cluster_id=cluster.id,
                risk_score=uniform(0.5, 0.9),
                days_to_critical_deficit=randint(5, 20),
                rainfall_forecast_14d_mm=uniform(0, 50),
                soil_water_deficit_mm=uniform(30, 100),
                suggested_interventions={
                    "irrigation": "possible",
                    "mulching": "recommended",
                    "water_harvesting": "urgent",
                },
                created_at=datetime.utcnow() - timedelta(days=2),
                resolved_at=None,
            )
            
            db.add(alert_active)
            alerts.append(alert_active)
            
            # Resolved alert
            alert_resolved = models.DroughtAlert(
                cluster_id=cluster.id,
                risk_score=uniform(0.2, 0.4),
                days_to_critical_deficit=randint(20, 45),
                rainfall_forecast_14d_mm=uniform(50, 150),
                soil_water_deficit_mm=uniform(10, 40),
                suggested_interventions={},
                created_at=datetime.utcnow() - timedelta(days=30),
                resolved_at=datetime.utcnow() - timedelta(days=10),
                resolution_notes="Rainfall received",
            )
            
            db.add(alert_resolved)
            alerts.append(alert_resolved)
        
        db.flush()
        
        logger.info(f"Created {len(alerts)} drought alerts")
        
        # ====================================================================
        # CREATE HARVEST RECORDS (2 per farmer, 2 seasons)
        # ====================================================================
        
        harvests = []
        seasons = ["2023-short", "2023-long"]
        
        for farmer in farmers[:30]:  # Create for first 30 farmers
            for season in seasons:
                harvest = models.HarvestRecord(
                    farm_id=farmer.id,
                    cluster_id=farmer.cluster_id,
                    crop=farmer.primary_crop,
                    harvest_date=datetime.utcnow() - timedelta(days=randint(30, 200)),
                    season=season,
                    yield_kg_per_hectare=uniform(400, 2500),
                    area_harvested_hectares=uniform(0.5, 3.0),
                    rainfall_during_season_mm=uniform(300, 800),
                    notes=f"Harvest for {season}",
                    recorded_by="mobile_app",
                )
                
                db.add(harvest)
                harvests.append(harvest)
        
        db.flush()
        
        logger.info(f"Created {len(harvests)} harvest records")
        
        # ====================================================================
        # CREATE CALIBRATION SAMPLES
        # ====================================================================
        
        samples = []
        
        for cluster in clusters:
            for i in range(3):
                sample = models.CalibrationSample(
                    cluster_id=cluster.id,
                    farm_id=farmers[i].id if i < len(farmers) else None,
                    node_id=sensor_nodes[i].node_id if i < len(sensor_nodes) else None,
                    latitude=uniform(-4.0, -3.5),
                    longitude=uniform(37.5, 38.0),
                    lab_analysis_date=datetime.utcnow() - timedelta(days=randint(5, 30)),
                    nitrogen_ppm=uniform(20, 100),
                    phosphorus_ppm=uniform(5, 30),
                    potassium_ppm=uniform(100, 300),
                    pH=uniform(5.5, 7.5),
                    organic_matter_pct=uniform(1.5, 4.0),
                    soil_texture="loam",
                    notes=f"Lab sample from {cluster.name}",
                )
                
                db.add(sample)
                samples.append(sample)
        
        db.flush()
        
        logger.info(f"Created {len(samples)} calibration samples")
        
        # ====================================================================
        # CREATE FINANCIAL EXPORTS
        # ====================================================================
        
        exports = []
        
        for cluster in clusters:
            export = models.FinancialExport(
                cluster_id=cluster.id,
                season="2024-long",
                created_at=datetime.utcnow() - timedelta(days=2),
                expires_at=datetime.utcnow() + timedelta(days=2),
                farmer_count=10,
                status="active",
            )
            
            db.add(export)
            exports.append(export)
        
        db.flush()
        
        logger.info(f"Created {len(exports)} financial exports")
        
        # ====================================================================
        # CREATE CONSENT EVENTS
        # ====================================================================
        
        consent_events = []
        
        for farmer in farmers[:20]:
            # Grant event
            grant = models.ConsentEvent(
                farmer_id=farmer.id,
                event_type="GRANT",
                service="data_collection",
                details={"method": "registration"},
                created_at=farmer.created_at,
            )
            
            db.add(grant)
            consent_events.append(grant)
            
            # Optional withdrawal
            if farmer.consent_financial_export:
                withdrawal = models.ConsentEvent(
                    farmer_id=farmer.id,
                    event_type="GRANT",
                    service="financial_export",
                    details={"method": "mobile_app"},
                    created_at=farmer.created_at + timedelta(days=randint(1, 30)),
                )
                
                db.add(withdrawal)
                consent_events.append(withdrawal)
        
        db.flush()
        
        logger.info(f"Created {len(consent_events)} consent events")
        
        # ====================================================================
        # CREATE DISTRICT FOOD SECURITY STATUS
        # ====================================================================
        
        districts = ["Makueni", "Kajiado"]
        ipc_phases = [
            "PHASE_1_NONE",
            "PHASE_2_STRESSED",
            "PHASE_3_CRISIS",
        ]
        
        for district in districts:
            food_security = models.DistrictFoodSecurityStatus(
                district=district,
                ipc_phase=choice(ipc_phases),
                affected_population=randint(5000, 50000),
            )
            
            db.add(food_security)
        
        db.flush()
        
        logger.info("Created district food security status records")
        
        # ====================================================================
        # COMMIT ALL CHANGES
        # ====================================================================
        
        db.commit()
        
        logger.info("=" * 70)
        logger.info("DATABASE SEEDING COMPLETE")
        logger.info("=" * 70)
        logger.info(f"Clusters: {len(clusters)}")
        logger.info(f"Sensor Nodes: {len(sensor_nodes)}")
        logger.info(f"Farmers: {len(farmers)}")
        logger.info(f"Sensor Readings: {readings_count}")
        logger.info(f"Soil Estimates: {len(estimates)}")
        logger.info(f"Recommendations: {len(recommendations)}")
        logger.info(f"Drought Alerts: {len(alerts)}")
        logger.info(f"Harvest Records: {len(harvests)}")
        logger.info(f"Calibration Samples: {len(samples)}")
        logger.info(f"Financial Exports: {len(exports)}")
        logger.info(f"Consent Events: {len(consent_events)}")
        logger.info("=" * 70)
        
    except Exception as e:
        db.rollback()
        logger.error(f"Seeding failed: {e}", exc_info=True)
        raise
        
    finally:
        db.close()


if __name__ == "__main__":
    seed_database()
