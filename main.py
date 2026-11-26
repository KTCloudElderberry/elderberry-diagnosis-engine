from fastapi import FastAPI
from models import AlertmanagerPayload
from datetime import datetime, timezone
import uuid

import os
import httpx
import json
import sqlite3
import threading

RECOVERY_URL = os.getenv("RECOVERY_URL", "http://127.0.0.1:8000")
DIAGNOSIS_API_KEY = os.getenv("DIAGNOSIS_API_KEY")
DRY_RUN = os.getenv("DRY_RUN", "1") != "0"
IGNORE_TEST = os.getenv("IGNORE_TEST", "1") != "0"
SEND_RESOLVED = os.getenv("SEND_RESOLVED", "0") == "1"

def send_to_recovery(body):
    if DRY_RUN:
        print("WOULD SEND:", body)
        return True
    if not DIAGNOSIS_API_KEY:
        print("NO API KEY SET, NOT SENDING")
        return False
    print("SENDING:", body)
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
DB_PATH = os.getenv("DB_PATH", "incidents.db")
db = sqlite3.connect(DB_PATH, check_same_thread=False)
db_lock = threading.Lock()
db.execute("CREATE TABLE IF NOT EXISTS incidents (group_key TEXT PRIMARY KEY, data TEXT NOT NULL)")
db.commit()

def save_incident(key, record):
    with db_lock:
        db.execute("INSERT OR REPLACE INTO incidents (group_key, data) VALUES (?, ?)", (key, json.dumps(record)))
        db.commit()

def load_incidents():
    rows = db.execute("SELECT group_key, data FROM incidents").fetchall()
    return {k: json.loads(d) for k, d in rows}

incidents = load_incidents()

def counts(alert):
    if IGNORE_TEST and alert.labels.get("test", "").lower() == "true":
        return False
    if alert.labels.get("alertname") == "DeploymentReplicasUnavailable":
        return alert.labels.get("deployment") == "coupon" and alert.labels.get("namespace") == "coupon"
    return True

RULES = [
    ("SITE_OUTAGE", "aws", [["ServiceDomainDown", "AWSOriginDown"]]),
    ("RECOVERY_UNAVAILABLE", "onprem", [
        ["StandbyNotReady", "OnpremMetricsMissing"],
        ["StandbyNotReady", "DeploymentReplicasUnavailable"],
        ["ReplicationLagHigh"],
    ]),
]

def classify(payload):
    firing = {}
    for alert in payload.alerts:
        if alert.status == "firing" and counts(alert):
            firing[(alert.labels.get("env"), alert.labels.get("alertname"))] = alert
    for failure_type, env, name_sets in RULES:
        for names in name_sets:
            if all((env, n) in firing for n in names):
                return failure_type, [firing[(env, n)] for n in names]
    return "UNKNOWN", []

def build_request(record, matched):
    names = []
    details = []
    latest = matched[0]
    for alert in matched:
        names.append(alert.labels.get("alertname"))
        detail = {
            "alertname": alert.labels.get("alertname"),
            "fingerprint": alert.fingerprint,
            "status": alert.status,
            "severity": alert.labels.get("severity"),
            "startsAt": alert.startsAt,
        }
        for key in ["env", "namespace", "deployment", "test"]:
            if key in alert.labels:
                detail[key] = alert.labels[key]
        details.append(detail)
        if datetime.fromisoformat(alert.startsAt) > datetime.fromisoformat(latest.startsAt):
            latest = alert
    record["alerts"] = names
    record["detected_at"] = latest.startsAt
    record["sent_failure_type"] = record["failure_type"]
    body = {
        "event_id": record["event_id"],
        "incident_id": record["incident_id"],
        "failure_type": record["failure_type"],
        "source": "diagnosis-engine",
        "detected_at": latest.startsAt,
        "description": record["failure_type"] + ": " + ", ".join(names),
        "diagnosis_result": {
            "rule": record["failure_type"],
            "alerts": names,
            "alert_details": details,
        },
    }
    if SEND_RESOLVED:
        body["status"] = "firing"
        body["resolved_at"] = None
    return body


def build_resolved_request(record, payload):
    if "resolved_event_id" not in record:
        record["resolved_event_id"] = str(uuid.uuid4())
    names = record["alerts"]
    details = []
    ends = []
    for alert in payload.alerts:
        if alert.labels.get("alertname") in names:
            detail = {
                "alertname": alert.labels.get("alertname"),
                "fingerprint": alert.fingerprint,
                "status": alert.status,
                "severity": alert.labels.get("severity"),
                "startsAt": alert.startsAt,
            }
            ends_at = getattr(alert, "endsAt", None)
            if ends_at:
                detail["endsAt"] = ends_at
                ends.append(ends_at)
            for key in ["env", "namespace", "deployment", "test"]:
                if key in alert.labels:
                    detail[key] = alert.labels[key]
            details.append(detail)
    if ends:
        resolved_at = max(ends, key=datetime.fromisoformat)
    else:
        resolved_at = datetime.now(timezone.utc).isoformat()
    return {
        "event_id": record["resolved_event_id"],
        "incident_id": record["incident_id"],
        "failure_type": record["sent_failure_type"],
        "source": "diagnosis-engine",
        "status": "resolved",
        "detected_at": record["detected_at"],
        "resolved_at": resolved_at,
        "description": "RESOLVED " + record["sent_failure_type"] + ": " + ", ".join(names),
        "diagnosis_result": {
            "rule": record["sent_failure_type"],
            "alerts": names,
            "alert_details": details,
        },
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
        failure_type, matched = classify(payload)
        incidents[key]["failure_type"] = failure_type
        record = incidents[key]
        if failure_type != "UNKNOWN" and not record["sent_to_recovery"]:
            if "firing_body" not in record:
                record["firing_body"] = build_request(record, matched)
            if send_to_recovery(record["firing_body"]):
                record["sent_to_recovery"] = True
    elif payload.status == "resolved":
        if current is not None and "firing" in current["status"]:
            current["status"] = "resolved"
        if SEND_RESOLVED and current is not None and current.get("sent_to_recovery") and "alerts" in current and not current.get("resolved_sent"):
            if "resolved_body" not in current:
                current["resolved_body"] = build_resolved_request(current, payload)
            if send_to_recovery(current["resolved_body"]):
                current["resolved_sent"] = True
    if key in incidents:
        save_incident(key, incidents[key])
    return {"received": len(payload.alerts)}


@app.get("/incidents")
def get_incidents():
    return incidents

