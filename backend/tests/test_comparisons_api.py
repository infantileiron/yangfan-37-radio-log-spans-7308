import time
from datetime import datetime, timedelta
from threading import Thread

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from src.business.compare import current_actuals, evaluate, index_estimates
from src.schemas.requests import ComparisonRequest, MeasurementRequest
from src.schemas.resources import utc
from src.services import comparisons, measurements

BASE = datetime(2026, 12, 1, 8, 0, 0)
FIN_A = BASE + timedelta(hours=1)
FIN_B = BASE + timedelta(hours=2)

ESTIMATES_A = {"HB-P01": 10.0, "HB-P02": 20.0, "HB-P03": 30.0, "HB-P04": 40.0}
ESTIMATES_B = {"HB-P01": 13.0, "HB-P02": 18.0, "HB-P03": 28.0, "HB-P05": 50.0}


def seed_runs(make_run):
    run_a = make_run("甲班计算单", FIN_A, ESTIMATES_A)
    run_b = make_run("乙班计算单", FIN_B, ESTIMATES_B)
    return run_a, run_b


def issue(client, headers, run_a, run_b):
    return client.post("/api/comparisons", json={"run_a": run_a, "run_b": run_b}, headers=headers)


def test_issue_comparison_buckets(client, analyst, make_run, make_measurement):
    run_a, run_b = seed_runs(make_run)
    make_measurement("HB-P01", 12.0, BASE + timedelta(hours=3))   # 两份估算都早于首份实测 → 计入
    make_measurement("HB-P02", 25.0, BASE + timedelta(minutes=30))  # 实测先于估算到达 → 剔除

    response = issue(client, analyst, run_a, run_b)
    assert response.status_code == 201
    body = response.json()
    assert body["counts"] == {"scored": 1, "single_estimate": 2, "awaiting_actual": 1, "late_actual": 1}
    assert body["mae"] == {"a": 2.0, "b": 1.0}
    assert body["leader"] == "b"

    payload = body["payload"]
    assert payload["runs"]["a"]["label"] == "甲班计算单"
    assert payload["scored"] == [{
        "sample_id": "HB-P01", "actual": 12.0, "estimate_a": 10.0, "estimate_b": 13.0,
        "error_a": 2.0, "error_b": 1.0,
    }]
    assert payload["single_estimate"] == [
        {"sample_id": "HB-P04", "side": "a", "estimate": 40.0},
        {"sample_id": "HB-P05", "side": "b", "estimate": 50.0},
    ]
    assert payload["awaiting_actual"] == ["HB-P03"]
    assert [row["sample_id"] for row in payload["late_actual"]] == ["HB-P02"]
    assert payload["source"]["measurement_events"] == 2


def test_correction_applies_to_new_comparison_only(client, analyst, make_run, make_measurement):
    run_a, run_b = seed_runs(make_run)
    make_measurement("HB-P01", 12.0, BASE + timedelta(hours=3))
    first = issue(client, analyst, run_a, run_b).json()

    make_measurement("HB-P01", 20.0, BASE + timedelta(hours=4), kind="correction")
    second = issue(client, analyst, run_a, run_b).json()
    assert second["payload"]["scored"][0]["actual"] == 20.0
    assert second["payload"]["mae"] == {"a": 10.0, "b": 7.0}
    assert second["payload"]["source"]["measurement_events"] == 2

    # 已出具的结论照原样回读
    reread = client.get(f"/api/comparisons/{first['id']}", headers=analyst).json()
    assert reread["payload"]["scored"][0]["actual"] == 12.0
    assert reread["payload"]["mae"] == {"a": 2.0, "b": 1.0}
    assert reread["payload"]["source"]["measurement_events"] == 1


def test_withdrawal_moves_program_to_awaiting(client, analyst, make_run, make_measurement):
    run_a, run_b = seed_runs(make_run)
    make_measurement("HB-P01", 12.0, BASE + timedelta(hours=3))
    make_measurement("HB-P01", None, BASE + timedelta(hours=5), kind="withdrawal")

    body = issue(client, analyst, run_a, run_b).json()
    assert body["payload"]["awaiting_actual"] == ["HB-P01", "HB-P02", "HB-P03"]
    assert body["payload"]["scored"] == []
    assert body["mae"] == {"a": None, "b": None}
    assert body["leader"] is None


def test_comparison_validation(client, analyst, make_run, make_measurement):
    run_a, run_b = seed_runs(make_run)
    queued = make_run("未完成的计算单", FIN_A, ESTIMATES_A, status="queued")

    assert issue(client, analyst, run_a, run_a).status_code == 422
    assert issue(client, analyst, run_a, queued).status_code == 409
    missing = "0" * 36
    assert issue(client, analyst, run_a, missing).status_code == 404
    assert client.get(f"/api/comparisons/{missing}", headers=analyst).status_code == 404


def test_comparison_permissions_and_listing(client, analyst, viewer, make_run, make_measurement):
    run_a, run_b = seed_runs(make_run)
    assert issue(client, viewer, run_a, run_b).status_code == 403
    assert issue(client, analyst, run_a, run_b).status_code == 201

    listed = client.get("/api/comparisons", headers=viewer).json()
    assert len(listed) == 1
    assert listed[0]["label_a"] == "甲班计算单"
    assert listed[0]["counts"] == {"scored": 0, "single_estimate": 2, "awaiting_actual": 3, "late_actual": 0}
    assert "payload" not in listed[0]

    detail = client.get(f"/api/comparisons/{listed[0]['id']}", headers=viewer).json()
    assert detail["payload"]["runs"]["b"]["label"] == "乙班计算单"
    actions = [row["action"] for row in client.get("/api/audit", headers=viewer).json()]
    assert "comparison_issued" in actions


def with_retry(fn, attempts=10):
    for _ in range(attempts - 1):
        try:
            return fn()
        except OperationalError:  # SQLite 测试库写锁冲突；生产 PostgreSQL 无此问题
            time.sleep(0.05)
    return fn()


@pytest.mark.parametrize("rounds", [6])
def test_concurrent_corrections_and_issuances(client, analyst, make_run, make_measurement, rounds):
    """出具期间照常收更正：并发下每份结论的入选节目、误差和计数都对应同一版实测。"""
    programs = [f"HB-C{i:02d}" for i in range(1, 7)]
    run_a = make_run("并发甲", FIN_A, {sid: 10.0 for sid in programs})
    run_b = make_run("并发乙", FIN_B, {sid: 12.0 for sid in programs})
    for index, sid in enumerate(programs):
        make_measurement(sid, 11.0 + index, BASE + timedelta(hours=3))

    issued, failures = [], []

    def correct():
        for n in range(rounds * 2):
            body = MeasurementRequest(sample_id=programs[n % len(programs)], value=float(20 + n))
            with_retry(lambda: measurements.record_measurement(body, "analyst@demo.local"))

    def publish():
        for _ in range(rounds):
            body = ComparisonRequest(run_a=run_a, run_b=run_b)
            issued.append(with_retry(lambda: comparisons.issue(body, "analyst@demo.local")))

    threads = [Thread(target=correct), Thread(target=publish), Thread(target=publish)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert all(not thread.is_alive() for thread in threads)
    assert not failures
    assert len(issued) == rounds * 2

    from src.config.settings import Session
    from src.models.measurement import Measurement
    from src.models.run import Run

    with Session() as db:
        events = db.scalars(select(Measurement).order_by(Measurement.created_at, Measurement.id)).all()
        runs = {run.id: run for run in db.scalars(select(Run)).all()}
    est_a = index_estimates(runs[run_a].result["rows"])
    est_b = index_estimates(runs[run_b].result["rows"])

    for view in issued:
        payload = view["payload"]
        marker = payload["source"]["latest_measurement_at"]
        visible = [event for event in events if utc(event.created_at) <= marker]
        assert payload["source"]["measurement_events"] == len(visible)
        expected = evaluate(est_a, est_b, current_actuals(visible), FIN_A, FIN_B)
        assert payload["scored"] == expected["scored"]
        assert payload["mae"] == expected["mae"]
        assert payload["counts"] == expected["counts"]
        assert payload["awaiting_actual"] == expected["awaiting_actual"]
        assert payload["single_estimate"] == expected["single_estimate"]
        assert [row["sample_id"] for row in payload["late_actual"]] == [
            row["sample_id"] for row in expected["late_actual"]
        ]
