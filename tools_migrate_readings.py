#!/usr/bin/env python3
"""
Push locally captured readings to a deployed ASDT backend.

    python3 tools_migrate_readings.py <csv> <https://host/sync/upload> <token>

Sends in batches through the real /sync/upload endpoint rather than writing to
the database directly, so the deployed validation and foreign keys are exercised
exactly as they would be by the node.
"""
import csv, json, sys, urllib.request

CSV_PATH, URL, TOKEN = sys.argv[1], sys.argv[2], sys.argv[3]
BATCH = 100

rows = list(csv.DictReader(open(CSV_PATH)))
print(f"{len(rows)} readings to send")

sent = failed = 0
for i in range(0, len(rows), BATCH):
    chunk = rows[i:i + BATCH]
    readings = [{
        "nodeID": "node-soil-01",
        "timestamp": r["timestamp_utc"],
        "moisture": float(r["moisture_pct"]),
        "nitrogen": None, "phosphorus": None, "potassium": None, "pH": None,
        "temperature": float(r["air_temp_c"]) if r.get("air_temp_c") else None,
        "batteryVoltage": None,
    } for r in chunk]

    body = json.dumps({
        "coordinatorDeviceID": "esp32-coordinator-01",
        "clusterID": "cluster-demo",
        "sensorReadings": readings,
    }).encode()

    req = urllib.request.Request(f"{URL}?token={TOKEN}", data=body,
                                 headers={"Content-Type": "application/json"},
                                 method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = json.loads(resp.read())
            sent += result["accepted_reading_count"]
            failed += result["rejected_reading_count"]
            print(f"  batch {i//BATCH + 1}: +{result['accepted_reading_count']}")
    except Exception as exc:
        failed += len(chunk)
        print(f"  batch {i//BATCH + 1} FAILED: {exc}")

print(f"\naccepted {sent}, rejected {failed}")
