import re
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


def normalize_sku(sku: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (sku or "").upper())


def validate_gtin_checksum(code: str) -> tuple[bool, str]:
    digits = re.sub(r"[\s-]", "", (code or "").strip())
    if not digits:
        return True, ""
    if not digits.isdigit():
        return False, "Barcode/GTIN must contain only numeric digits (8, 12, 13, or 14 digits)."
    if len(digits) not in {8, 12, 13, 14}:
        return False, f"Barcode length ({len(digits)}) must be 8 (EAN-8), 12 (UPC-A), 13 (EAN-13), or 14 (GTIN-14)."

    body = [int(d) for d in digits[:-1]]
    check_digit = int(digits[-1])
    total = 0
    for idx, num in enumerate(reversed(body)):
        weight = 3 if idx % 2 == 0 else 1
        total += num * weight
    expected = (10 - (total % 10)) % 10
    if check_digit != expected:
        return False, f"Invalid GS1 barcode checksum: expected check digit {expected}, got {check_digit}."
    return True, digits


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=160)
    password: str = Field(..., min_length=4, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    role_name: str
    permissions: Dict[str, bool]
    is_demo_seeded: bool = False


class AuthResponse(BaseModel):
    access_token: str
    csrf_token: str
    token_type: str = "bearer"
    demo_auth_notice: str
    user: UserOut


class ProductCreateRequest(BaseModel):
    sku: str = Field(..., min_length=1, max_length=80)
    price: float = Field(..., ge=0.0, le=1_000_000.0)
    compare_at_price: Optional[float] = Field(default=None, ge=0.0, le=1_000_000.0)
    inventory_quantity: int = Field(default=1, ge=0, le=1_000_000)
    barcode: Optional[str] = Field(default=None, max_length=64)
    brand: Optional[str] = Field(default=None, max_length=120)
    condition: str = Field(default="New - Factory Sealed", max_length=60)
    employee_notes: Optional[str] = Field(default=None, max_length=4000)
    is_draft: bool = True

    @field_validator("sku")
    @classmethod
    def check_sku(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned or not normalize_sku(cleaned):
            raise ValueError("SKU must contain at least one alphanumeric character.")
        return cleaned

    @field_validator("barcode")
    @classmethod
    def check_barcode(cls, v: Optional[str]) -> Optional[str]:
        if not v or not v.strip():
            return None
        ok, msg_or_clean = validate_gtin_checksum(v)
        if not ok:
            raise ValueError(msg_or_clean)
        return msg_or_clean


class ProductUpdateRequest(BaseModel):
    sku: Optional[str] = Field(default=None, min_length=1, max_length=80)
    price: Optional[float] = Field(default=None, ge=0.0, le=1_000_000.0)
    compare_at_price: Optional[float] = Field(default=None, ge=0.0, le=1_000_000.0)
    inventory_quantity: Optional[int] = Field(default=None, ge=0, le=1_000_000)
    barcode: Optional[str] = Field(default=None, max_length=64)
    brand: Optional[str] = Field(default=None, max_length=120)
    condition: Optional[str] = Field(default=None, max_length=60)
    employee_notes: Optional[str] = Field(default=None, max_length=4000)

    @field_validator("sku")
    @classmethod
    def check_sku(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned or not normalize_sku(cleaned):
            raise ValueError("SKU must contain at least one alphanumeric character.")
        return cleaned

    @field_validator("barcode")
    @classmethod
    def check_barcode(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        if not v.strip():
            return ""
        ok, msg_or_clean = validate_gtin_checksum(v)
        if not ok:
            raise ValueError(msg_or_clean)
        return msg_or_clean


class ImageReorderRequest(BaseModel):
    ordered_image_ids: List[int] = Field(..., min_length=1)
    primary_image_id: Optional[int] = None


class ImageReprocessRequest(BaseModel):
    padding_ratio: float = Field(default=0.06, ge=0.0, le=0.35)
    provider: Optional[str] = Field(default=None)


class CandidateSelectRequest(BaseModel):
    candidate_id: int
    confirm_facts: bool = True


class AIContentStructuredSchema(BaseModel):
    title: str = Field(..., min_length=3, max_length=255)
    short_description: str = Field(..., min_length=10, max_length=800)
    full_description_html: str = Field(..., min_length=20, max_length=12000)
    key_features: List[str] = Field(default_factory=list, max_length=15)
    product_type: str = Field(default="Collectible Figure", max_length=120)
    vendor: str = Field(default="", max_length=120)
    category: str = Field(default="Toys & Games > Collectibles", max_length=180)
    tags: List[str] = Field(default_factory=list, max_length=30)
    seo_title: str = Field(default="", max_length=120)
    seo_description: str = Field(default="", max_length=320)
    url_handle: str = Field(default="", max_length=200)
    image_alt_text: str = Field(default="", max_length=255)
    metafields: Dict[str, Any] = Field(default_factory=dict)
    field_confirmations_needed: List[Dict[str, str]] = Field(default_factory=list)


class ContentUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=255)
    short_description: Optional[str] = Field(default=None, max_length=2000)
    full_description_html: Optional[str] = Field(default=None, max_length=15000)
    key_features: Optional[List[str]] = None
    product_type: Optional[str] = Field(default=None, max_length=120)
    vendor: Optional[str] = Field(default=None, max_length=120)
    category: Optional[str] = Field(default=None, max_length=180)
    tags: Optional[List[str]] = None
    seo_title: Optional[str] = Field(default=None, max_length=120)
    seo_description: Optional[str] = Field(default=None, max_length=320)
    url_handle: Optional[str] = Field(default=None, max_length=200)
    image_alt_text: Optional[str] = Field(default=None, max_length=255)
    metafields: Optional[Dict[str, Any]] = None


class FieldRegenerateRequest(BaseModel):
    field_name: str
    overwrite_employee_edit: bool = False
    template_id: Optional[int] = None


class DuplicateResolveRequest(BaseModel):
    resolution_status: str = Field(..., pattern="^(acknowledged_not_duplicate|confirmed_variant|blocked)$")
    resolution_note: str = Field(default="", max_length=255)


class ProductApprovalRequest(BaseModel):
    approved: bool = True
    reviewer_note: Optional[str] = Field(default=None, max_length=500)


class ShopifySubmitRequest(BaseModel):
    publish_live: bool = False
    confirm_live_publish: bool = False
    simulate_partial_failure: bool = False


class PromptTemplateUpdateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=140)
    brand_voice: str = Field(..., min_length=5, max_length=3000)
    title_format_rule: str = Field(..., min_length=3, max_length=255)
    description_template: str = Field(..., min_length=5, max_length=4000)
    required_fields: List[str] = Field(default_factory=list)
    forbidden_words: List[str] = Field(default_factory=list)
    seo_title_max_len: int = Field(default=60, ge=30, le=100)
    seo_desc_max_len: int = Field(default=155, ge=70, le=300)
    category_mappings: Dict[str, str] = Field(default_factory=dict)
    tag_normalization_rules: Dict[str, str] = Field(default_factory=dict)
    system_prompt: str = Field(..., min_length=10, max_length=6000)
    user_prompt_template: str = Field(..., min_length=10, max_length=6000)
    change_note: str = Field(default="Updated prompt template rules", max_length=255)


class SettingsUpdateRequest(BaseModel):
    demo_mode: Optional[bool] = None
    ai_provider: Optional[str] = Field(default=None, pattern="^(demo|gemini|openai|claude)$")
    gemini_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    anthropic_api_key: Optional[str] = None
    segmentation_provider: Optional[str] = Field(default=None, pattern="^(auto|rembg|opencv_grabcut)$")
    default_image_padding_ratio: Optional[float] = Field(default=None, ge=0.0, le=0.35)
    research_provider: Optional[str] = Field(default=None, pattern="^(demo|custom_catalog_api)$")
    research_api_url: Optional[str] = None
    research_api_key: Optional[str] = None
    shopify_mode: Optional[str] = Field(default=None, pattern="^(demo|live)$")
    shopify_shop_domain: Optional[str] = None
    shopify_access_token: Optional[str] = None
    shopify_api_version: Optional[str] = None
    shopify_location_id: Optional[str] = None
    manual_listing_minutes_baseline: Optional[float] = Field(default=None, ge=1.0, le=120.0)
