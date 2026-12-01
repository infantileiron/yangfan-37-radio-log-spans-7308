from fastapi import HTTPException
from sqlalchemy import select

from src.business.compare import current_actuals
from src.business.profile import PROFILE
from src.config.settings import Session
from src.models.measurement import Measurement
from src.schemas.resources import measurement_state_view, measurement_view
from src.services.audit import record

USABLE = next(field for field in PROFILE["columns"] if field["key"] == "usable")


def events_of(db, sample_id):
    return db.scalars(
        select(Measurement).where(Measurement.sample_id == sample_id)
        .order_by(Measurement.created_at, Measurement.id)
    ).all()


def record_measurement(body, actor):
    """登记实测；已有有效实测时本次为更正，撤回后重新登记视为新的首份。"""
    if not USABLE["min"] <= body.value <= USABLE["max"]:
        raise HTTPException(422, f"「{USABLE['label']}」超出允许范围。")
    with Session.begin() as db:
        history = events_of(db, body.sample_id)
        latest = history[-1] if history else None
        kind = "correction" if latest is not None and latest.value is not None else "initial"
        event = Measurement(sample_id=body.sample_id, value=body.value, kind=kind, note=body.note, actor=actor)
        db.add(event)
        db.flush()
        record(db, actor, "measurement_corrected" if kind == "correction" else "measurement_recorded", body.sample_id)
        return measurement_view(event)


def withdraw(sample_id, body, actor):
    with Session.begin() as db:
        history = events_of(db, sample_id)
        latest = history[-1] if history else None
        if latest is None or latest.value is None:
            raise HTTPException(409, "该节目当前没有可撤回的实测记录。")
        event = Measurement(sample_id=sample_id, value=None, kind="withdrawal", note=body.note, actor=actor)
        db.add(event)
        db.flush()
        record(db, actor, "measurement_withdrawn", sample_id)
        return measurement_view(event)


def list_current():
    with Session() as db:
        events = db.scalars(select(Measurement).order_by(Measurement.created_at, Measurement.id)).all()
    actuals = current_actuals(events)
    return [measurement_state_view(sample_id, state) for sample_id, state in sorted(actuals.items())]


def history(sample_id):
    with Session() as db:
        events = events_of(db, sample_id)
    if not events:
        raise HTTPException(404, "该节目还没有实测记录。")
    actuals = current_actuals(events)
    current = actuals.get(sample_id)
    return {
        "sample_id": sample_id,
        "current": measurement_state_view(sample_id, current) if current else None,
        "history": [measurement_view(event) for event in events],
    }
