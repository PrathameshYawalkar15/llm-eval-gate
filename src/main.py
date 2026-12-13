import json
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from sqlalchemy.orm import Session

from src.auth import verify_api_key
from src.db import EvalRun, get_db, init_db
from src.guardrails import run_all_guardrails
from src.logging_config import setup_logging
from src.schemas import EvaluateRequest, EvaluateResponse, GuardrailCheckResult

logger = setup_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    logger.info("service_started", extra={"extra_data": {"event": "startup"}})
    yield


app = FastAPI(
    title="LLM Guard API",
    description="Automated guardrail and evaluation release-gate microservice for LLM outputs.",
    version="0.2.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    duration_ms = round((time.perf_counter() - start) * 1000, 2)
    logger.info(
        "http_request",
        extra={
            "extra_data": {
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            }
        },
    )
    return response


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.post(
    "/evaluate",
    response_model=EvaluateResponse,
    dependencies=[Depends(verify_api_key)],
)
def evaluate_llm_output(
    request: EvaluateRequest,
    db: Session = Depends(get_db),
) -> EvaluateResponse:
    overall_passed, checks = run_all_guardrails(request)

    db_run = EvalRun(
        model_name=request.model_name,
        overall_passed=overall_passed,
        checks_json=json.dumps([c.model_dump() for c in checks]),
    )
    db.add(db_run)
    db.commit()
    db.refresh(db_run)

    failed_check_names = [c.check_name for c in checks if not c.passed]
    logger.info(
        "evaluation_completed",
        extra={
            "extra_data": {
                "run_id": db_run.id,
                "model_name": db_run.model_name,
                "overall_passed": db_run.overall_passed,
                "failed_checks": failed_check_names,
            }
        },
    )

    return EvaluateResponse(
        run_id=db_run.id,
        model_name=db_run.model_name,
        overall_passed=db_run.overall_passed,
        checks=checks,
    )


@app.get(
    "/runs",
    response_model=list[EvaluateResponse],
    dependencies=[Depends(verify_api_key)],
)
def list_eval_runs(
    limit: int = 20,
    db: Session = Depends(get_db),
) -> list[EvaluateResponse]:
    runs = db.query(EvalRun).order_by(EvalRun.id.desc()).limit(limit).all()
    return [
        EvaluateResponse(
            run_id=run.id,
            model_name=run.model_name,
            overall_passed=run.overall_passed,
            checks=[GuardrailCheckResult(**c) for c in json.loads(run.checks_json)],
        )
        for run in runs
    ]


@app.get(
    "/runs/{run_id}",
    response_model=EvaluateResponse,
    dependencies=[Depends(verify_api_key)],
)
def get_eval_run(
    run_id: int,
    db: Session = Depends(get_db),
) -> EvaluateResponse:
    run = db.query(EvalRun).filter(EvalRun.id == run_id).first()
    if not run:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")

    return EvaluateResponse(
        run_id=run.id,
        model_name=run.model_name,
        overall_passed=run.overall_passed,
        checks=[GuardrailCheckResult(**c) for c in json.loads(run.checks_json)],
    )