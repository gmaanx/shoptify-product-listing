from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models import ShopifySubmission, User
from app.routers.products import _load_full_product, compute_readiness_checklist, serialize_product_detail
from app.schemas import ShopifySubmitRequest
from app.security import get_current_user, record_audit_event, require_roles
from app.services.duplicate_detector import run_duplicate_detection
from app.services.shopify_adapter import (
    query_shopify_catalog_candidates,
    submit_product_to_shopify,
    test_shopify_connection,
)
from app.state_machine import ProductState, validate_transition


router = APIRouter(prefix="/api", tags=["shopify"])


@router.get("/shopify/status")
def get_shopify_status(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    conn = test_shopify_connection(db)
    recent_subs = (
        db.query(ShopifySubmission)
        .options(joinedload(ShopifySubmission.product))
        .order_by(ShopifySubmission.id.desc())
        .limit(20)
        .all()
    )
    return {
        "connection": conn,
        "submissions": [
            {
                "id": s.id,
                "product_id": s.product_id,
                "sku": s.product.sku if s.product else "",
                "mode": s.mode,
                "target_status": s.target_status,
                "submission_state": s.submission_state,
                "shopify_product_gid": s.shopify_product_gid,
                "admin_url": s.admin_url,
                "storefront_url": s.storefront_url,
                "media_uploaded": s.media_uploaded,
                "inventory_assigned": s.inventory_assigned,
                "retry_count": s.retry_count,
                "last_error": s.last_error,
                "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None,
            }
            for s in recent_subs
        ],
    }


@router.post("/shopify/test-connection")
def trigger_connection_test(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        res = test_shopify_connection(db)
        record_audit_event(
            db,
            user=current_user,
            action="shopify.connection_tested",
            entity_type="integration",
            entity_id="shopify",
            summary=f"Tested Shopify connectivity ({res.get('mode')})",
            details={"connected": res.get("connected"), "mode": res.get("mode")},
            ip_address=request.client.host if request.client else None,
        )
        db.commit()
        return res
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.get("/shopify/catalog")
def lookup_shopify_catalog(
    sku: Optional[str] = Query(default=None),
    barcode: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items = query_shopify_catalog_candidates(db, sku=sku, barcode=barcode, title_query=q)
    return {"items": items, "count": len(items)}


@router.post("/products/{product_id}/submit-shopify")
def submit_product_endpoint(
    product_id: int,
    payload: ShopifySubmitRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin", "reviewer"])),
):
    prod = _load_full_product(db, product_id)

    if payload.publish_live and not payload.confirm_live_publish:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit confirmation (confirm_live_publish=true) is required to publish ACTIVE instead of DRAFT.",
        )

    if not prod.is_approved:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Explicit human reviewer approval is required before submitting to Shopify.",
        )

    # Mandatory pre-submission duplicate recheck
    dup_recheck = run_duplicate_detection(db, prod)
    db.refresh(prod)
    prod = _load_full_product(db, product_id)

    readiness = compute_readiness_checklist(prod)
    if not readiness["can_submit"]:
        failed = [c["label"] for c in readiness["checks"] if c["blocking"] and not c["passed"]]
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Pre-submission validation blocked Shopify sync: {'; '.join(failed)}",
        )

    validate_transition(prod.status, ProductState.SUBMITTING)
    prod.status = ProductState.SUBMITTING.value
    db.commit()

    try:
        sub = submit_product_to_shopify(
            db,
            prod,
            approved_by_user_id=current_user.id,
            publish_live=payload.publish_live,
            simulate_partial_failure=payload.simulate_partial_failure,
        )
        validate_transition(prod.status, ProductState.SUBMITTED)
        prod.status = ProductState.SUBMITTED.value
        record_audit_event(
            db,
            user=current_user,
            action="shopify.submitted",
            entity_type="product",
            entity_id=prod.id,
            summary=f"Submitted SKU '{prod.sku}' to Shopify ({sub.mode.upper()} / {sub.target_status}) -> {sub.shopify_product_gid}",
            details={
                "mode": sub.mode,
                "target_status": sub.target_status,
                "shopify_product_gid": sub.shopify_product_gid,
                "duplicate_recheck": dup_recheck,
            },
            ip_address=request.client.host if request.client else None,
        )
        db.commit()
        return serialize_product_detail(_load_full_product(db, prod.id))
    except Exception as exc:
        validate_transition(prod.status, ProductState.FAILED)
        prod.status = ProductState.FAILED.value
        record_audit_event(
            db,
            user=current_user,
            action="shopify.submission_failed",
            entity_type="product",
            entity_id=prod.id,
            summary=f"Shopify submission failed for SKU '{prod.sku}': {str(exc)[:140]}",
            details={"error": str(exc)[:400]},
            ip_address=request.client.host if request.client else None,
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
