from pathlib import Path
from typing import Dict, List

import cv2
import numpy as np
from PIL import Image, ImageDraw
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    AuditEvent,
    OriginalImage,
    Product,
    ProductVariant,
    PromptTemplate,
    PromptVersion,
    Role,
    User,
)
from app.schemas import normalize_sku
from app.security import hash_password
from app.services.barcode_ocr import draw_ean13_barcode_array
from app.services.image_pipeline import create_thumbnail, inspect_and_validate_upload
from app.services.job_runner import enqueue_processing_job
from app.services.shopify_adapter import submit_product_to_shopify
from app.state_machine import ProductState


SAMPLE_FIXTURES: List[Dict[str, str]] = [
    {
        "slug": "bandai-goku-front",
        "filename": "bandai_shf_goku_bas55124_front.png",
        "label": "Bandai S.H.Figuarts Son Goku Box (Front + EAN-13 Barcode)",
        "box_color": "#e8631c",
        "accent_color": "#1d3557",
        "header_text": "TAMASHII NATIONS / S.H.FIGUARTS",
        "title_text": "SON GOKU - SAIYAN RAISED ON EARTH",
        "model_code": "BAS55124",
        "ean13": "4573102551245",
    },
    {
        "slug": "takara-optimus-front",
        "filename": "takara_mp44s_optimus_prime_box.png",
        "label": "Takara Tomy Masterpiece MP-44S Optimus Prime Box",
        "box_color": "#b91c1c",
        "accent_color": "#1e293b",
        "header_text": "TAKARA TOMY / MASTERPIECE",
        "title_text": "MP-44S OPTIMUS PRIME G1 TOY VER.",
        "model_code": "MP-44S",
        "ean13": "4904810909101",
    },
    {
        "slug": "goodsmile-link-dx",
        "filename": "gsc_nendoroid_733dx_link_zelda.png",
        "label": "Good Smile Nendoroid #733-DX Link Breath of the Wild",
        "box_color": "#0284c7",
        "accent_color": "#0f172a",
        "header_text": "GOOD SMILE COMPANY / NENDOROID 733-DX",
        "title_text": "LINK: BREATH OF THE WILD DX EDITION",
        "model_code": "GSC-90305",
        "ean13": "4580416903059",
    },
    {
        "slug": "hasbro-mando-duplicate",
        "filename": "hasbro_swbs_mandalorian_e9358.png",
        "label": "Hasbro Star Wars Black Series Mandalorian E9358 (Duplicate Check Sample)",
        "box_color": "#27272a",
        "accent_color": "#d97706",
        "header_text": "HASBRO / STAR WARS THE BLACK SERIES",
        "title_text": "THE MANDALORIAN (BESKAR ARMOR)",
        "model_code": "E9358",
        "ean13": "5010993754793",
    },
]


def _hex_to_rgb(h: str) -> tuple[int, int, int]:
    c = h.lstrip("#")
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))


def generate_sample_collectible_photo(dest_path: Path, spec: Dict[str, str]) -> Path:
    """
    Creates a realistic 1200x1400 tabletop product photograph (collectible window box resting on a slate/wood studio desk
    with a genuine scannable GS1 EAN-13 barcode label) so the real segmentation + barcode pipeline can be exercised locally.
    """
    if dest_path.exists():
        return dest_path
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    w, h = 1100, 1320
    # Non-white textured dark-slate workbench background so background removal visibly segments the box cleanly!
    yy, xx = np.mgrid[0:h, 0:w]
    bg_r = np.clip(46 + (yy * 18 // h) + ((xx * 7 // w) % 5), 30, 80).astype(np.uint8)
    bg_g = np.clip(52 + (yy * 16 // h), 35, 85).astype(np.uint8)
    bg_b = np.clip(62 + (yy * 14 // h), 42, 95).astype(np.uint8)
    bg_arr = np.dstack([bg_r, bg_g, bg_b])
    img = Image.fromarray(bg_arr, mode="RGB")
    draw = ImageDraw.Draw(img)

    # Collector window box centered with realistic margins
    bx0, by0, bx1, by1 = 195, 130, 905, 1185
    box_rgb = _hex_to_rgb(spec["box_color"])
    acc_rgb = _hex_to_rgb(spec["accent_color"])

    # Outer box body
    draw.rectangle([bx0, by0, bx1, by1], fill=box_rgb, outline=(235, 235, 235), width=4)
    # Top collector header band
    draw.rectangle([bx0 + 4, by0 + 4, bx1 - 4, by0 + 115], fill=acc_rgb)
    draw.text((bx0 + 28, by0 + 36), spec["header_text"], fill=(248, 250, 252))
    draw.text((bx0 + 28, by0 + 70), f"MODEL: {spec['model_code']}", fill=(253, 224, 71))

    # Blister display window showing collectible figure silhouette inside packaging
    wx0, wy0, wx1, wy1 = bx0 + 58, by0 + 155, bx1 - 58, by1 - 285
    draw.rectangle([wx0, wy0, wx1, wy1], fill=(236, 240, 246), outline=(30, 41, 59), width=5)
    # Inner figure stand & articulated collectible silhouette
    cx = (wx0 + wx1) // 2
    draw.ellipse([cx - 62, wy0 + 70, cx + 62, wy0 + 194], fill=acc_rgb)
    draw.rectangle([cx - 82, wy0 + 198, cx + 82, wy0 + 415], fill=box_rgb, outline=acc_rgb, width=4)
    draw.rectangle([cx - 120, wy0 + 210, cx - 86, wy0 + 370], fill=acc_rgb)
    draw.rectangle([cx + 86, wy0 + 210, cx + 120, wy0 + 370], fill=acc_rgb)
    draw.rectangle([cx - 72, wy0 + 418, cx - 16, wy1 - 45], fill=acc_rgb)
    draw.rectangle([cx + 16, wy0 + 418, cx + 72, wy1 - 45], fill=acc_rgb)

    # Foil authenticity seal sticker on corner of window
    draw.ellipse([wx1 - 110, wy1 - 110, wx1 - 22, wy1 - 22], fill=(250, 204, 21), outline=(161, 98, 7), width=3)
    draw.text((wx1 - 92, wy1 - 74), "OFFICIAL", fill=(20, 20, 20))

    # Title nameplate strip
    draw.rectangle([bx0 + 24, by1 - 255, bx1 - 24, by1 - 178], fill=acc_rgb)
    draw.text((bx0 + 42, by1 - 226), spec["title_text"], fill=(255, 255, 255))

    # Paste real scannable GS1 EAN-13 barcode label at bottom of collector box
    bc_np = draw_ean13_barcode_array(spec["ean13"], bar_width=3, bar_height=82)
    bc_pil = Image.fromarray(bc_np, mode="RGB")
    bc_x = bx0 + ((bx1 - bx0 - bc_pil.width) // 2)
    bc_y = by1 - 156
    draw.rectangle([bc_x - 14, bc_y - 8, bc_x + bc_pil.width + 14, bc_y + bc_pil.height + 22], fill=(255, 255, 255))
    img.paste(bc_pil, (bc_x, bc_y))
    draw.text((bc_x + 70, bc_y + bc_pil.height + 2), f"EAN-13: {spec['ean13']}", fill=(15, 23, 42))

    img.save(dest_path, format="PNG", optimize=True)
    return dest_path


def ensure_sample_files() -> List[Dict[str, str]]:
    samples_dir = settings.storage_path / "samples"
    out = []
    for spec in SAMPLE_FIXTURES:
        p = generate_sample_collectible_photo(samples_dir / spec["filename"], spec)
        item = dict(spec)
        item["abs_path"] = str(p)
        item["rel_url"] = f"/media/samples/{spec['filename']}"
        out.append(item)
    return out


def seed_initial_data(db: Session) -> None:
    ensure_sample_files()

    # 1. Roles
    roles_spec = [
        {
            "name": "admin",
            "description": "Full platform administrator (settings, templates, Shopify live credentials, approvals, audit logs)",
            "can_manage_settings": True,
            "can_approve_products": True,
            "can_submit_shopify": True,
            "can_resolve_duplicates": True,
            "can_edit_products": True,
        },
        {
            "name": "reviewer",
            "description": "Senior catalog reviewer (approves product accuracy, resolves duplicate conflicts, submits to Shopify)",
            "can_manage_settings": False,
            "can_approve_products": True,
            "can_submit_shopify": True,
            "can_resolve_duplicates": True,
            "can_edit_products": True,
        },
        {
            "name": "employee",
            "description": "Catalog intake associate (photographs products, enters SKU/pricing, edits drafts, requests review)",
            "can_manage_settings": False,
            "can_approve_products": False,
            "can_submit_shopify": False,
            "can_resolve_duplicates": False,
            "can_edit_products": True,
        },
    ]
    role_map: Dict[str, Role] = {}
    for r_data in roles_spec:
        r = db.query(Role).filter(Role.name == r_data["name"]).first()
        if not r:
            r = Role(**r_data)
            db.add(r)
            db.flush()
        role_map[r.name] = r

    # 2. Users (Demo Staff Accounts)
    users_spec = [
        ("admin@collectiblesvault.local", "Maya Lin (Catalog Director)", "AdminDemo!2026", "admin"),
        ("reviewer@collectiblesvault.local", "Devon Brooks (Lead QA Reviewer)", "ReviewDemo!2026", "reviewer"),
        ("staff@collectiblesvault.local", "Jordan Vance (Intake Associate)", "StaffDemo!2026", "employee"),
    ]
    admin_user = None
    for email, full_name, pwd, r_name in users_spec:
        u = db.query(User).filter(User.email == email).first()
        if not u:
            u = User(
                email=email,
                full_name=full_name,
                password_hash=hash_password(pwd),
                role_id=role_map[r_name].id,
                is_active=True,
                is_demo_seeded=True,
            )
            db.add(u)
            db.flush()
        if r_name == "admin":
            admin_user = u

    # 3. Default Retailer Prompt Template + Version 1
    tmpl = db.query(PromptTemplate).filter(PromptTemplate.slug == "collectibles-standard").first()
    if not tmpl:
        tmpl = PromptTemplate(
            slug="collectibles-standard",
            name="Toy & Collectibles Accurate Retail Standard",
            brand_voice=(
                "Knowledgeable, collector-trusted, accurate, and concise. Highlight official manufacturer lineage, "
                "scale, edition specifics, and physical packaging condition without hype or unverified rarity claims."
            ),
            title_format_rule="[Brand] [Product Line] [Character / Model] ([Edition / Scale])",
            description_template=(
                "Lead with verified manufacturer, line, and packaging summary. Follow with bulleted collector "
                "specifications and physical inspection notes."
            ),
            required_fields=["title", "short_description", "full_description_html", "vendor", "product_type"],
            forbidden_words=[
                "guaranteed rare",
                "mint investment",
                "knockoff",
                "bootleg",
                "100% grail",
                "investment grade",
            ],
            seo_title_max_len=60,
            seo_desc_max_len=155,
            category_mappings={
                "action figure": "Toys & Games > Collectibles > Action & Toy Figures",
                "vinyl figure": "Toys & Games > Collectibles > Vinyl Figures",
                "chibi collector figure": "Toys & Games > Collectibles > Imported Figures",
                "transforming robot figure": "Toys & Games > Action Figures > Transforming Robots",
            },
            tag_normalization_rules={
                "shf": "S.H.Figuarts",
                "swbs": "Star Wars The Black Series",
                "dbz": "Dragon Ball Z",
                "gitd": "Glow in the Dark",
            },
            is_active=True,
            current_version=1,
        )
        db.add(tmpl)
        db.flush()

        ver = PromptVersion(
            template_id=tmpl.id,
            version_number=1,
            system_prompt=(
                "You are an expert catalog copywriter for an established toy and collectibles retailer. "
                "Use ONLY verified product facts and employee intake observations. Never invent safety ratings, "
                "piece counts, release years, or rarity claims."
            ),
            user_prompt_template=(
                "Generate structured JSON listing fields adhering to {{title_format_rule}} and brand voice."
            ),
            formatting_rules={"seo_title_max_len": 60, "seo_desc_max_len": 155},
            change_note="Initial production-oriented collectible listing standard",
            created_by_id=admin_user.id if admin_user else None,
        )
        db.add(ver)
        db.flush()

    db.commit()

    # 4. Seed 2 realistic demonstration products (only if database has 0 products) using the REAL pipeline!
    if db.query(Product).count() == 0:
        storage_root = settings.storage_path
        samples_dir = storage_root / "samples"

        def _seed_one_product(
            sku: str,
            price: float,
            qty: int,
            brand: str,
            condition: str,
            notes: str,
            sample_filename: str,
            auto_submit_demo: bool = False,
        ) -> None:
            p = Product(
                sku=sku,
                normalized_sku=normalize_sku(sku),
                barcode=None,  # Let the real ZXing barcode scanner decode the EAN-13 directly from the box photo!
                price=price,
                inventory_quantity=qty,
                brand=brand,
                condition=condition,
                employee_notes=notes,
                status=ProductState.UPLOADED.value,
                is_demo_seeded=True,
                created_by_id=admin_user.id if admin_user else None,
            )
            db.add(p)
            db.flush()
            db.add(
                ProductVariant(
                    product_id=p.id,
                    sku=sku,
                    price=price,
                    inventory_quantity=qty,
                    option1_name="Condition",
                    option1_value=condition,
                )
            )

            raw_bytes = (samples_dir / sample_filename).read_bytes()
            insp = inspect_and_validate_upload(raw_bytes)
            orig_rel = f"originals/seed_prod_{p.id}_{sample_filename}"
            thumb_rel = f"thumbnails/seed_prod_{p.id}_{sample_filename}.jpg"
            (storage_root / orig_rel).write_bytes(raw_bytes)
            create_thumbnail(storage_root / orig_rel, storage_root / thumb_rel)

            orig = OriginalImage(
                product_id=p.id,
                original_filename=sample_filename,
                safe_filename=sample_filename,
                storage_rel_path=orig_rel,
                thumbnail_rel_path=thumb_rel,
                mime_type=insp.mime_type,
                file_size_bytes=len(raw_bytes),
                width=insp.width,
                height=insp.height,
                exif_orientation=insp.exif_orientation,
                sha256_hash=insp.sha256_hash,
                phash=insp.phash,
                sort_order=0,
                is_primary=True,
            )
            db.add(orig)
            db.flush()
            p.primary_image_id = orig.id
            db.commit()

            enqueue_processing_job(db, p, run_async=False)

            if auto_submit_demo and admin_user:
                db.refresh(p)
                for c in p.candidates:
                    if c.is_selected:
                        c.confirmed_by_employee = True
                p.is_approved = True
                p.approved_by_id = admin_user.id
                p.status = ProductState.READY_FOR_SUBMISSION.value
                db.commit()
                submit_product_to_shopify(db, p, approved_by_user_id=admin_user.id, publish_live=False)
                p.status = ProductState.SUBMITTED.value
                db.commit()

        _seed_one_product(
            sku="BAN-SHF-55124",
            price=37.99,
            qty=14,
            brand="Bandai Tamashii Nations",
            condition="New - Factory Sealed",
            notes="Tamashii Quality silver sticker verified on front window; crisp corners.",
            sample_filename="bandai_shf_goku_bas55124_front.png",
            auto_submit_demo=False,
        )
        _seed_one_product(
            sku="TAK-MP-44S",
            price=249.99,
            qty=4,
            brand="Takara Tomy",
            condition="New - Factory Sealed",
            notes="Japanese import closed collector box; factory double-tape seal inspected.",
            sample_filename="takara_mp44s_optimus_prime_box.png",
            auto_submit_demo=True,
        )

        db.add(
            AuditEvent(
                actor_user_id=admin_user.id if admin_user else None,
                actor_email=admin_user.email if admin_user else "system",
                actor_role="admin",
                action="system.demo_seed_initialized",
                entity_type="system",
                entity_id="seed-v1",
                summary="Initialized Demo Mode workspace with 2 real-pipeline processed sample collectibles.",
                details_json={"is_demo_seeded": True},
            )
        )
        db.commit()
