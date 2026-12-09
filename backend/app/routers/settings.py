from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import IntegrationSetting, User
from app.schemas import SettingsUpdateRequest
from app.security import (
    get_current_user,
    mask_secret,
    record_audit_event,
    require_roles,
    validate_outbound_url,
)


router = APIRouter(prefix="/api/settings", tags=["settings"])


def _upsert_setting(db: Session, key: str, val: str, is_secret: bool, category: str, user_id: int) -> None:
    row = db.query(IntegrationSetting).filter(IntegrationSetting.key == key).first()
    if not row:
        row = IntegrationSetting(key=key, is_secret=is_secret, category=category)
        db.add(row)
    row.value_text = val
    row.is_secret = is_secret
    row.updated_by_id = user_id


def load_persisted_settings_into_runtime(db: Session) -> None:
    rows = db.query(IntegrationSetting).all()
    for r in rows:
        k = r.key
        v = r.value_text
        if k == "demo_mode":
            settings.demo_mode = v.lower() == "true"
        elif k == "default_image_padding_ratio":
            settings.default_image_padding_ratio = float(v)
        elif k == "manual_listing_minutes_baseline":
            settings.manual_listing_minutes_baseline = float(v)
        elif hasattr(settings, k):
            setattr(settings, k, v)


def _serialize_safe_settings() -> dict:
    """Returns platform configuration with ALL secret tokens masked so credentials NEVER reach frontend clients."""
    return {
        "demo_mode": settings.demo_mode,
        "app_env": settings.app_env,
        "ai_provider": settings.ai_provider,
        "gemini_fast_model": settings.gemini_fast_model,
        "gemini_pro_model": settings.gemini_pro_model,
        "has_gemini_api_key": bool(settings.gemini_api_key),
        "gemini_api_key_masked": mask_secret(settings.gemini_api_key),
        "openai_fast_model": settings.openai_fast_model,
        "openai_pro_model": settings.openai_pro_model,
        "has_openai_api_key": bool(settings.openai_api_key),
        "openai_api_key_masked": mask_secret(settings.openai_api_key),
        "anthropic_model": settings.anthropic_model,
        "has_anthropic_api_key": bool(settings.anthropic_api_key),
        "anthropic_api_key_masked": mask_secret(settings.anthropic_api_key),
        "segmentation_provider": settings.segmentation_provider,
        "rembg_model": settings.rembg_model,
        "default_image_padding_ratio": settings.default_image_padding_ratio,
        "output_canvas_size": settings.output_canvas_size,
        "research_provider": settings.research_provider,
        "research_api_url": settings.research_api_url,
        "has_research_api_key": bool(settings.research_api_key),
        "research_api_key_masked": mask_secret(settings.research_api_key),
        "shopify_mode": settings.shopify_mode,
        "shopify_shop_domain": settings.shopify_shop_domain,
        "shopify_api_version": settings.shopify_api_version,
        "shopify_location_id": settings.shopify_location_id,
        "has_shopify_access_token": bool(settings.effective_shopify_token),
        "shopify_access_token_masked": mask_secret(settings.effective_shopify_token),
        "manual_listing_minutes_baseline": settings.manual_listing_minutes_baseline,
        "job_concurrency_limit": settings.job_concurrency_limit,
    }


@router.get("")
def get_settings(current_user: User = Depends(get_current_user)):
    return _serialize_safe_settings()


@router.put("")
def update_settings(
    payload: SettingsUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin"])),
):
    updates = payload.model_dump(exclude_unset=True)
    if "research_api_url" in updates and updates["research_api_url"]:
        try:
            updates["research_api_url"] = validate_outbound_url(updates["research_api_url"], require_https=True)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    if "shopify_shop_domain" in updates and updates["shopify_shop_domain"]:
        dom = updates["shopify_shop_domain"].strip().replace("https://", "").replace("http://", "").strip("/")
        try:
            validate_outbound_url(f"https://{dom}/admin/api/2024-10/graphql.json", require_https=True)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        updates["shopify_shop_domain"] = dom

    secret_keys = {"gemini_api_key", "openai_api_key", "anthropic_api_key", "research_api_key", "shopify_access_token"}
    logged_changes = []

    for k, v in updates.items():
        if v is None:
            continue
        is_sec = k in secret_keys
        if is_sec and isinstance(v, str) and "••••" in v:
            continue
        setattr(settings, k, v)
        _upsert_setting(db, k, str(v), is_sec, "integration", current_user.id)
        logged_changes.append(k if not is_sec else f"{k}(updated)")

    record_audit_event(
        db,
        user=current_user,
        action="settings.updated",
        entity_type="settings",
        entity_id="global",
        summary=f"Updated platform settings: {', '.join(logged_changes) or 'no changes'}",
        details={"updated_keys": logged_changes},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return _serialize_safe_settings()
