import io
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image
import pytest
from fastapi.testclient import TestClient

# Configure isolated test database & storage before importing app
import os
TEST_DIR = Path(__file__).resolve().parent / "_test_runtime"
TEST_DIR.mkdir(parents=True, exist_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{(TEST_DIR / 'test_listingflow.db').as_posix()}"
os.environ["STORAGE_DIR"] = str(TEST_DIR / "storage")
os.environ["DEMO_MODE"] = "true"

from app.config import settings
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import OriginalImage, ProcessingJob, Product
from app.schemas import validate_gtin_checksum
from app.security import sanitize_html, validate_outbound_url
from app.services.ai_content import generate_product_listing_content
from app.services.barcode_ocr import decode_barcodes_from_image, draw_ean13_barcode_array
from app.services.image_pipeline import ImageValidationError, inspect_and_validate_upload, process_product_photograph
from app.services.job_runner import recover_interrupted_jobs


def _make_product_photo_bytes(
    bg_rgb=(45, 52, 64),
    box_w=360,
    box_h=600,
    canvas_w=900,
    canvas_h=1100,
    box_rgb=(220, 68, 35),
    exif_orientation: int = 1,
) -> bytes:
    arr = np.full((canvas_h, canvas_w, 3), bg_rgb, dtype=np.uint8)
    x0 = (canvas_w - box_w) // 2
    y0 = (canvas_h - box_h) // 2
    arr[y0 : y0 + box_h, x0 : x0 + box_w] = box_rgb
    # Add inner collector graphic detail so foreground has realistic edges & texture
    arr[y0 + 40 : y0 + box_h - 40, x0 + 40 : x0 + box_w - 40] = (240, 242, 248)
    arr[y0 + 90 : y0 + box_h - 90, x0 + 80 : x0 + box_w - 80] = (25, 55, 110)

    pil_img = Image.fromarray(arr, mode="RGB")
    buf = io.BytesIO()
    if exif_orientation != 1:
        exif = pil_img.getexif()
        exif[274] = exif_orientation
        pil_img.save(buf, format="JPEG", quality=94, exif=exif.tobytes())
    else:
        pil_img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture(scope="module")
def client():
    # Clean previous test DB
    db_file = TEST_DIR / "test_listingflow.db"
    if db_file.exists():
        Base.metadata.drop_all(bind=engine)
    with TestClient(app) as c:
        yield c


def _auth_headers(client: TestClient, email: str, password: str) -> dict:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


# ============================================================================
# 1. IMAGE PROCESSING & COMPUTER VISION TESTS
# ============================================================================


def test_image_output_2048_white_bg_and_aspect_ratio_preserved(tmp_path):
    # Tall 360x600 subject (aspect ratio 0.60) on dark tabletop background
    raw = _make_product_photo_bytes(box_w=360, box_h=600, canvas_w=900, canvas_h=1100)
    src = tmp_path / "tall_figure_box.png"
    src.write_bytes(raw)

    res = process_product_photograph(
        source_path=src,
        output_filename="test_tall_2048.png",
        mask_filename="test_tall_mask.png",
        padding_ratio=0.06,
        provider_override="opencv_grabcut",
    )
    assert res.width == 2048
    assert res.height == 2048
    assert res.output_abs_path.exists()

    with Image.open(res.output_abs_path) as out_img:
        assert out_img.size == (2048, 2048)
        assert out_img.mode == "RGB"
        out_np = np.asarray(out_img)

        # Verify pure white RGB(255, 255, 255) background at all 4 corners and outer padding ring
        for cy, cx in [(0, 0), (0, 2047), (2047, 0), (2047, 2047), (20, 1024), (1024, 20)]:
            assert tuple(int(v) for v in out_np[cy, cx]) == (255, 255, 255)

        # Verify non-white subject bounding box inside 2048x2048 preserves ~0.60 width/height aspect ratio (not stretched!)
        non_white = np.any(out_np < 250, axis=2)
        ys, xs = np.where(non_white)
        rendered_w = int(xs.max() - xs.min() + 1)
        rendered_h = int(ys.max() - ys.min() + 1)
        rendered_ratio = rendered_w / float(rendered_h)
        expected_ratio = 360.0 / 600.0
        assert abs(rendered_ratio - expected_ratio) < 0.05, f"Aspect ratio distorted: got {rendered_ratio}, expected {expected_ratio}"


def test_exif_orientation_handling(tmp_path):
    # Create landscape array (1000w x 700h with wide box 600w x 300h) tagged with EXIF orientation 6 (90° CW -> becomes portrait 300w x 600h!)
    raw_rotated = _make_product_photo_bytes(
        box_w=600, box_h=300, canvas_w=1000, canvas_h=700, exif_orientation=6
    )
    insp = inspect_and_validate_upload(raw_rotated)
    assert insp.exif_orientation == 6
    # After EXIF transpose, 1000x700 becomes 700w x 1000h!
    assert insp.width == 700
    assert insp.height == 1000

    src = tmp_path / "exif_rotated.jpg"
    src.write_bytes(raw_rotated)
    res = process_product_photograph(
        source_path=src,
        output_filename="test_exif_2048.png",
        mask_filename="test_exif_mask.png",
        provider_override="opencv_grabcut",
    )
    with Image.open(res.output_abs_path) as out_img:
        out_np = np.asarray(out_img)
        non_white = np.any(out_np < 250, axis=2)
        ys, xs = np.where(non_white)
        # Transposed box is now taller than wide!
        assert (ys.max() - ys.min()) > (xs.max() - xs.min())


def test_invalid_and_unsafe_images_rejected():
    with pytest.raises(ImageValidationError):
        inspect_and_validate_upload(b"")

    with pytest.raises(ImageValidationError):
        inspect_and_validate_upload(b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>")

    with pytest.raises(ImageValidationError):
        inspect_and_validate_upload(b"not-a-valid-image-binary-stream")

    # Undersized 80x80 image rejected
    tiny_buf = io.BytesIO()
    Image.new("RGB", (80, 80), (100, 100, 100)).save(tiny_buf, format="PNG")
    with pytest.raises(ImageValidationError, match="too small"):
        inspect_and_validate_upload(tiny_buf.getvalue())


def test_multiple_images_upload_reorder_and_duplicate_photo_detection(client: TestClient):
    hdr = _auth_headers(client, "admin@collectiblesvault.local", "AdminDemo!2026")
    create_res = client.post(
        "/api/products",
        headers=hdr,
        json={"sku": "MULTI-IMG-001", "price": 44.99, "inventory_quantity": 5, "brand": "Good Smile Company"},
    )
    assert create_res.status_code == 201
    pid = create_res.json()["id"]

    img1 = _make_product_photo_bytes(box_rgb=(30, 130, 210))
    img2 = _make_product_photo_bytes(box_rgb=(180, 50, 90))

    up_res = client.post(
        f"/api/products/{pid}/images",
        headers=hdr,
        files=[
            ("files", ("front_view.png", img1, "image/png")),
            ("files", ("back_view.png", img2, "image/png")),
        ],
    )
    assert up_res.status_code == 200
    imgs = up_res.json()["images"]
    assert len(imgs) == 2
    assert imgs[0]["is_primary"] is True

    # Reorder so second image becomes primary
    reorder_res = client.put(
        f"/api/products/{pid}/images/reorder",
        headers=hdr,
        json={"ordered_image_ids": [imgs[1]["id"], imgs[0]["id"]], "primary_image_id": imgs[1]["id"]},
    )
    assert reorder_res.status_code == 200
    reordered = reorder_res.json()["images"]
    assert reordered[0]["id"] == imgs[1]["id"]
    assert reordered[0]["is_primary"] is True

    # Re-uploading byte-identical image to same product is rejected as duplicate (409)
    dup_img_res = client.post(
        f"/api/products/{pid}/images",
        headers=hdr,
        files=[("files", ("front_copy.png", img1, "image/png"))],
    )
    assert dup_img_res.status_code == 409


# ============================================================================
# 2. PRODUCT, BARCODE, DUPLICATE & CONTENT PRESERVATION TESTS
# ============================================================================


def test_barcode_checksum_and_physical_photo_decoding(tmp_path):
    ok, clean = validate_gtin_checksum("4580416903059")
    assert ok is True and clean == "4580416903059"

    bad_ok, bad_msg = validate_gtin_checksum("4580416903050")
    assert bad_ok is False and "Invalid GS1 barcode checksum" in bad_msg

    # Verify real ZXing physical barcode decoding on rendered barcode bitmap
    bc_arr = draw_ean13_barcode_array("4580416903059")
    bc_path = tmp_path / "ean13_test.png"
    Image.fromarray(bc_arr).save(bc_path)
    decoded = decode_barcodes_from_image(bc_path)
    assert len(decoded) >= 1
    assert decoded[0].normalized_gtin == "4580416903059"


def test_required_fields_and_invalid_price_quantity_validation(client: TestClient):
    hdr = _auth_headers(client, "admin@collectiblesvault.local", "AdminDemo!2026")
    # Negative price rejected
    r1 = client.post("/api/products", headers=hdr, json={"sku": "BAD-PRICE", "price": -5.0, "inventory_quantity": 1})
    assert r1.status_code == 422

    # Negative inventory rejected
    r2 = client.post("/api/products", headers=hdr, json={"sku": "BAD-QTY", "price": 19.99, "inventory_quantity": -3})
    assert r2.status_code == 422

    # Invalid barcode check digit rejected
    r3 = client.post(
        "/api/products",
        headers=hdr,
        json={"sku": "BAD-EAN", "price": 19.99, "inventory_quantity": 1, "barcode": "4573102551240"},
    )
    assert r3.status_code == 422


def test_exact_duplicate_sku_detection_and_simulated_shopify_catalog_match(client: TestClient):
    hdr = _auth_headers(client, "admin@collectiblesvault.local", "AdminDemo!2026")
    # HAS-SWBS-E9358 exists in Demo Simulated Shopify Catalog!
    res = client.post(
        "/api/products",
        headers=hdr,
        json={
            "sku": "HAS-SWBS-E9358",
            "barcode": "5010993754793",
            "price": 24.99,
            "inventory_quantity": 2,
            "brand": "Hasbro",
        },
    )
    assert res.status_code == 201
    data = res.json()
    assert data["duplicate_status"] == "exact_duplicate"
    assert any(m["classification"] == "exact_duplicate" for m in data["duplicate_matches"])


def test_employee_edits_preserved_and_unverified_facts_flagged(client: TestClient):
    hdr = _auth_headers(client, "admin@collectiblesvault.local", "AdminDemo!2026")
    # Create an unknown custom collectible not in reference catalog -> unverified facts must be flagged!
    p_res = client.post(
        "/api/products",
        headers=hdr,
        json={
            "sku": "CUSTOM-MECHA-99",
            "price": 89.00,
            "inventory_quantity": 3,
            "condition": "Used - Complete in Box",
            "employee_notes": "Minor shelf wear on top flap.",
        },
    )
    pid = p_res.json()["id"]
    img_bytes = _make_product_photo_bytes(box_rgb=(90, 70, 160))
    client.post(f"/api/products/{pid}/images", headers=hdr, files=[("files", ("mecha99.png", img_bytes, "image/png"))])

    proc_res = client.post(f"/api/products/{pid}/process?run_async=false", headers=hdr)
    assert proc_res.status_code == 200
    detail = proc_res.json()["product"]
    assert detail["status"] == "needs_review"

    # Unverified facts must be flagged for employee confirmation
    confirmations = detail["generated_content"]["field_confirmations_needed"]
    assert len(confirmations) >= 1
    assert len(detail["candidates"][0]["missing_info"]) >= 1

    # Employee manually edits title -> locks 'title' in employee_edited_fields
    custom_title = "Super Robot Chogokin Custom Mecha-99 Complete in Box"
    edit_res = client.patch(
        f"/api/products/{pid}/content",
        headers=hdr,
        json={"title": custom_title},
    )
    assert edit_res.status_code == 200
    assert edit_res.json()["generated_content"]["title"] == custom_title
    assert "title" in edit_res.json()["generated_content"]["employee_edited_fields"]

    # Attempting to regenerate 'title' without overwrite_employee_edit=True MUST fail with 409!
    regen_blocked = client.post(
        f"/api/products/{pid}/content/regenerate-field",
        headers=hdr,
        json={"field_name": "title", "overwrite_employee_edit": False},
    )
    assert regen_blocked.status_code == 409

    # Regenerating 'short_description' succeeds AND preserves the employee's custom title!
    regen_other = client.post(
        f"/api/products/{pid}/content/regenerate-field",
        headers=hdr,
        json={"field_name": "short_description", "overwrite_employee_edit": False},
    )
    assert regen_other.status_code == 200
    assert regen_other.json()["generated_content"]["title"] == custom_title


# ============================================================================
# 3. END-TO-END WORKFLOW, FAILURE RECOVERY & SHOPIFY IDEMPOTENCY TESTS
# ============================================================================


def test_end_to_end_workflow_approval_gate_and_partial_shopify_recovery(client: TestClient):
    hdr = _auth_headers(client, "admin@collectiblesvault.local", "AdminDemo!2026")

    # 1. Intake Link Nendoroid DX using real barcode sample
    p_res = client.post(
        "/api/products",
        headers=hdr,
        json={
            "sku": "GSC-NEN-733DX-TEST",
            "price": 79.99,
            "inventory_quantity": 6,
            "brand": "Good Smile Company",
            "condition": "New - Factory Sealed",
        },
    )
    assert p_res.status_code == 201
    pid = p_res.json()["id"]

    att = client.post(f"/api/products/{pid}/attach-sample/goodsmile-link-dx", headers=hdr)
    assert att.status_code == 200

    # 2. Run complete pipeline synchronously
    run_res = client.post(f"/api/products/{pid}/process?run_async=false", headers=hdr)
    assert run_res.status_code == 200
    prod = run_res.json()["product"]
    assert prod["status"] == "needs_review"
    # Verify physical barcode was automatically decoded from sample photograph!
    assert prod["barcode"] == "4580416903059"
    assert "Link" in prod["generated_content"]["title"]

    # 3. Attempting Shopify submission BEFORE explicit human approval MUST be rejected (422)
    premature = client.post(
        f"/api/products/{pid}/submit-shopify",
        headers=hdr,
        json={"publish_live": False},
    )
    assert premature.status_code == 422

    # 4. Confirm candidate & explicitly approve product
    cand_id = prod["candidates"][0]["id"]
    client.post(f"/api/products/{pid}/candidates/select", headers=hdr, json={"candidate_id": cand_id, "confirm_facts": True})
    app_res = client.post(
        f"/api/products/{pid}/approve",
        headers=hdr,
        json={"approved": True, "reviewer_note": "Verified DX edition accessories and EAN-13."},
    )
    assert app_res.status_code == 200
    assert app_res.json()["is_approved"] is True
    assert app_res.json()["status"] == "ready_for_submission"

    # 5. Live ACTIVE publish without confirm_live_publish=true MUST be rejected (400)
    unconfirmed_live = client.post(
        f"/api/products/{pid}/submit-shopify",
        headers=hdr,
        json={"publish_live": True, "confirm_live_publish": False},
    )
    assert unconfirmed_live.status_code == 400

    # 6. Simulate partial Shopify submission failure AFTER product GID creation
    partial_fail = client.post(
        f"/api/products/{pid}/submit-shopify",
        headers=hdr,
        json={"publish_live": False, "simulate_partial_failure": True},
    )
    assert partial_fail.status_code == 502

    after_fail = client.get(f"/api/products/{pid}", headers=hdr).json()
    assert after_fail["status"] == "failed"
    preserved_gid = after_fail["latest_submission"]["shopify_product_gid"]
    assert preserved_gid is not None
    assert after_fail["latest_submission"]["submission_state"] == "partial_failure"

    # 7. Safe retry recovers using the EXACT SAME shopify_product_gid (zero duplicate products created!)
    recover_sub = client.post(
        f"/api/products/{pid}/submit-shopify",
        headers=hdr,
        json={"publish_live": False, "simulate_partial_failure": False},
    )
    assert recover_sub.status_code == 200
    final_prod = recover_sub.json()
    assert final_prod["status"] == "submitted"
    assert final_prod["latest_submission"]["shopify_product_gid"] == preserved_gid
    assert final_prod["latest_submission"]["submission_state"] == "completed"
    assert final_prod["latest_submission"]["target_status"] == "DRAFT"
    assert final_prod["latest_submission"]["retry_count"] == 1


def test_failed_image_processing_interrupted_recovery_and_retry_without_duplicate_work(client: TestClient):
    hdr = _auth_headers(client, "admin@collectiblesvault.local", "AdminDemo!2026")
    p_res = client.post(
        "/api/products",
        headers=hdr,
        json={"sku": "RETRY-FLOW-01", "price": 29.99, "inventory_quantity": 2},
    )
    pid = p_res.json()["id"]
    img_bytes = _make_product_photo_bytes(box_rgb=(60, 150, 95))
    client.post(f"/api/products/{pid}/images", headers=hdr, files=[("files", ("box.png", img_bytes, "image/png"))])

    # Simulate content_generation failure (e.g. AI provider unavailable / invalid AI response) AFTER image & ID succeed!
    with patch("app.services.job_runner.generate_product_listing_content", side_effect=ValueError("Simulated malformed AI JSON response")):
        fail_run = client.post(f"/api/products/{pid}/process?run_async=false", headers=hdr)
        assert fail_run.status_code == 200
        failed_prod = fail_run.json()["product"]
        assert failed_prod["status"] == "failed"
        failed_job_id = failed_prod["latest_job"]["id"]
        assert "image_processing" in failed_prod["latest_job"]["steps_completed"]
        assert "product_identification" in failed_prod["latest_job"]["steps_completed"]
        assert "content_generation" not in failed_prod["latest_job"]["steps_completed"]

    # Retry failed job -> must preserve completed steps (image_processing & product_identification NOT repeated!)
    with patch("app.services.job_runner.process_product_photograph") as mock_img_proc:
        retry_res = client.post(f"/api/jobs/{failed_job_id}/retry?run_async=false", headers=hdr)
        assert retry_res.status_code == 200
        mock_img_proc.assert_not_called()

    recovered_prod = client.get(f"/api/products/{pid}", headers=hdr).json()
    assert recovered_prod["status"] == "needs_review"

    # Verify interrupted job startup recovery helper
    db = SessionLocal()
    try:
        dummy_job = ProcessingJob(product_id=pid, status="running", current_step="content_generation")
        db.add(dummy_job)
        db.commit()
        count = recover_interrupted_jobs()
        assert count >= 1
        db.refresh(dummy_job)
        assert dummy_job.status == "failed"
    finally:
        db.close()


def test_ai_unavailable_and_invalid_ai_json_schema_rejected():
    db = SessionLocal()
    try:
        prod = db.query(Product).first()
        assert prod is not None
        # Temporarily simulate live AI mode with missing key -> raises clear RuntimeError
        old_demo, old_prov, old_key = settings.demo_mode, settings.ai_provider, settings.openai_api_key
        try:
            settings.demo_mode = False
            settings.ai_provider = "openai"
            settings.openai_api_key = ""
            with pytest.raises(RuntimeError, match="API key is not configured"):
                generate_product_listing_content(db, prod)

            # Simulate live AI returning invalid JSON schema (missing required fields) -> raises schema ValidationError
            settings.openai_api_key = "sk-test-dummy"
            class _FakeResp:
                def raise_for_status(self): pass
                def json(self):
                    return {"choices": [{"message": {"content": '{"wrong_field": 123}'}}], "usage": {}}

            with patch("httpx.Client.post", return_value=_FakeResp()):
                with pytest.raises(ValueError, match="failed structured schema validation"):
                    generate_product_listing_content(db, prod)
        finally:
            settings.demo_mode = old_demo
            settings.ai_provider = old_prov
            settings.openai_api_key = old_key
    finally:
        db.close()


# ============================================================================
# 4. SECURITY, RBAC, SECRET MASKING & SSRF TESTS
# ============================================================================


def test_security_unauthorized_rbac_secrets_and_ssrf(client: TestClient):
    # 1. Unauthenticated request rejected (401) when no Bearer token or session cookie is present
    client.cookies.clear()
    unauth = client.get("/api/products")
    assert unauth.status_code == 401

    # 2. Employee role permissions enforced (cannot approve, submit to Shopify, or modify global settings)
    emp_hdr = _auth_headers(client, "staff@collectiblesvault.local", "StaffDemo!2026")
    prods = client.get("/api/products", headers=emp_hdr).json()["items"]
    any_pid = prods[0]["id"]

    assert client.post(f"/api/products/{any_pid}/approve", headers=emp_hdr, json={"approved": True}).status_code == 403
    assert client.post(f"/api/products/{any_pid}/submit-shopify", headers=emp_hdr, json={"publish_live": False}).status_code == 403
    assert client.put("/api/settings", headers=emp_hdr, json={"manual_listing_minutes_baseline": 20.0}).status_code == 403

    # 3. Secrets are NEVER returned to the frontend even after admin configures them
    admin_hdr = _auth_headers(client, "admin@collectiblesvault.local", "AdminDemo!2026")
    secret_tok = "shpat_super_secret_live_token_99887766"
    upd = client.put("/api/settings", headers=admin_hdr, json={"shopify_access_token": secret_tok})
    assert upd.status_code == 200
    body_text = upd.text
    assert secret_tok not in body_text
    assert "••••" in upd.json()["shopify_access_token_masked"]

    get_set = client.get("/api/settings", headers=admin_hdr)
    assert secret_tok not in get_set.text

    # 4. SSRF protection blocks localhost / private IPs / plain HTTP
    with pytest.raises(ValueError):
        validate_outbound_url("http://example.com/api", require_https=True)
    with pytest.raises(ValueError, match="SSRF"):
        validate_outbound_url("https://127.0.0.1:8080/internal")
    with pytest.raises(ValueError, match="SSRF"):
        validate_outbound_url("https://192.168.1.50/catalog")

    ssrf_set = client.put("/api/settings", headers=admin_hdr, json={"research_api_url": "https://localhost:9000/hook"})
    assert ssrf_set.status_code == 400

    # 5. HTML sanitizer strips script/XSS tags from generated descriptions
    dirty = '<p>Official figure</p><script>fetch("https://evil.tld")</script><img src=x onerror=alert(1)>'
    cleaned = sanitize_html(dirty)
    assert "<script" not in cleaned
    assert "onerror" not in cleaned
    assert "<p>Official figure</p>" in cleaned
