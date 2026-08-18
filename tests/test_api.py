def test_full_api_workflow(client) -> None:
    assert client.post("/areas", json={"identifier": "kitchen", "display_name": "Kitchen", "weight": 1}).status_code == 201
    response = client.post("/maintenance-items", json={
        "identifier": "sink", "area_id": "kitchen", "display_name": "Clean sink",
        "decay_model": "linear", "expected_interval_hours": 24,
        "weight": 1, "estimated_completion_minutes": 5,
    })
    assert response.status_code == 201
    assert client.get("/health", params={"at": "2026-01-01T00:00:00Z"}).json()["home_health"] == 0
    response = client.post("/maintenance-items/sink/completions", json={"completed_at": "2026-01-01T00:00:00Z", "method": "test"})
    assert response.status_code == 201
    assert client.get("/health", params={"at": "2026-01-01T00:00:00Z"}).json()["home_health"] == 100
    assert client.get("/areas/kitchen/health", params={"at": "2026-01-01T12:00:00Z"}).json()["health"] == 50
    actions = client.get("/recovery-recommendations", params={"at": "2026-01-01T12:00:00Z"}).json()["actions"]
    assert actions[0]["maintenance_item_id"] == "sink"


def test_api_not_found_and_conflict(client) -> None:
    missing = {"identifier": "x", "area_id": "missing", "display_name": "X", "decay_model": "linear", "expected_interval_hours": 1}
    assert client.post("/maintenance-items", json=missing).status_code == 404
    area = {"identifier": "kitchen", "display_name": "Kitchen"}
    assert client.post("/areas", json=area).status_code == 201
    assert client.post("/areas", json=area).status_code == 409
    assert client.post("/maintenance-items/missing/completions", json={}).status_code == 404


def test_dashboard_and_completion_history(client) -> None:
    assert client.get("/").status_code == 200
    assert "Home Health" in client.get("/").text
    client.post("/areas", json={"identifier": "kitchen", "display_name": "Kitchen"})
    client.post("/maintenance-items", json={
        "identifier": "sink", "area_id": "kitchen", "display_name": "Clean sink",
        "decay_model": "linear", "expected_interval_hours": 24,
    })
    client.post("/maintenance-items/sink/completions", json={
        "completed_at": "2026-01-01T00:00:00Z", "method": "dashboard",
    })
    history = client.get("/completions", params={"area_id": "kitchen"})
    assert history.status_code == 200
    assert history.json()[0]["maintenance_item_id"] == "sink"
    assert client.get("/completions", params={"area_id": "missing"}).status_code == 404
