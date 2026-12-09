from datetime import datetime, timezone
import hashlib
import json
import re
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    GeneratedContent,
    IdentificationCandidate,
    Product,
    PromptTemplate,
    PromptVersion,
    ResearchCache,
    UsageMetric,
)
from app.schemas import AIContentStructuredSchema
from app.security import sanitize_html


def slugify_handle(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return slug[:160] or "collectible-product"


def get_active_template(db: Session, template_id: Optional[int] = None) -> Tuple[PromptTemplate, Optional[PromptVersion]]:
    q = db.query(PromptTemplate)
    if template_id:
        tmpl = q.filter(PromptTemplate.id == template_id).first()
    else:
        tmpl = q.filter(PromptTemplate.is_active.is_(True)).order_by(PromptTemplate.id.asc()).first()
    if not tmpl:
        raise RuntimeError("No prompt template configured in database.")
    ver = (
        db.query(PromptVersion)
        .filter(PromptVersion.template_id == tmpl.id)
        .order_by(PromptVersion.version_number.desc())
        .first()
    )
    return tmpl, ver


def _normalize_tags(raw_tags: List[str], rules: Dict[str, str]) -> List[str]:
    normalized: List[str] = []
    seen: set[str] = set()
    lower_map = {k.lower(): v for k, v in (rules or {}).items()}
    for tag in raw_tags:
        clean = re.sub(r"\s+", " ", (tag or "").strip())
        if not clean:
            continue
        mapped = lower_map.get(clean.lower(), clean)
        key = mapped.lower()
        if key not in seen:
            seen.add(key)
            normalized.append(mapped[:60])
    return normalized[:25]


def _enforce_template_constraints(
    payload: AIContentStructuredSchema,
    tmpl: PromptTemplate,
) -> Tuple[AIContentStructuredSchema, List[str]]:
    warnings: List[str] = []
    forbidden = [w.strip() for w in (tmpl.forbidden_words or []) if w.strip()]

    def scrub(text: str, field_label: str) -> str:
        out = text
        for word in forbidden:
            pattern = re.compile(re.escape(word), re.IGNORECASE)
            if pattern.search(out):
                warnings.append(f"Removed forbidden phrase '{word}' from {field_label}.")
                out = pattern.sub("", out)
        return re.sub(r"\s{2,}", " ", out).strip()

    payload.title = scrub(payload.title, "title")
    payload.short_description = scrub(payload.short_description, "short_description")
    payload.full_description_html = sanitize_html(scrub(payload.full_description_html, "full_description_html"))
    payload.seo_title = scrub(payload.seo_title or payload.title, "seo_title")
    payload.seo_description = scrub(payload.seo_description or payload.short_description, "seo_description")

    if len(payload.seo_title) > tmpl.seo_title_max_len:
        warnings.append(
            f"SEO title length ({len(payload.seo_title)}) exceeds target {tmpl.seo_title_max_len} chars — trimmed cleanly."
        )
        payload.seo_title = payload.seo_title[: tmpl.seo_title_max_len - 1].rstrip() + "…"

    if len(payload.seo_description) > tmpl.seo_desc_max_len:
        warnings.append(
            f"SEO description length ({len(payload.seo_description)}) exceeds target {tmpl.seo_desc_max_len} chars — trimmed cleanly."
        )
        payload.seo_description = payload.seo_description[: tmpl.seo_desc_max_len - 1].rstrip() + "…"

    # Apply category mapping rules
    cat_map = {k.lower(): v for k, v in (tmpl.category_mappings or {}).items()}
    pt_key = payload.product_type.lower()
    for k, mapped_cat in cat_map.items():
        if k in pt_key or k in payload.title.lower():
            payload.category = mapped_cat
            break

    payload.tags = _normalize_tags(payload.tags, tmpl.tag_normalization_rules or {})
    payload.url_handle = slugify_handle(payload.url_handle or payload.title)

    for req_field in tmpl.required_fields or []:
        val = getattr(payload, req_field, None)
        if not val:
            warnings.append(f"Required template field '{req_field}' is empty and needs employee input.")

    return payload, warnings


def _build_deterministic_demo_content(
    product: Product,
    candidate: Optional[IdentificationCandidate],
    tmpl: PromptTemplate,
) -> AIContentStructuredSchema:
    """
    Deterministic, fact-grounded collectible content fixture used in Demo Mode (or when no AI API key is set).
    Uses ONLY verified/candidate facts and employee inputs; marks unverified details explicitly for employee confirmation.
    """
    brand = (candidate.brand if candidate and candidate.brand else product.brand) or "Unconfirmed Brand"
    product_line = (candidate.product_line if candidate and candidate.product_line else None)
    char_name = (candidate.character_name if candidate and candidate.character_name else None)
    franchise = (candidate.franchise if candidate and candidate.franchise else None)
    edition = (candidate.edition if candidate and candidate.edition else None)
    model_num = (candidate.model_number if candidate and candidate.model_number else None)
    scale = (candidate.scale if candidate and candidate.scale else None)
    packaging = (candidate.packaging_type if candidate and candidate.packaging_type else None)
    variant_details = (candidate.variant_details if candidate and candidate.variant_details else None)
    release_year = (candidate.release_year if candidate and candidate.release_year else None)

    if candidate and candidate.confidence_score >= 0.5:
        title = candidate.product_name
        if edition and edition.lower() not in title.lower() and "standard" not in edition.lower():
            title = f"{title} ({edition})"
    else:
        parts = [p for p in [brand if brand != "Unconfirmed Brand" else None, product_line, char_name, f"Collectible ({product.sku})"] if p]
        title = " - ".join(parts) if parts else f"Collectible Toy / Figure - SKU {product.sku}"

    short_parts = [f"Authentic {title}."]
    if packaging:
        short_parts.append(f"Packaged in {packaging.lower()}.")
    short_parts.append(f"Condition: {product.condition}.")
    if product.barcode:
        short_parts.append(f"GTIN/UPC: {product.barcode}.")
    short_desc = " ".join(short_parts)

    features: List[str] = []
    if brand and brand != "Unconfirmed Brand":
        features.append(f"Official {brand} release" + (f" ({product_line} series)" if product_line else ""))
    if franchise or char_name:
        features.append(
            " / ".join([x for x in [f"Franchise: {franchise}" if franchise else None, f"Character: {char_name}" if char_name else None] if x])
        )
    if edition:
        features.append(f"Edition: {edition}")
    if variant_details:
        features.append(f"Packaging & Variant Notes: {variant_details}")
    if scale:
        features.append(f"Scale / Size Class: {scale}")
    if model_num:
        features.append(f"Manufacturer Model Code: {model_num}")
    features.append(f"Recorded Physical Condition: {product.condition}")
    features.append("Photographed directly from physical stock in pure-white 2048x2048px studio resolution (non-generative)")

    li_html = "".join(f"<li>{f}</li>" for f in features)
    notes_html = (
        f"<p><strong>Staff Inspection Notes:</strong> {product.employee_notes}</p>"
        if product.employee_notes
        else ""
    )
    full_html = (
        f"<p>{short_desc}</p>"
        f"<h3>Verified Product Highlights</h3>"
        f"<ul>{li_html}</ul>"
        f"{notes_html}"
        f"<p><em>Photographs show the actual physical product architecture without generative AI alteration.</em></p>"
    )

    product_type = "Action Figure"
    if product_line and "pop" in product_line.lower():
        product_type = "Vinyl Figure"
    elif product_line and "nendoroid" in product_line.lower():
        product_type = "Chibi Collector Figure"
    elif product_line and "masterpiece" in product_line.lower():
        product_type = "Transforming Robot Figure"

    raw_tags = [
        brand if brand != "Unconfirmed Brand" else "",
        product_line or "",
        franchise or "",
        char_name or "",
        edition or "",
        scale or "",
        product.condition,
        f"SKU:{product.sku}",
    ]

    seo_title = f"{title[:44]} | {brand}"[: tmpl.seo_title_max_len]
    seo_desc = f"Shop {title} ({product.condition}). Authentic collectible photographed in-house. SKU {product.sku}."[
        : tmpl.seo_desc_max_len
    ]

    alt_bits = [title, f"({product.condition})", "on pure white background"]
    alt_text = " ".join(alt_bits)[:250]

    confirmations: List[Dict[str, str]] = []
    if not candidate or not candidate.confirmed_by_employee:
        confirmations.append(
            {
                "field": "title",
                "reason": "Product identification candidate has not yet been explicitly confirmed by an employee.",
            }
        )
    if candidate and candidate.conflicting_info:
        confirmations.append(
            {
                "field": "metafields.edition",
                "reason": candidate.conflicting_info[0],
            }
        )
    if not product.barcode:
        confirmations.append(
            {
                "field": "barcode",
                "reason": "No GTIN/UPC barcode entered or decoded from packaging photographs.",
            }
        )
    if brand == "Unconfirmed Brand":
        confirmations.append(
            {
                "field": "vendor",
                "reason": "Brand/vendor could not be verified automatically — enter manufacturer name.",
            }
        )

    metafields = {
        "collectible.brand": brand if brand != "Unconfirmed Brand" else "Requires Confirmation",
        "collectible.product_line": product_line or "Unspecified",
        "collectible.model_number": model_num or "Unspecified",
        "collectible.character": char_name or "Unspecified",
        "collectible.franchise": franchise or "Unspecified",
        "collectible.edition": edition or "Standard / Unverified",
        "collectible.scale": scale or "Unspecified",
        "collectible.packaging_type": packaging or "Unspecified",
        "collectible.release_year": release_year or "Unspecified",
        "collectible.condition_grade": product.condition,
    }

    return AIContentStructuredSchema(
        title=title,
        short_description=short_desc,
        full_description_html=full_html,
        key_features=features,
        product_type=product_type,
        vendor=brand if brand != "Unconfirmed Brand" else "Collectibles Vault",
        category="Toys & Games > Collectibles > Action & Toy Figures",
        tags=[t for t in raw_tags if t],
        seo_title=seo_title,
        seo_description=seo_desc,
        url_handle=slugify_handle(f"{title}-{product.sku}"),
        image_alt_text=alt_text,
        metafields=metafields,
        field_confirmations_needed=confirmations,
    )


def _call_live_llm_content(
    facts_payload: Dict[str, Any],
    tmpl: PromptTemplate,
    ver: Optional[PromptVersion],
) -> Tuple[AIContentStructuredSchema, int, int, str]:
    provider = settings.ai_provider.lower()
    sys_prompt = (
        ver.system_prompt
        if ver
        else "You write factual, zero-hallucination Shopify listings for a toy and collectibles retailer."
    )
    user_prompt = (
        f"Brand Voice: {tmpl.brand_voice}\n"
        f"Title Rule: {tmpl.title_format_rule}\n"
        f"Forbidden Words (NEVER USE): {', '.join(tmpl.forbidden_words or [])}\n"
        f"SEO Limits: title <= {tmpl.seo_title_max_len} chars, description <= {tmpl.seo_desc_max_len} chars.\n"
        f"Verified Product Facts JSON (DO NOT invent facts outside this payload; flag uncertain items in field_confirmations_needed):\n"
        f"{json.dumps(facts_payload, indent=2)}\n\n"
        "Return strictly a JSON object with keys: title, short_description, full_description_html, "
        "key_features (array of strings), product_type, vendor, category, tags (array of strings), "
        "seo_title, seo_description, url_handle, image_alt_text, metafields (object), "
        "field_confirmations_needed (array of {field, reason})."
    )

    if provider == "gemini" and settings.gemini_api_key:
        model = settings.gemini_fast_model
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body = {
            "systemInstruction": {"parts": [{"text": sys_prompt}]},
            "contents": [{"parts": [{"text": user_prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
        }
        with httpx.Client(timeout=25.0) as client:
            resp = client.post(url, params={"key": settings.gemini_api_key}, json=body)
            resp.raise_for_status()
            data = resp.json()
            raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
            parsed = AIContentStructuredSchema.model_validate_json(raw_text)
            usage = data.get("usageMetadata", {})
            return (
                parsed,
                int(usage.get("promptTokenCount", 0)),
                int(usage.get("candidatesTokenCount", 0)),
                f"gemini:{model}",
            )

    if provider == "openai" and settings.openai_api_key:
        model = settings.openai_fast_model
        url = "https://api.openai.com/v1/chat/completions"
        body = {
            "model": model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        with httpx.Client(timeout=25.0) as client:
            resp = client.post(
                url,
                headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                json=body,
            )
            resp.raise_for_status()
            data = resp.json()
            raw_text = data["choices"][0]["message"]["content"]
            parsed = AIContentStructuredSchema.model_validate_json(raw_text)
            usage = data.get("usage", {})
            return (
                parsed,
                int(usage.get("prompt_tokens", 0)),
                int(usage.get("completion_tokens", 0)),
                f"openai:{model}",
            )

    if provider == "claude" and settings.anthropic_api_key:
        model = settings.anthropic_model
        url = "https://api.anthropic.com/v1/messages"
        body = {
            "model": model,
            "max_tokens": 2000,
            "temperature": 0.2,
            "system": sys_prompt,
            "messages": [{"role": "user", "content": user_prompt + "\nOutput raw JSON only."}],
        }
        with httpx.Client(timeout=25.0) as client:
            resp = client.post(
                url,
                headers={
                    "x-api-key": settings.anthropic_api_key,
                    "anthropic-version": "2023-06-01",
                },
                json=body,
            )
            resp.raise_for_status()
            data = resp.json()
            raw_text = data["content"][0]["text"]
            parsed = AIContentStructuredSchema.model_validate_json(raw_text)
            usage = data.get("usage", {})
            return (
                parsed,
                int(usage.get("input_tokens", 0)),
                int(usage.get("output_tokens", 0)),
                f"claude:{model}",
            )

    raise RuntimeError(f"AI provider '{provider}' is selected, but its API key is not configured.")


def generate_product_listing_content(
    db: Session,
    product: Product,
    *,
    template_id: Optional[int] = None,
    overwrite_employee_edits: bool = False,
    job_id: Optional[int] = None,
) -> GeneratedContent:
    t0 = time.perf_counter()
    tmpl, ver = get_active_template(db, template_id=template_id)

    selected_cand = next(
        (c for c in product.candidates if c.is_selected),
        product.candidates[0] if product.candidates else None,
    )

    facts_payload = {
        "sku": product.sku,
        "barcode": product.barcode,
        "price": product.price,
        "condition": product.condition,
        "employee_brand": product.brand,
        "employee_notes": product.employee_notes,
        "candidate": {
            "product_name": selected_cand.product_name if selected_cand else None,
            "brand": selected_cand.brand if selected_cand else None,
            "manufacturer": selected_cand.manufacturer if selected_cand else None,
            "product_line": selected_cand.product_line if selected_cand else None,
            "model_number": selected_cand.model_number if selected_cand else None,
            "character_name": selected_cand.character_name if selected_cand else None,
            "franchise": selected_cand.franchise if selected_cand else None,
            "edition": selected_cand.edition if selected_cand else None,
            "variant_details": selected_cand.variant_details if selected_cand else None,
            "scale": selected_cand.scale if selected_cand else None,
            "packaging_type": selected_cand.packaging_type if selected_cand else None,
            "release_year": selected_cand.release_year if selected_cand else None,
            "confirmed_by_employee": selected_cand.confirmed_by_employee if selected_cand else False,
            "conflicting_info": selected_cand.conflicting_info if selected_cand else [],
        },
        "template_version": ver.id if ver else tmpl.current_version,
    }

    is_demo_fixture = True
    provider_used = "demo_fixture"
    p_tok = 0
    c_tok = 0
    cache_hit = False

    if not settings.demo_mode and settings.ai_provider in ("gemini", "openai", "claude"):
        cache_hash = hashlib.sha256(
            json.dumps({"provider": settings.ai_provider, "facts": facts_payload}, sort_keys=True).encode("utf-8")
        ).hexdigest()
        now = datetime.now(timezone.utc)
        cached_ai = (
            db.query(ResearchCache)
            .filter(ResearchCache.cache_key == f"ai:{cache_hash}", ResearchCache.expires_at > now)
            .first()
        )
        if cached_ai:
            structured = AIContentStructuredSchema.model_validate(cached_ai.payload_json["content"])
            provider_used = cached_ai.payload_json.get("provider_used", settings.ai_provider)
            is_demo_fixture = False
            cache_hit = True
        else:
            try:
                structured, p_tok, c_tok, provider_used = _call_live_llm_content(facts_payload, tmpl, ver)
                is_demo_fixture = False
                db.add(
                    ResearchCache(
                        cache_namespace="ai_content",
                        cache_key=f"ai:{cache_hash}",
                        payload_json={"content": structured.model_dump(), "provider_used": provider_used},
                        expires_at=datetime.fromtimestamp(now.timestamp() + 86400 * 3, tz=timezone.utc),
                    )
                )
            except ValidationError as ve:
                raise ValueError(f"AI response failed structured schema validation: {ve}") from ve
    else:
        structured = _build_deterministic_demo_content(product, selected_cand, tmpl)

    structured, constraint_warnings = _enforce_template_constraints(structured, tmpl)

    existing = product.generated_content
    content_fields = [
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

    if not existing:
        existing = GeneratedContent(
            product_id=product.id,
            prompt_version_id=ver.id if ver else None,
            provider_used=provider_used,
            is_demo_fixture=is_demo_fixture,
            employee_edited_fields=[],
            revision_history=[],
        )
        for f in content_fields:
            setattr(existing, f, getattr(structured, f))
        existing.field_confirmations_needed = structured.field_confirmations_needed
        existing.validation_warnings = constraint_warnings
        db.add(existing)
    else:
        # Snapshot previous state into revision_history before updating non-locked fields
        snapshot = {f: getattr(existing, f) for f in content_fields}
        history = list(existing.revision_history or [])
        history.append(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "reason": "full_regeneration",
                "snapshot": snapshot,
            }
        )
        existing.revision_history = history[-15:]

        locked = set() if overwrite_employee_edits else set(existing.employee_edited_fields or [])
        for f in content_fields:
            if f not in locked:
                setattr(existing, f, getattr(structured, f))
        if overwrite_employee_edits:
            existing.employee_edited_fields = []
        existing.prompt_version_id = ver.id if ver else None
        existing.provider_used = provider_used
        existing.is_demo_fixture = is_demo_fixture
        existing.field_confirmations_needed = structured.field_confirmations_needed
        existing.validation_warnings = constraint_warnings

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    est_cost = 0.0 if is_demo_fixture or cache_hit else round((p_tok * 0.00000015) + (c_tok * 0.0000006), 6)
    db.add(
        UsageMetric(
            product_id=product.id,
            job_id=job_id,
            operation_type="content_generation",
            provider=provider_used,
            model_name=provider_used,
            is_estimated_cost=True,
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            estimated_cost_usd=est_cost,
            duration_ms=elapsed_ms,
            cache_hit=cache_hit,
            success=True,
        )
    )
    db.flush()
    return existing


def regenerate_single_field(
    db: Session,
    product: Product,
    field_name: str,
    *,
    overwrite_employee_edit: bool = False,
    template_id: Optional[int] = None,
) -> GeneratedContent:
    allowed_fields = {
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
    }
    if field_name not in allowed_fields:
        raise ValueError(f"Unsupported field '{field_name}' for selective regeneration.")

    existing = product.generated_content
    if not existing:
        return generate_product_listing_content(
            db, product, template_id=template_id, overwrite_employee_edits=overwrite_employee_edit
        )

    edited_set = set(existing.employee_edited_fields or [])
    if field_name in edited_set and not overwrite_employee_edit:
        raise PermissionError(
            f"Field '{field_name}' contains manual employee edits. Confirm overwrite to regenerate this field."
        )

    tmpl, ver = get_active_template(db, template_id=template_id)
    selected_cand = next(
        (c for c in product.candidates if c.is_selected),
        product.candidates[0] if product.candidates else None,
    )

    if not settings.demo_mode and settings.ai_provider in ("gemini", "openai", "claude"):
        facts_payload = {
            "sku": product.sku,
            "barcode": product.barcode,
            "condition": product.condition,
            "employee_brand": product.brand,
            "employee_notes": product.employee_notes,
            "target_field": field_name,
            "candidate_name": selected_cand.product_name if selected_cand else None,
        }
        fresh, _, _, provider_used = _call_live_llm_content(facts_payload, tmpl, ver)
        is_demo = False
    else:
        fresh = _build_deterministic_demo_content(product, selected_cand, tmpl)
        provider_used = "demo_fixture"
        is_demo = True

    fresh, warnings = _enforce_template_constraints(fresh, tmpl)

    history = list(existing.revision_history or [])
    history.append(
        {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "reason": f"regenerate_field:{field_name}",
            "field": field_name,
            "previous_value": getattr(existing, field_name),
        }
    )
    existing.revision_history = history[-15:]
    setattr(existing, field_name, getattr(fresh, field_name))

    if field_name in edited_set:
        edited_set.remove(field_name)
        existing.employee_edited_fields = sorted(edited_set)

    existing.provider_used = provider_used
    existing.is_demo_fixture = is_demo
    existing.validation_warnings = warnings
    db.flush()
    return existing
