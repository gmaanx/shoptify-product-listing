from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
from typing import Any, Dict, List, Optional

import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.models import ResearchCache
from app.security import validate_outbound_url


# Realistic Demo Toy & Collectibles Reference Catalog (clearly labeled as local demo catalog fixtures)
DEMO_REFERENCE_CATALOG: List[Dict[str, Any]] = [
    {
        "catalog_id": "CAT-SHF-GOKU-SROE",
        "barcode": "4573102551245",
        "sku_example": "BAN-SHF-55124",
        "product_name": "Bandai Tamashii Nations S.H.Figuarts Son Goku (A Saiyan Raised on Earth)",
        "brand": "Bandai Tamashii Nations",
        "manufacturer": "Bandai Spirits",
        "product_line": "S.H.Figuarts",
        "model_number": "BAS55124",
        "character_name": "Son Goku",
        "franchise": "Dragon Ball Z",
        "edition": "Standard Retail Reissue",
        "variant_details": "Orange Gi with Tamashii Quality foil sticker on window box",
        "color": "Orange / Blue",
        "scale": "1/12 (Approx. 140mm)",
        "packaging_type": "Collector Window Box",
        "release_year": "2023",
        "keywords": ["goku", "saiyan", "figuarts", "bandai", "bas55124", "dragon", "shf"],
        "existing_in_demo_shopify": False,
    },
    {
        "catalog_id": "CAT-SHF-GOKU-SDCC",
        "barcode": "4573102618993",
        "sku_example": "BAN-SHF-SDCC-GOKU",
        "product_name": "Bandai Tamashii Nations S.H.Figuarts Son Goku (Event Exclusive Metallic Color Edition)",
        "brand": "Bandai Tamashii Nations",
        "manufacturer": "Bandai Spirits",
        "product_line": "S.H.Figuarts",
        "model_number": "BAS61899",
        "character_name": "Son Goku",
        "franchise": "Dragon Ball Z",
        "edition": "Convention Event Exclusive",
        "variant_details": "Metallic pearl shading Gi with black monochrome outer slipcase",
        "color": "Metallic Orange / Navy",
        "scale": "1/12 (Approx. 140mm)",
        "packaging_type": "Slipcase Collector Window Box",
        "release_year": "2022",
        "keywords": ["goku", "saiyan", "figuarts", "bandai", "exclusive", "metallic", "sdcc"],
        "existing_in_demo_shopify": False,
    },
    {
        "catalog_id": "CAT-SWBS-MANDO-01",
        "barcode": "5010993754793",
        "sku_example": "HAS-SWBS-E9358",
        "product_name": "Hasbro Star Wars The Black Series The Mandalorian (Beskar Armor) 6-Inch Action Figure",
        "brand": "Hasbro",
        "manufacturer": "Hasbro",
        "product_line": "Star Wars: The Black Series",
        "model_number": "E9358",
        "character_name": "Din Djarin (The Mandalorian)",
        "franchise": "Star Wars",
        "edition": "Galaxy Packaging #01",
        "variant_details": "Single-carded Orange mural side-art box with Amban phase-pulse blaster & jetpack",
        "color": "Silver Beskar / Brown",
        "scale": "6-inch (1/12)",
        "packaging_type": "Angled Mural Window Box",
        "release_year": "2020",
        "keywords": ["mandalorian", "beskar", "black series", "hasbro", "e9358", "star wars", "mando"],
        "existing_in_demo_shopify": True,
        "demo_shopify_gid": "gid://shopify/Product/880100101",
        "demo_shopify_sku": "HAS-SWBS-E9358",
    },
    {
        "catalog_id": "CAT-SWBS-MANDO-DLX",
        "barcode": "5010993796953",
        "sku_example": "HAS-SWBS-F0893",
        "product_name": "Hasbro Star Wars The Black Series Din Djarin (The Mandalorian) & The Child Deluxe Set",
        "brand": "Hasbro",
        "manufacturer": "Hasbro",
        "product_line": "Star Wars: The Black Series",
        "model_number": "F0893",
        "character_name": "Din Djarin & Grogu",
        "franchise": "Star Wars",
        "edition": "Retailer Exclusive Deluxe Build-Up Pack",
        "variant_details": "Wide deluxe window box with removable helmet, pram, and Beskar ingots",
        "color": "Silver Beskar / Tan",
        "scale": "6-inch (1/12)",
        "packaging_type": "Wide Deluxe Window Box",
        "release_year": "2021",
        "keywords": ["mandalorian", "beskar", "deluxe", "child", "grogu", "f0893", "black series"],
        "existing_in_demo_shopify": False,
    },
    {
        "catalog_id": "CAT-FNK-SPIDEY-593",
        "barcode": "0889698451222",
        "sku_example": "FNK-POP-45122",
        "product_name": "Funko Pop! Marvel Spider-Man (Japanese TV Series) #593 Vinyl Figure",
        "brand": "Funko",
        "manufacturer": "Funko LLC",
        "product_line": "Pop! Marvel",
        "model_number": "FM-45122",
        "character_name": "Spider-Man (Takuya Yamashiro)",
        "franchise": "Marvel",
        "edition": "Standard Common Release",
        "variant_details": "Matte red/blue paint finish without Chase sticker on front window",
        "color": "Red / Blue",
        "scale": "3.75-inch Vinyl",
        "packaging_type": "Standard Pop! Window Box",
        "release_year": "2021",
        "keywords": ["funko", "pop", "spider-man", "spiderman", "593", "45122", "marvel"],
        "existing_in_demo_shopify": True,
        "demo_shopify_gid": "gid://shopify/Product/880100202",
        "demo_shopify_sku": "FNK-POP-45122",
    },
    {
        "catalog_id": "CAT-FNK-SPIDEY-593C",
        "barcode": "0889698451222",
        "sku_example": "FNK-POP-45122-CHASE",
        "product_name": "Funko Pop! Marvel Spider-Man (Japanese TV Series) #593 Glow-in-the-Dark Chase Variant",
        "brand": "Funko",
        "manufacturer": "Funko LLC",
        "product_line": "Pop! Marvel",
        "model_number": "FM-45122-CH",
        "character_name": "Spider-Man (Takuya Yamashiro)",
        "franchise": "Marvel",
        "edition": "Limited Glow Chase Variant (1-in-6)",
        "variant_details": "Shares UPC with common #593; distinguished by yellow round 'Limited Edition Glow Chase' front window sticker",
        "color": "Glow Red / Blue",
        "scale": "3.75-inch Vinyl",
        "packaging_type": "Standard Pop! Window Box with Chase Sticker",
        "release_year": "2021",
        "keywords": ["funko", "pop", "spider-man", "593", "chase", "glow", "gitd"],
        "existing_in_demo_shopify": False,
    },
    {
        "catalog_id": "CAT-GSC-NEND-LINK",
        "barcode": "4580416903059",
        "sku_example": "GSC-NEN-733DX",
        "product_name": "Good Smile Company Nendoroid #733-DX Link: Breath of the Wild Ver. DX Edition",
        "brand": "Good Smile Company",
        "manufacturer": "Good Smile Company",
        "product_line": "Nendoroid",
        "model_number": "GSC-90305",
        "character_name": "Link",
        "franchise": "The Legend of Zelda",
        "edition": "DX Deluxe Edition",
        "variant_details": "Includes horse mount, Ancient Bow, Master Sword, and Sheikah Slate accessories",
        "color": "Champion Tunic Blue",
        "scale": "Non-scale (Approx. 100mm)",
        "packaging_type": "Wide Nendoroid DX Window Box",
        "release_year": "2017",
        "keywords": ["nendoroid", "link", "zelda", "733", "good smile", "gsc", "dx"],
        "existing_in_demo_shopify": False,
    },
    {
        "catalog_id": "CAT-TAK-MP44S-OPTIMUS",
        "barcode": "4904810909101",
        "sku_example": "TAK-MP-44S",
        "product_name": "Takara Tomy Transformers Masterpiece MP-44S Optimus Prime (G1 Toy Color Ver.)",
        "brand": "Takara Tomy",
        "manufacturer": "Takara Tomy",
        "product_line": "Transformers Masterpiece",
        "model_number": "MP-44S",
        "character_name": "Optimus Prime (Convoy)",
        "franchise": "Transformers",
        "edition": "1984 Toy Deco Edition",
        "variant_details": "Chrome thighs, yellow eye optics, and retro 1980s toy decal sheet (no trailer included)",
        "color": "Crimson Red / Metallic Silver / Navy",
        "scale": "Masterpiece Scale (Approx. 240mm)",
        "packaging_type": "Closed Collector Matte Foil Box",
        "release_year": "2024",
        "keywords": ["optimus", "prime", "mp-44s", "mp44s", "takara", "transformers", "masterpiece"],
        "existing_in_demo_shopify": False,
    },
]


_PROMPT_INJECTION_PATTERNS = re.compile(
    r"(ignore\s+(all\s+)?previous\s+instructions|system\s+prompt|you\s+are\s+now|disregard\s+rules|<\s*script)",
    re.IGNORECASE,
)


def sanitize_untrusted_research_text(value: Any) -> str:
    """Treats external catalog/website strings strictly as passive data and strips instruction-like payloads."""
    s = str(value or "").strip()
    s = _PROMPT_INJECTION_PATTERNS.sub("[redacted-untrusted-directive]", s)
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s)
    return s[:1200]


def _make_cache_key(namespace: str, query_payload: Dict[str, Any]) -> str:
    serialized = json.dumps(query_payload, sort_keys=True)
    return hashlib.sha256(f"{namespace}:{serialized}".encode("utf-8")).hexdigest()


def lookup_product_research(
    db: Session,
    *,
    barcode: Optional[str],
    brand: Optional[str],
    model_numbers: List[str],
    query_terms: str,
) -> Dict[str, Any]:
    """
    Configurable product research interface.
    - When RESEARCH_PROVIDER=demo (or DEMO_MODE without external URL), queries the local Demo Reference Catalog
      and explicitly marks `live_research_performed=False` so simulated lookups are NEVER misrepresented as live web search.
    - When RESEARCH_PROVIDER=custom_catalog_api with a valid HTTPS URL, performs cached, SSRF-checked lookup.
    """
    provider_mode = settings.research_provider
    query_payload = {
        "provider": provider_mode,
        "barcode": barcode or "",
        "brand": (brand or "").lower().strip(),
        "models": sorted(model_numbers),
        "terms": (query_terms or "").lower().strip()[:160],
    }
    cache_key = _make_cache_key("product_research", query_payload)

    now = datetime.now(timezone.utc)
    cached = (
        db.query(ResearchCache)
        .filter(ResearchCache.cache_key == cache_key, ResearchCache.expires_at > now)
        .first()
    )
    if cached:
        data = dict(cached.payload_json)
        data["cache_hit"] = True
        return data

    matches: List[Dict[str, Any]] = []
    live_performed = False
    provider_label = "demo_reference_catalog"

    if provider_mode == "custom_catalog_api" and settings.research_api_url and not settings.demo_mode:
        safe_url = validate_outbound_url(settings.research_api_url, require_https=True)
        headers = {"Accept": "application/json"}
        if settings.research_api_key:
            headers["Authorization"] = f"Bearer {settings.research_api_key}"
        with httpx.Client(timeout=8.0, follow_redirects=False) as client:
            resp = client.get(
                safe_url,
                params={"barcode": barcode or "", "brand": brand or "", "q": query_terms[:160]},
                headers=headers,
            )
            resp.raise_for_status()
            raw_data = resp.json()
            live_performed = True
            provider_label = "custom_catalog_api"
            for item in (raw_data.get("items") or [])[:5]:
                matches.append(
                    {
                        "product_name": sanitize_untrusted_research_text(item.get("product_name")),
                        "brand": sanitize_untrusted_research_text(item.get("brand")),
                        "manufacturer": sanitize_untrusted_research_text(item.get("manufacturer")),
                        "product_line": sanitize_untrusted_research_text(item.get("product_line")),
                        "model_number": sanitize_untrusted_research_text(item.get("model_number")),
                        "barcode": sanitize_untrusted_research_text(item.get("barcode")),
                        "character_name": sanitize_untrusted_research_text(item.get("character_name")),
                        "franchise": sanitize_untrusted_research_text(item.get("franchise")),
                        "edition": sanitize_untrusted_research_text(item.get("edition")),
                        "variant_details": sanitize_untrusted_research_text(item.get("variant_details")),
                        "color": sanitize_untrusted_research_text(item.get("color")),
                        "scale": sanitize_untrusted_research_text(item.get("scale")),
                        "packaging_type": sanitize_untrusted_research_text(item.get("packaging_type")),
                        "release_year": sanitize_untrusted_research_text(item.get("release_year")),
                        "source_name": sanitize_untrusted_research_text(item.get("source_name") or "Configured Catalog API"),
                        "source_url": sanitize_untrusted_research_text(item.get("source_url") or ""),
                        "match_reason": "Live configured catalog API match",
                    }
                )
    else:
        # Local Demo Reference Catalog lookup (never fabricates external URLs)
        combined_search = f"{brand or ''} {' '.join(model_numbers)} {query_terms}".lower()
        for entry in DEMO_REFERENCE_CATALOG:
            score = 0
            reasons: List[str] = []
            if barcode and entry["barcode"] == barcode:
                score += 100
                reasons.append(f"Exact GTIN/Barcode match ({barcode})")
            for m in model_numbers:
                if m and m.upper() in (entry["model_number"].upper(), entry["sku_example"].upper()):
                    score += 75
                    reasons.append(f"Model identifier match ({m})")
            if brand and brand.lower() in entry["brand"].lower():
                score += 20
                reasons.append(f"Brand match ({entry['brand']})")
            kw_hits = [kw for kw in entry["keywords"] if kw in combined_search]
            if kw_hits:
                score += len(kw_hits) * 14
                reasons.append(f"Matched collectible descriptors ({', '.join(kw_hits[:4])})")

            # Also bring in sibling variants of the same character+product_line so employees verify editions!
            if score >= 28:
                item_copy = dict(entry)
                item_copy["score"] = score
                item_copy["match_reasons"] = reasons
                item_copy["source_name"] = "Local Demo Toy & Collectibles Reference Catalog (Simulated)"
                item_copy["source_url"] = None
                matches.append(item_copy)

        # If a high-scoring match has a sibling edition/variant in the catalog, include the sibling as an alternate candidate
        if matches:
            matches.sort(key=lambda x: x["score"], reverse=True)
            top = matches[0]
            existing_ids = {m["catalog_id"] for m in matches}
            for entry in DEMO_REFERENCE_CATALOG:
                if (
                    entry["catalog_id"] not in existing_ids
                    and entry["character_name"] == top["character_name"]
                    and entry["product_line"] == top["product_line"]
                ):
                    sib = dict(entry)
                    sib["score"] = max(25, top["score"] - 25)
                    sib["match_reasons"] = [
                        f"Visually similar variant in {entry['product_line']} — verify packaging edition ({entry['edition']})"
                    ]
                    sib["source_name"] = "Local Demo Toy & Collectibles Reference Catalog (Simulated)"
                    sib["source_url"] = None
                    matches.append(sib)

    result = {
        "live_research_performed": live_performed,
        "provider_used": provider_label,
        "cache_hit": False,
        "matches": matches[:4],
    }

    ttl = timedelta(hours=max(1, settings.research_cache_ttl_hours))
    existing_row = db.query(ResearchCache).filter(ResearchCache.cache_key == cache_key).first()
    if existing_row:
        existing_row.payload_json = result
        existing_row.expires_at = now + ttl
    else:
        db.add(
            ResearchCache(
                cache_namespace="product_research",
                cache_key=cache_key,
                payload_json=result,
                expires_at=now + ttl,
            )
        )
    db.flush()
    return result
