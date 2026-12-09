from datetime import datetime, timezone
import hashlib
from pathlib import Path
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Product, ShopifySubmission, UsageMetric
from app.security import validate_outbound_url
from app.services.research import DEMO_REFERENCE_CATALOG


def _is_demo_shopify() -> bool:
    return settings.demo_mode or settings.shopify_mode.lower() != "live" or not settings.effective_shopify_token


def _graphql_endpoint() -> str:
    domain = settings.shopify_shop_domain.strip().replace("https://", "").replace("http://", "").strip("/")
    url = f"https://{domain}/admin/api/{settings.shopify_api_version}/graphql.json"
    return validate_outbound_url(url, require_https=True)


def _execute_shopify_graphql(
    query: str,
    variables: Optional[Dict[str, Any]] = None,
    max_retries: int = 3,
) -> Dict[str, Any]:
    """
    Executes a Shopify Admin GraphQL request with timeout, rate-limit cost/throttle awareness,
    and bounded exponential backoff. Never logs or leaks the access token.
    """
    endpoint = _graphql_endpoint()
    token = settings.effective_shopify_token
    if not token:
        raise RuntimeError("Shopify Admin API access token is not configured.")

    headers = {
        "Content-Type": "application/json",
        "X-Shopify-Access-Token": token,
    }

    last_exc: Optional[Exception] = None
    for attempt in range(max_retries):
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(endpoint, headers=headers, json={"query": query, "variables": variables or {}})

            if resp.status_code == 429 or resp.status_code >= 500:
                backoff = min(6.0, 0.8 * (2**attempt))
                time.sleep(backoff)
                continue

            resp.raise_for_status()
            body = resp.json()

            # Inspect GraphQL cost throttle status if provided
            throttle = body.get("extensions", {}).get("cost", {}).get("throttleStatus", {})
            avail = throttle.get("currentlyAvailable")
            restore_rate = throttle.get("restoreRate", 50.0)
            if avail is not None and float(avail) < 80.0:
                time.sleep(min(2.0, (80.0 - float(avail)) / max(10.0, float(restore_rate))))

            if body.get("errors"):
                err_msgs = "; ".join(str(e.get("message", e)) for e in body["errors"])
                if "Throttled" in err_msgs and attempt < max_retries - 1:
                    time.sleep(1.0 * (2**attempt))
                    continue
                raise RuntimeError(f"Shopify GraphQL error: {err_msgs}")

            return body.get("data") or {}
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries - 1:
                time.sleep(0.6 * (2**attempt))
            else:
                raise RuntimeError(f"Shopify request failed after {max_retries} attempts: {exc}") from exc

    raise RuntimeError(f"Shopify request failed: {last_exc}")


def test_shopify_connection(db: Session) -> Dict[str, Any]:
    if _is_demo_shopify():
        sim_catalog_count = sum(1 for c in DEMO_REFERENCE_CATALOG if c.get("existing_in_demo_shopify"))
        submitted_count = (
            db.query(ShopifySubmission)
            .filter(ShopifySubmission.mode == "demo", ShopifySubmission.submission_state == "completed")
            .count()
        )
        return {
            "connected": True,
            "mode": "demo",
            "is_simulated": True,
            "shop_name": "Collectibles Vault (Simulated Demo Store)",
            "shop_domain": settings.shopify_shop_domain,
            "api_version": settings.shopify_api_version,
            "location_id": settings.shopify_location_id,
            "catalog_items_indexed": sim_catalog_count + submitted_count,
            "required_scopes": ["read_products", "write_products", "read_inventory", "write_inventory", "write_files"],
            "message": "Simulated Shopify Store active (Demo Mode). Switch SHOPIFY_MODE=live with valid credentials for live GraphQL sync.",
        }

    query = """
    query ConnectivityCheck {
      shop {
        name
        myshopifyDomain
        currencyCode
      }
      locations(first: 5) {
        nodes {
          id
          name
          isActive
        }
      }
    }
    """
    data = _execute_shopify_graphql(query)
    shop = data.get("shop") or {}
    locs = (data.get("locations") or {}).get("nodes") or []
    return {
        "connected": True,
        "mode": "live",
        "is_simulated": False,
        "shop_name": shop.get("name"),
        "shop_domain": shop.get("myshopifyDomain") or settings.shopify_shop_domain,
        "currency": shop.get("currencyCode"),
        "api_version": settings.shopify_api_version,
        "location_id": settings.shopify_location_id,
        "available_locations": locs,
        "required_scopes": ["read_products", "write_products", "read_inventory", "write_inventory", "write_files"],
        "message": "Connected to live Shopify Admin GraphQL API.",
    }


def query_shopify_catalog_candidates(
    db: Session,
    *,
    sku: Optional[str],
    barcode: Optional[str],
    title_query: Optional[str] = None,
) -> List[Dict[str, Any]]:
    if _is_demo_shopify():
        records: List[Dict[str, Any]] = []
        for c in DEMO_REFERENCE_CATALOG:
            if c.get("existing_in_demo_shopify"):
                records.append(
                    {
                        "shopify_gid": c.get("demo_shopify_gid"),
                        "title": c["product_name"],
                        "sku": c.get("demo_shopify_sku") or c.get("sku_example"),
                        "barcode": c.get("barcode"),
                        "vendor": c.get("brand"),
                        "model_number": c.get("model_number"),
                        "edition": c.get("edition"),
                        "status": "ACTIVE",
                        "is_simulated": True,
                        "source": "demo_shopify_seed",
                    }
                )
        # Include previously submitted demo products
        subs = (
            db.query(ShopifySubmission)
            .filter(ShopifySubmission.submission_state == "completed")
            .order_by(ShopifySubmission.id.desc())
            .limit(50)
            .all()
        )
        for s in subs:
            summary = s.response_summary or {}
            records.append(
                {
                    "shopify_gid": s.shopify_product_gid,
                    "title": summary.get("title", ""),
                    "sku": summary.get("sku", ""),
                    "barcode": summary.get("barcode"),
                    "vendor": summary.get("vendor", ""),
                    "status": s.target_status,
                    "is_simulated": s.mode == "demo",
                    "source": "local_submission",
                }
            )
        return records

    q_parts = []
    if sku:
        q_parts.append(f"sku:{sku}")
    if barcode:
        q_parts.append(f"barcode:{barcode}")
    if not q_parts and title_query:
        q_parts.append(title_query[:50])
    if not q_parts:
        return []

    gql = """
    query LookupVariants($q: String!) {
      productVariants(first: 10, query: $q) {
        nodes {
          id
          sku
          barcode
          price
          product {
            id
            title
            vendor
            status
          }
        }
      }
    }
    """
    try:
        data = _execute_shopify_graphql(gql, {"q": " OR ".join(q_parts)})
        nodes = (data.get("productVariants") or {}).get("nodes") or []
        out = []
        for n in nodes:
            prod = n.get("product") or {}
            out.append(
                {
                    "shopify_gid": prod.get("id"),
                    "title": prod.get("title"),
                    "sku": n.get("sku"),
                    "barcode": n.get("barcode"),
                    "vendor": prod.get("vendor"),
                    "status": prod.get("status"),
                    "is_simulated": False,
                    "source": "live_shopify",
                }
            )
        return out
    except Exception:
        return []


def _stage_and_upload_media_live(product_gid: str, image_paths: List[Tuple[Path, str]]) -> int:
    """Uploads processed 2048x2048 studio PNGs via Shopify stagedUploadsCreate + productCreateMedia."""
    if not image_paths:
        return 0
    staged_inputs = [
        {
            "filename": p.name,
            "mimeType": "image/png",
            "httpMethod": "POST",
            "resource": "IMAGE",
        }
        for p, _ in image_paths
    ]
    stage_mutation = """
    mutation StageImages($input: [StagedUploadInput!]!) {
      stagedUploadsCreate(input: $input) {
        stagedTargets {
          url
          resourceUrl
          parameters {
            name
            value
          }
        }
        userErrors {
          field
          message
        }
      }
    }
    """
    stage_data = _execute_shopify_graphql(stage_mutation, {"input": staged_inputs})
    res = stage_data.get("stagedUploadsCreate") or {}
    if res.get("userErrors"):
        raise RuntimeError(f"stagedUploadsCreate userErrors: {res['userErrors']}")
    targets = res.get("stagedTargets") or []

    media_inputs = []
    with httpx.Client(timeout=30.0) as client:
        for (img_path, alt_text), target in zip(image_paths, targets):
            form_data = {param["name"]: param["value"] for param in target.get("parameters", [])}
            with open(img_path, "rb") as fh:
                up_resp = client.post(
                    target["url"],
                    data=form_data,
                    files={"file": (img_path.name, fh, "image/png")},
                )
                up_resp.raise_for_status()
            media_inputs.append(
                {
                    "originalSource": target["resourceUrl"],
                    "alt": alt_text[:250],
                    "mediaContentType": "IMAGE",
                }
            )

    attach_mutation = """
    mutation AttachMedia($productId: ID!, $media: [CreateMediaInput!]!) {
      productCreateMedia(productId: $productId, media: $media) {
        media {
          id
          status
        }
        mediaUserErrors {
          field
          message
        }
      }
    }
    """
    attach_data = _execute_shopify_graphql(attach_mutation, {"productId": product_gid, "media": media_inputs})
    attach_res = attach_data.get("productCreateMedia") or {}
    if attach_res.get("mediaUserErrors"):
        raise RuntimeError(f"productCreateMedia errors: {attach_res['mediaUserErrors']}")
    return len(media_inputs)


def submit_product_to_shopify(
    db: Session,
    product: Product,
    *,
    approved_by_user_id: int,
    publish_live: bool = False,
    simulate_partial_failure: bool = False,
) -> ShopifySubmission:
    """
    Idempotent, partial-failure-resilient Shopify product submission.
    - Defaults to DRAFT status unless `publish_live=True` was explicitly confirmed.
    - If a prior submission created `shopify_product_gid` but failed during media upload or inventory assignment,
      reuses the existing `ShopifySubmission` and `shopify_product_gid` so retries NEVER create duplicate products!
    """
    t0 = time.perf_counter()
    target_status = "ACTIVE" if publish_live else "DRAFT"
    mode = "demo" if _is_demo_shopify() else "live"
    content = product.generated_content
    if not content or not content.title.strip():
        raise ValueError("Cannot submit product without generated/reviewed listing content.")

    idemp_seed = f"prod:{product.id}:sku:{product.sku}:mode:{mode}"
    idemp_key = hashlib.sha256(idemp_seed.encode("utf-8")).hexdigest()[:32]

    submission = (
        db.query(ShopifySubmission)
        .filter(ShopifySubmission.idempotency_key == idemp_key)
        .first()
    )

    if submission and submission.submission_state == "completed" and submission.target_status == target_status:
        return submission

    if not submission:
        submission = ShopifySubmission(
            product_id=product.id,
            idempotency_key=idemp_key,
            mode=mode,
            target_status=target_status,
            submission_state="pending",
            approved_by_id=approved_by_user_id,
        )
        db.add(submission)
        db.flush()
    else:
        submission.retry_count = (submission.retry_count or 0) + 1
        submission.target_status = target_status
        submission.approved_by_id = approved_by_user_id
        submission.last_error = None
        db.flush()

    storage_root = settings.storage_path
    ordered_processed: List[Tuple[Path, str]] = []
    for orig in sorted(product.original_images, key=lambda im: (not im.is_primary, im.sort_order)):
        if orig.processed_image:
            p_abs = storage_root / orig.processed_image.storage_rel_path
            if p_abs.exists():
                ordered_processed.append((p_abs, content.image_alt_text or content.title))

    domain = settings.shopify_shop_domain.strip().replace("https://", "").replace("http://", "").strip("/")

    try:
        if mode == "demo":
            # Step 1: Create simulated draft/active product GID only if not already created on a partial failure
            if not submission.shopify_product_gid:
                sim_num = 990000000 + product.id
                submission.shopify_product_gid = f"gid://shopify/Product/{sim_num}"
                submission.shopify_variant_gid = f"gid://shopify/ProductVariant/{sim_num}01"
                submission.shopify_inventory_item_gid = f"gid://shopify/InventoryItem/{sim_num}02"
                submission.submission_state = "product_created"
                db.flush()

            if simulate_partial_failure:
                submission.submission_state = "partial_failure"
                submission.last_error = (
                    "Simulated network timeout during media/inventory assignment after product creation. "
                    "Shopify Product GID was preserved — retry will safely resume without creating a duplicate."
                )
                db.flush()
                raise RuntimeError(submission.last_error)

            # Step 2: Simulated staged media upload
            submission.media_uploaded = len(ordered_processed) > 0
            submission.submission_state = "media_uploaded"
            db.flush()

            # Step 3: Simulated location inventory assignment & reconciliation
            submission.inventory_assigned = True
            numeric_id = submission.shopify_product_gid.rsplit("/", 1)[-1]
            submission.admin_url = f"https://{domain}/admin/products/{numeric_id}?simulated_demo=1"
            submission.storefront_url = f"https://{domain}/products/{content.url_handle}?simulated_demo=1"
            submission.submission_state = "completed"
            submission.response_summary = {
                "is_simulated": True,
                "notice": "SIMULATED DEMO SUBMISSION — Not sent to a live Shopify store.",
                "title": content.title,
                "sku": product.sku,
                "barcode": product.barcode,
                "price": f"{product.price:.2f}",
                "inventory_quantity": product.inventory_quantity,
                "location_id": settings.shopify_location_id,
                "status": target_status,
                "vendor": content.vendor,
                "product_type": content.product_type,
                "tags": content.tags,
                "seo": {"title": content.seo_title, "description": content.seo_description},
                "images_attached": len(ordered_processed),
            }
        else:
            # LIVE SHOPIFY ADMIN GRAPHQL 2024-10 EXECUTION
            if not submission.shopify_product_gid:
                metafield_inputs = [
                    {
                        "namespace": "collectible",
                        "key": k.split(".", 1)[-1][:30],
                        "type": "single_line_text_field",
                        "value": str(v)[:255],
                    }
                    for k, v in (content.metafields or {}).items()
                    if v
                ]
                create_mutation = """
                mutation CreateProduct($product: ProductCreateInput!) {
                  productCreate(product: $product) {
                    product {
                      id
                      handle
                      status
                      variants(first: 1) {
                        nodes {
                          id
                          inventoryItem {
                            id
                          }
                        }
                      }
                    }
                    userErrors {
                      field
                      message
                    }
                  }
                }
                """
                prod_input: Dict[str, Any] = {
                    "title": content.title,
                    "descriptionHtml": content.full_description_html,
                    "vendor": content.vendor,
                    "productType": content.product_type,
                    "handle": content.url_handle,
                    "tags": content.tags,
                    "status": target_status,
                    "seo": {"title": content.seo_title, "description": content.seo_description},
                }
                if metafield_inputs:
                    prod_input["metafields"] = metafield_inputs

                c_data = _execute_shopify_graphql(create_mutation, {"product": prod_input})
                c_res = c_data.get("productCreate") or {}
                if c_res.get("userErrors"):
                    raise RuntimeError(f"Shopify productCreate userErrors: {c_res['userErrors']}")
                created_prod = c_res["product"]
                submission.shopify_product_gid = created_prod["id"]
                variants_nodes = (created_prod.get("variants") or {}).get("nodes") or []
                if variants_nodes:
                    submission.shopify_variant_gid = variants_nodes[0]["id"]
                    submission.shopify_inventory_item_gid = (variants_nodes[0].get("inventoryItem") or {}).get("id")
                submission.submission_state = "product_created"
                db.flush()

            # Update variant price, SKU, barcode
            if submission.shopify_variant_gid:
                var_mutation = """
                mutation UpdateVariant($productId: ID!, $variants: [ProductVariantsBulkInput!]!) {
                  productVariantsBulkUpdate(productId: $productId, variants: $variants) {
                    productVariants {
                      id
                      sku
                      barcode
                      price
                    }
                    userErrors {
                      field
                      message
                    }
                  }
                }
                """
                var_input: Dict[str, Any] = {
                    "id": submission.shopify_variant_gid,
                    "price": f"{product.price:.2f}",
                    "inventoryItem": {"sku": product.sku, "tracked": True},
                }
                if product.barcode:
                    var_input["barcode"] = product.barcode
                v_data = _execute_shopify_graphql(
                    var_mutation,
                    {"productId": submission.shopify_product_gid, "variants": [var_input]},
                )
                v_err = (v_data.get("productVariantsBulkUpdate") or {}).get("userErrors")
                if v_err:
                    raise RuntimeError(f"Shopify productVariantsBulkUpdate userErrors: {v_err}")

            # Upload processed 2048x2048 images if not yet uploaded
            if not submission.media_uploaded and ordered_processed:
                _stage_and_upload_media_live(submission.shopify_product_gid, ordered_processed)
                submission.media_uploaded = True
                submission.submission_state = "media_uploaded"
                db.flush()

            # Set location inventory quantity if not yet assigned
            if not submission.inventory_assigned and submission.shopify_inventory_item_gid:
                inv_mutation = """
                mutation SetInventory($input: InventorySetQuantitiesInput!) {
                  inventorySetQuantities(input: $input) {
                    userErrors {
                      field
                      message
                    }
                  }
                }
                """
                inv_payload = {
                    "name": "available",
                    "reason": "correction",
                    "ignoreCompareQuantity": True,
                    "quantities": [
                        {
                            "inventoryItemId": submission.shopify_inventory_item_gid,
                            "locationId": settings.shopify_location_id,
                            "quantity": int(product.inventory_quantity),
                        }
                    ],
                }
                i_data = _execute_shopify_graphql(inv_mutation, {"input": inv_payload})
                i_err = (i_data.get("inventorySetQuantities") or {}).get("userErrors")
                if i_err:
                    raise RuntimeError(f"Shopify inventorySetQuantities userErrors: {i_err}")
                submission.inventory_assigned = True

            numeric_id = submission.shopify_product_gid.rsplit("/", 1)[-1]
            submission.admin_url = f"https://{domain}/admin/products/{numeric_id}"
            submission.storefront_url = f"https://{domain}/products/{content.url_handle}"
            submission.submission_state = "completed"
            submission.response_summary = {
                "is_simulated": False,
                "title": content.title,
                "sku": product.sku,
                "status": target_status,
                "images_attached": len(ordered_processed),
            }

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        db.add(
            UsageMetric(
                product_id=product.id,
                operation_type="shopify_sync",
                provider=f"shopify_{mode}",
                model_name=settings.shopify_api_version,
                is_estimated_cost=False,
                estimated_cost_usd=0.0,
                duration_ms=elapsed_ms,
                retry_count=submission.retry_count,
                success=True,
            )
        )
        db.flush()
        return submission

    except Exception as exc:
        if submission.submission_state != "partial_failure":
            submission.submission_state = "partial_failure" if submission.shopify_product_gid else "failed"
        submission.last_error = str(exc)[:600]
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        db.add(
            UsageMetric(
                product_id=product.id,
                operation_type="shopify_sync",
                provider=f"shopify_{mode}",
                model_name=settings.shopify_api_version,
                is_estimated_cost=False,
                estimated_cost_usd=0.0,
                duration_ms=elapsed_ms,
                retry_count=submission.retry_count,
                success=False,
            )
        )
        db.flush()
        raise
