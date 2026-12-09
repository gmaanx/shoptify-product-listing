from difflib import SequenceMatcher
import re
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.models import DuplicateMatch, OriginalImage, Product
from app.schemas import normalize_sku
from app.services.image_pipeline import hamming_distance_hex
from app.services.shopify_adapter import query_shopify_catalog_candidates


def _title_similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    ca = re.sub(r"[^a-z0-9\s]", " ", a.lower())
    cb = re.sub(r"[^a-z0-9\s]", " ", b.lower())
    seq_ratio = SequenceMatcher(None, ca, cb).ratio()
    tok_a = {t for t in ca.split() if len(t) > 2}
    tok_b = {t for t in cb.split() if len(t) > 2}
    if not tok_a or not tok_b:
        return seq_ratio
    jaccard = len(tok_a & tok_b) / float(len(tok_a | tok_b))
    return round((seq_ratio * 0.55) + (jaccard * 0.45), 3)


def _extract_product_summary(product: Product) -> Dict[str, Any]:
    cand = next((c for c in product.candidates if c.is_selected), product.candidates[0] if product.candidates else None)
    title = (
        (product.generated_content.title if product.generated_content and product.generated_content.title else None)
        or (cand.product_name if cand else None)
        or f"{product.brand or ''} {product.sku}".strip()
    )
    return {
        "title": title,
        "brand": (cand.brand if cand and cand.brand else product.brand) or "",
        "model_number": (cand.model_number if cand and cand.model_number else "") or "",
        "edition": (cand.edition if cand and cand.edition else "") or "",
        "phashes": [im.phash for im in product.original_images if im.phash],
    }


def _evaluate_pair(
    target: Product,
    target_meta: Dict[str, Any],
    other_sku: str,
    other_barcode: Optional[str],
    other_title: str,
    other_brand: str,
    other_model: str,
    other_edition: str,
    other_phashes: List[str],
    other_condition: str = "",
) -> Tuple[str, float, List[str], Dict[str, Any]]:
    reasons: List[str] = []
    signals: Dict[str, Any] = {}
    score = 0.0

    t_norm_sku = normalize_sku(target.sku)
    o_norm_sku = normalize_sku(other_sku)

    exact_sku = bool(target.sku and other_sku and target.sku.strip() == other_sku.strip())
    norm_sku = bool(t_norm_sku and o_norm_sku and t_norm_sku == o_norm_sku)
    exact_barcode = bool(target.barcode and other_barcode and target.barcode.strip() == other_barcode.strip())

    edition_differs = bool(
        target_meta["edition"]
        and other_edition
        and target_meta["edition"].strip().lower() != other_edition.strip().lower()
    ) or (
        "chase" in (target.sku.lower() + " " + target_meta["title"].lower())
        and "chase" not in (other_sku.lower() + " " + other_title.lower())
    )
    condition_differs = bool(
        other_condition and target.condition.strip().lower() != other_condition.strip().lower()
    )

    if exact_sku:
        reasons.append(f"Exact SKU collision ('{target.sku}')")
        signals["exact_sku"] = True
        score = max(score, 1.0)
    elif norm_sku:
        reasons.append(f"Normalized SKU match ('{target.sku}' vs '{other_sku}')")
        signals["normalized_sku"] = True
        score = max(score, 0.94)

    if exact_barcode:
        if edition_differs:
            reasons.append(
                f"Shared GTIN/UPC barcode ({target.barcode}) across distinct collectible edition/chase variant"
            )
            signals["shared_barcode_variant"] = True
            score = max(score, 0.78)
        else:
            reasons.append(f"Exact GTIN/Barcode match ({target.barcode})")
            signals["exact_barcode"] = True
            score = max(score, 0.95)

    if (
        target_meta["brand"]
        and other_brand
        and target_meta["brand"].lower() == other_brand.lower()
        and target_meta["model_number"]
        and other_model
        and target_meta["model_number"].upper() == other_model.upper()
    ):
        reasons.append(f"Matching Brand + Model Number ({target_meta['brand']} / {target_meta['model_number']})")
        signals["brand_model_match"] = True
        score = max(score, 0.86)

    title_sim = _title_similarity(target_meta["title"], other_title)
    if title_sim >= 0.72:
        reasons.append(f"High product title similarity ({int(title_sim * 100)}%)")
        signals["title_similarity"] = title_sim
        score = max(score, round(title_sim, 2))

    min_hamming = 64
    for h1 in target_meta["phashes"]:
        for h2 in other_phashes:
            dist = hamming_distance_hex(h1, h2)
            if dist < min_hamming:
                min_hamming = dist
    if min_hamming <= 8:
        reasons.append(f"Perceptual photograph hash match (dHash Hamming distance {min_hamming}/64)")
        signals["image_phash_distance"] = min_hamming
        score = max(score, 0.90 if min_hamming <= 3 else 0.76)

    if not reasons:
        return "no_duplicate", 0.0, [], {}

    # Classification logic with collectible variant awareness
    if exact_sku or (norm_sku and not edition_differs):
        classification = "exact_duplicate"
    elif exact_barcode and not edition_differs and not condition_differs:
        classification = "exact_duplicate"
    elif edition_differs or condition_differs:
        classification = "similar_variant"
        if condition_differs:
            reasons.append(f"Condition differs ('{target.condition}' vs '{other_condition}')")
    elif score >= 0.80:
        classification = "potential_duplicate"
    else:
        classification = "similar_variant"

    return classification, round(score, 2), reasons, signals


def run_duplicate_detection(db: Session, product: Product) -> Dict[str, Any]:
    """
    Runs multi-signal duplicate detection against both local products and the configured/simulated Shopify catalog.
    Preserves prior authorized conflict resolutions if the same target entity was already reviewed.
    """
    prior_resolutions: Dict[str, Tuple[str, Optional[int], Optional[str]]] = {}
    for old_m in product.duplicate_matches:
        key = f"{old_m.source_type}:{old_m.matched_product_id or old_m.external_shopify_id}:{old_m.classification}"
        if old_m.resolution_status != "unresolved":
            prior_resolutions[key] = (old_m.resolution_status, old_m.resolved_by_id, old_m.resolution_note)

    db.query(DuplicateMatch).filter(DuplicateMatch.product_id == product.id).delete()
    db.flush()

    target_meta = _extract_product_summary(product)
    new_matches: List[DuplicateMatch] = []

    # 1. Compare against existing local products
    other_products = (
        db.query(Product)
        .filter(Product.id != product.id, Product.status != "cancelled")
        .all()
    )
    for other in other_products:
        other_meta = _extract_product_summary(other)
        classification, score, reasons, signals = _evaluate_pair(
            product,
            target_meta,
            other_sku=other.sku,
            other_barcode=other.barcode,
            other_title=other_meta["title"],
            other_brand=other_meta["brand"],
            other_model=other_meta["model_number"],
            other_edition=other_meta["edition"],
            other_phashes=other_meta["phashes"],
            other_condition=other.condition,
        )
        if classification != "no_duplicate":
            res_key = f"local_db:{other.id}:{classification}"
            res_status, res_by, res_note = prior_resolutions.get(res_key, ("unresolved", None, None))
            new_matches.append(
                DuplicateMatch(
                    product_id=product.id,
                    matched_product_id=other.id,
                    source_type="local_db",
                    matched_title=other_meta["title"],
                    matched_sku=other.sku,
                    matched_barcode=other.barcode,
                    classification=classification,
                    similarity_score=score,
                    reasons=reasons,
                    signals=signals,
                    resolution_status=res_status,
                    resolved_by_id=res_by,
                    resolution_note=res_note,
                )
            )

    # 2. Compare against Shopify Catalog (Live GraphQL or Simulated Demo Shopify Catalog)
    shopify_records = query_shopify_catalog_candidates(
        db,
        sku=product.sku,
        barcode=product.barcode,
        title_query=target_meta["title"],
    )
    already_matched_skus = {m.matched_sku for m in new_matches if m.matched_sku}
    for s_rec in shopify_records:
        if s_rec.get("sku") in already_matched_skus and s_rec.get("source") == "local_submission":
            continue
        classification, score, reasons, signals = _evaluate_pair(
            product,
            target_meta,
            other_sku=s_rec.get("sku") or "",
            other_barcode=s_rec.get("barcode"),
            other_title=s_rec.get("title") or "",
            other_brand=s_rec.get("vendor") or "",
            other_model=s_rec.get("model_number") or "",
            other_edition=s_rec.get("edition") or "",
            other_phashes=[],
        )
        if classification != "no_duplicate":
            ext_id = s_rec.get("shopify_gid") or s_rec.get("sku")
            res_key = f"shopify_catalog:{ext_id}:{classification}"
            res_status, res_by, res_note = prior_resolutions.get(res_key, ("unresolved", None, None))
            reasons = [*reasons, f"Found in {'Demo Simulated' if s_rec.get('is_simulated') else 'Live'} Shopify Catalog ({ext_id})"]
            new_matches.append(
                DuplicateMatch(
                    product_id=product.id,
                    external_shopify_id=ext_id,
                    source_type="shopify_catalog",
                    matched_title=s_rec.get("title") or "Shopify Product",
                    matched_sku=s_rec.get("sku"),
                    matched_barcode=s_rec.get("barcode"),
                    classification=classification,
                    similarity_score=score,
                    reasons=reasons,
                    signals=signals,
                    resolution_status=res_status,
                    resolved_by_id=res_by,
                    resolution_note=res_note,
                )
            )

    for m in new_matches:
        db.add(m)

    unresolved = [m for m in new_matches if m.resolution_status == "unresolved"]
    blocked = [m for m in new_matches if m.resolution_status == "blocked"]

    if blocked or any(m.classification == "exact_duplicate" for m in unresolved):
        overall = "exact_duplicate"
    elif any(m.classification == "potential_duplicate" for m in unresolved):
        overall = "potential_duplicate"
    elif any(m.classification == "similar_variant" for m in unresolved):
        overall = "similar_variant"
    else:
        overall = "no_duplicate"

    product.duplicate_status = overall
    db.flush()

    return {
        "overall_classification": overall,
        "match_count": len(new_matches),
        "unresolved_count": len(unresolved),
    }
