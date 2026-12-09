from enum import Enum
from typing import Dict, Set


class ProductState(str, Enum):
    DRAFT = "draft"
    UPLOADED = "uploaded"
    PROCESSING_IMAGES = "processing_images"
    IDENTIFYING_PRODUCT = "identifying_product"
    GENERATING_CONTENT = "generating_content"
    NEEDS_REVIEW = "needs_review"
    READY_FOR_SUBMISSION = "ready_for_submission"
    SUBMITTING = "submitting"
    SUBMITTED = "submitted"
    FAILED = "failed"
    CANCELLED = "cancelled"


ALLOWED_TRANSITIONS: Dict[ProductState, Set[ProductState]] = {
    ProductState.DRAFT: {
        ProductState.DRAFT,
        ProductState.UPLOADED,
        ProductState.PROCESSING_IMAGES,
        ProductState.CANCELLED,
    },
    ProductState.UPLOADED: {
        ProductState.UPLOADED,
        ProductState.DRAFT,
        ProductState.PROCESSING_IMAGES,
        ProductState.IDENTIFYING_PRODUCT,
        ProductState.FAILED,
        ProductState.CANCELLED,
    },
    ProductState.PROCESSING_IMAGES: {
        ProductState.PROCESSING_IMAGES,
        ProductState.IDENTIFYING_PRODUCT,
        ProductState.GENERATING_CONTENT,
        ProductState.NEEDS_REVIEW,
        ProductState.FAILED,
        ProductState.CANCELLED,
    },
    ProductState.IDENTIFYING_PRODUCT: {
        ProductState.IDENTIFYING_PRODUCT,
        ProductState.GENERATING_CONTENT,
        ProductState.NEEDS_REVIEW,
        ProductState.FAILED,
        ProductState.CANCELLED,
    },
    ProductState.GENERATING_CONTENT: {
        ProductState.GENERATING_CONTENT,
        ProductState.NEEDS_REVIEW,
        ProductState.FAILED,
        ProductState.CANCELLED,
    },
    ProductState.NEEDS_REVIEW: {
        ProductState.NEEDS_REVIEW,
        ProductState.PROCESSING_IMAGES,
        ProductState.IDENTIFYING_PRODUCT,
        ProductState.GENERATING_CONTENT,
        ProductState.READY_FOR_SUBMISSION,
        ProductState.FAILED,
        ProductState.CANCELLED,
    },
    ProductState.READY_FOR_SUBMISSION: {
        ProductState.READY_FOR_SUBMISSION,
        ProductState.NEEDS_REVIEW,
        ProductState.PROCESSING_IMAGES,
        ProductState.GENERATING_CONTENT,
        ProductState.SUBMITTING,
        ProductState.CANCELLED,
    },
    ProductState.SUBMITTING: {
        ProductState.SUBMITTING,
        ProductState.SUBMITTED,
        ProductState.FAILED,
        ProductState.READY_FOR_SUBMISSION,
    },
    ProductState.SUBMITTED: {
        ProductState.SUBMITTED,
        ProductState.NEEDS_REVIEW,
        ProductState.SUBMITTING,
    },
    ProductState.FAILED: {
        ProductState.FAILED,
        ProductState.DRAFT,
        ProductState.UPLOADED,
        ProductState.PROCESSING_IMAGES,
        ProductState.IDENTIFYING_PRODUCT,
        ProductState.GENERATING_CONTENT,
        ProductState.NEEDS_REVIEW,
        ProductState.READY_FOR_SUBMISSION,
        ProductState.SUBMITTING,
        ProductState.CANCELLED,
    },
    ProductState.CANCELLED: {
        ProductState.CANCELLED,
        ProductState.DRAFT,
        ProductState.UPLOADED,
        ProductState.PROCESSING_IMAGES,
        ProductState.NEEDS_REVIEW,
    },
}


class InvalidStateTransitionError(ValueError):
    pass


def validate_transition(current: str, target: ProductState) -> ProductState:
    try:
        cur_enum = ProductState(current)
    except ValueError:
        cur_enum = ProductState.DRAFT
    if target not in ALLOWED_TRANSITIONS.get(cur_enum, set()):
        raise InvalidStateTransitionError(
            f"Illegal product state transition from '{cur_enum.value}' to '{target.value}'"
        )
    return target
