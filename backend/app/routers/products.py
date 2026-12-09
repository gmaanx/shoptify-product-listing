from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.database import get_db
from app.models import (
    DuplicateMatch,
    GeneratedContent,
    IdentificationCandidate,
    OriginalImage,
    ProcessedImage,
    Product,
    ProductVariant,
    User,
)
from app.schemas import (
    CandidateSelectRequest,
    ContentUpdateRequest,
    DuplicateResolveRequest,
    FieldRegenerateRequest,
    ImageReorderRequest,
    ImageReprocessRequest,
    ProductApprovalRequest,
    ProductCreateRequest,
    ProductUpdateRequest,
    normalize_sku,
)
from app.security import (
    get_current_user,
    record_audit_event,
    require_roles,
    sanitize_filename,
    sanitize_html,
)
from app.seed import SAMPLE_FIXTURES, ensure_sample_files
from app.services.ai_content import generate_product_listing_content, regenerate_single_field
from app.services.duplicate_detector import run_duplicate_detection
from app.services.image_pipeline import (
    ImageValidationError,
    create_thumbnail,
    inspect_and_validate_upload,
    process_product_photograph,
)
from app.state_machine import ProductState, validate_transition


router = APIRouter(prefix="/api", tags=["products"])


def compute_readiness_checklist(product: Product) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []

    has_images = len(product.original_images) > 0
    checks.append(
        {
            "key": "images_uploaded",
            "label": "At least one product photograph uploaded",
            "passed": has_images,
            "blocking": True,
        }
    )

    all_processed = has_images and all(
        im.processed_image is not None and im.processed_image.width == 2048 and im.processed_image.height == 2048
        for im in product.original_images
    )
    checks.append(
        {
            "key": "images_processed_2048",
            "label": "All photographs processed to 2048×2048 RGB(255,255,255) studio standard",
            "passed": all_processed,
            "blocking": True,
        }
    )

    valid_sku_price = bool(product.sku.strip()) and product.price > 0.0 and product.inventory_quantity >= 0
    checks.append(
        {
            "key": "commercial_fields",
            "label": "Valid SKU, positive retail price (> $0.00), and non-negative inventory quantity",
            "passed": valid_sku_price,
            "blocking": True,
        }
    )

    gc = product.generated_content
    has_content = bool(
        gc and gc.title.strip() and gc.short_description.strip() and gc.full_description_html.strip() and gc.vendor.strip()
    )
    checks.append(
        {
            "key": "listing_content_complete",
            "label": "Title, vendor, and structured descriptions populated",
            "passed": has_content,
            "blocking": True,
        }
    )

    unresolved_blocking_dups = [
        m
        for m in product.duplicate_matches
        if m.resolution_status == "blocked"
        or (m.resolution_status == "unresolved" and m.classification in ("exact_duplicate", "potential_duplicate"))
    ]
    checks.append(
        {
            "key": "duplicates_cleared",
            "label": "No unresolved exact or potential duplicate conflicts",
            "passed": len(unresolved_blocking_dups) == 0,
            "blocking": True,
        }
    )

    cand_confirmed = any(c.is_selected and c.confirmed_by_employee for c in product.candidates)
    checks.append(
        {
            "key": "identification_confirmed",
            "label": "Selected product identification candidate confirmed by staff",
            "passed": cand_confirmed,
            "blocking": False,
        }
    )

    low_conf_imgs = [im for im in product.original_images if im.processed_image and im.processed_image.needs_review]
    checks.append(
        {
            "key": "image_quality_clear",
            "label": "Image segmentation quality warnings reviewed",
            "passed": len(low_conf_imgs) == 0 or product.is_approved,
            "blocking": False,
        }
    )

    checks.append(
        {
            "key": "human_approved",
            "label": "Explicit human reviewer approval recorded",
            "passed": bool(product.is_approved),
            "blocking": True,
        }
    )

    can_approve = all(c["passed"] for c in checks if c["blocking"] and c["key"] != "human_approved")
    can_submit = all(c["passed"] for c in checks if c["blocking"])
    return {
        "can_approve": can_approve,
        "can_submit": can_submit,
        "checks": checks,
    }


def serialize_product_detail(product: Product) -> Dict[str, Any]:
    images_out = []
    for orig in sorted(product.original_images, key=lambda x: x.sort_order):
        proc = orig.processed_image
        images_out.append(
            {
                "id": orig.id,
                "original_filename": orig.original_filename,
                "original_url": f"/media/{orig.storage_rel_path}",
                "thumbnail_url": f"/media/{orig.thumbnail_rel_path}" if orig.thumbnail_rel_path else f"/media/{orig.storage_rel_path}",
                "mime_type": orig.mime_type,
                "file_size_bytes": orig.file_size_bytes,
                "width": orig.width,
                "height": orig.height,
                "exif_orientation": orig.exif_orientation,
                "sha256_hash": orig.sha256_hash,
                "phash": orig.phash,
                "sort_order": orig.sort_order,
                "is_primary": orig.is_primary,
                "processed": (
                    {
                        "id": proc.id,
                        "url": f"/media/{proc.storage_rel_path}?v={int(proc.created_at.timestamp()) if proc.created_at else 1}",
                        "download_url": f"/api/products/{product.id}/images/{orig.id}/download-processed",
                        "mask_url": f"/media/{proc.mask_rel_path}?v={int(proc.created_at.timestamp()) if proc.created_at else 1}"
                        if proc.mask_rel_path
                        else None,
                        "width": proc.width,
                        "height": proc.height,
                        "file_size_bytes": proc.file_size_bytes,
                        "padding_ratio": proc.padding_ratio,
                        "segmentation_backend": proc.segmentation_backend,
                        "foreground_coverage": proc.foreground_coverage,
                        "confidence_score": proc.confidence_score,
                        "needs_review": proc.needs_review,
                        "is_manual_override": proc.is_manual_override,
                        "quality_warnings": proc.quality_warnings or [],
                        "bounding_box": proc.bounding_box or {},
                        "processing_ms": proc.processing_ms,
                    }
                    if proc
                    else None
                ),
            }
        )

    candidates_out = [
        {
            "id": c.id,
            "rank": c.rank,
            "stage_source": c.stage_source,
            "product_name": c.product_name,
            "brand": c.brand,
            "manufacturer": c.manufacturer,
            "product_line": c.product_line,
            "model_number": c.model_number,
            "barcode": c.barcode,
            "character_name": c.character_name,
            "franchise": c.franchise,
            "edition": c.edition,
            "variant_details": c.variant_details,
            "color": c.color,
            "scale": c.scale,
            "packaging_type": c.packaging_type,
            "visible_condition": c.visible_condition,
            "release_year": c.release_year,
            "confidence_score": c.confidence_score,
            "is_heuristic_confidence": c.is_heuristic_confidence,
            "is_demo_fixture": c.is_demo_fixture,
            "supporting_evidence": c.supporting_evidence or [],
            "source_references": c.source_references or [],
            "conflicting_info": c.conflicting_info or [],
            "missing_info": c.missing_info or [],
            "is_selected": c.is_selected,
            "confirmed_by_employee": c.confirmed_by_employee,
        }
        for c in product.candidates
    ]

    evidence_out = [
        {
            "id": ev.id,
            "fact_key": ev.fact_key,
            "fact_value": ev.fact_value,
            "provenance_type": ev.provenance_type,
            "source_name": ev.source_name,
            "source_url": ev.source_url,
            "needs_confirmation": ev.needs_confirmation,
        }
        for ev in product.evidence_items
    ]

    gc = product.generated_content
    content_out = (
        {
            "id": gc.id,
            "provider_used": gc.provider_used,
            "is_demo_fixture": gc.is_demo_fixture,
            "prompt_version_id": gc.prompt_version_id,
            "title": gc.title,
            "short_description": gc.short_description,
            "full_description_html": gc.full_description_html,
            "key_features": gc.key_features or [],
            "product_type": gc.product_type,
            "vendor": gc.vendor,
            "category": gc.category,
            "tags": gc.tags or [],
            "seo_title": gc.seo_title,
            "seo_description": gc.seo_description,
            "url_handle": gc.url_handle,
            "image_alt_text": gc.image_alt_text,
            "metafields": gc.metafields or {},
            "employee_edited_fields": gc.employee_edited_fields or [],
            "field_confirmations_needed": gc.field_confirmations_needed or [],
            "validation_warnings": gc.validation_warnings or [],
            "revision_count": len(gc.revision_history or []),
            "revision_history": (gc.revision_history or [])[-5:],
        }
        if gc
        else None
    )

    dups_out = [
        {
            "id": m.id,
            "matched_product_id": m.matched_product_id,
            "external_shopify_id": m.external_shopify_id,
            "source_type": m.source_type,
            "matched_title": m.matched_title,
            "matched_sku": m.matched_sku,
            "matched_barcode": m.matched_barcode,
            "classification": m.classification,
            "similarity_score": m.similarity_score,
            "reasons": m.reasons or [],
            "signals": m.signals or {},
            "resolution_status": m.resolution_status,
            "resolution_note": m.resolution_note,
        }
        for m in product.duplicate_matches
    ]

    latest_job = product.jobs[0] if product.jobs else None
    latest_sub = product.submissions[0] if product.submissions else None

    return {
        "id": product.id,
        "sku": product.sku,
        "normalized_sku": product.normalized_sku,
        "barcode": product.barcode,
        "price": product.price,
        "compare_at_price": product.compare_at_price,
        "inventory_quantity": product.inventory_quantity,
        "brand": product.brand,
        "condition": product.condition,
        "employee_notes": product.employee_notes,
        "status": product.status,
        "is_approved": product.is_approved,
        "approved_at": product.approved_at.isoformat() if product.approved_at else None,
        "duplicate_status": product.duplicate_status,
        "is_demo_seeded": product.is_demo_seeded,
        "created_at": product.created_at.isoformat() if product.created_at else None,
        "updated_at": product.updated_at.isoformat() if product.updated_at else None,
        "images": images_out,
        "candidates": candidates_out,
        "evidence": evidence_out,
        "generated_content": content_out,
        "duplicate_matches": dups_out,
        "readiness": compute_readiness_checklist(product),
        "latest_job": (
            {
                "id": latest_job.id,
                "status": latest_job.status,
                "current_step": latest_job.current_step,
                "progress_pct": latest_job.progress_pct,
                "steps_completed": latest_job.steps_completed or [],
                "total_duration_ms": latest_job.total_duration_ms,
                "error_message": latest_job.error_message,
            }
            if latest_job
            else None
        ),
        "latest_submission": (
            {
                "id": latest_sub.id,
                "mode": latest_sub.mode,
                "target_status": latest_sub.target_status,
                "submission_state": latest_sub.submission_state,
                "shopify_product_gid": latest_sub.shopify_product_gid,
                "admin_url": latest_sub.admin_url,
                "storefront_url": latest_sub.storefront_url,
                "media_uploaded": latest_sub.media_uploaded,
                "inventory_assigned": latest_sub.inventory_assigned,
                "retry_count": latest_sub.retry_count,
                "last_error": latest_sub.last_error,
                "response_summary": latest_sub.response_summary or {},
                "submitted_at": latest_sub.submitted_at.isoformat() if latest_sub.submitted_at else None,
            }
            if latest_sub
            else None
        ),
    }


def _load_full_product(db: Session, product_id: int) -> Product:
    db.expire_all()
    prod = (
        db.query(Product)
        .populate_existing()
        .options(
            joinedload(Product.original_images).joinedload(OriginalImage.processed_image),
            joinedload(Product.candidates),
            joinedload(Product.evidence_items),
            joinedload(Product.generated_content),
            joinedload(Product.duplicate_matches),
            joinedload(Product.jobs),
            joinedload(Product.submissions),
        )
        .filter(Product.id == product_id)
        .first()
    )
    if not prod:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Product #{product_id} not found.")
    return prod


@router.get("/samples")
def list_demo_samples(current_user: User = Depends(get_current_user)):
    return {"samples": ensure_sample_files(), "demo_mode": settings.demo_mode}


@router.get("/products")
def list_products(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_filter: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(Product).options(
        joinedload(Product.original_images).joinedload(OriginalImage.processed_image),
        joinedload(Product.generated_content),
        joinedload(Product.submissions),
    )
    if status_filter and status_filter != "all":
        q = q.filter(Product.status == status_filter)
    if search and search.strip():
        term = f"%{search.strip()}%"
        q = q.outerjoin(GeneratedContent).filter(
            or_(
                Product.sku.ilike(term),
                Product.barcode.ilike(term),
                Product.brand.ilike(term),
                GeneratedContent.title.ilike(term),
            )
        )

    total = q.count()
    items = (
        q.order_by(Product.updated_at.desc(), Product.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    rows = []
    for p in items:
        primary_img = next((im for im in p.original_images if im.is_primary), p.original_images[0] if p.original_images else None)
        thumb_url = None
        if primary_img:
            if primary_img.processed_image:
                thumb_url = f"/media/{primary_img.processed_image.storage_rel_path}"
            elif primary_img.thumbnail_rel_path:
                thumb_url = f"/media/{primary_img.thumbnail_rel_path}"
            else:
                thumb_url = f"/media/{primary_img.storage_rel_path}"
        rows.append(
            {
                "id": p.id,
                "sku": p.sku,
                "barcode": p.barcode,
                "title": p.generated_content.title if p.generated_content and p.generated_content.title else f"Draft — {p.sku}",
                "brand": p.brand or (p.generated_content.vendor if p.generated_content else ""),
                "price": p.price,
                "inventory_quantity": p.inventory_quantity,
                "condition": p.condition,
                "status": p.status,
                "is_approved": p.is_approved,
                "duplicate_status": p.duplicate_status,
                "is_demo_seeded": p.is_demo_seeded,
                "image_count": len(p.original_images),
                "thumbnail_url": thumb_url,
                "shopify_mode": p.submissions[0].mode if p.submissions else None,
                "shopify_state": p.submissions[0].submission_state if p.submissions else None,
                "updated_at": p.updated_at.isoformat() if p.updated_at else None,
            }
        )

    return {
        "items": rows,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }


@router.post("/products", status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not payload.is_draft and payload.price <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Retail price must be greater than $0.00 before processing.",
        )

    prod = Product(
        sku=payload.sku,
        normalized_sku=normalize_sku(payload.sku),
        barcode=payload.barcode,
        price=payload.price,
        compare_at_price=payload.compare_at_price,
        inventory_quantity=payload.inventory_quantity,
        brand=payload.brand,
        condition=payload.condition,
        employee_notes=payload.employee_notes,
        status=ProductState.DRAFT.value,
        created_by_id=current_user.id,
        is_demo_seeded=False,
    )
    db.add(prod)
    db.flush()
    db.add(
        ProductVariant(
            product_id=prod.id,
            sku=prod.sku,
            barcode=prod.barcode,
            price=prod.price,
            compare_at_price=prod.compare_at_price,
            inventory_quantity=prod.inventory_quantity,
            option1_name="Condition",
            option1_value=prod.condition,
        )
    )
    run_duplicate_detection(db, prod)
    record_audit_event(
        db,
        user=current_user,
        action="product.created",
        entity_type="product",
        entity_id=prod.id,
        summary=f"Created product intake draft SKU '{prod.sku}'",
        details={"sku": prod.sku, "price": prod.price, "duplicate_status": prod.duplicate_status},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return serialize_product_detail(_load_full_product(db, prod.id))


@router.get("/products/{product_id}")
def get_product(
    product_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return serialize_product_detail(_load_full_product(db, product_id))


@router.patch("/products/{product_id}")
def update_product(
    product_id: int,
    payload: ProductUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    prod = _load_full_product(db, product_id)
    changed = {}
    if payload.sku is not None and payload.sku != prod.sku:
        prod.sku = payload.sku
        prod.normalized_sku = normalize_sku(payload.sku)
        changed["sku"] = payload.sku
    if payload.price is not None and payload.price != prod.price:
        prod.price = payload.price
        changed["price"] = payload.price
    if payload.compare_at_price is not None:
        prod.compare_at_price = payload.compare_at_price
    if payload.inventory_quantity is not None and payload.inventory_quantity != prod.inventory_quantity:
        prod.inventory_quantity = payload.inventory_quantity
        changed["inventory_quantity"] = payload.inventory_quantity
    if payload.barcode is not None:
        prod.barcode = payload.barcode or None
        changed["barcode"] = prod.barcode
    if payload.brand is not None:
        prod.brand = payload.brand or None
        changed["brand"] = prod.brand
    if payload.condition is not None:
        prod.condition = payload.condition
        changed["condition"] = prod.condition
    if payload.employee_notes is not None:
        prod.employee_notes = payload.employee_notes
        changed["employee_notes"] = True

    if prod.variants:
        v0 = prod.variants[0]
        v0.sku = prod.sku
        v0.barcode = prod.barcode
        v0.price = prod.price
        v0.inventory_quantity = prod.inventory_quantity
        v0.option1_value = prod.condition

    if changed:
        if prod.is_approved and any(k in changed for k in ("sku", "price", "barcode")):
            prod.is_approved = False
            if prod.status == ProductState.READY_FOR_SUBMISSION.value:
                prod.status = ProductState.NEEDS_REVIEW.value
        run_duplicate_detection(db, prod)
        record_audit_event(
            db,
            user=current_user,
            action="product.updated",
            entity_type="product",
            entity_id=prod.id,
            summary=f"Updated intake/commercial attributes on SKU '{prod.sku}'",
            details=changed,
            ip_address=request.client.host if request.client else None,
        )
        db.commit()

    return serialize_product_detail(_load_full_product(db, prod.id))


def _store_product_image_bytes(
    db: Session,
    prod: Product,
    raw_bytes: bytes,
    original_filename: str,
    content_type: Optional[str],
    replace_image_id: Optional[int] = None,
) -> Dict[str, Any]:
    try:
        insp = inspect_and_validate_upload(raw_bytes, content_type)
    except ImageValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    # Duplicate image detection within the same product
    existing_same = next(
        (im for im in prod.original_images if im.sha256_hash == insp.sha256_hash and im.id != replace_image_id),
        None,
    )
    if existing_same:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Duplicate photograph rejected: '{original_filename}' is byte-identical to already uploaded image '{existing_same.original_filename}'.",
        )

    # Cross-catalog duplicate image warning check
    cross_dup = (
        db.query(OriginalImage)
        .filter(OriginalImage.sha256_hash == insp.sha256_hash, OriginalImage.product_id != prod.id)
        .first()
    )

    safe_name = sanitize_filename(original_filename)
    uid = uuid.uuid4().hex[:10]
    ext = ".png" if insp.mime_type == "image/png" else (".webp" if insp.mime_type == "image/webp" else ".jpg")
    stem = Path(safe_name).stem[:60]
    orig_rel = f"originals/prod_{prod.id}_{uid}_{stem}{ext}"
    thumb_rel = f"thumbnails/prod_{prod.id}_{uid}_{stem}.jpg"

    storage_root = settings.storage_path
    (storage_root / orig_rel).write_bytes(raw_bytes)
    create_thumbnail(storage_root / orig_rel, storage_root / thumb_rel)

    if replace_image_id is not None:
        target_img = next((im for im in prod.original_images if im.id == replace_image_id), None)
        if not target_img:
            raise HTTPException(status_code=404, detail="Target image to replace not found.")
        target_img.original_filename = original_filename[:250]
        target_img.safe_filename = safe_name
        target_img.storage_rel_path = orig_rel
        target_img.thumbnail_rel_path = thumb_rel
        target_img.mime_type = insp.mime_type
        target_img.file_size_bytes = len(raw_bytes)
        target_img.width = insp.width
        target_img.height = insp.height
        target_img.exif_orientation = insp.exif_orientation
        target_img.sha256_hash = insp.sha256_hash
        target_img.phash = insp.phash
        if target_img.processed_image:
            db.delete(target_img.processed_image)
        orig_row = target_img
    else:
        is_first = len(prod.original_images) == 0
        next_order = max([im.sort_order for im in prod.original_images], default=-1) + 1
        orig_row = OriginalImage(
            product_id=prod.id,
            original_filename=original_filename[:250],
            safe_filename=safe_name,
            storage_rel_path=orig_rel,
            thumbnail_rel_path=thumb_rel,
            mime_type=insp.mime_type,
            file_size_bytes=len(raw_bytes),
            width=insp.width,
            height=insp.height,
            exif_orientation=insp.exif_orientation,
            sha256_hash=insp.sha256_hash,
            phash=insp.phash,
            sort_order=next_order,
            is_primary=is_first,
        )
        db.add(orig_row)
        db.flush()
        if is_first:
            prod.primary_image_id = orig_row.id

    if prod.status == ProductState.DRAFT.value:
        validate_transition(prod.status, ProductState.UPLOADED)
        prod.status = ProductState.UPLOADED.value

    db.flush()
    return {
        "image_id": orig_row.id,
        "cross_catalog_duplicate_product_id": cross_dup.product_id if cross_dup else None,
    }


@router.post("/products/{product_id}/images")
async def upload_product_images(
    product_id: int,
    request: Request,
    files: List[UploadFile] = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    prod = _load_full_product(db, product_id)
    if not files:
        raise HTTPException(status_code=400, detail="No image files provided.")

    uploaded_warnings: List[str] = []
    for uf in files:
        raw = await uf.read()
        meta = _store_product_image_bytes(
            db,
            prod,
            raw_bytes=raw,
            original_filename=uf.filename or "clipboard_image.png",
            content_type=uf.content_type,
        )
        if meta["cross_catalog_duplicate_product_id"]:
            uploaded_warnings.append(
                f"'{uf.filename}' matches an existing photograph on Product #{meta['cross_catalog_duplicate_product_id']}."
            )

    run_duplicate_detection(db, prod)
    record_audit_event(
        db,
        user=current_user,
        action="product.images_uploaded",
        entity_type="product",
        entity_id=prod.id,
        summary=f"Uploaded {len(files)} source photograph(s) to SKU '{prod.sku}'",
        details={"count": len(files), "cross_catalog_warnings": uploaded_warnings},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    detail = serialize_product_detail(_load_full_product(db, prod.id))
    detail["upload_warnings"] = uploaded_warnings
    return detail


@router.post("/products/{product_id}/attach-sample/{sample_slug}")
def attach_sample_photograph(
    product_id: int,
    sample_slug: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ensure_sample_files()
    spec = next((s for s in SAMPLE_FIXTURES if s["slug"] == sample_slug), None)
    if not spec:
        raise HTTPException(status_code=404, detail=f"Sample fixture '{sample_slug}' not found.")
    prod = _load_full_product(db, product_id)
    sample_path = settings.storage_path / "samples" / spec["filename"]
    _store_product_image_bytes(
        db,
        prod,
        raw_bytes=sample_path.read_bytes(),
        original_filename=spec["filename"],
        content_type="image/png",
    )
    run_duplicate_detection(db, prod)
    db.commit()
    return serialize_product_detail(_load_full_product(db, prod.id))


@router.put("/products/{product_id}/images/reorder")
def reorder_images(
    product_id: int,
    payload: ImageReorderRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    prod = _load_full_product(db, product_id)
    img_map = {im.id: im for im in prod.original_images}
    for idx, img_id in enumerate(payload.ordered_image_ids):
        if img_id in img_map:
            img_map[img_id].sort_order = idx

    primary_id = payload.primary_image_id or (payload.ordered_image_ids[0] if payload.ordered_image_ids else None)
    if primary_id and primary_id in img_map:
        for im in prod.original_images:
            im.is_primary = im.id == primary_id
        prod.primary_image_id = primary_id

    db.commit()
    return serialize_product_detail(_load_full_product(db, prod.id))


@router.post("/products/{product_id}/images/{image_id}/replace")
async def replace_source_image(
    product_id: int,
    image_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    prod = _load_full_product(db, product_id)
    raw = await file.read()
    _store_product_image_bytes(
        db,
        prod,
        raw_bytes=raw,
        original_filename=file.filename or "replacement.png",
        content_type=file.content_type,
        replace_image_id=image_id,
    )
    prod.is_approved = False
    db.commit()
    return serialize_product_detail(_load_full_product(db, prod.id))


@router.post("/products/{product_id}/images/{image_id}/manual-processed")
async def upload_manual_processed_override(
    product_id: int,
    image_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Allows an employee to manually replace a difficult processed cutout while preserving the immutable original photo."""
    prod = _load_full_product(db, product_id)
    orig = next((im for im in prod.original_images if im.id == image_id), None)
    if not orig:
        raise HTTPException(status_code=404, detail="Original image not found.")
    raw = await file.read()
    try:
        insp = inspect_and_validate_upload(raw, file.content_type)
    except ImageValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    temp_rel = f"originals/manual_tmp_{prod.id}_{image_id}_{uuid.uuid4().hex[:8]}.png"
    temp_abs = settings.storage_path / temp_rel
    temp_abs.write_bytes(raw)
    try:
        res = process_product_photograph(
            source_path=temp_abs,
            output_filename=f"prod_{prod.id}_orig_{orig.id}_manual_2048.png",
            mask_filename=f"prod_{prod.id}_orig_{orig.id}_manual_mask.png",
            padding_ratio=0.04,
        )
    finally:
        if temp_abs.exists():
            temp_abs.unlink()

    proc = orig.processed_image or ProcessedImage(product_id=prod.id, original_image_id=orig.id)
    if not orig.processed_image:
        db.add(proc)
    proc.storage_rel_path = res.output_rel_path
    proc.mask_rel_path = res.mask_rel_path
    proc.width = res.width
    proc.height = res.height
    proc.file_size_bytes = res.file_size_bytes
    proc.padding_ratio = res.padding_ratio
    proc.segmentation_backend = "manual_employee_override"
    proc.confidence_score = 1.0
    proc.needs_review = False
    proc.is_manual_override = True
    proc.quality_warnings = []
    proc.processing_ms = res.processing_ms
    db.commit()
    return serialize_product_detail(_load_full_product(db, prod.id))


@router.post("/products/{product_id}/images/{image_id}/reprocess")
def reprocess_single_image(
    product_id: int,
    image_id: int,
    payload: ImageReprocessRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    prod = _load_full_product(db, product_id)
    orig = next((im for im in prod.original_images if im.id == image_id), None)
    if not orig:
        raise HTTPException(status_code=404, detail="Image not found.")

    src_abs = settings.storage_path / orig.storage_rel_path
    res = process_product_photograph(
        source_path=src_abs,
        output_filename=f"prod_{prod.id}_orig_{orig.id}_2048.png",
        mask_filename=f"prod_{prod.id}_orig_{orig.id}_mask.png",
        padding_ratio=payload.padding_ratio,
        provider_override=payload.provider,
    )
    proc = orig.processed_image or ProcessedImage(product_id=prod.id, original_image_id=orig.id)
    if not orig.processed_image:
        db.add(proc)
    proc.storage_rel_path = res.output_rel_path
    proc.mask_rel_path = res.mask_rel_path
    proc.width = res.width
    proc.height = res.height
    proc.file_size_bytes = res.file_size_bytes
    proc.padding_ratio = res.padding_ratio
    proc.segmentation_backend = res.segmentation_backend
    proc.foreground_coverage = res.foreground_coverage
    proc.confidence_score = res.confidence_score
    proc.needs_review = res.needs_review
    proc.is_manual_override = False
    proc.quality_warnings = res.quality_warnings
    proc.bounding_box = res.bounding_box
    proc.phash = res.phash
    proc.processing_ms = res.processing_ms
    proc.created_at = datetime.now(timezone.utc)

    record_audit_event(
        db,
        user=current_user,
        action="image.reprocessed",
        entity_type="product",
        entity_id=prod.id,
        summary=f"Reprocessed image #{orig.id} with padding={payload.padding_ratio:.2f}",
        details={"image_id": orig.id, "padding_ratio": payload.padding_ratio, "backend": res.segmentation_backend},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return serialize_product_detail(_load_full_product(db, prod.id))


@router.get("/products/{product_id}/images/{image_id}/download-processed")
def download_processed_image(
    product_id: int,
    image_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    prod = _load_full_product(db, product_id)
    orig = next((im for im in prod.original_images if im.id == image_id), None)
    if not orig or not orig.processed_image:
        raise HTTPException(status_code=404, detail="Processed image not found.")
    abs_path = settings.storage_path / orig.processed_image.storage_rel_path
    if not abs_path.exists():
        raise HTTPException(status_code=404, detail="Processed image file missing on disk.")
    dl_name = f"{prod.sku}_{orig.sort_order + 1}_2048x2048.png"
    return FileResponse(abs_path, media_type="image/png", filename=sanitize_filename(dl_name))


@router.delete("/products/{product_id}/images/{image_id}")
def delete_product_image(
    product_id: int,
    image_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    prod = _load_full_product(db, product_id)
    orig = next((im for im in prod.original_images if im.id == image_id), None)
    if not orig:
        raise HTTPException(status_code=404, detail="Image not found.")
    was_primary = orig.is_primary
    db.delete(orig)
    db.flush()

    remaining = [im for im in prod.original_images if im.id != image_id]
    for idx, im in enumerate(sorted(remaining, key=lambda x: x.sort_order)):
        im.sort_order = idx
        if was_primary and idx == 0:
            im.is_primary = True
            prod.primary_image_id = im.id
    if not remaining:
        prod.primary_image_id = None
    db.commit()
    return serialize_product_detail(_load_full_product(db, prod.id))


@router.post("/products/{product_id}/candidates/select")
def select_identification_candidate(
    product_id: int,
    payload: CandidateSelectRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    prod = _load_full_product(db, product_id)
    target = next((c for c in prod.candidates if c.id == payload.candidate_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Candidate not found.")

    for c in prod.candidates:
        c.is_selected = c.id == target.id
        if c.id == target.id and payload.confirm_facts:
            c.confirmed_by_employee = True

    if target.brand and not prod.brand:
        prod.brand = target.brand
    if target.barcode and not prod.barcode:
        prod.barcode = target.barcode

    # Refresh non-edited generated content fields from newly confirmed candidate
    generate_product_listing_content(db, prod, overwrite_employee_edits=False)
    run_duplicate_detection(db, prod)

    record_audit_event(
        db,
        user=current_user,
        action="product.candidate_confirmed",
        entity_type="product",
        entity_id=prod.id,
        summary=f"Selected & confirmed identification candidate '{target.product_name}'",
        details={"candidate_id": target.id, "confirmed": payload.confirm_facts},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return serialize_product_detail(_load_full_product(db, prod.id))


@router.patch("/products/{product_id}/content")
def update_generated_content_inline(
    product_id: int,
    payload: ContentUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    prod = _load_full_product(db, product_id)
    gc = prod.generated_content
    if not gc:
        gc = GeneratedContent(product_id=prod.id, provider_used="manual_employee", is_demo_fixture=False)
        db.add(gc)
        db.flush()

    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        return serialize_product_detail(prod)

    tracked_fields = [
        "title",
        "short_description",
        "full_description_html",
        "key_features",
        "product_type",
        "vendor",
        "category",
        "tags",
        "seo_title",
        "seo_description",
        "url_handle",
        "image_alt_text",
        "metafields",
    ]
    snapshot = {f: getattr(gc, f) for f in tracked_fields}
    edited_set = set(gc.employee_edited_fields or [])
    changed_names: List[str] = []

    for field_name, new_val in updates.items():
        if field_name == "full_description_html" and isinstance(new_val, str):
            new_val = sanitize_html(new_val)
        if getattr(gc, field_name) != new_val:
            setattr(gc, field_name, new_val)
            edited_set.add(field_name)
            changed_names.append(field_name)

    if changed_names:
        history = list(gc.revision_history or [])
        history.append(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "actor": current_user.email,
                "reason": f"employee_edit:{','.join(changed_names)}",
                "snapshot": snapshot,
            }
        )
        gc.revision_history = history[-20:]
        gc.employee_edited_fields = sorted(edited_set)
        # Clear confirmation flags for fields the employee explicitly edited
        gc.field_confirmations_needed = [
            item for item in (gc.field_confirmations_needed or []) if item.get("field") not in edited_set
        ]
        record_audit_event(
            db,
            user=current_user,
            action="product.content_edited",
            entity_type="product",
            entity_id=prod.id,
            summary=f"Edited listing fields ({', '.join(changed_names)}) on SKU '{prod.sku}'",
            details={"edited_fields": changed_names},
            ip_address=request.client.host if request.client else None,
        )
        db.commit()

    return serialize_product_detail(_load_full_product(db, prod.id))


@router.post("/products/{product_id}/content/undo")
def undo_last_content_revision(
    product_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    prod = _load_full_product(db, product_id)
    gc = prod.generated_content
    if not gc or not gc.revision_history:
        raise HTTPException(status_code=400, detail="No revision history available to undo.")

    history = list(gc.revision_history)
    last_entry = history.pop()
    if "snapshot" in last_entry:
        for k, v in last_entry["snapshot"].items():
            if hasattr(gc, k):
                setattr(gc, k, v)
    elif "field" in last_entry and "previous_value" in last_entry:
        setattr(gc, last_entry["field"], last_entry["previous_value"])

    gc.revision_history = history
    db.commit()
    return serialize_product_detail(_load_full_product(db, prod.id))


@router.post("/products/{product_id}/content/regenerate-field")
def regenerate_content_field_endpoint(
    product_id: int,
    payload: FieldRegenerateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    prod = _load_full_product(db, product_id)
    try:
        regenerate_single_field(
            db,
            prod,
            payload.field_name,
            overwrite_employee_edit=payload.overwrite_employee_edit,
            template_id=payload.template_id,
        )
    except PermissionError as pe:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(pe)) from pe
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve)) from ve

    record_audit_event(
        db,
        user=current_user,
        action="product.field_regenerated",
        entity_type="product",
        entity_id=prod.id,
        summary=f"Regenerated field '{payload.field_name}' on SKU '{prod.sku}'",
        details={"field": payload.field_name, "overwrite": payload.overwrite_employee_edit},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return serialize_product_detail(_load_full_product(db, prod.id))


@router.post("/products/{product_id}/duplicates/{match_id}/resolve")
def resolve_duplicate_conflict(
    product_id: int,
    match_id: int,
    payload: DuplicateResolveRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin", "reviewer"])),
):
    prod = _load_full_product(db, product_id)
    match = next((m for m in prod.duplicate_matches if m.id == match_id), None)
    if not match:
        raise HTTPException(status_code=404, detail="Duplicate match record not found.")

    match.resolution_status = payload.resolution_status
    match.resolution_note = payload.resolution_note
    match.resolved_by_id = current_user.id

    unresolved = [m for m in prod.duplicate_matches if m.resolution_status == "unresolved"]
    blocked = [m for m in prod.duplicate_matches if m.resolution_status == "blocked"]
    if blocked or any(m.classification == "exact_duplicate" for m in unresolved):
        prod.duplicate_status = "exact_duplicate"
    elif any(m.classification == "potential_duplicate" for m in unresolved):
        prod.duplicate_status = "potential_duplicate"
    elif any(m.classification == "similar_variant" for m in unresolved):
        prod.duplicate_status = "similar_variant"
    else:
        prod.duplicate_status = "resolved"

    record_audit_event(
        db,
        user=current_user,
        action="duplicate.resolved",
        entity_type="product",
        entity_id=prod.id,
        summary=f"Resolved duplicate match #{match.id} as '{payload.resolution_status}'",
        details={"match_id": match.id, "resolution": payload.resolution_status, "note": payload.resolution_note},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return serialize_product_detail(_load_full_product(db, prod.id))


@router.post("/products/{product_id}/approve")
def approve_product_for_submission(
    product_id: int,
    payload: ProductApprovalRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin", "reviewer"])),
):
    prod = _load_full_product(db, product_id)
    if payload.approved:
        readiness = compute_readiness_checklist(prod)
        if not readiness["can_approve"]:
            failed_labels = [
                c["label"] for c in readiness["checks"] if c["blocking"] and not c["passed"] and c["key"] != "human_approved"
            ]
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Cannot approve product while critical checks fail: {'; '.join(failed_labels)}",
            )
        validate_transition(prod.status, ProductState.READY_FOR_SUBMISSION)
        prod.status = ProductState.READY_FOR_SUBMISSION.value
        prod.is_approved = True
        prod.approved_by_id = current_user.id
        prod.approved_at = datetime.now(timezone.utc)
        action_name = "product.approved"
        summary_msg = f"Approved SKU '{prod.sku}' for Shopify submission"
    else:
        validate_transition(prod.status, ProductState.NEEDS_REVIEW)
        prod.status = ProductState.NEEDS_REVIEW.value
        prod.is_approved = False
        prod.approved_by_id = None
        prod.approved_at = None
        action_name = "product.approval_revoked"
        summary_msg = f"Revoked approval on SKU '{prod.sku}'"

    record_audit_event(
        db,
        user=current_user,
        action=action_name,
        entity_type="product",
        entity_id=prod.id,
        summary=summary_msg,
        details={"note": payload.reviewer_note},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return serialize_product_detail(_load_full_product(db, prod.id))
