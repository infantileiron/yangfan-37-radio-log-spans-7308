from datetime import datetime, timedelta
from types import SimpleNamespace

from src.business.compare import current_actuals, evaluate, index_estimates

BASE = datetime(2026, 12, 1, 8, 0, 0)
FIN_A = BASE + timedelta(hours=1)
FIN_B = BASE + timedelta(hours=2)


def event(sample_id, value, offset_minutes):
    return SimpleNamespace(
        sample_id=sample_id, value=value,
        created_at=BASE + timedelta(minutes=offset_minutes), id=f"{sample_id}@{offset_minutes}",
    )


def actual(value, offset_minutes):
    at = BASE + timedelta(minutes=offset_minutes)
    return {"value": value, "first_at": at, "updated_at": at}


class TestCurrentActuals:
    def test_correction_keeps_first_time_and_latest_value(self):
        actuals = current_actuals([event("P1", 10.0, 5), event("P1", 12.5, 9)])
        assert actuals["P1"]["value"] == 12.5
        assert actuals["P1"]["first_at"] == BASE + timedelta(minutes=5)
        assert actuals["P1"]["updated_at"] == BASE + timedelta(minutes=9)

    def test_withdrawal_removes_actual(self):
        assert current_actuals([event("P1", 10.0, 5), event("P1", None, 9)]) == {}

    def test_rerecord_after_withdrawal_keeps_original_first_time(self):
        events = [event("P1", 10.0, 5), event("P1", None, 9), event("P1", 11.0, 12)]
        actuals = current_actuals(events)
        assert actuals["P1"]["value"] == 11.0
        assert actuals["P1"]["first_at"] == BASE + timedelta(minutes=5)


class TestEvaluate:
    def test_scored_requires_both_estimates_before_first_actual(self):
        outcome = evaluate({"P1": 10.0}, {"P1": 14.0}, {"P1": actual(12.0, 180)}, FIN_A, FIN_B)
        assert outcome["scored"] == [{
            "sample_id": "P1", "actual": 12.0, "estimate_a": 10.0, "estimate_b": 14.0,
            "error_a": 2.0, "error_b": 2.0,
        }]
        assert outcome["mae"] == {"a": 2.0, "b": 2.0}
        assert outcome["leader"] == "tie"

    def test_estimate_not_earlier_than_first_actual_is_excluded(self):
        # 首份实测在第 90 分钟到达：晚于甲单完成（60）、早于乙单完成（120）
        outcome = evaluate({"P1": 10.0}, {"P1": 14.0}, {"P1": actual(12.0, 90)}, FIN_A, FIN_B)
        assert outcome["scored"] == []
        assert outcome["late_actual"] == [{"sample_id": "P1", "first_actual_at": BASE + timedelta(minutes=90)}]
        assert outcome["mae"] == {"a": None, "b": None}
        assert outcome["leader"] is None

    def test_missing_one_estimate_is_listed_separately(self):
        outcome = evaluate({"P1": 10.0, "P2": 8.0}, {"P1": 9.0}, {}, FIN_A, FIN_B)
        assert outcome["single_estimate"] == [{"sample_id": "P2", "side": "a", "estimate": 8.0}]
        assert outcome["awaiting_actual"] == ["P1"]
        assert outcome["counts"] == {"scored": 0, "single_estimate": 1, "awaiting_actual": 1, "late_actual": 0}

    def test_both_estimates_without_actual_are_counted_apart(self):
        outcome = evaluate({"P1": 10.0}, {"P1": 9.0}, {}, FIN_A, FIN_B)
        assert outcome["awaiting_actual"] == ["P1"]
        assert outcome["scored"] == []

    def test_mae_and_leader(self):
        est_a = {"P1": 10.0, "P2": 20.0}
        est_b = {"P1": 13.0, "P2": 18.0}
        actuals = {"P1": actual(12.0, 180), "P2": actual(19.0, 180)}
        outcome = evaluate(est_a, est_b, actuals, FIN_A, FIN_B)
        assert outcome["mae"] == {"a": 1.5, "b": 1.0}
        assert outcome["leader"] == "b"

    def test_index_estimates(self):
        rows = [{"sample_id": "P1", "estimated": 3.5}, {"sample_id": "P2", "estimated": 4.0}]
        assert index_estimates(rows) == {"P1": 3.5, "P2": 4.0}
