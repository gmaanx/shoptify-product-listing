from dataclasses import dataclass, field
import hashlib
import io
from pathlib import Path
import time
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageFile, ImageOps

from app.config import settings

Image.MAX_IMAGE_PIXELS = 80_000_000
ImageFile.LOAD_TRUNCATED_IMAGES = False

ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp"}
_REMBG_SESSIONS: Dict[str, object] = {}
_REMBG_UNAVAILABLE_REASON: Optional[str] = None


@dataclass
class SourceImageInspection:
    width: int
    height: int
    mime_type: str
    exif_orientation: int
    sha256_hash: str
    phash: str


@dataclass
class ProcessedImageResult:
    output_abs_path: Path
    output_rel_path: str
    mask_abs_path: Path
    mask_rel_path: str
    width: int
    height: int
    file_size_bytes: int
    padding_ratio: float
    segmentation_backend: str
    foreground_coverage: float
    confidence_score: float
    needs_review: bool
    quality_warnings: List[str] = field(default_factory=list)
    bounding_box: Dict[str, int] = field(default_factory=dict)
    phash: str = ""
    processing_ms: int = 0


class ImageValidationError(ValueError):
    pass


def compute_dhash(pil_img: Image.Image, hash_size: int = 8) -> str:
    """Computes 64-bit difference perceptual hash (dHash) as a 16-char hex string."""
    gray = pil_img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
    pixels = np.asarray(gray, dtype=np.int16)
    diff = pixels[:, 1:] > pixels[:, :-1]
    bits = diff.flatten()
    val = 0
    for b in bits:
        val = (val << 1) | int(bool(b))
    return f"{val:016x}"


def hamming_distance_hex(h1: str, h2: str) -> int:
    if not h1 or not h2 or len(h1) != len(h2):
        return 64
    try:
        x = int(h1, 16) ^ int(h2, 16)
        return x.bit_count()
    except ValueError:
        return 64


def inspect_and_validate_upload(raw_bytes: bytes, declared_content_type: Optional[str] = None) -> SourceImageInspection:
    max_bytes = settings.max_upload_mb * 1024 * 1024
    if not raw_bytes:
        raise ImageValidationError("Uploaded file is empty.")
    if len(raw_bytes) > max_bytes:
        raise ImageValidationError(f"File exceeds maximum size limit of {settings.max_upload_mb} MB.")

    # Reject executable / script / SVG payloads upfront
    head = raw_bytes[:64].lstrip()
    if head.startswith((b"<svg", b"<?xml", b"<!DOCTYPE", b"<html", b"<script", b"MZ", b"\x7fELF")):
        raise ImageValidationError("Unsafe or unsupported file format rejected.")

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img_verify:
            img_verify.verify()
        with Image.open(io.BytesIO(raw_bytes)) as img:
            fmt = (img.format or "").upper()
            fmt_to_mime = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
            if fmt not in fmt_to_mime:
                raise ImageValidationError(f"Unsupported image format '{fmt or 'unknown'}'. Allowed: JPEG, PNG, WebP.")
            mime_type = fmt_to_mime[fmt]
            exif = img.getexif()
            exif_orientation = int(exif.get(274, 1)) if exif else 1
            transposed = ImageOps.exif_transpose(img)
            w, h = transposed.size
            if w < settings.min_image_dimension or h < settings.min_image_dimension:
                raise ImageValidationError(
                    f"Image dimensions ({w}x{h}px) are too small. Minimum required is {settings.min_image_dimension}x{settings.min_image_dimension}px."
                )
            if w > settings.max_image_dimension or h > settings.max_image_dimension:
                raise ImageValidationError(
                    f"Image dimensions ({w}x{h}px) exceed maximum allowed ({settings.max_image_dimension}px)."
                )
            phash = compute_dhash(transposed)
    except ImageValidationError:
        raise
    except Exception as exc:
        raise ImageValidationError(f"Invalid or corrupted image file: {exc}") from exc

    sha256_hash = hashlib.sha256(raw_bytes).hexdigest()
    return SourceImageInspection(
        width=w,
        height=h,
        mime_type=mime_type,
        exif_orientation=exif_orientation,
        sha256_hash=sha256_hash,
        phash=phash,
    )


def create_thumbnail(source_path: Path, thumb_path: Path, max_side: int = 480) -> None:
    thumb_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(source_path) as img:
        transposed = ImageOps.exif_transpose(img)
        if transposed.mode in ("RGBA", "LA") or (transposed.mode == "P" and "transparency" in transposed.info):
            rgba = transposed.convert("RGBA")
            white_bg = Image.new("RGB", rgba.size, (255, 255, 255))
            white_bg.paste(rgba, mask=rgba.split()[3])
            rgb = white_bg
        else:
            rgb = transposed.convert("RGB")
        rgb.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        rgb.save(thumb_path, format="JPEG", quality=86, optimize=True)


def create_ai_preview_bytes(source_path: Path, max_side: int = 1024) -> bytes:
    """Downscales large photos before AI vision inference to save tokens and bandwidth while preserving packaging text."""
    with Image.open(source_path) as img:
        transposed = ImageOps.exif_transpose(img).convert("RGB")
        transposed.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        transposed.save(buf, format="JPEG", quality=85, optimize=True)
        return buf.getvalue()


def _try_rembg_mask(rgb_pil: Image.Image, model_name: str) -> Tuple[Optional[np.ndarray], Optional[str]]:
    global _REMBG_UNAVAILABLE_REASON
    try:
        from rembg import new_session, remove  # type: ignore

        if model_name not in _REMBG_SESSIONS:
            _REMBG_SESSIONS[model_name] = new_session(model_name)
        session = _REMBG_SESSIONS[model_name]
        # Run segmentation on a bounded working copy if huge, then upsample mask cleanly
        orig_w, orig_h = rgb_pil.size
        work_pil = rgb_pil
        if max(orig_w, orig_h) > 1600:
            scale = 1600.0 / max(orig_w, orig_h)
            work_pil = rgb_pil.resize(
                (max(1, int(round(orig_w * scale))), max(1, int(round(orig_h * scale)))),
                Image.Resampling.LANCZOS,
            )
        mask_pil = remove(work_pil, session=session, only_mask=True, post_process_mask=True)
        if mask_pil.size != (orig_w, orig_h):
            mask_pil = mask_pil.resize((orig_w, orig_h), Image.Resampling.BILINEAR)
        mask_np = np.asarray(mask_pil.convert("L"), dtype=np.uint8)
        return mask_np, None
    except Exception as exc:
        _REMBG_UNAVAILABLE_REASON = str(exc)
        return None, str(exc)


def _opencv_grabcut_mask(rgb_np: np.ndarray) -> np.ndarray:
    """
    Deterministic computer-vision foreground segmentation using CIE LAB border modeling + OpenCV GrabCut.
    Used when explicitly selected or when neural rembg model weights are offline.
    """
    h, w = rgb_np.shape[:2]
    max_work = 900
    scale = min(1.0, max_work / float(max(h, w)))
    if scale < 1.0:
        small = cv2.resize(rgb_np, (max(32, int(w * scale)), max(32, int(h * scale))), interpolation=cv2.INTER_AREA)
    else:
        small = rgb_np.copy()

    sh, sw = small.shape[:2]
    lab = cv2.cvtColor(small, cv2.COLOR_RGB2LAB).astype(np.float32)

    border = max(4, int(min(sh, sw) * 0.05))
    border_pixels = np.concatenate(
        [
            lab[:border, :, :].reshape(-1, 3),
            lab[-border:, :, :].reshape(-1, 3),
            lab[:, :border, :].reshape(-1, 3),
            lab[:, -border:, :].reshape(-1, 3),
        ],
        axis=0,
    )
    bg_median = np.median(border_pixels, axis=0)
    bg_std = np.maximum(np.std(border_pixels, axis=0), 6.0)

    dist = np.linalg.norm((lab - bg_median) / bg_std, axis=2)
    dist_u8 = np.clip(dist * 38.0, 0, 255).astype(np.uint8)
    _, init_fg = cv2.threshold(dist_u8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    gc_mask = np.full((sh, sw), cv2.GC_PR_BGD, dtype=np.uint8)
    gc_mask[:border, :] = cv2.GC_BGD
    gc_mask[-border:, :] = cv2.GC_BGD
    gc_mask[:, :border] = cv2.GC_BGD
    gc_mask[:, -border:] = cv2.GC_BGD

    gc_mask[init_fg > 0] = cv2.GC_PR_FGD
    eroded = cv2.erode(init_fg, np.ones((7, 7), np.uint8), iterations=2)
    if np.count_nonzero(eroded) > (sh * sw * 0.01):
        gc_mask[eroded > 0] = cv2.GC_FGD

    bgd_model = np.zeros((1, 65), np.float64)
    fgd_model = np.zeros((1, 65), np.float64)
    try:
        cv2.grabCut(
            cv2.cvtColor(small, cv2.COLOR_RGB2BGR),
            gc_mask,
            None,
            bgd_model,
            fgd_model,
            3,
            cv2.GC_INIT_WITH_MASK,
        )
        final_small = np.where((gc_mask == cv2.GC_FGD) | (gc_mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    except Exception:
        final_small = init_fg

    if np.count_nonzero(final_small) < (sh * sw * 0.008):
        final_small = init_fg

    if (sh, sw) != (h, w):
        full_mask = cv2.resize(final_small, (w, h), interpolation=cv2.INTER_LINEAR)
    else:
        full_mask = final_small
    return full_mask


def _refine_foreground_mask(raw_mask: np.ndarray) -> Tuple[np.ndarray, int]:
    """
    Cleans isolated background noise, fills interior holes (critical for toy window boxes, blister cards,
    and printed white logos inside packaging), and produces a smooth anti-aliased edge boundary without
    modifying interior foreground opacity.
    Returns (refined_alpha_u8, significant_component_count).
    """
    h, w = raw_mask.shape[:2]
    _, binary = cv2.threshold(raw_mask, 115, 255, cv2.THRESH_BINARY)

    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    closed = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel, iterations=2)

    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(closed, connectivity=8)
    if num_labels <= 1:
        return raw_mask, 0

    areas = stats[1:, cv2.CC_STAT_AREA]
    max_area = int(np.max(areas)) if len(areas) > 0 else 0
    min_keep_area = max(int(h * w * 0.0015), int(max_area * 0.015))

    clean = np.zeros_like(binary)
    sig_components = 0
    for lbl in range(1, num_labels):
        area = int(stats[lbl, cv2.CC_STAT_AREA])
        if area >= min_keep_area:
            clean[labels == lbl] = 255
            if area >= max(int(max_area * 0.03), int(h * w * 0.004)):
                sig_components += 1

    # Flood-fill from outer border to fill enclosed interior holes (e.g. white text/window inside toy box)
    padded = cv2.copyMakeBorder(clean, 2, 2, 2, 2, cv2.BORDER_CONSTANT, value=0)
    flood = padded.copy()
    ff_mask = np.zeros((padded.shape[0] + 2, padded.shape[1] + 2), np.uint8)
    cv2.floodFill(flood, ff_mask, (0, 0), 255)
    holes = cv2.bitwise_not(flood)[2:-2, 2:-2]
    solid = cv2.bitwise_or(clean, holes)

    # Preserve solid 255 interior while gently anti-aliasing the 2px contour boundary
    interior = cv2.erode(solid, np.ones((3, 3), np.uint8), iterations=1)
    blurred = cv2.GaussianBlur(solid, (3, 3), 0.9)
    alpha = np.where(interior > 0, 255, blurred)
    alpha = np.where(solid == 0, np.minimum(alpha, 35), alpha).astype(np.uint8)
    alpha[alpha < 18] = 0
    return alpha, sig_components


def _analyze_difficult_cases(
    rgb_np: np.ndarray,
    alpha_np: np.ndarray,
    sig_components: int,
    backend_used: str,
    fallback_reason: Optional[str],
) -> Tuple[List[str], float, bool]:
    warnings: List[str] = []
    confidence = 0.94
    h, w = rgb_np.shape[:2]

    if fallback_reason:
        warnings.append(
            f"Neural rembg segmentation unavailable ({fallback_reason[:90]}); used OpenCV GrabCut fallback — human review required."
        )
        confidence -= 0.22

    if min(h, w) < 800:
        warnings.append(
            f"Low-resolution source photograph ({w}x{h}px < 800px); conservative non-generative Lanczos upscaling applied."
        )
        confidence -= 0.10

    fg_mask = alpha_np > 127
    fg_count = int(np.count_nonzero(fg_mask))
    total_px = h * w
    coverage = fg_count / float(max(1, total_px))

    if coverage < 0.03:
        warnings.append("Detected product occupies less than 3% of the frame — verify subject framing.")
        confidence -= 0.25
    elif coverage > 0.93:
        warnings.append("Foreground covers >93% of frame — background separation may be incomplete.")
        confidence -= 0.22

    gray = cv2.cvtColor(rgb_np, cv2.COLOR_RGB2GRAY)
    if fg_count > 100:
        ys, xs = np.where(fg_mask)
        y0, y1, x0, x1 = int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())
        crop_gray = gray[y0 : y1 + 1, x0 : x1 + 1]
        lap_var = float(cv2.Laplacian(crop_gray, cv2.CV_64F).var())
        if lap_var < 48.0:
            warnings.append(f"Low edge sharpness (Laplacian variance {lap_var:.1f}) — photograph may be slightly blurry.")
            confidence -= 0.12

        fg_luma = float(np.mean(gray[fg_mask]))
        if fg_luma < 48.0:
            warnings.append("Dark/underexposed product lighting detected — inspect shadow details.")
            confidence -= 0.10

        # Specular glare / transparent blister plastic check
        bright_ratio = float(np.count_nonzero(gray[fg_mask] > 246)) / float(fg_count)
        if bright_ratio > 0.22:
            warnings.append(
                "High specular highlights or white-surface reflectance detected (possible transparent blister or white packaging)."
            )
            confidence -= 0.09

    # White-on-white / low foreground-to-background contrast check
    bg_mask = alpha_np == 0
    if fg_count > 200 and int(np.count_nonzero(bg_mask)) > 200:
        lab = cv2.cvtColor(rgb_np, cv2.COLOR_RGB2LAB).astype(np.float32)
        fg_border_band = cv2.dilate((alpha_np > 127).astype(np.uint8), np.ones((9, 9), np.uint8)) - (
            cv2.erode((alpha_np > 127).astype(np.uint8), np.ones((9, 9), np.uint8))
        )
        bg_ring = cv2.dilate((alpha_np > 127).astype(np.uint8), np.ones((21, 21), np.uint8)) - (
            cv2.dilate((alpha_np > 127).astype(np.uint8), np.ones((9, 9), np.uint8))
        )
        if np.count_nonzero(fg_border_band) > 50 and np.count_nonzero(bg_ring) > 50:
            delta_e = float(
                np.linalg.norm(
                    np.median(lab[fg_border_band > 0], axis=0) - np.median(lab[bg_ring > 0], axis=0)
                )
            )
            if delta_e < 13.5:
                warnings.append(
                    "Low edge contrast between product and original background (white-on-white or translucent edge)."
                )
                confidence -= 0.14

    # Frame cutoff / border touch detection
    top_touch = np.count_nonzero(fg_mask[0, :]) / float(w)
    bot_touch = np.count_nonzero(fg_mask[-1, :]) / float(w)
    left_touch = np.count_nonzero(fg_mask[:, 0]) / float(h)
    right_touch = np.count_nonzero(fg_mask[:, -1]) / float(h)
    if max(top_touch, bot_touch, left_touch, right_touch) > 0.05:
        warnings.append("Product touches image border — verify product or packaging is not clipped out of frame.")
        confidence -= 0.12

    if sig_components > 1:
        warnings.append(
            f"Multiple distinct foreground objects detected ({sig_components} items) — verify accessories and packaging pieces."
        )
        confidence -= 0.06

    confidence = round(float(np.clip(confidence, 0.15, 0.99)), 2)
    needs_review = confidence < 0.78 or bool(fallback_reason) or coverage < 0.03 or coverage > 0.93
    return warnings, confidence, needs_review


def process_product_photograph(
    source_path: Path,
    output_filename: str,
    mask_filename: str,
    padding_ratio: Optional[float] = None,
    provider_override: Optional[str] = None,
) -> ProcessedImageResult:
    """
    Executes the 12-step authentic non-generative studio photograph pipeline:
    1. EXIF orientation transpose
    2. Foreground product detection & segmentation (rembg U2-Net or explicit OpenCV GrabCut)
    3. Background removal (or native alpha preservation if source already provides clean cutout transparency)
    4. Foreground mask hole-filling & noise cleanup
    5. Edge-preserving boundary anti-aliasing (zero interior pixel alteration)
    6. Tight foreground bounding box calculation
    7. Crop unnecessary surrounding space
    8. Aspect-ratio preserving conservative Lanczos resize (zero stretching/distortion)
    9. Exact centering on square canvas
    10. Pure white RGB(255, 255, 255) studio background
    11. Exact 2048 x 2048 pixel export
    12. Output lossless optimization & post-export validation
    """
    t0 = time.perf_counter()
    canvas_size = settings.output_canvas_size  # 2048
    pad = settings.default_image_padding_ratio if padding_ratio is None else float(np.clip(padding_ratio, 0.0, 0.35))
    provider = (provider_override or settings.segmentation_provider or "auto").lower()

    if not source_path.exists():
        raise ImageValidationError(f"Source image does not exist: {source_path}")

    with Image.open(source_path) as raw_img:
        oriented = ImageOps.exif_transpose(raw_img)
        has_meaningful_alpha = False
        existing_alpha: Optional[np.ndarray] = None
        if oriented.mode in ("RGBA", "LA") or (oriented.mode == "P" and "transparency" in oriented.info):
            rgba_src = oriented.convert("RGBA")
            alpha_ch = np.asarray(rgba_src.split()[3], dtype=np.uint8)
            if int(np.count_nonzero(alpha_ch < 245)) > int(alpha_ch.size * 0.05) and int(
                np.count_nonzero(alpha_ch > 20)
            ) > int(alpha_ch.size * 0.01):
                has_meaningful_alpha = True
                existing_alpha = alpha_ch
            # Composite over white for clean RGB color reference
            white_ref = Image.new("RGB", rgba_src.size, (255, 255, 255))
            white_ref.paste(rgba_src, mask=rgba_src.split()[3])
            rgb_pil = white_ref
        else:
            rgb_pil = oriented.convert("RGB")

    rgb_np = np.asarray(rgb_pil, dtype=np.uint8)
    fallback_reason: Optional[str] = None

    if has_meaningful_alpha and existing_alpha is not None and provider == "auto":
        raw_mask = existing_alpha
        backend_used = "source_alpha_channel"
    elif provider in ("auto", "rembg"):
        rembg_mask, err = _try_rembg_mask(rgb_pil, settings.rembg_model)
        if rembg_mask is not None:
            raw_mask = rembg_mask
            backend_used = f"rembg:{settings.rembg_model}"
        else:
            if provider == "rembg":
                raise RuntimeError(f"Configured rembg background removal provider failed to run: {err}")
            raw_mask = _opencv_grabcut_mask(rgb_np)
            backend_used = "opencv_grabcut_fallback"
            fallback_reason = err or "rembg unavailable"
    elif provider == "opencv_grabcut":
        raw_mask = _opencv_grabcut_mask(rgb_np)
        backend_used = "opencv_grabcut"
    else:
        raise ValueError(f"Unknown segmentation provider '{provider}'")

    alpha_np, sig_components = _refine_foreground_mask(raw_mask)
    warnings, confidence, needs_review = _analyze_difficult_cases(
        rgb_np, alpha_np, sig_components, backend_used, fallback_reason
    )

    # Step 6 & 7: Determine product foreground bounding box and crop surrounding space
    ys, xs = np.where(alpha_np > 20)
    orig_h, orig_w = rgb_np.shape[:2]
    if len(xs) == 0 or len(ys) == 0:
        x0, y0, x1, y1 = 0, 0, orig_w, orig_h
        warnings.append("No distinct foreground mask found — retained full frame and flagged for mandatory human review.")
        alpha_np = np.full((orig_h, orig_w), 255, dtype=np.uint8)
        confidence = 0.20
        needs_review = True
    else:
        x0, x1 = int(xs.min()), int(xs.max()) + 1
        y0, y1 = int(ys.min()), int(ys.max()) + 1

    bbox = {"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0}
    crop_rgb = rgb_np[y0:y1, x0:x1]
    crop_alpha = alpha_np[y0:y1, x0:x1]
    crop_h, crop_w = crop_rgb.shape[:2]

    # Step 8: Resize while strictly preserving aspect ratio (uniform scale factor)
    usable_span = max(256, int(round(canvas_size * (1.0 - 2.0 * pad))))
    scale = usable_span / float(max(crop_w, crop_h))
    new_w = max(1, min(canvas_size, int(round(crop_w * scale))))
    new_h = max(1, min(canvas_size, int(round(crop_h * scale))))

    crop_rgba_pil = Image.fromarray(np.dstack([crop_rgb, crop_alpha]), mode="RGBA")
    resized_rgba = crop_rgba_pil.resize((new_w, new_h), Image.Resampling.LANCZOS)

    # Step 9 & 10: Center on exact 2048 x 2048 pure white RGB(255, 255, 255) canvas
    canvas = Image.new("RGB", (canvas_size, canvas_size), (255, 255, 255))
    offset_x = (canvas_size - new_w) // 2
    offset_y = (canvas_size - new_h) // 2
    canvas.paste(resized_rgba.convert("RGB"), (offset_x, offset_y), mask=resized_rgba.split()[3])

    # Enforce strict RGB(255, 255, 255) outside foreground mask
    canvas_np = np.asarray(canvas, dtype=np.uint8).copy()
    full_alpha_canvas = np.zeros((canvas_size, canvas_size), dtype=np.uint8)
    resized_alpha_np = np.asarray(resized_rgba.split()[3], dtype=np.uint8)
    full_alpha_canvas[offset_y : offset_y + new_h, offset_x : offset_x + new_w] = resized_alpha_np
    canvas_np[full_alpha_canvas == 0] = (255, 255, 255)
    final_pil = Image.fromarray(canvas_np, mode="RGB")

    # Save 2048x2048 processed studio output & mask preview
    storage_root = settings.storage_path
    output_rel = f"processed/{output_filename}"
    mask_rel = f"masks/{mask_filename}"
    output_abs = storage_root / output_rel
    mask_abs = storage_root / mask_rel
    output_abs.parent.mkdir(parents=True, exist_ok=True)
    mask_abs.parent.mkdir(parents=True, exist_ok=True)

    final_pil.save(output_abs, format="PNG", optimize=True, compress_level=6)

    # Save visual mask preview (512x512 high-contrast matte preview for fast UI inspection)
    mask_preview = Image.fromarray(full_alpha_canvas, mode="L").resize((512, 512), Image.Resampling.NEAREST)
    mask_preview.save(mask_abs, format="PNG", optimize=True)

    # Post-export verification
    with Image.open(output_abs) as verify_out:
        vw, vh = verify_out.size
        if (vw, vh) != (canvas_size, canvas_size) or verify_out.mode != "RGB":
            raise RuntimeError(f"Output verification failed: expected {canvas_size}x{canvas_size} RGB, got {vw}x{vh} {verify_out.mode}")

    fg_coverage = round(float(np.count_nonzero(alpha_np > 127)) / float(max(1, orig_h * orig_w)), 4)
    out_phash = compute_dhash(final_pil)
    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    return ProcessedImageResult(
        output_abs_path=output_abs,
        output_rel_path=output_rel,
        mask_abs_path=mask_abs,
        mask_rel_path=mask_rel,
        width=canvas_size,
        height=canvas_size,
        file_size_bytes=output_abs.stat().st_size,
        padding_ratio=pad,
        segmentation_backend=backend_used,
        foreground_coverage=fg_coverage,
        confidence_score=confidence,
        needs_review=needs_review,
        quality_warnings=warnings,
        bounding_box=bbox,
        phash=out_phash,
        processing_ms=elapsed_ms,
    )
