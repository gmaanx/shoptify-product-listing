from datetime import datetime, timezone
import threading
import time
from typing import List, Optional

from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models import (
    ProcessedImage,
    ProcessingAttempt,
    ProcessingJob,
    Product,
    UsageMetric,
)
from app.services.ai_content import generate_product_listing_content
from app.services.duplicate_detector import run_duplicate_detection
from app.services.identification import run_product_identification
from app.services.image_pipeline import process_product_photograph
from app.state_machine import ProductState, validate_transition


PIPELINE_STEPS = [
    "image_processing",
    "product_identification",
    "content_generation",
    "duplicate_detection",
]

_CONCURRENCY_SEMAPHORE = threading.BoundedSemaphore(max(1, settings.job_concurrency_limit))


def _set_product_state(product: Product, target: ProductState) -> None:
    validate_transition(product.status, target)
    product.status = target.value


def execute_job_synchronously(job_id: int, only_steps: Optional[List[str]] = None) -> None:
    """
    Executes the product processing pipeline under bounded concurrency.
    Processes images sequentially one-by-one to prevent loading multiple large arrays into RAM simultaneously.
    Preserves intermediate completed steps so retries never repeat succeeded work unless explicitly requested.
    """
    with _CONCURRENCY_SEMAPHORE:
        db: Session = SessionLocal()
        t_job_start = time.perf_counter()
        try:
            job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
            if not job:
                return
            product = db.query(Product).filter(Product.id == job.product_id).first()
            if not product:
                return

            if job.cancel_requested:
                job.status = "cancelled"
                _set_product_state(product, ProductState.CANCELLED)
                db.commit()
                return

            job.status = "running"
            job.started_at = datetime.now(timezone.utc)
            job.error_message = None
            db.commit()

            completed_set = set(job.steps_completed or [])
            steps_to_run = only_steps or [s for s in PIPELINE_STEPS if s not in completed_set]
            storage_root = settings.storage_path

            for idx, step in enumerate(steps_to_run):
                db.refresh(job)
                if job.cancel_requested:
                    job.status = "cancelled"
                    job.current_step = "cancelled"
                    _set_product_state(product, ProductState.CANCELLED)
                    db.commit()
                    return

                job.current_step = step
                job.progress_pct = int(((idx) / max(1, len(steps_to_run))) * 100)
                prior_attempts = (
                    db.query(ProcessingAttempt)
                    .filter(ProcessingAttempt.job_id == job.id, ProcessingAttempt.step_name == step)
                    .count()
                )
                attempt = ProcessingAttempt(
                    job_id=job.id,
                    step_name=step,
                    attempt_number=prior_attempts + 1,
                    status="running",
                )
                db.add(attempt)
                db.commit()

                t_step = time.perf_counter()
                try:
                    if step == "image_processing":
                        _set_product_state(product, ProductState.PROCESSING_IMAGES)
                        db.commit()
                        processed_count = 0
                        last_backend = "none"
                        for orig in product.original_images:
                            # Skip already processed image on retry unless missing
                            if orig.processed_image and (storage_root / orig.processed_image.storage_rel_path).exists():
                                last_backend = orig.processed_image.segmentation_backend
                                processed_count += 1
                                continue

                            src_abs = storage_root / orig.storage_rel_path
                            out_name = f"prod_{product.id}_orig_{orig.id}_2048.png"
                            mask_name = f"prod_{product.id}_orig_{orig.id}_mask.png"
                            res = process_product_photograph(
                                source_path=src_abs,
                                output_filename=out_name,
                                mask_filename=mask_name,
                                padding_ratio=settings.default_image_padding_ratio,
                            )
                            last_backend = res.segmentation_backend
                            if orig.processed_image:
                                proc = orig.processed_image
                            else:
                                proc = ProcessedImage(product_id=product.id, original_image_id=orig.id)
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
                            proc.quality_warnings = res.quality_warnings
                            proc.bounding_box = res.bounding_box
                            proc.phash = res.phash
                            proc.processing_ms = res.processing_ms

                            db.add(
                                UsageMetric(
                                    product_id=product.id,
                                    job_id=job.id,
                                    operation_type="image_processing",
                                    provider=res.segmentation_backend,
                                    model_name=res.segmentation_backend,
                                    is_estimated_cost=False,
                                    estimated_cost_usd=0.0,
                                    duration_ms=res.processing_ms,
                                    success=True,
                                )
                            )
                            processed_count += 1
                            db.commit()

                        attempt.provider_used = last_backend
                        attempt.metadata_json = {"images_processed": processed_count}

                    elif step == "product_identification":
                        _set_product_state(product, ProductState.IDENTIFYING_PRODUCT)
                        db.commit()
                        id_meta = run_product_identification(db, product, job_id=job.id)
                        attempt.provider_used = "live_vision" if id_meta.get("live_vision_used") else "catalog_pipeline"
                        attempt.metadata_json = id_meta
                        db.commit()

                    elif step == "content_generation":
                        _set_product_state(product, ProductState.GENERATING_CONTENT)
                        db.commit()
                        gen = generate_product_listing_content(db, product, job_id=job.id)
                        attempt.provider_used = gen.provider_used
                        attempt.metadata_json = {"is_demo_fixture": gen.is_demo_fixture}
                        db.commit()

                    elif step == "duplicate_detection":
                        dup_meta = run_duplicate_detection(db, product)
                        attempt.provider_used = "multi_signal_detector"
                        attempt.metadata_json = dup_meta
                        db.commit()

                    attempt.status = "succeeded"
                    attempt.duration_ms = int((time.perf_counter() - t_step) * 1000)
                    completed_set.add(step)
                    job.steps_completed = [s for s in PIPELINE_STEPS if s in completed_set]
                    db.commit()

                except Exception as step_exc:
                    attempt.status = "failed"
                    attempt.duration_ms = int((time.perf_counter() - t_step) * 1000)
                    attempt.error_detail = str(step_exc)[:800]
                    job.status = "failed"
                    job.error_message = f"Step '{step}' failed: {str(step_exc)[:400]}"
                    job.total_duration_ms = int((time.perf_counter() - t_job_start) * 1000)
                    _set_product_state(product, ProductState.FAILED)
                    db.add(
                        UsageMetric(
                            product_id=product.id,
                            job_id=job.id,
                            operation_type=step,
                            provider="pipeline",
                            model_name="pipeline",
                            duration_ms=attempt.duration_ms,
                            retry_count=max(0, attempt.attempt_number - 1),
                            success=False,
                        )
                    )
                    db.commit()
                    return

            # All steps succeeded -> move product to NEEDS_REVIEW (explicit human approval required before submission)
            _set_product_state(product, ProductState.NEEDS_REVIEW)
            product.is_approved = False
            job.status = "completed"
            job.current_step = "completed"
            job.progress_pct = 100
            job.completed_at = datetime.now(timezone.utc)
            job.total_duration_ms = int((time.perf_counter() - t_job_start) * 1000)
            db.commit()

        finally:
            db.close()


def enqueue_processing_job(
    db: Session,
    product: Product,
    *,
    run_async: bool = True,
    only_steps: Optional[List[str]] = None,
    preserve_completed_from_job: Optional[ProcessingJob] = None,
) -> ProcessingJob:
    # Prevent duplicate active jobs on the same product
    active = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.product_id == product.id, ProcessingJob.status.in_(["queued", "running"]))
        .first()
    )
    if active:
        return active

    preserved = list(preserve_completed_from_job.steps_completed or []) if preserve_completed_from_job else []
    job = ProcessingJob(
        product_id=product.id,
        status="queued",
        current_step="queued",
        progress_pct=0,
        steps_completed=preserved,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    if run_async:
        t = threading.Thread(
            target=execute_job_synchronously,
            args=(job.id, only_steps),
            daemon=True,
            name=f"listingflow-job-{job.id}",
        )
        t.start()
    else:
        execute_job_synchronously(job.id, only_steps)
        db.refresh(job)
        db.refresh(product)

    return job


def recover_interrupted_jobs() -> int:
    """Marks or resumes jobs interrupted by an unexpected server shutdown."""
    db = SessionLocal()
    try:
        interrupted = (
            db.query(ProcessingJob)
            .filter(ProcessingJob.status.in_(["running", "queued"]))
            .all()
        )
        count = 0
        for job in interrupted:
            job.status = "failed"
            job.error_message = "Job interrupted by server restart — ready for safe 1-click resume from last completed step."
            prod = db.query(Product).filter(Product.id == job.product_id).first()
            if prod and prod.status in ("processing_images", "identifying_product", "generating_content"):
                prod.status = ProductState.FAILED.value
            count += 1
        db.commit()
        return count
    finally:
        db.close()
