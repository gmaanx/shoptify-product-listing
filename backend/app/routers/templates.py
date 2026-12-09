from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models import PromptTemplate, PromptVersion, User
from app.schemas import PromptTemplateUpdateRequest
from app.security import get_current_user, record_audit_event, require_roles


router = APIRouter(prefix="/api/templates", tags=["templates"])


def _serialize_template(t: PromptTemplate) -> dict:
    return {
        "id": t.id,
        "slug": t.slug,
        "name": t.name,
        "brand_voice": t.brand_voice,
        "title_format_rule": t.title_format_rule,
        "description_template": t.description_template,
        "required_fields": t.required_fields or [],
        "forbidden_words": t.forbidden_words or [],
        "seo_title_max_len": t.seo_title_max_len,
        "seo_desc_max_len": t.seo_desc_max_len,
        "category_mappings": t.category_mappings or {},
        "tag_normalization_rules": t.tag_normalization_rules or {},
        "is_active": t.is_active,
        "current_version": t.current_version,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
        "versions": [
            {
                "id": v.id,
                "version_number": v.version_number,
                "system_prompt": v.system_prompt,
                "user_prompt_template": v.user_prompt_template,
                "formatting_rules": v.formatting_rules or {},
                "change_note": v.change_note,
                "created_at": v.created_at.isoformat() if v.created_at else None,
            }
            for v in t.versions
        ],
    }


@router.get("")
def list_templates(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    templates = (
        db.query(PromptTemplate)
        .options(joinedload(PromptTemplate.versions))
        .order_by(PromptTemplate.id.asc())
        .all()
    )
    return {"items": [_serialize_template(t) for t in templates]}


@router.put("/{template_id}")
def update_template(
    template_id: int,
    payload: PromptTemplateUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin", "reviewer"])),
):
    tmpl = (
        db.query(PromptTemplate)
        .options(joinedload(PromptTemplate.versions))
        .filter(PromptTemplate.id == template_id)
        .first()
    )
    if not tmpl:
        raise HTTPException(status_code=404, detail="Prompt template not found.")

    tmpl.name = payload.name
    tmpl.brand_voice = payload.brand_voice
    tmpl.title_format_rule = payload.title_format_rule
    tmpl.description_template = payload.description_template
    tmpl.required_fields = payload.required_fields
    tmpl.forbidden_words = payload.forbidden_words
    tmpl.seo_title_max_len = payload.seo_title_max_len
    tmpl.seo_desc_max_len = payload.seo_desc_max_len
    tmpl.category_mappings = payload.category_mappings
    tmpl.tag_normalization_rules = payload.tag_normalization_rules

    next_ver_num = (max([v.version_number for v in tmpl.versions], default=0)) + 1
    tmpl.current_version = next_ver_num

    ver = PromptVersion(
        template_id=tmpl.id,
        version_number=next_ver_num,
        system_prompt=payload.system_prompt,
        user_prompt_template=payload.user_prompt_template,
        formatting_rules={
            "title_format_rule": payload.title_format_rule,
            "seo_title_max_len": payload.seo_title_max_len,
            "seo_desc_max_len": payload.seo_desc_max_len,
            "forbidden_words": payload.forbidden_words,
        },
        change_note=payload.change_note,
        created_by_id=current_user.id,
    )
    db.add(ver)
    record_audit_event(
        db,
        user=current_user,
        action="template.version_created",
        entity_type="prompt_template",
        entity_id=tmpl.id,
        summary=f"Published Prompt Template '{tmpl.name}' v{next_ver_num}: {payload.change_note}",
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(tmpl)
    return _serialize_template(
        db.query(PromptTemplate).options(joinedload(PromptTemplate.versions)).filter(PromptTemplate.id == tmpl.id).first()
    )


@router.post("/{template_id}/rollback/{version_id}")
def rollback_template_version(
    template_id: int,
    version_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin", "reviewer"])),
):
    tmpl = (
        db.query(PromptTemplate)
        .options(joinedload(PromptTemplate.versions))
        .filter(PromptTemplate.id == template_id)
        .first()
    )
    if not tmpl:
        raise HTTPException(status_code=404, detail="Template not found.")
    target_v = next((v for v in tmpl.versions if v.id == version_id), None)
    if not target_v:
        raise HTTPException(status_code=404, detail="Version not found.")

    next_ver_num = (max([v.version_number for v in tmpl.versions], default=0)) + 1
    rules = target_v.formatting_rules or {}
    if "title_format_rule" in rules:
        tmpl.title_format_rule = rules["title_format_rule"]
    if "seo_title_max_len" in rules:
        tmpl.seo_title_max_len = int(rules["seo_title_max_len"])
    if "seo_desc_max_len" in rules:
        tmpl.seo_desc_max_len = int(rules["seo_desc_max_len"])
    if "forbidden_words" in rules:
        tmpl.forbidden_words = rules["forbidden_words"]

    tmpl.current_version = next_ver_num
    new_v = PromptVersion(
        template_id=tmpl.id,
        version_number=next_ver_num,
        system_prompt=target_v.system_prompt,
        user_prompt_template=target_v.user_prompt_template,
        formatting_rules=rules,
        change_note=f"Rolled back to v{target_v.version_number}",
        created_by_id=current_user.id,
    )
    db.add(new_v)
    record_audit_event(
        db,
        user=current_user,
        action="template.rolled_back",
        entity_type="prompt_template",
        entity_id=tmpl.id,
        summary=f"Rolled back template '{tmpl.name}' to v{target_v.version_number} (published as v{next_ver_num})",
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return _serialize_template(
        db.query(PromptTemplate).options(joinedload(PromptTemplate.versions)).filter(PromptTemplate.id == tmpl.id).first()
    )
