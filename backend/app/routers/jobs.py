from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models import ProcessingJob, Product, User
from app.routers.products import _load_full_product, serialize_product_detail
from app.security import get_current_user, record_audit_event
from app.services.job_runner import PIPELINE_STEPS, enqueue_processing_job
from app.state_machine import ProductState, validate_transition


router = APIRouter(prefix="/api", tags=["jobs"])


@router.get("/jobs")
def list_jobs(
    status_filter: Optional[str] = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(ProcessingJob).options(
        joinedload(ProcessingJob.product),
        joinedload(ProcessingJob.attempts),
    )
    if status_filter and status_filter != "all":
        q = q.filter(ProcessingJob.status == status_filter)
    jobs = q.order_by(ProcessingJob.id.desc()).limit(limit).all()

    return {
        "items": [
            {
                "id": j.id,
                "product_id": j.product_id,
                "product_sku": j.product.sku if j.product else f"#{j.product_id}",
                "product_status": j.product.status if j.product else "unknown",
                "status": j.status,
                "current_step": j.current_step,
                "progress_pct": j.progress_pct,
                "steps_completed": j.steps_completed or [],
                "total_duration_ms": j.total_duration_ms,
                "error_message": j.error_message,
                "started_at": j.started_at.isoformat() if j.started_at else None,
                "completed_at": j.completed_at.isoformat() if j.completed_at else None,
                "created_at": j.created_at.isoformat() if j.created_at else None,
                "attempts": [
                    {
                        "id": a.id,
                        "step_name": a.step_name,
                        "attempt_number": a.attempt_number,
                        "status": a.status,
                        "provider_used": a.provider_used,
                        "duration_ms": a.duration_ms,
                        "error_detail": a.error_detail,
                    }
                    for a in j.attempts
                ],
            }
            for j in jobs
        ]
    }


@router.post("/products/{product_id}/process")
def trigger_product_processing(
    product_id: int,
    request: Request,
    run_async: bool = Query(default=True),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    prod = _load_full_product(db, product_id)
    if not prod.original_images:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Upload at least one product photograph before running the processing pipeline.",
        )
    if prod.price <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Enter a valid positive retail price (> $0.00) before starting automation.",
        )

    job = enqueue_processing_job(db, prod, run_async=run_async)
    record_audit_event(
        db,
        user=current_user,
        action="job.started",
        entity_type="processing_job",
        entity_id=job.id,
        summary=f"Started automation pipeline Job #{job.id} for SKU '{prod.sku}'",
        details={"product_id": prod.id, "run_async": run_async},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {
        "job_id": job.id,
        "status": job.status,
        "product": serialize_product_detail(_load_full_product(db, prod.id)),
    }


@router.post("/jobs/{job_id}/retry")
def retry_failed_job(
    job_id: int,
    request: Request,
    step_name: Optional[str] = Query(default=None),
    run_async: bool = Query(default=True),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    old_job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
    if not old_job:
        raise HTTPException(status_code=404, detail="Job not found.")
    if old_job.status in ("running", "queued"):
        raise HTTPException(status_code=409, detail="Job is already running.")

    prod = _load_full_product(db, old_job.product_id)
    only_steps = None
    if step_name:
        if step_name not in PIPELINE_STEPS:
            raise HTTPException(status_code=400, detail=f"Unknown pipeline step '{step_name}'.")
        only_steps = [step_name]

    new_job = enqueue_processing_job(
        db,
        prod,
        run_async=run_async,
        only_steps=only_steps,
        preserve_completed_from_job=None if only_steps else old_job,
    )
    record_audit_event(
        db,
        user=current_user,
        action="job.retried",
        entity_type="processing_job",
        entity_id=new_job.id,
        summary=f"Retried pipeline from Job #{old_job.id} -> Job #{new_job.id} (preserved steps: {old_job.steps_completed})",
        details={"old_job_id": old_job.id, "step_name": step_name},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {"job_id": new_job.id, "status": new_job.status, "preserved_steps": new_job.steps_completed}


@router.post("/jobs/{job_id}/cancel")
def cancel_job(
    job_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    job.cancel_requested = True
    if job.status == "queued":
        job.status = "cancelled"
        prod = db.query(Product).filter(Product.id == job.product_id).first()
        if prod:
            validate_transition(prod.status, ProductState.CANCELLED)
            prod.status = ProductState.CANCELLED.value

    record_audit_event(
        db,
        user=current_user,
        action="job.cancel_requested",
        entity_type="processing_job",
        entity_id=job.id,
        summary=f"Requested cancellation of Job #{job.id}",
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {"job_id": job.id, "status": job.status, "cancel_requested": job.cancel_requested}
