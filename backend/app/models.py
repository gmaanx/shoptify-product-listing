from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(40), unique=True, index=True)  # admin | reviewer | employee
    description: Mapped[str] = mapped_column(String(255), default="")
    can_manage_settings: Mapped[bool] = mapped_column(Boolean, default=False)
    can_approve_products: Mapped[bool] = mapped_column(Boolean, default=False)
    can_submit_shopify: Mapped[bool] = mapped_column(Boolean, default=False)
    can_resolve_duplicates: Mapped[bool] = mapped_column(Boolean, default=False)
    can_edit_products: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    users: Mapped[List["User"]] = relationship("User", back_populates="role")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_demo_seeded: Mapped[bool] = mapped_column(Boolean, default=False)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    role: Mapped["Role"] = relationship("Role", back_populates="users")


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sku: Mapped[str] = mapped_column(String(80), index=True)
    normalized_sku: Mapped[str] = mapped_column(String(80), index=True)
    barcode: Mapped[Optional[str]] = mapped_column(String(64), index=True, nullable=True)
    price: Mapped[float] = mapped_column(Float, default=0.0)
    compare_at_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    inventory_quantity: Mapped[int] = mapped_column(Integer, default=1)
    brand: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    condition: Mapped[str] = mapped_column(String(60), default="New - Factory Sealed")
    employee_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    status: Mapped[str] = mapped_column(String(40), default="draft", index=True)
    is_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    approved_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    duplicate_status: Mapped[str] = mapped_column(String(40), default="unchecked")
    primary_image_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    is_demo_seeded: Mapped[bool] = mapped_column(Boolean, default=False)

    created_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    variants: Mapped[List["ProductVariant"]] = relationship(
        "ProductVariant", back_populates="product", cascade="all, delete-orphan"
    )
    original_images: Mapped[List["OriginalImage"]] = relationship(
        "OriginalImage",
        back_populates="product",
        cascade="all, delete-orphan",
        order_by="OriginalImage.sort_order",
    )
    processed_images: Mapped[List["ProcessedImage"]] = relationship(
        "ProcessedImage", back_populates="product", cascade="all, delete-orphan"
    )
    candidates: Mapped[List["IdentificationCandidate"]] = relationship(
        "IdentificationCandidate",
        back_populates="product",
        cascade="all, delete-orphan",
        order_by="IdentificationCandidate.rank",
    )
    evidence_items: Mapped[List["ResearchEvidence"]] = relationship(
        "ResearchEvidence", back_populates="product", cascade="all, delete-orphan"
    )
    generated_content: Mapped[Optional["GeneratedContent"]] = relationship(
        "GeneratedContent", back_populates="product", uselist=False, cascade="all, delete-orphan"
    )
    jobs: Mapped[List["ProcessingJob"]] = relationship(
        "ProcessingJob",
        back_populates="product",
        cascade="all, delete-orphan",
        order_by="ProcessingJob.id.desc()",
    )
    duplicate_matches: Mapped[List["DuplicateMatch"]] = relationship(
        "DuplicateMatch",
        back_populates="product",
        foreign_keys="DuplicateMatch.product_id",
        cascade="all, delete-orphan",
    )
    submissions: Mapped[List["ShopifySubmission"]] = relationship(
        "ShopifySubmission",
        back_populates="product",
        cascade="all, delete-orphan",
        order_by="ShopifySubmission.id.desc()",
    )


class ProductVariant(Base):
    __tablename__ = "product_variants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    sku: Mapped[str] = mapped_column(String(80), index=True)
    barcode: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    option1_name: Mapped[str] = mapped_column(String(60), default="Condition / Edition")
    option1_value: Mapped[str] = mapped_column(String(120), default="Standard")
    price: Mapped[float] = mapped_column(Float, default=0.0)
    compare_at_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    inventory_quantity: Mapped[int] = mapped_column(Integer, default=1)
    weight_grams: Mapped[int] = mapped_column(Integer, default=350)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    product: Mapped["Product"] = relationship("Product", back_populates="variants")


class OriginalImage(Base):
    __tablename__ = "original_images"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    original_filename: Mapped[str] = mapped_column(String(255))
    safe_filename: Mapped[str] = mapped_column(String(255))
    storage_rel_path: Mapped[str] = mapped_column(String(400))
    thumbnail_rel_path: Mapped[Optional[str]] = mapped_column(String(400), nullable=True)
    mime_type: Mapped[str] = mapped_column(String(80))
    file_size_bytes: Mapped[int] = mapped_column(Integer)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    exif_orientation: Mapped[int] = mapped_column(Integer, default=1)
    sha256_hash: Mapped[str] = mapped_column(String(64), index=True)
    phash: Mapped[str] = mapped_column(String(32), index=True, default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    product: Mapped["Product"] = relationship("Product", back_populates="original_images")
    processed_image: Mapped[Optional["ProcessedImage"]] = relationship(
        "ProcessedImage", back_populates="original_image", uselist=False, cascade="all, delete-orphan"
    )


class ProcessedImage(Base):
    __tablename__ = "processed_images"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    original_image_id: Mapped[int] = mapped_column(
        ForeignKey("original_images.id", ondelete="CASCADE"), unique=True, index=True
    )
    storage_rel_path: Mapped[str] = mapped_column(String(400))
    mask_rel_path: Mapped[Optional[str]] = mapped_column(String(400), nullable=True)
    width: Mapped[int] = mapped_column(Integer, default=2048)
    height: Mapped[int] = mapped_column(Integer, default=2048)
    file_size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    padding_ratio: Mapped[float] = mapped_column(Float, default=0.06)
    segmentation_backend: Mapped[str] = mapped_column(String(80))
    background_rgb: Mapped[str] = mapped_column(String(32), default="255,255,255")
    foreground_coverage: Mapped[float] = mapped_column(Float, default=0.0)
    confidence_score: Mapped[float] = mapped_column(Float, default=0.0)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    is_manual_override: Mapped[bool] = mapped_column(Boolean, default=False)
    quality_warnings: Mapped[List[str]] = mapped_column(JSON, default=list)
    bounding_box: Mapped[Dict[str, int]] = mapped_column(JSON, default=dict)
    phash: Mapped[str] = mapped_column(String(32), index=True, default="")
    processing_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    product: Mapped["Product"] = relationship("Product", back_populates="processed_images")
    original_image: Mapped["OriginalImage"] = relationship("OriginalImage", back_populates="processed_image")


class IdentificationCandidate(Base):
    __tablename__ = "identification_candidates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    rank: Mapped[int] = mapped_column(Integer, default=1)
    stage_source: Mapped[str] = mapped_column(String(80))  # employee_gtin | photo_barcode | packaging_ocr | brand_model | visual_ai | catalog_research
    product_name: Mapped[str] = mapped_column(String(255))
    brand: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    manufacturer: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    product_line: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    model_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    barcode: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    character_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    franchise: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    edition: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    variant_details: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    color: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    scale: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    packaging_type: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    visible_condition: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    release_year: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)

    confidence_score: Mapped[float] = mapped_column(Float, default=0.5)
    is_heuristic_confidence: Mapped[bool] = mapped_column(Boolean, default=True)
    is_demo_fixture: Mapped[bool] = mapped_column(Boolean, default=False)
    supporting_evidence: Mapped[List[str]] = mapped_column(JSON, default=list)
    source_references: Mapped[List[Dict[str, str]]] = mapped_column(JSON, default=list)
    conflicting_info: Mapped[List[str]] = mapped_column(JSON, default=list)
    missing_info: Mapped[List[str]] = mapped_column(JSON, default=list)
    is_selected: Mapped[bool] = mapped_column(Boolean, default=False)
    confirmed_by_employee: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    product: Mapped["Product"] = relationship("Product", back_populates="candidates")


class ResearchEvidence(Base):
    __tablename__ = "research_evidence"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    fact_key: Mapped[str] = mapped_column(String(80))
    fact_value: Mapped[str] = mapped_column(Text)
    provenance_type: Mapped[str] = mapped_column(String(50))  # verified_fact | photo_extracted | ai_inferred | employee_provided | unverified
    source_name: Mapped[str] = mapped_column(String(160))
    source_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    needs_confirmation: Mapped[bool] = mapped_column(Boolean, default=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    product: Mapped["Product"] = relationship("Product", back_populates="evidence_items")


class PromptTemplate(Base):
    __tablename__ = "prompt_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(140))
    brand_voice: Mapped[str] = mapped_column(Text)
    title_format_rule: Mapped[str] = mapped_column(String(255))
    description_template: Mapped[str] = mapped_column(Text)
    required_fields: Mapped[List[str]] = mapped_column(JSON, default=list)
    forbidden_words: Mapped[List[str]] = mapped_column(JSON, default=list)
    seo_title_max_len: Mapped[int] = mapped_column(Integer, default=60)
    seo_desc_max_len: Mapped[int] = mapped_column(Integer, default=155)
    category_mappings: Mapped[Dict[str, str]] = mapped_column(JSON, default=dict)
    tag_normalization_rules: Mapped[Dict[str, str]] = mapped_column(JSON, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    versions: Mapped[List["PromptVersion"]] = relationship(
        "PromptVersion",
        back_populates="template",
        cascade="all, delete-orphan",
        order_by="PromptVersion.version_number.desc()",
    )


class PromptVersion(Base):
    __tablename__ = "prompt_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    template_id: Mapped[int] = mapped_column(ForeignKey("prompt_templates.id", ondelete="CASCADE"), index=True)
    version_number: Mapped[int] = mapped_column(Integer)
    system_prompt: Mapped[str] = mapped_column(Text)
    user_prompt_template: Mapped[str] = mapped_column(Text)
    formatting_rules: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict)
    change_note: Mapped[str] = mapped_column(String(255), default="Initial version")
    created_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    template: Mapped["PromptTemplate"] = relationship("PromptTemplate", back_populates="versions")


class GeneratedContent(Base):
    __tablename__ = "generated_contents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), unique=True, index=True
    )
    prompt_version_id: Mapped[Optional[int]] = mapped_column(ForeignKey("prompt_versions.id"), nullable=True)
    provider_used: Mapped[str] = mapped_column(String(80), default="demo_fixture")
    is_demo_fixture: Mapped[bool] = mapped_column(Boolean, default=True)

    title: Mapped[str] = mapped_column(String(255), default="")
    short_description: Mapped[str] = mapped_column(Text, default="")
    full_description_html: Mapped[str] = mapped_column(Text, default="")
    key_features: Mapped[List[str]] = mapped_column(JSON, default=list)
    product_type: Mapped[str] = mapped_column(String(120), default="Collectible Figure")
    vendor: Mapped[str] = mapped_column(String(120), default="")
    category: Mapped[str] = mapped_column(String(180), default="Toys & Games > Collectibles")
    tags: Mapped[List[str]] = mapped_column(JSON, default=list)
    seo_title: Mapped[str] = mapped_column(String(120), default="")
    seo_description: Mapped[str] = mapped_column(String(320), default="")
    url_handle: Mapped[str] = mapped_column(String(200), default="")
    image_alt_text: Mapped[str] = mapped_column(String(255), default="")
    metafields: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict)

    employee_edited_fields: Mapped[List[str]] = mapped_column(JSON, default=list)
    field_confirmations_needed: Mapped[List[Dict[str, str]]] = mapped_column(JSON, default=list)
    validation_warnings: Mapped[List[str]] = mapped_column(JSON, default=list)
    revision_history: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list)

    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    product: Mapped["Product"] = relationship("Product", back_populates="generated_content")


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(40), default="queued", index=True)  # queued | running | completed | failed | cancelled
    current_step: Mapped[str] = mapped_column(String(80), default="pending")
    progress_pct: Mapped[int] = mapped_column(Integer, default=0)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    total_duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    steps_completed: Mapped[List[str]] = mapped_column(JSON, default=list)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    product: Mapped["Product"] = relationship("Product", back_populates="jobs")
    attempts: Mapped[List["ProcessingAttempt"]] = relationship(
        "ProcessingAttempt", back_populates="job", cascade="all, delete-orphan"
    )


class ProcessingAttempt(Base):
    __tablename__ = "processing_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("processing_jobs.id", ondelete="CASCADE"), index=True)
    step_name: Mapped[str] = mapped_column(String(80))
    attempt_number: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(40))  # running | succeeded | failed | skipped
    provider_used: Mapped[str] = mapped_column(String(80), default="local")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    error_detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    job: Mapped["ProcessingJob"] = relationship("ProcessingJob", back_populates="attempts")


class DuplicateMatch(Base):
    __tablename__ = "duplicate_matches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    matched_product_id: Mapped[Optional[int]] = mapped_column(ForeignKey("products.id"), nullable=True)
    external_shopify_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    source_type: Mapped[str] = mapped_column(String(40), default="local_db")  # local_db | shopify_catalog
    matched_title: Mapped[str] = mapped_column(String(255))
    matched_sku: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    matched_barcode: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    classification: Mapped[str] = mapped_column(String(40), index=True)  # exact_duplicate | potential_duplicate | similar_variant | no_duplicate
    similarity_score: Mapped[float] = mapped_column(Float, default=0.0)
    reasons: Mapped[List[str]] = mapped_column(JSON, default=list)
    signals: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict)
    resolution_status: Mapped[str] = mapped_column(String(40), default="unresolved")  # unresolved | acknowledged_not_duplicate | confirmed_variant | blocked
    resolved_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    resolution_note: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    product: Mapped["Product"] = relationship(
        "Product", back_populates="duplicate_matches", foreign_keys=[product_id]
    )


class ShopifySubmission(Base):
    __tablename__ = "shopify_submissions"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_shopify_idempotency_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(120), index=True)
    mode: Mapped[str] = mapped_column(String(20), default="demo")  # demo | live
    target_status: Mapped[str] = mapped_column(String(20), default="DRAFT")  # DRAFT | ACTIVE
    submission_state: Mapped[str] = mapped_column(String(40), default="pending")  # pending | product_created | media_uploaded | completed | partial_failure | failed
    shopify_product_gid: Mapped[Optional[str]] = mapped_column(String(140), nullable=True, index=True)
    shopify_variant_gid: Mapped[Optional[str]] = mapped_column(String(140), nullable=True)
    shopify_inventory_item_gid: Mapped[Optional[str]] = mapped_column(String(140), nullable=True)
    admin_url: Mapped[Optional[str]] = mapped_column(String(400), nullable=True)
    storefront_url: Mapped[Optional[str]] = mapped_column(String(400), nullable=True)
    media_uploaded: Mapped[bool] = mapped_column(Boolean, default=False)
    inventory_assigned: Mapped[bool] = mapped_column(Boolean, default=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    response_summary: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict)
    approved_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    product: Mapped["Product"] = relationship("Product", back_populates="submissions")


class IntegrationSetting(Base):
    __tablename__ = "integration_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    value_text: Mapped[str] = mapped_column(Text, default="")
    is_secret: Mapped[bool] = mapped_column(Boolean, default=False)
    category: Mapped[str] = mapped_column(String(50), default="general")
    updated_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    actor_email: Mapped[str] = mapped_column(String(160), default="system")
    actor_role: Mapped[str] = mapped_column(String(40), default="system")
    action: Mapped[str] = mapped_column(String(100), index=True)
    entity_type: Mapped[str] = mapped_column(String(60), index=True)
    entity_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    summary: Mapped[str] = mapped_column(String(300))
    details_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class UsageMetric(Base):
    __tablename__ = "usage_metrics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[Optional[int]] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True)
    job_id: Mapped[Optional[int]] = mapped_column(ForeignKey("processing_jobs.id", ondelete="SET NULL"), nullable=True)
    operation_type: Mapped[str] = mapped_column(String(80), index=True)  # image_processing | identification | research | content_generation | shopify_sync
    provider: Mapped[str] = mapped_column(String(60))
    model_name: Mapped[str] = mapped_column(String(80), default="local")
    is_estimated_cost: Mapped[bool] = mapped_column(Boolean, default=True)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    cache_hit: Mapped[bool] = mapped_column(Boolean, default=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    is_demo_seeded: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class ResearchCache(Base):
    __tablename__ = "research_cache"
    __table_args__ = (Index("ix_research_cache_lookup", "cache_namespace", "cache_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cache_namespace: Mapped[str] = mapped_column(String(50))
    cache_key: Mapped[str] = mapped_column(String(128), unique=True)
    payload_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
