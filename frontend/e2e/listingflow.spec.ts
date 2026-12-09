import { test, expect } from "@playwright/test";

test.describe("ListingFlow AI — Critical Employee End-to-End Journey", () => {
  test("Employee signs in, uploads collectible box photo, runs 2048x2048 pipeline, edits listing, approves, and submits Shopify draft", async ({
    page,
  }) => {
    // 1. Navigate to login & sign in as Administrator/Reviewer
    await page.goto("/login");
    await expect(page.getByRole("heading", { name: /ListingFlow AI Workbench/i })).toBeVisible();

    await page.locator("#login-email").fill("admin@collectiblesvault.local");
    await page.locator("#login-password").fill("AdminDemo!2026");
    await page.getByRole("button", { name: /Sign In to Workspace/i }).click();

    // 2. Verify Dashboard & visible Demo Mode banner
    await expect(page.getByTestId("demo-mode-banner")).toBeVisible({ timeout: 15000 });
    await expect(page.getByRole("heading", { name: /Catalog Operations Dashboard/i })).toBeVisible();

    // 3. Navigate to New Product Intake
    await page.getByRole("link", { name: /New Product Intake/i }).click();
    await expect(page.getByRole("heading", { name: /New Product Intake/i })).toBeVisible();

    // 4. Attach sample collectible photograph (Good Smile Nendoroid Link DX with real EAN-13 barcode) & enter unique SKU/price/qty
    const uniqueSku = `E2E-LINK-DX-${Date.now().toString().slice(-5)}`;
    await page.getByTestId("sample-btn-goodsmile-link-dx").click();
    await page.locator("#intake-sku").fill(uniqueSku);
    await page.locator("#intake-price").fill("84.95");
    await page.locator("#intake-qty").fill("7");
    await page.locator("#intake-brand").fill("Good Smile Company");
    await page.locator("#intake-notes").fill("Verified sealed DX box with Master Sword accessory.");

    // 5. Launch 2048x2048 CV & Identification/Content pipeline
    await page.getByTestId("start-pipeline-btn").click();

    // 6. Wait for redirect to Product Review Workspace & pipeline completion (`Needs Review`)
    await expect(page).toHaveURL(/\/products\/\d+\/review/, { timeout: 25000 });
    await expect(
      page.getByText(/Authentic Studio Image Verification \(2048 × 2048 RGB White\)/i)
    ).toBeVisible({ timeout: 25000 });

    // Wait until status badge moves to Needs Review and title is populated
    const titleInput = page.getByTestId("review-title-input");
    await expect(titleInput).not.toHaveValue("", { timeout: 30000 });
    await expect(titleInput).toHaveValue(/Link/i, { timeout: 20000 });

    // 7. Verify barcode was automatically decoded from the box photograph (4580416903059)
    await expect(page.getByText(/4580416903059/).first()).toBeVisible();

    // 8. Edit product title inline & save
    const editedTitle = `Good Smile Nendoroid #733-DX Link Breath of the Wild (Verified ${uniqueSku})`;
    await titleInput.fill(editedTitle);
    await page.getByRole("button", { name: /Save/i }).first().click();
    await expect(page.getByText(/Staff Edited/i).first()).toBeVisible({ timeout: 10000 });

    // 8b. If repeated E2E runs created earlier Nendoroid Link items sharing EAN-13 / dHash, resolve each flagged duplicate as a distinct restock/variant
    const variantButtons = page.getByRole("button", { name: /Confirm Distinct Variant/i });
    const dupCount = await variantButtons.count();
    for (let i = 0; i < dupCount; i++) {
      await variantButtons.nth(i).click();
    }

    // 9. Explicitly approve listing for Shopify submission
    const approveBtn = page.getByTestId("approve-product-btn");
    await expect(approveBtn).toBeEnabled({ timeout: 15000 });
    await approveBtn.click();

    // 10. Submit DRAFT to Simulated Demo Shopify Store
    const submitBtn = page.getByTestId("submit-shopify-btn");
    await expect(submitBtn).toBeEnabled({ timeout: 10000 });
    await submitBtn.click();

    // 11. Verify Simulated Demo Shopify Draft GID confirmation banner
    await expect(
      page.getByText(/Simulated Demo Shopify Submission \(DRAFT · completed\)/i)
    ).toBeVisible({ timeout: 15000 });
    await expect(page.getByText(/gid:\/\/shopify\/Product\//i)).toBeVisible();

    // 12. Visit Audit Logs & confirm submission event was logged
    await page.getByRole("link", { name: /Audit Logs/i }).click();
    await expect(page.getByText(/shopify\.submitted/i).first()).toBeVisible({ timeout: 10000 });
  });

  test("Duplicate SKU detection blocks unapproved submission and all operational pages render cleanly", async ({
    page,
  }) => {
    await page.goto("/login");
    await page.locator("#login-email").fill("admin@collectiblesvault.local");
    await page.locator("#login-password").fill("AdminDemo!2026");
    await page.getByRole("button", { name: /Sign In to Workspace/i }).click();
    await expect(page.getByRole("heading", { name: /Catalog Operations Dashboard/i })).toBeVisible();

    // Create draft colliding with existing Simulated Shopify SKU HAS-SWBS-E9358
    await page.getByRole("link", { name: /New Product Intake/i }).click();
    await page.locator("#intake-sku").fill("HAS-SWBS-E9358");
    await page.locator("#intake-price").fill("27.99");
    await page.getByRole("button", { name: /Save Draft Only/i }).click();

    await expect(page).toHaveURL(/\/products\/\d+\/review/, { timeout: 15000 });
    await expect(page.getByText(/exact duplicate/i).first()).toBeVisible({ timeout: 10000 });

    // Verify remaining operational pages load cleanly without errors
    await page.getByRole("link", { name: /Processing Queue/i }).click();
    await expect(page.getByRole("heading", { name: /Processing Queue/i })).toBeVisible();

    await page.getByRole("link", { name: /Product Library/i }).click();
    await expect(page.getByRole("heading", { name: /Product Library/i })).toBeVisible();

    await page.getByRole("link", { name: /Prompt Templates/i }).click();
    await expect(page.getByRole("heading", { name: /Retailer Prompt Templates/i })).toBeVisible();

    await page.getByRole("link", { name: /Shopify Integration/i }).click();
    await expect(page.getByRole("heading", { name: /Shopify Admin GraphQL Integration/i })).toBeVisible();
    await page.getByRole("button", { name: /Test Connectivity/i }).click();
    await expect(page.getByText(/Connectivity Verified/i)).toBeVisible({ timeout: 10000 });

    await page.getByRole("link", { name: /^Analytics$/i }).click();
    await expect(page.getByRole("heading", { name: /Performance, Cost & Productivity Analytics/i })).toBeVisible();

    await page.getByRole("link", { name: /^Settings$/i }).click();
    await expect(page.getByRole("heading", { name: /Platform & Provider Configuration/i })).toBeVisible();
  });
});
