import base64
import json
from pathlib import Path
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.models import IdentificationCandidate, Product, ResearchEvidence, UsageMetric
from app.services.barcode_ocr import (
    DetectedBarcode,
    decode_barcodes_from_image,
    extract_packaging_identifiers_from_clues,
)
from app.services.image_pipeline import create_ai_preview_bytes
from app.services.research import lookup_product_research


def _call_live_vision_identification(
    image_path: Path,
    employee_clues: Dict[str, Any],
) -> Tuple[Optional[Dict[str, Any]], int, int, str]:
    """
    Calls configured Gemini or OpenAI vision model using a downscaled 1024px JPEG preview.
    Strictly instructs the model NEVER to invent specifications, safety certifications, rarity, or URLs.
    Returns (parsed_json_or_none, prompt_tokens, completion_tokens, model_used).
    """
    provider = settings.ai_provider.lower()
    preview_bytes = create_ai_preview_bytes(image_path, max_side=1024)
    b64_img = base64.b64encode(preview_bytes).decode("ascii")

    prompt = (
        "You are a toy and collectible product identification specialist. Inspect the photograph and extract ONLY "
        "visibly verifiable attributes. Do NOT guess safety certifications, age ratings, rarity, or value. "
        "If edition or variant is ambiguous, return multiple candidates and list missing_info.\n"
        f"Employee intake clues: {json.dumps(employee_clues)}\n"
        "Respond strictly with JSON matching:\n"
        '{"candidates": [{"product_name": "", "brand": null, "manufacturer": null, "product_line": null, '
        '"model_number": null, "character_name": null, "franchise": null, "edition": null, "variant_details": null, '
        '"color": null, "scale": null, "packaging_type": null, "visible_condition": null, "confidence_score": 0.7, '
        '"supporting_evidence": [], "conflicting_info": [], "missing_info": []}], '
        '"ocr_observations": []}'
    )

    if provider == "gemini" and settings.gemini_api_key:
        model = settings.gemini_fast_model
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body = {
            "contents": [
                {
                    "parts": [
                        {"text": prompt},
                        {"inline_data": {"mime_type": "image/jpeg", "data": b64_img}},
                    ]
                }
            ],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
        }
        with httpx.Client(timeout=25.0) as client:
            resp = client.post(url, params={"key": settings.gemini_api_key}, json=body)
            resp.raise_for_status()
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            usage = data.get("usageMetadata", {})
            return (
                json.loads(text),
                int(usage.get("promptTokenCount", 0)),
                int(usage.get("candidatesTokenCount", 0)),
                f"gemini:{model}",
            )

    if provider == "openai" and settings.openai_api_key:
        model = settings.openai_fast_model
        url = "https://api.openai.com/v1/chat/completions"
        body = {
            "model": model,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_img}", "detail": "low"}},
                    ],
                }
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
            text = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {})
            return (
                json.loads(text),
                int(usage.get("prompt_tokens", 0)),
                int(usage.get("completion_tokens", 0)),
                f"openai:{model}",
            )

    return None, 0, 0, "none"


def run_product_identification(
    db: Session,
    product: Product,
    job_id: Optional[int] = None,
) -> Dict[str, Any]:
    """
    7-Stage Priority Product Identification Pipeline:
    1. Employee-provided barcode / GTIN
    2. Barcode detected from photographs (ZXing-CPP + GS1 checksum verification)
    3. Packaging identifier / OCR extraction
    4. Brand and model identifiers
    5. Visual product recognition (configured live Vision AI or honest Demo Fixture fallback)
    6. Configured online research / catalog lookup with provenance
    7. Employee confirmation flag
    """
    t0 = time.perf_counter()
    storage_root = settings.storage_path

    # Clear prior unconfirmed candidates & evidence on re-identification
    db.query(IdentificationCandidate).filter(IdentificationCandidate.product_id == product.id).delete()
    db.query(ResearchEvidence).filter(ResearchEvidence.product_id == product.id).delete()
    db.flush()

    evidence_rows: List[ResearchEvidence] = []

    def add_evidence(
        key: str,
        val: Optional[str],
        prov: str,
        source: str,
        url: Optional[str] = None,
        needs_conf: bool = False,
    ) -> None:
        if not val:
            return
        evidence_rows.append(
            ResearchEvidence(
                product_id=product.id,
                fact_key=key,
                fact_value=str(val),
                provenance_type=prov,
                source_name=source,
                source_url=url,
                needs_confirmation=needs_conf,
            )
        )

    # Stage 1: Employee-provided attributes
    effective_barcode = product.barcode or None
    barcode_stage = "employee_gtin" if effective_barcode else None
    if product.barcode:
        add_evidence("gtin_barcode", product.barcode, "employee_provided", "Employee Intake Form")
    if product.brand:
        add_evidence("brand", product.brand, "employee_provided", "Employee Intake Form")
    add_evidence("condition", product.condition, "employee_provided", "Employee Intake Form")
    add_evidence("sku", product.sku, "employee_provided", "Employee Intake Form")

    # Stage 2: Scan all uploaded original images for physical barcodes
    detected_barcodes: List[DetectedBarcode] = []
    for orig in product.original_images:
        abs_img = storage_root / orig.storage_rel_path
        found = decode_barcodes_from_image(abs_img)
        detected_barcodes.extend(found)

    photo_gtin: Optional[str] = None
    barcode_conflict: Optional[str] = None
    for db_code in detected_barcodes:
        if db_code.is_valid_gtin:
            photo_gtin = db_code.normalized_gtin
            add_evidence(
                "photo_barcode",
                f"{db_code.normalized_gtin} ({db_code.symbology})",
                "photo_extracted",
                f"Decoded from photograph ({Path(db_code.source_image_path).name})",
            )
            if effective_barcode and effective_barcode != photo_gtin:
                barcode_conflict = (
                    f"Employee-entered barcode ({effective_barcode}) differs from barcode decoded on box ({photo_gtin})."
                )
            elif not effective_barcode:
                effective_barcode = photo_gtin
                barcode_stage = "photo_barcode"
                product.barcode = photo_gtin
            break

    # Stage 3 & 4: Packaging / filename / intake notes structured identifier extraction
    filenames = [img.original_filename for img in product.original_images]
    clue_info = extract_packaging_identifiers_from_clues(
        filenames=filenames,
        employee_notes=product.employee_notes,
        brand_hint=product.brand,
    )
    model_numbers = clue_info["detected_model_numbers"]
    for m in model_numbers:
        add_evidence("model_number_clue", m, "employee_provided", "Intake Metadata / Packaging Code")

    # Stage 5: Optional Live Vision AI Recognition (when Gemini or OpenAI is configured and live)
    vision_candidates_raw: List[Dict[str, Any]] = []
    used_live_vision = False
    vision_model_used = "demo_fixture"
    if (
        not settings.demo_mode
        and settings.ai_provider in ("gemini", "openai")
        and product.original_images
    ):
        primary_orig = next(
            (im for im in product.original_images if im.is_primary), product.original_images[0]
        )
        primary_path = storage_root / primary_orig.storage_rel_path
        if primary_path.exists():
            try:
                v_start = time.perf_counter()
                parsed_v, p_tok, c_tok, v_model = _call_live_vision_identification(
                    primary_path,
                    {
                        "sku": product.sku,
                        "barcode": effective_barcode,
                        "brand": product.brand,
                        "condition": product.condition,
                        "notes": product.employee_notes,
                    },
                )
                v_ms = int((time.perf_counter() - v_start) * 1000)
                if parsed_v:
                    used_live_vision = True
                    vision_model_used = v_model
                    vision_candidates_raw = parsed_v.get("candidates") or []
                    for obs in (parsed_v.get("ocr_observations") or [])[:6]:
                        add_evidence("packaging_ocr", str(obs), "photo_extracted", f"Vision OCR ({v_model})", needs_conf=True)
                    est_cost = round((p_tok * 0.00000015) + (c_tok * 0.0000006), 6)
                    db.add(
                        UsageMetric(
                            product_id=product.id,
                            job_id=job_id,
                            operation_type="identification_vision",
                            provider=settings.ai_provider,
                            model_name=v_model,
                            is_estimated_cost=True,
                            prompt_tokens=p_tok,
                            completion_tokens=c_tok,
                            estimated_cost_usd=est_cost,
                            duration_ms=v_ms,
                            cache_hit=False,
                            success=True,
                        )
                    )
            except Exception as exc:
                add_evidence(
                    "vision_provider_warning",
                    f"Live vision model unavailable ({str(exc)[:120]}); falling back to barcode/catalog matching.",
                    "unverified",
                    "Identification Pipeline",
                    needs_conf=True,
                )

    # Stage 6: Configured Online Research / Reference Catalog Lookup
    query_terms = " ".join(
        filter(
            None,
            [
                product.sku,
                product.brand,
                product.employee_notes,
                " ".join(filenames),
            ],
        )
    )
    research_res = lookup_product_research(
        db,
        barcode=effective_barcode,
        brand=product.brand,
        model_numbers=model_numbers,
        query_terms=query_terms,
    )

    candidates_out: List[IdentificationCandidate] = []
    catalog_matches = research_res.get("matches") or []

    # Build structured candidates from catalog research first (highest factual reliability)
    for idx, m in enumerate(catalog_matches):
        conflicts: List[str] = []
        if barcode_conflict:
            conflicts.append(barcode_conflict)
        if len(catalog_matches) > 1:
            sibling_editions = [
                other["edition"]
                for j, other in enumerate(catalog_matches)
                if j != idx and other.get("character_name") == m.get("character_name")
            ]
            if sibling_editions:
                conflicts.append(
                    f"Visually similar variant(s) exist ({', '.join(sibling_editions[:2])}). Confirm box sticker/slipcase edition before publishing."
                )

        missing: List[str] = [
            "Manufacturer age rating / safety certifications not inferred (verify physical box back if required)",
        ]
        if not effective_barcode:
            missing.append("Physical GTIN/UPC barcode not scanned — confirm against box bottom")

        stage = barcode_stage or ("brand_model" if model_numbers else "catalog_research")
        raw_score = float(m.get("score", 60))
        heur_conf = min(0.95 if effective_barcode and len(catalog_matches) == 1 else 0.84, max(0.42, raw_score / 120.0))

        src_refs = []
        if m.get("source_url"):
            src_refs.append({"name": m["source_name"], "url": m["source_url"]})
        else:
            src_refs.append({"name": m["source_name"], "url": ""})

        cand = IdentificationCandidate(
            product_id=product.id,
            rank=len(candidates_out) + 1,
            stage_source=stage,
            product_name=m["product_name"],
            brand=m.get("brand") or product.brand,
            manufacturer=m.get("manufacturer"),
            product_line=m.get("product_line"),
            model_number=m.get("model_number"),
            barcode=m.get("barcode") or effective_barcode,
            character_name=m.get("character_name"),
            franchise=m.get("franchise"),
            edition=m.get("edition"),
            variant_details=m.get("variant_details"),
            color=m.get("color"),
            scale=m.get("scale"),
            packaging_type=m.get("packaging_type"),
            visible_condition=product.condition,
            release_year=m.get("release_year"),
            confidence_score=round(heur_conf, 2),
            is_heuristic_confidence=True,
            is_demo_fixture=not research_res.get("live_research_performed", False),
            supporting_evidence=m.get("match_reasons") or ["Matched reference catalog attributes"],
            source_references=src_refs,
            conflicting_info=conflicts,
            missing_info=missing,
            is_selected=(len(candidates_out) == 0),
            confirmed_by_employee=False,
        )
        candidates_out.append(cand)

        if idx == 0:
            prov_tag = "verified_fact" if research_res.get("live_research_performed") else "ai_inferred"
            src_label = m["source_name"]
            add_evidence("product_name", m["product_name"], prov_tag, src_label, m.get("source_url"), needs_conf=len(catalog_matches) > 1)
            add_evidence("product_line", m.get("product_line"), prov_tag, src_label, m.get("source_url"))
            add_evidence("model_number", m.get("model_number"), prov_tag, src_label, m.get("source_url"))
            add_evidence("edition", m.get("edition"), prov_tag, src_label, m.get("source_url"), needs_conf=True)
            add_evidence("scale", m.get("scale"), prov_tag, src_label, m.get("source_url"))
            add_evidence("packaging_type", m.get("packaging_type"), prov_tag, src_label, m.get("source_url"))

    # Append live Vision AI candidates if any were returned
    for v_cand in vision_candidates_raw[:3]:
        cand = IdentificationCandidate(
            product_id=product.id,
            rank=len(candidates_out) + 1,
            stage_source="visual_ai",
            product_name=v_cand.get("product_name") or "Unverified Collectible Product",
            brand=v_cand.get("brand") or product.brand,
            manufacturer=v_cand.get("manufacturer"),
            product_line=v_cand.get("product_line"),
            model_number=v_cand.get("model_number"),
            barcode=effective_barcode,
            character_name=v_cand.get("character_name"),
            franchise=v_cand.get("franchise"),
            edition=v_cand.get("edition"),
            variant_details=v_cand.get("variant_details"),
            color=v_cand.get("color"),
            scale=v_cand.get("scale"),
            packaging_type=v_cand.get("packaging_type"),
            visible_condition=v_cand.get("visible_condition") or product.condition,
            confidence_score=round(float(v_cand.get("confidence_score") or 0.62), 2),
            is_heuristic_confidence=True,
            is_demo_fixture=False,
            supporting_evidence=v_cand.get("supporting_evidence") or ["Extracted visually from product photograph"],
            source_references=[{"name": f"AI Vision ({vision_model_used})", "url": ""}],
            conflicting_info=v_cand.get("conflicting_info") or ([barcode_conflict] if barcode_conflict else []),
            missing_info=v_cand.get("missing_info") or ["Requires employee verification against physical packaging"],
            is_selected=(len(candidates_out) == 0),
            confirmed_by_employee=False,
        )
        candidates_out.append(cand)

    # Honest fallback when neither barcode/catalog nor live vision matched a known collectible:
    # NEVER fabricate specifications — create an explicit "Requires Employee Identification Confirmation" candidate!
    if not candidates_out:
        inferred_brand = product.brand or "Unconfirmed Brand"
        inferred_model = model_numbers[0] if model_numbers else None
        base_title_parts = [p for p in [product.brand, inferred_model, f"Collectible Item ({product.sku})"] if p]
        fallback_name = " ".join(base_title_parts)
        supporting = [f"Employee SKU: {product.sku}", f"Condition: {product.condition}"]
        if effective_barcode:
            supporting.append(f"Validated GTIN/Barcode: {effective_barcode}")
        if clue_info["detected_edition"]:
            supporting.append(f"Edition clue: {clue_info['detected_edition']}")

        cand = IdentificationCandidate(
            product_id=product.id,
            rank=1,
            stage_source=barcode_stage or "employee_confirmation_required",
            product_name=fallback_name,
            brand=product.brand,
            manufacturer=product.brand,
            product_line=None,
            model_number=inferred_model,
            barcode=effective_barcode,
            character_name=None,
            franchise=None,
            edition=clue_info["detected_edition"],
            variant_details="Exact collectible variant not found in local demo catalog; employee confirmation required",
            scale=clue_info["detected_scale"],
            packaging_type=None,
            visible_condition=product.condition,
            confidence_score=0.38,
            is_heuristic_confidence=True,
            is_demo_fixture=True,
            supporting_evidence=supporting,
            source_references=[
                {
                    "name": "No live research provider configured (Demo Mode honest fallback)",
                    "url": "",
                }
            ],
            conflicting_info=[barcode_conflict] if barcode_conflict else [],
            missing_info=[
                "Exact product title and franchise require employee confirmation",
                "Product line, release year, and packaging type unverified",
                "No online research performed (research provider is in Demo Mode)",
            ],
            is_selected=True,
            confirmed_by_employee=False,
        )
        candidates_out.append(cand)
        add_evidence(
            "identification_status",
            "No exact match in local demo catalog; flagged for mandatory employee confirmation without fabricating specs.",
            "unverified",
            "Identification Engine",
            needs_conf=True,
        )

    for c in candidates_out:
        db.add(c)
    for ev in evidence_rows:
        db.add(ev)

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    db.add(
        UsageMetric(
            product_id=product.id,
            job_id=job_id,
            operation_type="identification",
            provider=research_res.get("provider_used", "local"),
            model_name=vision_model_used if used_live_vision else "deterministic_pipeline",
            is_estimated_cost=True,
            prompt_tokens=0,
            completion_tokens=0,
            estimated_cost_usd=0.0,
            duration_ms=elapsed_ms,
            cache_hit=bool(research_res.get("cache_hit", False)),
            success=True,
        )
    )
    db.flush()

    return {
        "candidate_count": len(candidates_out),
        "detected_barcodes": [b.normalized_gtin or b.text for b in detected_barcodes],
        "live_research_performed": research_res.get("live_research_performed", False),
        "live_vision_used": used_live_vision,
        "duration_ms": elapsed_ms,
    }
