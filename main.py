from fastapi import FastAPI
from models import AlertmanagerPayload
import uuid

import os
import httpx

RECOVERY_URL = os.getenv("RECOVERY_URL", "http://127.0.0.1:8000")
DIAGNOSIS_API_KEY = os.getenv("DIAGNOSIS_API_KEY")
DRY_RUN = os.getenv("DRY_RUN", "1") != "0"

def send_to_recovery(body):
    if DRY_RUN:
        print("WOULD SEND:", body)
        return True
    if not DIAGNOSIS_API_KEY:
        print("NO API KEY SET, NOT SENDING")
        return False
    try:
        r = httpx.post(
            RECOVERY_URL + "/api/v1/diagnosis/events",
            json=body,
            headers={"X-Diagnosis-API-Key": DIAGNOSIS_API_KEY},
            timeout=5,
        )
    except httpx.HTTPError as e:
        print("SEND FAILED:", e)
        return False
    if r.status_code // 100 == 2:
        print("SENT:", r.status_code, r.text)
        return True
    print("RECOVERY REJECTED:", r.status_code, r.text)
    return False

app = FastAPI()
incidents = {}

def classify(payload):
    firing_names = []
    for alert in payload.alerts:
        if alert.status == "firing" and alert.labels.get("env") == "aws":
            firing_names.append(alert.labels.get("alertname"))
    if "ServiceDomainDown" in firing_names and "AWSOriginDown" in firing_names:
        return "SITE_OUTAGE"
    return "UNKNOWN"

def build_request(record, payload):
    names = []
    for alert in payload.alerts:
        names.append(alert.labels.get("alertname"))
    return {
        "event_id": record["event_id"],
        "incident_id": record["incident_id"],
        "failure_type": record["failure_type"],
        "source": "diagnosis-engine",
        "detected_at": payload.alerts[0].startsAt,
        "description": "AWS site outage: " + ", ".join(names),
    }

@app.get("/healthz")
def healthz():
    return {"status": "healthy"}


@app.post("/alerts")
def receive_webhook(payload: AlertmanagerPayload):
    for alert in payload.alerts:
        print(alert.labels.get("alertname"), alert.status, alert.fingerprint)
    key = payload.groupKey
    current = incidents.get(key)

    if payload.status == "firing":
        if current is None or "firing" not in current["status"]:
            incidents[key] = {"incident_id": str(uuid.uuid4()), "event_id": str(uuid.uuid4()), "status": "firing", "alert_count": len(payload.alerts), "sent_to_recovery": False}
        else:
            current["alert_count"] = len(payload.alerts)
        incidents[key]["failure_type"] = classify(payload)
        record = incidents[key]
        if record["failure_type"] == "SITE_OUTAGE" and not record["sent_to_recovery"]:
            body = build_request(record, payload)
            if send_to_recovery(body):
                record["sent_to_recovery"] = True
    elif payload.status == "resolved":
        if current is not None and "firing" in current["status"]:
            current["status"] = "resolved"
    return {"received": len(payload.alerts)}


@app.get("/incidents")
def get_incidents():
    return incidents

