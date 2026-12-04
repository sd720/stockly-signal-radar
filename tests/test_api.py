from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)


def test_health_and_configs():
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    sigs = client.get("/api/config/signals")
    assert sigs.status_code == 200
    assert len(sigs.json()["signals"]) == 15

    icp = client.get("/api/config/icp")
    assert icp.status_code == 200
    assert icp.json()["icp"]["employee_max"] == 5000


def test_evaluation_endpoint():
    r = client.get("/api/evaluation")
    assert r.status_code == 200
    data = r.json()
    assert data["available"] is True
    assert data["total_documents"] >= 40
