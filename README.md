# ListingFlow AI — Shopify Product Listing Automation Platform

**ListingFlow AI** is an internal, production-oriented Shopify product listing automation platform engineered for an established **toy and collectibles retailer**.

It automates repetitive studio image preparation, physical GS1 barcode decoding, collectible variant identification, structured retail copy generation, multi-signal duplicate prevention, and draft-first Shopify Admin GraphQL synchronization — while preserving **100% authentic product photographs (zero generative image replacement)** and **mandatory human review control**.

---

## Quick-Start Instructions (Zero API Keys Required for Demo Mode)

### Prerequisites
- **Python 3.12+** with [`uv`](https://docs.astral.sh/uv/)
- **Node.js 20+** and `npm`

### Option A — One-Command Windows PowerShell Launch
```powershell
.\start-dev.ps1
```

### Option B — Manual Two-Terminal Launch (Windows / macOS / Linux)

**Terminal 1 — FastAPI Image CV & Orchestration Backend (`http://127.0.0.1:8005`):**
```bash
cd backend
uv sync
uv run uvicorn app.main:app --host 127.0.0.1 --port 8005 --reload
```

**Terminal 2 — Next.js Employee Workbench (`http://localhost:3000`):**
```bash
cd frontend
npm install
npm run dev
```

Open **`http://localhost:3000`** and sign in using one of the Demo Mode evaluation accounts:
- **Administrator:** `admin@collectiblesvault.local` / `AdminDemo!2026`
- **QA Reviewer:** `reviewer@collectiblesvault.local` / `ReviewDemo!2026`
- **Intake Associate:** `staff@collectiblesvault.local` / `StaffDemo!2026`

### Option C — Docker Compose
```bash
docker compose up --build
```
- Frontend: `http://localhost:3000`
- Backend OpenAPI Docs: `http://127.0.0.1:8000/docs` (mapped in `docker-compose.yml`)

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    Next.js 16 + TypeScript + Tailwind                   │
│   10-Page Internal Retail Workbench (Operate Mode, Accessible UI)       │
│  Dashboard · Intake · Queue · Review (Before/After 2048px) · Library    │
│  Prompt Templates · Shopify Adapter · Analytics · Settings · Audit Log  │
└───────────────────────────────────┬─────────────────────────────────────┘
                                    │ /api/* & /media/* (HttpOnly + CSRF / Bearer)
┌───────────────────────────────────▼─────────────────────────────────────┐
│                  Python 3.12 FastAPI Orchestration Core                 │
│  ┌─────────────────────┐  ┌─────────────────────┐  ┌─────────────────┐  │
│  │ 12-Step Non-Gen CV  │  │ 7-Stage Collectible │  │ Structured AI   │  │
│  │ Pillow + OpenCV +   │  │ ID + ZXing Barcode  │  │ Gemini / OpenAI │  │
│  │ rembg (2048x2048)   │  │ + Provenance Cache  │  │ Claude / Demo   │  │
│  └──────────┬──────────┘  └──────────┬──────────┘  └────────┬────────┘  │
│             └────────────────────────┼──────────────────────┘           │
│  ┌───────────────────────────────────▼───────────────────────────────┐  │
│  │ Bounded-Concurrency State Machine + Multi-Signal Duplicate Engine │  │
│  │ + Shopify Admin GraphQL (2024-10) Adapter / Simulated Demo Store  │  │
│  └───────────────────────────────────┬───────────────────────────────┘  │
└──────────────────────────────────────┼──────────────────────────────────┘
                                       │
          ┌────────────────────────────┴────────────────────────────┐
          ▼                                                         ▼
┌───────────────────────────┐                         ┌───────────────────────────┐
│ SQLite (WAL) / PostgreSQL │                         │ Local File Storage        │
│ 19 Relational ORM Tables  │                         │ originals/ (immutable)    │
│ (SQLAlchemy 2.0)          │                         │ processed/ (2048x2048)    │
└───────────────────────────┘                         │ masks/ & thumbnails/      │
                                                      └───────────────────────────┘
```

---

## Implemented vs. Simulated Functionality (Honest Operational Matrix)

| Capability | In Demo Mode (`DEMO_MODE=true`) | In Live Mode (`DEMO_MODE=false` + Credentials) |
|---|---|---|
| **2048×2048 White-BG Studio Cutout** | **LIVE** (`rembg:u2netp` neural matting + OpenCV GrabCut fallback) | **LIVE** |
| **EXIF Transpose, Aspect Ratio & Difficult-Case Quality Warnings** | **LIVE** | **LIVE** |
| **Physical Barcode Decoding from Photos** | **LIVE** (`zxing-cpp` EAN-13/UPC-A/EAN-8 + GS1 modulo-10 checksum) | **LIVE** |
| **Multi-Signal Duplicate Detection (SKU, GTIN, dHash, Variant Check)** | **LIVE** (checks local DB + Simulated Demo Shopify Catalog) | **LIVE** (checks local DB + Live Shopify GraphQL Catalog) |
| **Product Identification & Research** | **SIMULATED CATALOG** (matches local collectible reference catalog; labeled `Demo Reference Catalog`) | **LIVE** (Gemini/OpenAI Vision 1024px OCR + configured HTTPS Catalog API with caching) |
| **AI Listing Content Generation** | **DETERMINISTIC FIXTURES** (fact-grounded template output labeled `Deterministic Demo Fixture`) | **LIVE** (Gemini `2.5-flash`, OpenAI `gpt-4o-mini`, or Anthropic Claude JSON validated via Pydantic) |
| **Shopify Draft Submission & Partial-Failure Recovery** | **SIMULATED STORE** (assigns simulated `gid://shopify/Product/...`, labeled `Simulated Demo Store`) | **LIVE** (Shopify Admin GraphQL `2024-10`: `productCreate`, `productVariantsBulkUpdate`, `stagedUploadsCreate`, `inventorySetQuantities`) |

---

## Environment Configuration Guide

Copy `.env.example` to `backend/.env` (or configure via **Settings** in the UI as an Administrator):

| Variable | Default | Purpose |
|---|---|---|
| `DEMO_MODE` | `true` | Enables zero-key evaluation with honest demo badges. Set `false` for live production. |
| `SECRET_KEY` | *(dev placeholder)* | **Must** be replaced with 32+ cryptographic random bytes in production. |
| `DATABASE_URL` | `sqlite:///./listingflow.db` | SQLAlchemy connection string. Swap to `postgresql+psycopg://user:pass@host:5432/listingflow` for PostgreSQL. |
| `SEGMENTATION_PROVIDER` | `auto` | `auto` tries `rembg` neural segmentation first and falls back to `opencv_grabcut` with an explicit human-review warning if neural weights are offline. |
| `DEFAULT_IMAGE_PADDING_RATIO` | `0.06` | Close-crop studio padding (`6%` per side on `2048×2048` canvas). Adjustable per image in Review UI. |
| `MANUAL_LISTING_MINUTES_BASELINE` | `18.0` | Retailer's baseline manual listing minutes per product for honest time-saved calculation. |

---

## Shopify Admin GraphQL (`2024-10`) Setup Guide

1. In your Shopify Admin, navigate to **Settings → Apps and sales channels → Develop apps → Create an app**.
2. Configure **Admin API integration** with **least-privilege scopes only**:
   - `read_products`
   - `write_products`
   - `read_inventory`
   - `write_inventory`
   - `write_files` *(for staged asynchronous 2048×2048 PNG uploads)*
3. Install the app to your store and copy the `shpat_...` Admin API access token.
4. Retrieve your target **Location ID** (`gid://shopify/Location/<ID>`) via **Shopify Integration → Test Connectivity** or your Shopify Admin URL.
5. Set in `backend/.env` (or **Settings** UI):
   ```env
   DEMO_MODE=false
   SHOPIFY_MODE=live
   SHOPIFY_SHOP_DOMAIN=your-store.myshopify.com
   SHOPIFY_ACCESS_TOKEN=shpat_xxxxxxxxxxxxxxxxxxxxxxxx
   SHOPIFY_API_VERSION=2024-10
   SHOPIFY_LOCATION_ID=gid://shopify/Location/123456789
   ```
6. **Safety Guarantees:**
   - Products are created as **`DRAFT` by default** (`status: DRAFT`). Live `ACTIVE` publishing requires ticking two explicit confirmation controls.
   - If `productCreate` succeeds (`shopify_product_gid` persisted) and media upload or inventory assignment times out, retrying reuses the saved `shopify_product_gid` and **never creates duplicate Shopify products**.

---

## AI Provider Setup Guide

ListingFlow AI uses a provider-agnostic structured schema (`AIContentStructuredSchema`) so you are never locked into a single AI vendor:

- **Google Gemini (Recommended for low cost + strong packaging OCR):**
  Set `DEMO_MODE=false`, `AI_PROVIDER=gemini`, `GEMINI_API_KEY=...` (uses `gemini-2.5-flash` by default).
- **OpenAI:**
  Set `DEMO_MODE=false`, `AI_PROVIDER=openai`, `OPENAI_API_KEY=sk-...` (uses `gpt-4o-mini` by default).
- **Anthropic Claude:**
  Set `DEMO_MODE=false`, `AI_PROVIDER=claude`, `ANTHROPIC_API_KEY=sk-ant-...` (uses `claude-3-5-sonnet-latest`).

**Cost-control protections built in:**
- Photographs are downscaled to max `1024px` JPEG previews in memory before vision API calls while keeping full-resolution originals untouched for `2048×2048` studio output.
- Identical identification/content prompts are cached in `research_cache`.
- Selective single-field regeneration updates one field without re-running the entire pipeline or overwriting locked employee edits.

---

## 12-Step Non-Generative Image Processing Pipeline

Located in `backend/app/services/image_pipeline.py`:
1. **EXIF Orientation Correction:** Reads EXIF tag `274` and applies `ImageOps.exif_transpose`.
2. **Foreground Segmentation:** Executes `rembg` (`u2netp` / `u2net`) neural alpha matting (or explicit `opencv_grabcut` CIE-LAB border background modeling).
3. **Background Removal:** Strips tabletop/studio clutter without altering product pixels.
4. **Interior Hole-Filling & Speckle Cleanup:** Flood-fills enclosed packaging regions so collector window blisters, white logos, and barcodes inside the box silhouette are never punched out.
5. **Contour Anti-Aliasing:** Applies a 2px boundary ramp while keeping interior alpha strictly `255`.
6. **Tight Foreground Bounding Box:** Computes exact non-zero alpha extents.
7. **Whitespace Cropping:** Crops dead space around the physical item.
8. **Aspect-Ratio-Preserving Resize:** Uniform scale factor (`Image.Resampling.LANCZOS`) — **zero stretching, zero generative hallucination**.
9. **Square Centering:** Centers cropped product symmetrically on a `2048 × 2048` canvas.
10. **Pure White Studio Background:** Enforces exact `RGB(255, 255, 255)` outside the foreground mask.
11. **Exact `2048 × 2048` Export:** Lossless optimized 24-bit RGB PNG.
12. **Post-Export Verification & Difficult-Case Warnings:** Verifies dimensions/mode and flags low resolution (`<800px`), blur (Laplacian variance), dark exposure, white-on-white low Delta-E contrast, high blister glare, border cutoff, and multi-object scenes for human review.

---

## Database Schema Documentation (19 Tables)

Defined in `backend/app/models.py` using SQLAlchemy 2.0 ORM (SQLite WAL default, PostgreSQL-compatible):
1. `roles` — RBAC roles (`admin`, `reviewer`, `employee`) and granular capability flags.
2. `users` — Staff accounts, PBKDF2-SHA256 password hashes, active status, login timestamps.
3. `products` — Core intake fields, 11-state workflow status, approval metadata, duplicate summary.
4. `product_variants` — Variant SKU, GTIN, pricing, weight, condition option, inventory quantity.
5. `original_images` — Immutable source file path, thumbnail path, dimensions, EXIF, SHA-256, 64-bit `dHash`.
6. `processed_images` — `2048×2048` output path, mask preview path, padding ratio, segmentation engine, heuristic confidence, quality warnings JSON.
7. `identification_candidates` — Ranked collectible matches, model/edition/scale attributes, supporting evidence, conflicting edition warnings, missing unverified facts.
8. `research_evidence` — Per-fact provenance ledger (`verified_fact`, `photo_extracted`, `ai_inferred`, `employee_provided`, `unverified`).
9. `generated_contents` — Structured listing fields, sanitized HTML, `collectible.*` metafields, `employee_edited_fields` locks, `revision_history` snapshots.
10. `prompt_templates` — Brand voice, title pattern, forbidden words, SEO character targets, category & tag rules.
11. `prompt_versions` — Immutable version history for prompt templates enabling 1-click rollback.
12. `processing_jobs` — Persistent pipeline runs, progress percentage, completed step list, durations, errors.
13. `processing_attempts` — Per-step execution audit (`attempt_number`, provider, latency, error details).
14. `duplicate_matches` — Multi-signal collision records and authorized Reviewer resolutions.
15. `shopify_submissions` — Idempotency key (`UNIQUE`), target status (`DRAFT`/`ACTIVE`), preserved `shopify_product_gid`, media/inventory sync flags, retry counter.
16. `integration_settings` — Runtime configuration overrides persisted in DB.
17. `audit_events` — Append-only security and operational audit trail.
18. `usage_metrics` — Token counts, estimated USD costs, latencies, cache hits, retry telemetry.
19. `research_cache` — Hashed TTL cache for catalog research and AI responses.

---

## Automated Testing Instructions

### 1. Backend Unit, CV, Workflow & Security Suite (Pytest)
```bash
cd backend
uv run pytest -v
```
Verifies `2048×2048` white background & aspect ratio preservation, EXIF rotation, unsafe/SVG upload rejection, multi-image reorder & SHA-256 duplicate rejection, GS1 barcode checksum & ZXing photo decoding, duplicate SKU detection, employee edit locking, end-to-end approval gate, partial Shopify failure recovery without duplicate creation, interrupted job retry without duplicate work, AI schema validation, RBAC enforcement, secret masking, XSS sanitization, and SSRF protection.

### 2. Critical Employee Journey End-to-End Suite (Playwright)
With backend (`:8005`) and frontend (`:3000`) running:
```bash
cd frontend
npx playwright test
```

---

## Known Limitations

1. **Translucent Blisters & White-on-White Subjects:** Transparent plastic clamshells shot against bright white backgrounds have inherently low edge contrast. Rather than guessing or using generative fill, the pipeline detects low border CIE-LAB Delta-E / high specular glare, flags `needs_review=true`, and provides an adjustable margin reprocessor plus a **Manual Cutout** override upload.
2. **Demo Catalog Coverage:** In offline Demo Mode without a live AI vision key or supplier catalog API, products outside the seeded collectible catalog fall back honestly to an `"Unconfirmed — Requires Employee Confirmation"` candidate rather than fabricating franchise or edition specs.
3. **Single-Node Thread Queue:** Background jobs execute via a bounded in-process thread semaphore (`JOB_CONCURRENCY_LIMIT=2`), avoiding Redis operational overhead for an internal retail team. Multi-node horizontal scaling would replace `job_runner.py`'s thread trigger with Dramatiq/Celery backed by PostgreSQL/Redis.
4. **Demo Authentication Notice:** Seeded demo accounts (`*@collectiblesvault.local`) exist strictly for local evaluation. Production deployment must disable `DEMO_MODE`, rotate `SECRET_KEY`, and provision real employee accounts (or SSO).

---

## Production Deployment Checklist

- [ ] Set `APP_ENV=production` and `DEMO_MODE=false`.
- [ ] Generate a strong 64-byte `SECRET_KEY` and remove/deactivate seeded `*.local` demo accounts.
- [ ] Point `DATABASE_URL` to managed PostgreSQL (`postgresql+psycopg://...`) with automated daily backups.
- [ ] Mount `STORAGE_DIR` on durable backed-up block/NAS storage (or S3-compatible object storage).
- [ ] Configure TLS/HTTPS termination (Nginx / Caddy / Cloudflare Tunnel) so `Secure` HttpOnly session cookies are enforced.
- [ ] Provision least-privilege Shopify custom app token (`SHOPIFY_MODE=live`) and verify connectivity on `/shopify`.
- [ ] Configure `GEMINI_API_KEY` or `OPENAI_API_KEY` and set budget alerts in your cloud provider console.

---

## Estimated Operating Cost Model (Representative Retail Workload)

Assumptions: **1,000 new collectible listings / month** (~3 photographs per product = 3,000 photos/month):

| Component | Provider / Mode | Estimated Monthly Cost (USD) |
|---|---|---|
| **2048×2048 Image Background Removal** | Local CPU (`rembg` ONNX + Pillow + OpenCV) | **$0.00** (runs locally; zero per-image SaaS fee vs. ~$90–$290/mo on commercial cutout APIs) |
| **Barcode Decoding & Duplicate Detection** | Local CPU (`zxing-cpp` + 64-bit `dHash` + SQLite/Postgres) | **$0.00** |
| **Vision OCR + Structured Listing Generation** | Gemini 2.5 Flash or GPT-4o-mini (~1,800 input tokens incl. 1024px JPEG + ~650 output tokens/product, ~20% cache hit rate) | **~$0.65 – $2.40 / month** |
| **Application Hosting (Internal VM or On-Prem Workstation)** | Existing warehouse workstation ($0) or 2 vCPU / 4 GB Cloud VM | **$0.00 – $24.00 / month** |
| **Total Estimated Operating Cost** | **1,000 products / month** | **~$0.65 – $26.40 / month** |

---

## Dependency & License Information (Permissive, Client-Owned Stack)

All core dependencies use permissive open-source licenses with zero proprietary vendor lock-in:
- **Backend:** FastAPI (MIT), Uvicorn (BSD-3-Clause), SQLAlchemy (MIT), Pydantic (MIT), Pillow (MIT-CMU), OpenCV-Python-Headless (Apache-2.0), NumPy (BSD-3-Clause), ONNX Runtime (MIT), `rembg` (MIT), `zxing-cpp` (Apache-2.0), HTTPX (BSD-3-Clause), PyJWT (MIT), Pytest (MIT).
- **Frontend:** Next.js (MIT), React (MIT), TypeScript (Apache-2.0), Tailwind CSS (MIT), Lucide Icons (ISC), Playwright (Apache-2.0).
