def test_record_correct_withdraw_flow(client, analyst):
    response = client.post("/api/measurements", json={"sample_id": "HB-P01", "value": 12.5}, headers=analyst)
    assert response.status_code == 201
    assert response.json()["kind"] == "initial"

    response = client.post("/api/measurements", json={"sample_id": "HB-P01", "value": 13.0, "note": "复测"}, headers=analyst)
    assert response.status_code == 201
    assert response.json()["kind"] == "correction"

    current = client.get("/api/measurements", headers=analyst).json()
    assert [row["value"] for row in current] == [13.0]
    first_at = current[0]["first_at"]
    assert first_at < current[0]["updated_at"]

    history = client.get("/api/measurements/HB-P01", headers=analyst).json()
    assert [row["kind"] for row in history["history"]] == ["initial", "correction"]
    assert history["current"]["value"] == 13.0

    response = client.post("/api/measurements/HB-P01/withdraw", json={"note": "误录"}, headers=analyst)
    assert response.status_code == 201
    assert response.json()["kind"] == "withdrawal"
    assert client.get("/api/measurements", headers=analyst).json() == []
    assert client.get("/api/measurements/HB-P01", headers=analyst).json()["current"] is None

    response = client.post("/api/measurements/HB-P01/withdraw", json={}, headers=analyst)
    assert response.status_code == 409

    # 撤回后重新登记视为新的首份，但首份实测时间仍保留最早记录
    response = client.post("/api/measurements", json={"sample_id": "HB-P01", "value": 11.0}, headers=analyst)
    assert response.json()["kind"] == "initial"
    current = client.get("/api/measurements", headers=analyst).json()
    assert current[0]["value"] == 11.0
    assert current[0]["first_at"] == first_at


def test_measurement_value_bounds(client, analyst):
    for value in (-1, 180.5):
        response = client.post("/api/measurements", json={"sample_id": "HB-P02", "value": value}, headers=analyst)
        assert response.status_code == 422
    response = client.post("/api/measurements", json={"sample_id": "HB-P02", "value": 180}, headers=analyst)
    assert response.status_code == 201


def test_measurement_history_unknown_sample(client, analyst):
    assert client.get("/api/measurements/HB-X99", headers=analyst).status_code == 404


def test_measurement_permissions(client, analyst, viewer):
    response = client.post("/api/measurements", json={"sample_id": "HB-P03", "value": 10}, headers=viewer)
    assert response.status_code == 403
    response = client.post("/api/measurements/HB-P03/withdraw", json={}, headers=viewer)
    assert response.status_code == 403
    response = client.post("/api/measurements", json={"sample_id": "HB-P03", "value": 10})
    assert response.status_code == 401
    assert client.get("/api/measurements", headers=viewer).status_code == 200


def test_measurement_audit_trail(client, analyst):
    client.post("/api/measurements", json={"sample_id": "HB-P04", "value": 10}, headers=analyst)
    client.post("/api/measurements", json={"sample_id": "HB-P04", "value": 11}, headers=analyst)
    client.post("/api/measurements/HB-P04/withdraw", json={}, headers=analyst)
    actions = [row["action"] for row in client.get("/api/audit", headers=analyst).json()]
    assert actions == ["measurement_withdrawn", "measurement_corrected", "measurement_recorded"]
