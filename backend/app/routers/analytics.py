from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import (
    AuditEvent,
    DuplicateMatch,
    ProcessingJob,
    Product,
    UsageMetric,
    User,
)
from app.security import get_current_user


router = APIRouter(prefix="/api", tags=["analytics"])


@router.get("/analytics/summary")
def get_analytics_summary(
    days: Optional[int] = Query(default=30, ge=1, le=3650),
    status_filter: Optional[str] = Query(default=None),
    exclude_demo_seeded: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    cutoff = datetime.now(timezone.utc) - timedelta(days=days) if days else None

    prod_q = db.query(Product).filter(Product.created_at >= cutoff) if cutoff else db.query(Product)
    if exclude_demo_seeded:
        prod_q = prod_q.filter(Product.is_demo_seeded.is_(False))
    if status_filter and status_filter != "all":
        prod_q = prod_q.filter(Product.status == status_filter)

    products = prod_q.all()
    total_products = len(products)
    seeded_count = sum(1 for p in products if p.is_demo_seeded)
    awaiting_review = sum(1 for p in products if p.status in ("needs_review", "ready_for_submission"))
    submitted_count = sum(1 for p in products if p.status == "submitted")
    failed_products = sum(1 for p in products if p.status == "failed")
    processed_count = sum(
        1
        for p in products
        if p.status in ("needs_review", "ready_for_submission", "submitting", "submitted")
    )

    dup_prevented = (
        db.query(DuplicateMatch)
        .filter(DuplicateMatch.classification.in_(["exact_duplicate", "potential_duplicate"]))
        .count()
    )

    jobs_q = db.query(ProcessingJob)
    if cutoff:
        jobs_q = jobs_q.filter(ProcessingJob.created_at >= cutoff)
    jobs = jobs_q.order_by(ProcessingJob.id.desc()).all()
    completed_jobs = [j for j in jobs if j.status == "completed" and j.total_duration_ms > 0]
    failed_jobs = [j for j in jobs if j.status == "failed"]

    avg_processing_ms = (
        int(sum(j.total_duration_ms for j in completed_jobs) / len(completed_jobs))
        if completed_jobs
        else 0
    )
    failure_rate_pct = round((len(failed_jobs) / len(jobs)) * 100.0, 1) if jobs else 0.0

    usage_q = db.query(UsageMetric)
    if cutoff:
        usage_q = usage_q.filter(UsageMetric.created_at >= cutoff)
    usage_rows = usage_q.all()

    ai_rows = [u for u in usage_rows if u.operation_type in ("content_generation", "identification_vision")]
    img_rows = [u for u in usage_rows if u.operation_type == "image_processing"]
    total_est_cost_usd = round(sum(u.estimated_cost_usd for u in usage_rows), 5)
    total_prompt_tokens = sum(u.prompt_tokens for u in usage_rows)
    total_completion_tokens = sum(u.completion_tokens for u in usage_rows)
    total_retries = sum(u.retry_count for u in usage_rows)
    cache_hits = sum(1 for u in usage_rows if u.cache_hit)
    cache_hit_rate_pct = round((cache_hits / len(usage_rows)) * 100.0, 1) if usage_rows else 0.0
    avg_image_ms = int(sum(u.duration_ms for u in img_rows) / len(img_rows)) if img_rows else 0

    # Time saved grounded strictly in configurable manual baseline minus actual average automated pipeline time + 2m review estimate
    baseline_min = settings.manual_listing_minutes_baseline
    automated_plus_review_min = round((avg_processing_ms / 60000.0) + 2.0, 2)
    net_saved_per_product_min = max(0.0, round(baseline_min - automated_plus_review_min, 2))
    estimated_minutes_saved = round(processed_count * net_saved_per_product_min, 1)

    status_breakdown: dict[str, int] = {}
    for p in products:
        status_breakdown[p.status] = status_breakdown.get(p.status, 0) + 1

    recent_failures = [
        {
            "job_id": j.id,
            "product_id": j.product_id,
            "step": j.current_step,
            "error_message": j.error_message,
            "created_at": j.created_at.isoformat() if j.created_at else None,
        }
        for j in failed_jobs[:8]
    ]

    recent_events = (
        db.query(AuditEvent)
        .order_by(AuditEvent.id.desc())
        .limit(12)
        .all()
    )

    return {
        "demo_mode": settings.demo_mode,
        "filters_applied": {
            "days": days,
            "status_filter": status_filter or "all",
            "exclude_demo_seeded": exclude_demo_seeded,
        },
        "kpis": {
            "total_products": total_products,
            "seeded_demo_products": seeded_count,
            "products_processed": processed_count,
            "awaiting_review": awaiting_review,
            "products_submitted": submitted_count,
            "processing_failures": failed_products,
            "duplicates_flagged": dup_prevented,
            "avg_processing_ms": avg_processing_ms,
            "avg_image_processing_ms": avg_image_ms,
            "failure_rate_pct": failure_rate_pct,
            "ai_requests_count": len(ai_rows),
            "prompt_tokens": total_prompt_tokens,
            "completion_tokens": total_completion_tokens,
            "estimated_ai_cost_usd": total_est_cost_usd,
            "cost_is_estimated": True,
            "cache_hit_rate_pct": cache_hit_rate_pct,
            "retry_count": total_retries,
            "manual_baseline_minutes": baseline_min,
            "estimated_review_minutes_per_item": 2.0,
            "estimated_minutes_saved_total": estimated_minutes_saved,
        },
        "status_breakdown": status_breakdown,
        "recent_failures": recent_failures,
        "recent_activity": [
            {
                "id": e.id,
                "actor_email": e.actor_email,
                "actor_role": e.actor_role,
                "action": e.action,
                "entity_type": e.entity_type,
                "entity_id": e.entity_id,
                "summary": e.summary,
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
            for e in recent_events
        ],
    }


@router.get("/audit-logs")
def list_audit_logs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
    action_filter: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(AuditEvent)
    if action_filter and action_filter != "all":
        q = q.filter(AuditEvent.action.ilike(f"%{action_filter.strip()}%"))

    total = q.count()
    rows = (
        q.order_by(AuditEvent.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "items": [
            {
                "id": e.id,
                "actor_email": e.actor_email,
                "actor_role": e.actor_role,
                "action": e.action,
                "entity_type": e.entity_type,
                "entity_id": e.entity_id,
                "summary": e.summary,
                "details": e.details_json or {},
                "ip_address": e.ip_address,
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
            for e in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }
