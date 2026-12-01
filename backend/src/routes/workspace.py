from fastapi import APIRouter, Depends

from src.business.profile import PROFILE
from src.controllers import workspace
from src.routes.dependencies import analyst, current_account, reviewer
from src.schemas.requests import ComparisonRequest, Import, MeasurementRequest, ReviewRequest, RunRequest, WithdrawRequest
from src.services import audit, comparisons, datasets, exports, measurements, reviews, runs

router = APIRouter(dependencies=[Depends(current_account)])


@router.get("/profile")
def profile():
    return PROFILE


@router.get("/datasets")
def list_datasets():
    return datasets.list_datasets()


@router.post("/datasets")
def import_dataset(body: Import, account=Depends(analyst)):
    return datasets.ingest(body.name, body.csv, account.email)


router.add_api_route("/datasets/{dataset_id}", workspace.dataset_details, methods=["GET"])
router.add_api_route("/datasets/{dataset_id}/csv", workspace.dataset_csv, methods=["GET"])


@router.get("/runs")
def list_runs():
    return runs.list_runs()


@router.post("/runs", status_code=202)
def queue_run(body: RunRequest, account=Depends(analyst)):
    return runs.submit(body, account.email)


router.add_api_route("/runs/{run_id}", workspace.run_details, methods=["GET"])
router.add_api_route("/runs/{run_id}/csv", exports.download, methods=["GET"])
router.add_api_route("/runs/{run_id}/handoff.csv", exports.signed_download, methods=["GET"])


@router.post("/runs/{run_id}/review", status_code=201)
def review_run(run_id: str, body: ReviewRequest, account=Depends(reviewer)):
    return reviews.sign(run_id, body, account.email)


router.add_api_route("/reviews", reviews.list_reviews, methods=["GET"])
router.add_api_route("/audit", audit.recent, methods=["GET"])


@router.post("/measurements", status_code=201)
def record_measurement(body: MeasurementRequest, account=Depends(analyst)):
    return measurements.record_measurement(body, account.email)


@router.post("/measurements/{sample_id}/withdraw", status_code=201)
def withdraw_measurement(sample_id: str, body: WithdrawRequest, account=Depends(analyst)):
    return measurements.withdraw(sample_id, body, account.email)


@router.get("/measurements")
def list_measurements():
    return measurements.list_current()


@router.get("/measurements/{sample_id}")
def measurement_history(sample_id: str):
    return measurements.history(sample_id)


@router.post("/comparisons", status_code=201)
def issue_comparison(body: ComparisonRequest, account=Depends(analyst)):
    return comparisons.issue(body, account.email)


@router.get("/comparisons")
def list_comparisons():
    return comparisons.list_comparisons()


@router.get("/comparisons/{comparison_id}")
def comparison_details(comparison_id: str):
    return comparisons.details(comparison_id)
