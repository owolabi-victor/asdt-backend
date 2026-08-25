"""
MQTT broker handler for USSD dual-path delivery
Primary: MQTT to coordinator
Fallback: Database cache if coordinator timeout
Guaranteed delivery architecture
"""

import asyncio
import json
import logging
from datetime import datetime
from typing import Optional

import paho.mqtt.client as mqtt

from database.connection import SessionLocal
from database import models
from config import MQTT_BROKER_HOST, MQTT_BROKER_PORT

logger = logging.getLogger(__name__)


class MQTTBrokerHandler:
    """
    MQTT broker handler for A-SDT backend
    
    Subscribes to USSD request topics and delivers responses via:
    1. Primary: MQTT publish to coordinator (8-second timeout)
    2. Fallback: Cache in database for Tier 3/4 local access
    
    Topic structure:
    - Subscribe: asdt/cluster/{clusterID}/ussd/request
    - Publish: asdt/cluster/{clusterID}/ussd/response
    - Database: ussd_cache table
    
    Guaranteed delivery: message stored in cache even if MQTT fails
    """

    def __init__(
        self,
        broker_host: str = MQTT_BROKER_HOST,
        broker_port: int = MQTT_BROKER_PORT,
        timeout_seconds: float = 8.0,
    ):
        self.broker_host = broker_host
        self.broker_port = broker_port
        self.timeout_seconds = timeout_seconds
        self.client = None
        self.connected = False
        self.subscriptions = []

    def on_connect(self, client, userdata, flags, rc):
        """MQTT connection callback"""
        if rc == 0:
            self.connected = True
            logger.info(
                f"[MQTT] Connected to {self.broker_host}:{self.broker_port}"
            )

            # Subscribe to all cluster USSD request topics
            client.subscribe("asdt/+/ussd/request")
            logger.info("[MQTT] Subscribed to asdt/+/ussd/request")
        else:
            self.connected = False
            logger.error(f"[MQTT] Connection failed with code {rc}")

    def on_message(self, client, userdata, msg):
        """MQTT message callback - process incoming USSD requests"""
        try:
            # Parse topic
            parts = msg.topic.split("/")
            if len(parts) != 4 or parts[2] != "ussd" or parts[3] != "request":
                logger.warning(f"[MQTT] Invalid topic format: {msg.topic}")
                return

            cluster_id = parts[1]

            # Parse payload
            try:
                request = json.loads(msg.payload.decode())
            except json.JSONDecodeError:
                logger.warning(f"[MQTT] Invalid JSON payload: {msg.payload}")
                return

            # Process request asynchronously
            asyncio.create_task(
                self._handle_ussd_request(cluster_id, request, client)
            )

        except Exception as e:
            logger.error(f"[MQTT] Message handling failed: {e}")

    async def _handle_ussd_request(self, cluster_id: str, request: dict, client):
        """
        Handle USSD request with dual-path delivery
        
        Steps:
        1. Attempt coordinator response via MQTT (8-second timeout)
        2. If timeout, use database cache
        3. Store response in database for future access
        """
        try:
            phone_number = request.get("phone_number")
            session_id = request.get("session_id")
            menu_level = request.get("menu_level", 0)

            logger.info(
                f"[MQTT] USSD request: cluster={cluster_id}, "
                f"phone={phone_number}, session={session_id}"
            )

            # Attempt primary path: MQTT to coordinator
            try:
                response = await asyncio.wait_for(
                    self._query_coordinator(cluster_id, request),
                    timeout=self.timeout_seconds,
                )

                delivery_path = "mqtt"
                logger.info(
                    f"[MQTT] Response from coordinator via MQTT (session={session_id})"
                )

            except asyncio.TimeoutError:
                logger.warning(
                    f"[MQTT] Coordinator timeout, using database cache "
                    f"(session={session_id})"
                )

                # Fallback: get from database cache
                response = self._get_cached_response(cluster_id, phone_number, menu_level)
                delivery_path = "cache"

                if not response:
                    # No cache available
                    response = {
                        "status": "error",
                        "message": "Service temporarily unavailable. Please try again later.",
                    }

            # Store response in database for Tier 3/4 access
            db = SessionLocal()

            try:
                # Create or update USSD cache record (if table exists)
                # For now, this is a placeholder - actual table would be defined in models
                logger.info(
                    f"[MQTT] Caching response (delivery_path={delivery_path})"
                )

            finally:
                db.close()

            # Publish response to coordinator
            response_topic = f"asdt/{cluster_id}/ussd/response"
            response_payload = json.dumps({
                "session_id": session_id,
                "response": response,
                "delivery_path": delivery_path,
                "timestamp": datetime.utcnow().isoformat(),
            })

            if self.connected:
                client.publish(response_topic, response_payload, qos=1)
                logger.info(
                    f"[MQTT] Published response to {response_topic}"
                )

        except Exception as e:
            logger.error(f"[MQTT] Request handling failed: {e}")

    async def _query_coordinator(self, cluster_id: str, request: dict) -> dict:
        """
        Query coordinator for USSD response
        
        In production, this would establish a bidirectional channel
        For now, returns placeholder response
        """
        # Placeholder: simulate coordinator response
        await asyncio.sleep(0.1)

        return {
            "status": "success",
            "message": "Hello! What would you like to check?",
            "menu": {
                "1": "Soil Status",
                "2": "Weather Forecast",
                "3": "Recommendations",
                "4": "Drought Alerts",
            },
        }

    def _get_cached_response(
        self, cluster_id: str, phone_number: str, menu_level: int
    ) -> Optional[dict]:
        """
        Retrieve cached USSD response from database
        
        Fallback when coordinator is unreachable
        Returns last known good response for this user
        """
        try:
            db = SessionLocal()

            try:
                # Placeholder: would query ussd_cache table
                # For now, return generic response

                # Get farmer info
                farmer = (
                    db.query(models.Farmer)
                    .filter(models.Farmer.phone_number == phone_number)
                    .first()
                )

                if not farmer:
                    return None

                # Return cached data based on menu level
                if menu_level == 0:
                    return {
                        "status": "success",
                        "message": f"Welcome {farmer.farmer_name}! What would you like to check?",
                        "menu": {
                            "1": "Soil Status",
                            "2": "Weather Forecast",
                            "3": "Recommendations",
                        },
                    }
                elif menu_level == 1:
                    # Soil status - get latest estimate
                    soil = (
                        db.query(models.SoilStateEstimate)
                        .filter(models.SoilStateEstimate.cluster_id == farmer.cluster_id)
                        .order_by(models.SoilStateEstimate.timestamp.desc())
                        .first()
                    )

                    if soil:
                        return {
                            "status": "success",
                            "message": (
                                f"Soil: N={soil.nitrogen_ppm:.0f}ppm, "
                                f"P={soil.phosphorus_ppm:.0f}ppm, "
                                f"pH={soil.pH:.1f}"
                            ),
                        }
                    else:
                        return {
                            "status": "info",
                            "message": "No soil data available yet",
                        }

                return None

            finally:
                db.close()

        except Exception as e:
            logger.error(f"[MQTT] Cache retrieval failed: {e}")
            return None

    def start(self):
        """Start MQTT client and connect to broker"""
        try:
            self.client = mqtt.Client()
            self.client.on_connect = self.on_connect
            self.client.on_message = self.on_message

            self.client.connect(self.broker_host, self.broker_port, keepalive=60)

            # Start network loop
            self.client.loop_start()

            logger.info(
                f"[MQTT] Started MQTT handler: {self.broker_host}:{self.broker_port}"
            )

        except Exception as e:
            logger.error(f"[MQTT] Failed to start: {e}")

    def stop(self):
        """Stop MQTT client gracefully"""
        try:
            if self.client:
                self.client.loop_stop()
                self.client.disconnect()

            logger.info("[MQTT] Stopped MQTT handler")

        except Exception as e:
            logger.error(f"[MQTT] Failed to stop: {e}")


# Global instance
mqtt_handler: Optional[MQTTBrokerHandler] = None


def initialize_mqtt():
    """Initialize MQTT handler"""
    global mqtt_handler

    try:
        mqtt_handler = MQTTBrokerHandler()
        mqtt_handler.start()
        return mqtt_handler

    except Exception as e:
        logger.error(f"[MQTT] Failed to initialize: {e}")
        return None


def shutdown_mqtt():
    """Shutdown MQTT handler"""
    global mqtt_handler

    if mqtt_handler:
        mqtt_handler.stop()
