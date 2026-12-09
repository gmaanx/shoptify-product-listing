from dataclasses import dataclass
from pathlib import Path
import re
from typing import List, Optional

import cv2
import numpy as np
from PIL import Image, ImageOps

from app.schemas import validate_gtin_checksum

try:
    import zxingcpp  # type: ignore
    HAS_ZXING = True
except Exception:
    zxingcpp = None
    HAS_ZXING = False


@dataclass
class DetectedBarcode:
    text: str
    symbology: str
    is_valid_gtin: bool
    normalized_gtin: str
    source_image_path: str


def generate_ean13_with_checksum(prefix12: str) -> str:
    digits = re.sub(r"\D", "", prefix12)[:12].ljust(12, "0")
    total = sum(int(d) * (3 if i % 2 == 1 else 1) for i, d in enumerate(digits))
    check = (10 - (total % 10)) % 10
    return f"{digits}{check}"


def draw_ean13_barcode_array(ean13: str, bar_width: int = 3, bar_height: int = 90) -> np.ndarray:
    """Renders a real, standard-compliant scannable EAN-13 barcode bitmap for sample toy box fixtures & tests."""
    L_CODES = ["0001101", "0011001", "0010011", "0111101", "0100011", "0110001", "0101111", "0111011", "0110111", "0001011"]
    G_CODES = ["0100111", "0110011", "0011011", "0100001", "0011101", "0111001", "0000101", "0010001", "0001001", "0010111"]
    R_CODES = ["1110010", "1100110", "1101100", "1000010", "1011100", "1001110", "1010000", "1000100", "1001000", "1110100"]
    PARITY = ["LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG", "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL"]

    if len(ean13) != 13 or not ean13.isdigit():
        ean13 = generate_ean13_with_checksum(ean13)

    first = int(ean13[0])
    left_digits = ean13[1:7]
    right_digits = ean13[7:13]
    pattern_spec = PARITY[first]

    bits = "000000000" + "101"
    for d_char, p_char in zip(left_digits, pattern_spec):
        d = int(d_char)
        bits += L_CODES[d] if p_char == "L" else G_CODES[d]
    bits += "01010"
    for d_char in right_digits:
        bits += R_CODES[int(d_char)]
    bits += "101" + "000000000"

    width_px = len(bits) * bar_width
    canvas = np.full((bar_height + 24, width_px, 3), 255, dtype=np.uint8)
    for idx, bit in enumerate(bits):
        if bit == "1":
            x0 = idx * bar_width
            canvas[12 : 12 + bar_height, x0 : x0 + bar_width] = (15, 15, 15)
    return canvas


def decode_barcodes_from_image(image_path: Path) -> List[DetectedBarcode]:
    if not image_path.exists():
        return []
    results: List[DetectedBarcode] = []
    seen: set[str] = set()

    try:
        with Image.open(image_path) as pil_img:
            pil_img = ImageOps.exif_transpose(pil_img).convert("RGB")
            rgb = np.array(pil_img)
    except Exception:
        return []

    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8)).apply(gray)
    candidates_np = [rgb, gray, clahe]
    if max(gray.shape[:2]) > 1800:
        scale = 1400.0 / max(gray.shape[:2])
        resized = cv2.resize(gray, (0, 0), fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        candidates_np.append(resized)

    if HAS_ZXING and zxingcpp is not None:
        for arr in candidates_np:
            try:
                barcodes = zxingcpp.read_barcodes(arr)
                for b in barcodes:
                    raw_val = (b.text or "").strip()
                    if not raw_val or raw_val in seen:
                        continue
                    seen.add(raw_val)
                    ok, cleaned = validate_gtin_checksum(raw_val)
                    results.append(
                        DetectedBarcode(
                            text=raw_val,
                            symbology=str(b.format),
                            is_valid_gtin=ok and bool(cleaned),
                            normalized_gtin=cleaned if ok else "",
                            source_image_path=str(image_path),
                        )
                    )
            except Exception:
                continue

    return results


_MODEL_CODE_RE = re.compile(r"\b([A-Z]{2,5}[-_ ]?\d{2,6}[A-Z0-9]?)\b")


def extract_packaging_identifiers_from_clues(
    filenames: List[str],
    employee_notes: Optional[str],
    brand_hint: Optional[str],
) -> dict:
    """
    Extracts structured model numbers, edition tags, and scale indicators present in filenames or employee intake notes.
    Never fabricates OCR text that is not actually present.
    """
    combined = " | ".join([*(filenames or []), employee_notes or "", brand_hint or ""])
    upper = combined.upper()
    model_matches = _MODEL_CODE_RE.findall(upper)
    filtered_models = [
        m.replace(" ", "-").replace("_", "-")
        for m in model_matches
        if not m.startswith(("IMG", "DSC", "PHOTO", "SCREEN", "WEBP", "JPEG"))
    ]

    scale: Optional[str] = None
    for s in ("1/6", "1/12", "1/10", "1/18", "1/64", "1/144", "1/100", "3.75\"", "6-INCH", "6 INCH"):
        if s in upper or s.replace("/", "-") in upper:
            scale = s.replace("-INCH", " inch").lower() if "INCH" in s else s
            break

    edition: Optional[str] = None
    for ed_kw, label in [
        ("SDCC", "San Diego Comic-Con Exclusive"),
        ("CHASE", "Limited Chase Variant"),
        ("EXCLUSIVE", "Retailer Exclusive Edition"),
        ("DELUXE", "Deluxe Collector Edition"),
        ("FIRST EDITION", "First Edition Release"),
        ("METALLIC", "Metallic Paint Variant"),
        ("GITD", "Glow-in-the-Dark Variant"),
        ("RETRO", "Retro Cardback Edition"),
    ]:
        if ed_kw in upper:
            edition = label
            break

    return {
        "detected_model_numbers": list(dict.fromkeys(filtered_models)),
        "detected_scale": scale,
        "detected_edition": edition,
    }
