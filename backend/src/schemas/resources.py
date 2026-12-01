from datetime import datetime, timezone


def utc(value: datetime | None):
    return value.replace(tzinfo=timezone.utc).isoformat() if value else None


def dataset_view(dataset, include_rows=False):
    item = {
        "id": dataset.id, "name": dataset.name, "count": len(dataset.rows),
        "checksum": dataset.checksum, "author": dataset.author, "created_at": utc(dataset.created_at),
    }
    if include_rows:
        item["rows"] = dataset.rows
    return item


def run_view(run, include_result=False):
    item = {
        "id": run.id, "dataset_id": run.dataset_id, "label": run.label, "parameter": run.parameter,
        "status": run.status, "error": run.error, "actor": run.actor,
        "created_at": utc(run.created_at), "started_at": utc(run.started_at),
        "finished_at": utc(run.finished_at),
    }
    if include_result:
        item["result"] = run.result
    return item


def review_view(review):
    return {
        "id": review.id, "run_id": review.run_id, "decision": review.decision,
        "samples": review.samples, "note": review.note, "reviewer": review.reviewer,
        "created_at": utc(review.created_at),
    }


def audit_view(event):
    return {"actor": event.actor, "action": event.action, "subject": event.subject, "created_at": utc(event.created_at)}


def measurement_view(event):
    return {
        "id": event.id, "sample_id": event.sample_id, "value": event.value, "kind": event.kind,
        "note": event.note, "actor": event.actor, "created_at": utc(event.created_at),
    }


def measurement_state_view(sample_id, state):
    return {
        "sample_id": sample_id, "value": state["value"],
        "first_at": utc(state["first_at"]), "updated_at": utc(state["updated_at"]),
    }


def comparison_summary_view(comparison):
    payload = comparison.payload
    return {
        "id": comparison.id, "run_a": comparison.run_a, "run_b": comparison.run_b,
        "label_a": payload["runs"]["a"]["label"], "label_b": payload["runs"]["b"]["label"],
        "mae": payload["mae"], "leader": payload["leader"], "counts": payload["counts"],
        "actor": comparison.actor, "created_at": utc(comparison.created_at),
    }


def comparison_view(comparison):
    return {**comparison_summary_view(comparison), "payload": comparison.payload}
