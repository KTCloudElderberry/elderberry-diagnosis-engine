import json

import pytest
from fastapi.testclient import TestClient

import main

client = TestClient(main.app)


def load(name):
    with open(f"samples/{name}.json", encoding="utf-8") as f:
        return json.load(f)


def test_healthz():
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "healthy"}


# 샘플 알림을 보냈을 때 장애 유형이 기대대로 분류되는지 확인
@pytest.mark.parametrize(
    "sample, expected",
    [
        ("site_firing", "SITE_OUTAGE"),
        ("onprem_firing", "RECOVERY_UNAVAILABLE"),
    ],
)
def test_classify_samples(sample, expected):
    payload = load(sample)
    r = client.post("/alerts", json=payload)
    assert r.status_code == 200
    assert main.incidents[payload["groupKey"]]["failure_type"] == expected