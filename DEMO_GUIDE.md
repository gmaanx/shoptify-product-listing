# ListingFlow AI — 90-Second Executive Demo Guide

No external API keys, paid subscriptions, or live Shopify store credentials are required to run this demonstration.

---

## Pre-Flight (Already Running or 1-Command Start)

- **Frontend Workbench:** `http://localhost:3000`
- **FastAPI Backend API:** `http://127.0.0.1:8005/docs`
- **One-Command Windows Launcher:** `.\start-dev.ps1`

---

## The 90-Second Live Walkthrough

### 0:00 – 0:15 · Sign In & Inspect Operations Dashboard
1. Open `http://localhost:3000/login`.
2. Click the **Maya Lin — Administrator** demo card (or click **Sign In to Workspace**).
3. Point out the persistent **DEMO MODE ACTIVE** banner at the top: local 2048×2048 image segmentation and GS1 barcode decoding execute **live**, while AI listing copy and Shopify sync use honest, clearly labeled demo fixtures/simulators.
4. Review the **Catalog Operations Dashboard** showing products processed, awaiting review, duplicates flagged, measured pipeline duration, and time saved against the configurable 18-minute manual baseline.

### 0:15 – 0:35 · New Product Intake & Real Barcode Photograph Upload
1. Click **New Product Intake** in the left navigation rail.
2. Under *Quick-Load Sample Collectible Box Photos*, click **Good Smile Nendoroid #733-DX Link Breath of the Wild** (or drag-and-drop / `Ctrl+V` paste any physical toy photograph from your computer).
3. Notice SKU auto-populates (or enter e.g. `GSC-LINK-733DX-01`), set Retail Price to `84.99` and Inventory Qty to `5`, leaving **Barcode blank** so the vision pipeline scans the physical EAN-13 barcode directly off the box photograph.
4. Click **Process 2048px Studio Images & Generate Listing**.

### 0:35 – 1:05 · Authentic 2048×2048 Studio Image Comparison & Human Review
1. You land automatically in the **Product Review Workspace** as the 4-stage state machine completes (`image_processing` → `product_identification` → `content_generation` → `duplicate_detection` → `needs_review`).
2. Drag the **Before / After Slider** across the product photograph:
   - Left side shows the immutable dark-workbench original photograph.
   - Right side shows the authentic, non-generative **2048 × 2048 px pure white `RGB(255,255,255)`** studio output with aspect ratio strictly preserved.
   - Switch tabs to **Foreground Mask** or adjust the **Margin %** slider and click **Reprocess 2048×2048**.
3. Scroll down the left column to **Product Identification Candidates**:
   - Confirm that `EAN-13: 4580416903059` was decoded directly from the photograph (`photo_extracted` provenance) and matched to Nendoroid `#733-DX`.
4. In the right column **Inline Listing Editor**, edit the **Product Title** and press `Ctrl+S` (or click **Save**). Notice the **Staff Edited** lock badge protecting your manual edit from accidental AI regeneration. Switch tabs to **Product Preview** and **Google SEO Preview**.

### 1:05 – 1:25 · Explicit Human Approval & Simulated Shopify Draft Submission
1. Verify all blocking checks in **Publishing Readiness & Human Approval Gate** are green.
2. Click **Approve Listing for Shopify** (enforcing mandatory human sign-off).
3. Click **Submit DRAFT to Shopify** (safe Draft-by-default policy).
4. Inspect the green confirmation banner showing the assigned `gid://shopify/Product/...` identifier, attached 2048×2048 media status, location inventory assignment, and explicit `Simulated Demo Store` notice.

### Bonus (10 Seconds) · Demonstrate Duplicate Prevention
1. Click **New Product Intake**, enter existing catalog SKU `HAS-SWBS-E9358` (Hasbro Star Wars Black Series Mandalorian), and click **Save Draft Only**.
2. In the Review Workspace, inspect the red **Exact Duplicate** alert flagging the existing Simulated Shopify Catalog listing (`gid://shopify/Product/880100101`) and blocking submission until resolved by an authorized Reviewer.
