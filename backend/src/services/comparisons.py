from fastapi import HTTPException
from sqlalchemy import select

from src.business.compare import current_actuals, evaluate, index_estimates
from src.config.settings import Session
from src.constants.workflow import Stage
from src.models.comparison import Comparison
from src.models.measurement import Measurement
from src.schemas.resources import comparison_summary_view, comparison_view, utc
from src.services import runs
from src.services.audit import record


def issue(body, actor):
    """出具两张计算单的准确度对比。

    实测事件在同一事务内用一条 SELECT 读入，计算与落库随之完成：出具期间照常
    接收更正，与本结论同时提交的更正要么整体进入该语句快照、要么整体不进入，
    入选节目、误差和计数始终对应同一版实测。结论落库后不再随实测变化。
    """
    if body.run_a == body.run_b:
        raise HTTPException(422, "请选择两张不同的计算单。")
    with Session.begin() as db:
        first = runs.require(db, body.run_a)
        second = runs.require(db, body.run_b)
        for run in (first, second):
            if run.status != Stage.SUCCEEDED.value or run.result is None:
                raise HTTPException(409, "两张计算单都实算完成后才能对比。")
        events = db.scalars(select(Measurement).order_by(Measurement.created_at, Measurement.id)).all()
        outcome = evaluate(
            index_estimates(first.result["rows"]), index_estimates(second.result["rows"]),
            current_actuals(events), first.finished_at, second.finished_at,
        )
        payload = {
            "runs": {
                "a": {"id": first.id, "label": first.label, "finished_at": utc(first.finished_at)},
                "b": {"id": second.id, "label": second.label, "finished_at": utc(second.finished_at)},
            },
            "source": {
                "measurement_events": len(events),
                "latest_measurement_at": utc(events[-1].created_at) if events else None,
            },
            **outcome,
            "late_actual": [
                {"sample_id": row["sample_id"], "first_actual_at": utc(row["first_actual_at"])}
                for row in outcome["late_actual"]
            ],
        }
        comparison = Comparison(run_a=first.id, run_b=second.id, payload=payload, actor=actor)
        db.add(comparison)
        db.flush()
        record(db, actor, "comparison_issued", comparison.id)
        return comparison_view(comparison)


def list_comparisons():
    with Session() as db:
        rows = db.scalars(select(Comparison).order_by(Comparison.created_at.desc(), Comparison.id.desc())).all()
        return [comparison_summary_view(row) for row in rows]


def details(comparison_id):
    with Session() as db:
        comparison = db.get(Comparison, comparison_id)
        if comparison is None:
            raise HTTPException(404, "对比结论不存在。")
        return comparison_view(comparison)
