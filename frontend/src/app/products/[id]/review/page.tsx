"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ExternalLink,
  Eye,
  FlaskConical,
  Lock,
  Play,
  RefreshCw,
  RotateCcw,
  Save,
  Send,
  ShieldAlert,
  Sparkles,
  XCircle,
} from "lucide-react";
import {
  apiFetch,
  formatCurrency,
  ProductDetail,
  UserProfile,
} from "@/lib/api";
import { ImageComparisonWorkbench } from "@/components/ImageComparisonWorkbench";
import { AlertBanner, Button, cn, Skeleton, StatusPill } from "@/components/ui";

const PROVENANCE_STYLES: Record<string, string> = {
  verified_fact: "bg-emerald-50 text-emerald-800 border-emerald-300",
  photo_extracted: "bg-sky-50 text-sky-800 border-sky-300",
  employee_provided: "bg-slate-100 text-slate-800 border-slate-300",
  ai_inferred: "bg-amber-50 text-amber-900 border-amber-300",
  unverified: "bg-red-50 text-red-800 border-red-300",
};

export default function ProductReviewWorkspacePage() {
  const params = useParams<{ id: string }>();
  const productId = Number(params.id);

  const [product, setProduct] = useState<ProductDetail | null>(null);
  const [user, setUser] = useState<UserProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [regeneratingField, setRegeneratingField] = useState<string | null>(null);
  const [approving, setApproving] = useState(false);
  const [submittingShopify, setSubmittingShopify] = useState(false);
  const [publishLive, setPublishLive] = useState(false);
  const [confirmLivePublish, setConfirmLivePublish] = useState(false);
  const [activePreviewTab, setActivePreviewTab] = useState<"editor" | "storefront" | "seo">("editor");

  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  // Local editable form state synced with product
  const [sku, setSku] = useState("");
  const [price, setPrice] = useState("");
  const [qty, setQty] = useState("");
  const [barcode, setBarcode] = useState("");
  const [condition, setCondition] = useState("");

  const [title, setTitle] = useState("");
  const [shortDesc, setShortDesc] = useState("");
  const [fullHtml, setFullHtml] = useState("");
  const [featuresText, setFeaturesText] = useState("");
  const [vendor, setVendor] = useState("");
  const [productType, setProductType] = useState("");
  const [category, setCategory] = useState("");
  const [tagsText, setTagsText] = useState("");
  const [seoTitle, setSeoTitle] = useState("");
  const [seoDesc, setSeoDesc] = useState("");
  const [urlHandle, setUrlHandle] = useState("");
  const [altText, setAltText] = useState("");
  const [dirty, setDirty] = useState(false);

  const hydrateLocalForm = useCallback((p: ProductDetail) => {
    setProduct(p);
    setSku(p.sku);
    setPrice(String(p.price));
    setQty(String(p.inventory_quantity));
    setBarcode(p.barcode || "");
    setCondition(p.condition);

    const gc = p.generated_content;
    if (gc) {
      setTitle(gc.title || "");
      setShortDesc(gc.short_description || "");
      setFullHtml(gc.full_description_html || "");
      setFeaturesText((gc.key_features || []).join("\n"));
      setVendor(gc.vendor || "");
      setProductType(gc.product_type || "");
      setCategory(gc.category || "");
      setTagsText((gc.tags || []).join(", "));
      setSeoTitle(gc.seo_title || "");
      setSeoDesc(gc.seo_description || "");
      setUrlHandle(gc.url_handle || "");
      setAltText(gc.image_alt_text || "");
    }
    setDirty(false);
  }, []);

  const fetchProduct = useCallback(async () => {
    try {
      const [pData, uData] = await Promise.all([
        apiFetch<ProductDetail>(`/api/products/${productId}`),
        apiFetch<UserProfile>("/api/auth/me"),
      ]);
      setUser(uData);
      hydrateLocalForm(pData);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load product workspace.");
    } finally {
      setLoading(false);
    }
  }, [productId, hydrateLocalForm]);

  useEffect(() => {
    fetchProduct();
  }, [fetchProduct]);

  // Progressive polling while job is running
  useEffect(() => {
    if (!product) return;
    const activeStates = [
      "processing_images",
      "identifying_product",
      "generating_content",
      "submitting",
    ];
    const jobActive =
      activeStates.includes(product.status) ||
      product.latest_job?.status === "running" ||
      product.latest_job?.status === "queued";

    if (!jobActive) return;
    const timer = window.setInterval(async () => {
      try {
        const fresh = await apiFetch<ProductDetail>(`/api/products/${productId}`);
        hydrateLocalForm(fresh);
      } catch {
        // ignore transient poll error
      }
    }, 1500);
    return () => window.clearInterval(timer);
  }, [product, productId, hydrateLocalForm]);

  const saveAllEdits = useCallback(async () => {
    if (!product) return;
    setSaving(true);
    setError(null);
    try {
      await apiFetch<ProductDetail>(`/api/products/${productId}`, {
        method: "PATCH",
        body: JSON.stringify({
          sku: sku.trim(),
          price: Number(price),
          inventory_quantity: Number(qty),
          barcode: barcode.trim(),
          condition,
        }),
      });

      const updated = await apiFetch<ProductDetail>(
        `/api/products/${productId}/content`,
        {
          method: "PATCH",
          body: JSON.stringify({
            title,
            short_description: shortDesc,
            full_description_html: fullHtml,
            key_features: featuresText
              .split("\n")
              .map((s) => s.trim())
              .filter(Boolean),
            vendor,
            product_type: productType,
            category,
            tags: tagsText
              .split(",")
              .map((s) => s.trim())
              .filter(Boolean),
            seo_title: seoTitle,
            seo_description: seoDesc,
            url_handle: urlHandle,
            image_alt_text: altText,
          }),
        }
      );
      hydrateLocalForm(updated);
      setToast("Saved all commercial & listing edits.");
      window.setTimeout(() => setToast(null), 2800);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save changes.");
    } finally {
      setSaving(false);
    }
  }, [
    product,
    productId,
    sku,
    price,
    qty,
    barcode,
    condition,
    title,
    shortDesc,
    fullHtml,
    featuresText,
    vendor,
    productType,
    category,
    tagsText,
    seoTitle,
    seoDesc,
    urlHandle,
    altText,
    hydrateLocalForm,
  ]);

  // Keyboard shortcut Ctrl+S / Cmd+S to save edits
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        saveAllEdits();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [saveAllEdits]);

  const handleRegenerateField = async (fieldName: string) => {
    if (!product?.generated_content) return;
    const isLocked = product.generated_content.employee_edited_fields.includes(fieldName);
    let allowOverwrite = false;
    if (isLocked) {
      allowOverwrite = window.confirm(
        `Field '${fieldName}' has manual employee edits. Overwrite your edit with freshly generated content?`
      );
      if (!allowOverwrite) return;
    }

    setRegeneratingField(fieldName);
    setError(null);
    try {
      const updated = await apiFetch<ProductDetail>(
        `/api/products/${productId}/content/regenerate-field`,
        {
          method: "POST",
          body: JSON.stringify({
            field_name: fieldName,
            overwrite_employee_edit: allowOverwrite,
          }),
        }
      );
      hydrateLocalForm(updated);
      setToast(`Regenerated '${fieldName}'.`);
      window.setTimeout(() => setToast(null), 2500);
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to regenerate ${fieldName}.`);
    } finally {
      setRegeneratingField(null);
    }
  };

  const handleUndoRevision = async () => {
    setError(null);
    try {
      const updated = await apiFetch<ProductDetail>(
        `/api/products/${productId}/content/undo`,
        { method: "POST" }
      );
      hydrateLocalForm(updated);
      setToast("Restored previous content revision.");
      window.setTimeout(() => setToast(null), 2500);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Nothing to undo.");
    }
  };

  const handleConfirmCandidate = async (candidateId: number) => {
    setError(null);
    try {
      const updated = await apiFetch<ProductDetail>(
        `/api/products/${productId}/candidates/select`,
        {
          method: "POST",
          body: JSON.stringify({ candidate_id: candidateId, confirm_facts: true }),
        }
      );
      hydrateLocalForm(updated);
      setToast("Identification candidate confirmed and non-locked content synced.");
      window.setTimeout(() => setToast(null), 2500);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to select candidate.");
    }
  };

  const handleResolveDuplicate = async (
    matchId: number,
    resolutionStatus: "acknowledged_not_duplicate" | "confirmed_variant" | "blocked"
  ) => {
    setError(null);
    try {
      const updated = await apiFetch<ProductDetail>(
        `/api/products/${productId}/duplicates/${matchId}/resolve`,
        {
          method: "POST",
          body: JSON.stringify({
            resolution_status: resolutionStatus,
            resolution_note: `Reviewed in workspace (${resolutionStatus})`,
          }),
        }
      );
      hydrateLocalForm(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to resolve duplicate conflict.");
    }
  };

  const handleToggleApproval = async (approve: boolean) => {
    if (dirty) {
      await saveAllEdits();
    }
    setApproving(true);
    setError(null);
    try {
      const updated = await apiFetch<ProductDetail>(
        `/api/products/${productId}/approve`,
        {
          method: "POST",
          body: JSON.stringify({
            approved: approve,
            reviewer_note: approve ? "Verified in Human Review Workspace" : "Returned to review",
          }),
        }
      );
      hydrateLocalForm(updated);
      setToast(approve ? "Product approved for Shopify submission." : "Approval revoked.");
      window.setTimeout(() => setToast(null), 2800);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval failed.");
    } finally {
      setApproving(false);
    }
  };

  const handleSubmitToShopify = async () => {
    if (dirty) {
      await saveAllEdits();
    }
    setSubmittingShopify(true);
    setError(null);
    try {
      const updated = await apiFetch<ProductDetail>(
        `/api/products/${productId}/submit-shopify`,
        {
          method: "POST",
          body: JSON.stringify({
            publish_live: publishLive,
            confirm_live_publish: confirmLivePublish,
          }),
        }
      );
      hydrateLocalForm(updated);
      setToast("Product synchronized to Shopify adapter.");
      window.setTimeout(() => setToast(null), 3500);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Shopify submission failed.");
      fetchProduct();
    } finally {
      setSubmittingShopify(false);
    }
  };

  const handleRunOrRetryPipeline = async () => {
    setError(null);
    try {
      if (product?.latest_job && product.latest_job.status === "failed") {
        await apiFetch(`/api/jobs/${product.latest_job.id}/retry?run_async=true`, {
          method: "POST",
        });
      } else {
        await apiFetch(`/api/products/${productId}/process?run_async=true`, {
          method: "POST",
        });
      }
      fetchProduct();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start pipeline.");
    }
  };

  if (loading || !product) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-14" />
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          <Skeleton className="lg:col-span-6 h-96" />
          <Skeleton className="lg:col-span-6 h-96" />
        </div>
      </div>
    );
  }

  const gc = product.generated_content;
  const editedSet = new Set(gc?.employee_edited_fields || []);
  const canReviewRole = Boolean(user?.permissions.can_approve_products);

  const renderFieldHeader = (
    label: string,
    fieldKey: string,
    required = false,
    extraRight?: React.ReactNode
  ) => (
    <div className="flex items-center justify-between gap-2 mb-1">
      <label className="text-xs font-semibold text-slate-700 flex items-center gap-1.5">
        <span>
          {label} {required && <span className="text-red-600">*</span>}
        </span>
        {editedSet.has(fieldKey) && (
          <span className="px-1.5 py-0.2 rounded bg-blue-50 text-blue-800 border border-blue-200 text-[10px] font-medium inline-flex items-center gap-0.5">
            <Lock className="w-2.5 h-2.5" />
            <span>Staff Edited</span>
          </span>
        )}
      </label>
      <div className="flex items-center gap-2">
        {extraRight}
        {gc && (
          <button
            type="button"
            onClick={() => handleRegenerateField(fieldKey)}
            disabled={regeneratingField === fieldKey}
            className="text-[11px] font-medium text-blue-700 hover:text-blue-900 inline-flex items-center gap-1 disabled:opacity-50"
          >
            <RefreshCw
              className={cn(
                "w-3 h-3",
                regeneratingField === fieldKey && "animate-spin"
              )}
            />
            <span>Regenerate</span>
          </button>
        )}
      </div>
    </div>
  );

  return (
    <div className="space-y-5">
      {/* Top Sticky Action Header */}
      <div className="rounded-xl border border-slate-200 bg-white px-5 py-3.5 flex flex-wrap items-center justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-lg font-semibold text-slate-900 truncate max-w-xl">
              {gc?.title || `Product Draft — ${product.sku}`}
            </h1>
            <StatusPill status={product.status} />
            {product.is_demo_seeded && (
              <span className="px-2 py-0.5 rounded-full text-[11px] font-medium bg-amber-100 text-amber-900 border border-amber-300">
                Seeded Demo Item
              </span>
            )}
          </div>
          <div className="text-xs text-slate-600 mt-0.5 flex flex-wrap items-center gap-3 tabular-nums">
            <span className="font-mono">SKU: {product.sku}</span>
            {product.barcode && <span className="font-mono">GTIN: {product.barcode}</span>}
            <span>{formatCurrency(product.price)}</span>
            <span>Stock: {product.inventory_quantity}</span>
            {gc && (
              <span>
                Content Source:{" "}
                <strong>
                  {gc.is_demo_fixture
                    ? "Deterministic Demo Fixture (Not Live AI)"
                    : gc.provider_used}
                </strong>
              </span>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {gc && gc.revision_count > 0 && (
            <Button variant="outline" size="sm" onClick={handleUndoRevision}>
              <RotateCcw className="w-3.5 h-3.5" />
              <span>Undo ({gc.revision_count})</span>
            </Button>
          )}

          <Button
            variant="outline"
            size="sm"
            loading={saving}
            onClick={saveAllEdits}
          >
            <Save className="w-3.5 h-3.5" />
            <span>{dirty ? "Save Changes (Ctrl+S)*" : "Save (Ctrl+S)"}</span>
          </Button>

          {(product.status === "draft" ||
            product.status === "uploaded" ||
            product.status === "failed") && (
            <Button variant="secondary" size="sm" onClick={handleRunOrRetryPipeline}>
              <Play className="w-3.5 h-3.5" />
              <span>
                {product.status === "failed" ? "Retry Failed Step" : "Run Pipeline"}
              </span>
            </Button>
          )}
        </div>
      </div>

      {/* Progressive Job Banner */}
      {product.latest_job &&
        (product.latest_job.status === "running" ||
          product.latest_job.status === "queued") && (
          <AlertBanner
            tone="info"
            title={`Automation pipeline running — Step: ${product.latest_job.current_step.replace(/_/g, " ")}`}
          >
            <div className="mt-1.5 w-full max-w-md h-2 rounded-full bg-blue-200 overflow-hidden">
              <div
                className="h-full bg-blue-700 transition-all duration-300"
                style={{ width: `${Math.max(15, product.latest_job.progress_pct)}%` }}
              />
            </div>
          </AlertBanner>
        )}

      {product.latest_job?.status === "failed" && product.latest_job.error_message && (
        <AlertBanner
          tone="error"
          title="Pipeline or submission failure recorded"
          action={
            <Button variant="outline" size="sm" onClick={handleRunOrRetryPipeline}>
              Retry Step
            </Button>
          }
        >
          {product.latest_job.error_message}
        </AlertBanner>
      )}

      {error && (
        <AlertBanner tone="error" title="Workspace action blocked">
          {error}
        </AlertBanner>
      )}

      {toast && (
        <AlertBanner tone="success" title={toast} />
      )}

      {/* Shopify Submission Status Card (when submitted or partially failed) */}
      {product.latest_submission && (
        <AlertBanner
          tone={
            product.latest_submission.submission_state === "completed"
              ? "success"
              : "warning"
          }
          title={
            product.latest_submission.mode === "demo"
              ? `Simulated Demo Shopify Submission (${product.latest_submission.target_status} · ${product.latest_submission.submission_state})`
              : `Live Shopify Submission (${product.latest_submission.target_status} · ${product.latest_submission.submission_state})`
          }
        >
          <div className="space-y-1">
            <div>
              Product GID:{" "}
              <code className="font-mono bg-white/80 px-1.5 py-0.5 rounded border border-slate-200">
                {product.latest_submission.shopify_product_gid || "pending"}
              </code>{" "}
              · Media Uploaded: {product.latest_submission.media_uploaded ? "Yes" : "No"} ·
              Inventory Assigned: {product.latest_submission.inventory_assigned ? "Yes" : "No"}
            </div>
            {product.latest_submission.mode === "demo" && (
              <div className="font-medium">
                Note: This record was created in the Simulated Demo Store, not a live merchant storefront.
              </div>
            )}
            {product.latest_submission.last_error && (
              <div className="text-red-800 font-medium">
                Last Error: {product.latest_submission.last_error}
              </div>
            )}
            {product.latest_submission.admin_url && (
              <div className="pt-1 flex items-center gap-3">
                <span className="font-mono text-[11px] text-slate-700">
                  Admin Target: {product.latest_submission.admin_url}
                </span>
              </div>
            )}
          </div>
        </AlertBanner>
      )}

      {/* Two-Column Central Workbench */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
        {/* LEFT COLUMN (6 cols): Studio Image Workbench + Identification Candidates + Provenance + Duplicates */}
        <div className="xl:col-span-6 space-y-5">
          <ImageComparisonWorkbench
            productId={product.id}
            images={product.images}
            onProductUpdated={hydrateLocalForm}
          />

          {/* Duplicate Detection Panel */}
          <section className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-center justify-between mb-3">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  Multi-Signal Duplicate &amp; Variant Check
                </h2>
                <p className="text-xs text-slate-600">
                  Checks SKU, normalized SKU, GTIN, perceptual image dHash, and Shopify catalog
                </p>
              </div>
              <StatusPill
                status={
                  product.duplicate_status === "no_duplicate" ||
                  product.duplicate_status === "resolved"
                    ? "ready_for_submission"
                    : product.duplicate_status === "similar_variant"
                    ? "needs_review"
                    : "failed"
                }
              />
            </div>

            {product.duplicate_matches.length === 0 ? (
              <div className="rounded-lg bg-emerald-50 border border-emerald-200 px-3 py-2.5 text-xs text-emerald-900 flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-700 shrink-0" />
                <span>No duplicate SKU, barcode, photograph hash, or catalog conflicts detected.</span>
              </div>
            ) : (
              <div className="space-y-3">
                {product.duplicate_matches.map((m) => (
                  <div
                    key={m.id}
                    className={cn(
                      "rounded-lg border p-3 text-xs space-y-2",
                      m.resolution_status !== "unresolved" && m.resolution_status !== "blocked"
                        ? "border-slate-200 bg-slate-50"
                        : m.classification === "exact_duplicate"
                        ? "border-red-300 bg-red-50/70"
                        : "border-amber-300 bg-amber-50/70"
                    )}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="font-semibold text-slate-900">
                          {m.matched_title}
                        </div>
                        <div className="text-[11px] text-slate-600 font-mono mt-0.5">
                          Source: {m.source_type} · SKU: {m.matched_sku || "—"} · GTIN:{" "}
                          {m.matched_barcode || "—"}
                        </div>
                      </div>
                      <span className="px-2 py-0.5 rounded-full font-semibold uppercase text-[10px] border bg-white text-slate-800 border-slate-300 shrink-0">
                        {m.classification.replace(/_/g, " ")} ({Math.round(m.similarity_score * 100)}%)
                      </span>
                    </div>

                    <ul className="list-disc pl-4 space-y-0.5 text-slate-800">
                      {m.reasons.map((r, i) => (
                        <li key={i}>{r}</li>
                      ))}
                    </ul>

                    <div className="pt-1 flex flex-wrap items-center justify-between gap-2 border-t border-slate-200/80">
                      <span className="text-[11px] font-medium text-slate-700">
                        Resolution: <strong>{m.resolution_status.replace(/_/g, " ")}</strong>
                      </span>
                      {canReviewRole && (
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            onClick={() => handleResolveDuplicate(m.id, "confirmed_variant")}
                          >
                            Confirm Distinct Variant
                          </Button>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            onClick={() =>
                              handleResolveDuplicate(m.id, "acknowledged_not_duplicate")
                            }
                          >
                            Not a Duplicate
                          </Button>
                          <Button
                            type="button"
                            variant="danger"
                            size="sm"
                            onClick={() => handleResolveDuplicate(m.id, "blocked")}
                          >
                            Block Duplicate
                          </Button>
                        </div>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Identification Candidates & Fact Provenance */}
          <section className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Product Identification Candidates &amp; Variant Disambiguation
              </h2>
              <p className="text-xs text-slate-600">
                Confidence scores are heuristic indicators. Always verify collectible packaging editions &amp; stickers.
              </p>
            </div>

            {product.candidates.map((cand) => (
              <div
                key={cand.id}
                className={cn(
                  "rounded-lg border p-3.5 text-xs space-y-2",
                  cand.is_selected
                    ? "border-blue-600 bg-blue-50/30"
                    : "border-slate-200 bg-white"
                )}
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="font-semibold text-sm text-slate-900">
                      #{cand.rank} · {cand.product_name}
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-1.5">
                      <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-800 border border-slate-300 font-medium">
                        Stage: {cand.stage_source}
                      </span>
                      <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-800 border border-slate-300 tabular-nums">
                        Heuristic Score: {Math.round(cand.confidence_score * 100)}%
                      </span>
                      {cand.is_demo_fixture && (
                        <span className="px-2 py-0.5 rounded bg-amber-100 text-amber-900 border border-amber-300 font-medium">
                          Demo Reference Catalog
                        </span>
                      )}
                      {cand.confirmed_by_employee && (
                        <span className="px-2 py-0.5 rounded bg-emerald-100 text-emerald-900 border border-emerald-300 font-semibold">
                          Confirmed by Staff
                        </span>
                      )}
                    </div>
                  </div>

                  <Button
                    type="button"
                    variant={cand.is_selected && cand.confirmed_by_employee ? "outline" : "primary"}
                    size="sm"
                    onClick={() => handleConfirmCandidate(cand.id)}
                  >
                    <Check className="w-3.5 h-3.5" />
                    <span>
                      {cand.is_selected && cand.confirmed_by_employee
                        ? "Confirmed"
                        : "Select & Confirm"}
                    </span>
                  </Button>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 pt-1 text-[11px]">
                  <div>
                    <span className="text-slate-500">Brand:</span>{" "}
                    <strong>{cand.brand || "Unverified"}</strong>
                  </div>
                  <div>
                    <span className="text-slate-500">Line:</span>{" "}
                    <strong>{cand.product_line || "Unverified"}</strong>
                  </div>
                  <div>
                    <span className="text-slate-500">Model:</span>{" "}
                    <strong className="font-mono">{cand.model_number || "Unverified"}</strong>
                  </div>
                  <div>
                    <span className="text-slate-500">Edition:</span>{" "}
                    <strong>{cand.edition || "Unverified"}</strong>
                  </div>
                  <div>
                    <span className="text-slate-500">Scale:</span>{" "}
                    <strong>{cand.scale || "Unverified"}</strong>
                  </div>
                  <div>
                    <span className="text-slate-500">GTIN:</span>{" "}
                    <strong className="font-mono">{cand.barcode || "None"}</strong>
                  </div>
                </div>

                {cand.variant_details && (
                  <div className="text-slate-700 bg-white/80 rounded border border-slate-200 px-2.5 py-1.5">
                    <strong>Variant Notes:</strong> {cand.variant_details}
                  </div>
                )}

                {cand.supporting_evidence.length > 0 && (
                  <div>
                    <span className="font-semibold text-slate-700">Supporting Evidence: </span>
                    <span className="text-slate-600">{cand.supporting_evidence.join(" · ")}</span>
                  </div>
                )}

                {cand.conflicting_info.length > 0 && (
                  <div className="rounded border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-amber-950">
                    <strong>Conflicting / Ambiguous Edition Info:</strong>{" "}
                    {cand.conflicting_info.join(" ")}
                  </div>
                )}

                {cand.missing_info.length > 0 && (
                  <div className="text-[11px] text-slate-500">
                    <strong>Unverified / Not Inferred:</strong> {cand.missing_info.join(" · ")}
                  </div>
                )}
              </div>
            ))}

            {/* Fact Provenance Table */}
            {product.evidence.length > 0 && (
              <div className="pt-2">
                <h3 className="text-xs font-semibold text-slate-800 mb-2">
                  Fact Provenance &amp; Verification Ledger
                </h3>
                <div className="max-h-52 overflow-y-auto rounded-lg border border-slate-200 divide-y divide-slate-100 text-xs">
                  {product.evidence.map((ev) => (
                    <div
                      key={ev.id}
                      className="px-3 py-2 flex items-center justify-between gap-2 bg-white"
                    >
                      <div className="min-w-0">
                        <span className="font-semibold text-slate-800">{ev.fact_key}:</span>{" "}
                        <span className="text-slate-700">{ev.fact_value}</span>
                        <div className="text-[11px] text-slate-500">{ev.source_name}</div>
                      </div>
                      <span
                        className={cn(
                          "px-2 py-0.5 rounded-full text-[10px] font-semibold border shrink-0",
                          PROVENANCE_STYLES[ev.provenance_type] ||
                            "bg-slate-100 text-slate-700 border-slate-300"
                        )}
                      >
                        {ev.provenance_type.replace(/_/g, " ")}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </section>
        </div>

        {/* RIGHT COLUMN (6 cols): Readiness Checklist + Approval/Shopify Gate + Inline Content Editor & Previews */}
        <div className="xl:col-span-6 space-y-5">
          {/* Readiness Checklist & Explicit Approval / Submission Gate */}
          <section className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">
                Publishing Readiness &amp; Human Approval Gate
              </h2>
              <span className="text-xs font-medium text-slate-600">
                Default Target: <strong>Shopify DRAFT</strong>
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
              {product.readiness.checks.map((chk) => (
                <div
                  key={chk.key}
                  className={cn(
                    "px-2.5 py-1.5 rounded-lg border text-xs flex items-center gap-2",
                    chk.passed
                      ? "bg-emerald-50/60 border-emerald-200 text-emerald-950"
                      : chk.blocking
                      ? "bg-red-50/70 border-red-200 text-red-950"
                      : "bg-amber-50/70 border-amber-200 text-amber-950"
                  )}
                >
                  {chk.passed ? (
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-700 shrink-0" />
                  ) : chk.blocking ? (
                    <XCircle className="w-3.5 h-3.5 text-red-600 shrink-0" />
                  ) : (
                    <AlertTriangle className="w-3.5 h-3.5 text-amber-600 shrink-0" />
                  )}
                  <span className="leading-snug">{chk.label}</span>
                </div>
              ))}
            </div>

            {!canReviewRole ? (
              <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">
                Signed in as <strong>{user?.role_name}</strong>. You can edit all listing fields and reprocess photos; a <strong>Reviewer</strong> or <strong>Administrator</strong> must record final approval and submit to Shopify.
              </div>
            ) : (
              <div className="pt-2 border-t border-slate-200 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  {!product.is_approved ? (
                    <Button
                      type="button"
                      data-testid="approve-product-btn"
                      variant="success"
                      size="md"
                      loading={approving}
                      disabled={!product.readiness.can_approve}
                      onClick={() => handleToggleApproval(true)}
                    >
                      <CheckCircle2 className="w-4 h-4" />
                      <span>Approve Listing for Shopify</span>
                    </Button>
                  ) : (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      loading={approving}
                      onClick={() => handleToggleApproval(false)}
                    >
                      Revoke Approval
                    </Button>
                  )}

                  <Button
                    type="button"
                    data-testid="submit-shopify-btn"
                    variant="primary"
                    size="md"
                    loading={submittingShopify}
                    disabled={!product.is_approved || (publishLive && !confirmLivePublish)}
                    onClick={handleSubmitToShopify}
                  >
                    <Send className="w-4 h-4" />
                    <span>
                      {publishLive
                        ? "Publish ACTIVE to Shopify"
                        : "Submit DRAFT to Shopify"}
                    </span>
                  </Button>
                </div>

                {/* Optional Live Publish Explicit Confirmation */}
                <div className="flex flex-wrap items-center gap-4 text-xs text-slate-600">
                  <label className="inline-flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={publishLive}
                      onChange={(e) => {
                        setPublishLive(e.target.checked);
                        if (!e.target.checked) setConfirmLivePublish(false);
                      }}
                    />
                    <span>Publish ACTIVE immediately (override safe DRAFT default)</span>
                  </label>

                  {publishLive && (
                    <label className="inline-flex items-center gap-1.5 text-amber-900 font-semibold cursor-pointer">
                      <input
                        type="checkbox"
                        checked={confirmLivePublish}
                        onChange={(e) => setConfirmLivePublish(e.target.checked)}
                      />
                      <span>I confirm immediate live storefront visibility</span>
                    </label>
                  )}
                </div>
              </div>
            )}
          </section>

          {/* Items Needing Employee Confirmation */}
          {gc && gc.field_confirmations_needed.length > 0 && (
            <AlertBanner tone="warning" title="Fields flagged for employee verification">
              <ul className="list-disc pl-4 space-y-0.5 mt-1">
                {gc.field_confirmations_needed.map((item, i) => (
                  <li key={i}>
                    <strong>{item.field}:</strong> {item.reason}
                  </li>
                ))}
              </ul>
            </AlertBanner>
          )}

          {/* Editor / Storefront Preview / SEO SERP Tabs */}
          <section className="rounded-xl border border-slate-200 bg-white overflow-hidden">
            <div className="px-4 py-2.5 border-b border-slate-200 bg-slate-50 flex items-center justify-between">
              <div className="flex items-center gap-1.5">
                {(
                  [
                    ["editor", "Inline Listing Editor"],
                    ["storefront", "Product Preview"],
                    ["seo", "Google SEO Preview"],
                  ] as const
                ).map(([tab, label]) => (
                  <button
                    key={tab}
                    type="button"
                    onClick={() => setActivePreviewTab(tab)}
                    className={cn(
                      "px-3 py-1.5 rounded-md text-xs font-semibold transition-colors",
                      activePreviewTab === tab
                        ? "bg-slate-900 text-white"
                        : "text-slate-700 hover:bg-slate-200/70"
                    )}
                  >
                    {label}
                  </button>
                ))}
              </div>
              {dirty && (
                <span className="text-[11px] font-semibold text-amber-800">
                  Unsaved edits
                </span>
              )}
            </div>

            {activePreviewTab === "storefront" ? (
              <div className="p-5 space-y-4">
                <div className="text-xs font-semibold text-slate-500 uppercase">
                  Simulated Storefront Product Detail Preview
                </div>
                <div className="border border-slate-200 rounded-xl p-4 space-y-3">
                  <div className="text-xs font-semibold text-blue-700">{vendor}</div>
                  <h3 className="text-lg font-bold text-slate-900">{title}</h3>
                  <div className="text-xl font-semibold text-slate-900 tabular-nums">
                    {formatCurrency(Number(price))}
                  </div>
                  <div className="text-xs text-slate-600">
                    SKU: <span className="font-mono">{sku}</span> · Condition:{" "}
                    <strong>{condition}</strong> · {qty} in stock
                  </div>
                  <div
                    className="prose prose-sm max-w-none text-sm text-slate-800 space-y-2 pt-2 border-t border-slate-200"
                    dangerouslySetInnerHTML={{ __html: fullHtml }}
                  />
                  <div className="pt-2 flex flex-wrap gap-1.5">
                    {tagsText
                      .split(",")
                      .map((t) => t.trim())
                      .filter(Boolean)
                      .map((tag, i) => (
                        <span
                          key={i}
                          className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 text-[11px] border border-slate-200"
                        >
                          {tag}
                        </span>
                      ))}
                  </div>
                </div>
              </div>
            ) : activePreviewTab === "seo" ? (
              <div className="p-5 space-y-4">
                <div className="rounded-xl border border-slate-200 p-4 bg-white max-w-xl">
                  <div className="text-xs text-emerald-800 truncate">
                    https://collectibles-vault.myshopify.com/products/{urlHandle}
                  </div>
                  <div className="text-lg text-[#1a0dab] font-medium hover:underline mt-0.5 leading-snug">
                    {seoTitle || title}
                  </div>
                  <p className="text-xs text-slate-700 mt-1 leading-relaxed">
                    {seoDesc || shortDesc}
                  </p>
                </div>

                <div className="space-y-3 pt-2">
                  <div>
                    {renderFieldHeader(
                      "SEO Title",
                      "seo_title",
                      false,
                      <span className="text-[11px] text-slate-500 tabular-nums">
                        {seoTitle.length} / 60 chars
                      </span>
                    )}
                    <input
                      type="text"
                      value={seoTitle}
                      onChange={(e) => {
                        setSeoTitle(e.target.value);
                        setDirty(true);
                      }}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                    />
                  </div>

                  <div>
                    {renderFieldHeader(
                      "SEO Meta Description",
                      "seo_description",
                      false,
                      <span className="text-[11px] text-slate-500 tabular-nums">
                        {seoDesc.length} / 155 chars
                      </span>
                    )}
                    <textarea
                      rows={3}
                      value={seoDesc}
                      onChange={(e) => {
                        setSeoDesc(e.target.value);
                        setDirty(true);
                      }}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                    />
                  </div>

                  <div>
                    {renderFieldHeader("URL Handle", "url_handle")}
                    <input
                      type="text"
                      value={urlHandle}
                      onChange={(e) => {
                        setUrlHandle(e.target.value);
                        setDirty(true);
                      }}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
                    />
                  </div>

                  <div>
                    {renderFieldHeader("Primary Image Alt Text", "image_alt_text")}
                    <input
                      type="text"
                      value={altText}
                      onChange={(e) => {
                        setAltText(e.target.value);
                        setDirty(true);
                      }}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                    />
                  </div>
                </div>
              </div>
            ) : (
              /* Main Inline Listing Editor */
              <div className="p-4 space-y-4">
                {/* Commercial Row */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pb-3 border-b border-slate-200">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      SKU <span className="text-red-600">*</span>
                    </label>
                    <input
                      type="text"
                      value={sku}
                      onChange={(e) => {
                        setSku(e.target.value);
                        setDirty(true);
                      }}
                      className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs font-mono"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Price (USD) <span className="text-red-600">*</span>
                    </label>
                    <input
                      type="number"
                      step="0.01"
                      value={price}
                      onChange={(e) => {
                        setPrice(e.target.value);
                        setDirty(true);
                      }}
                      className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs tabular-nums"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Inventory <span className="text-red-600">*</span>
                    </label>
                    <input
                      type="number"
                      step="1"
                      value={qty}
                      onChange={(e) => {
                        setQty(e.target.value);
                        setDirty(true);
                      }}
                      className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs tabular-nums"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      GTIN / Barcode
                    </label>
                    <input
                      type="text"
                      value={barcode}
                      onChange={(e) => {
                        setBarcode(e.target.value);
                        setDirty(true);
                      }}
                      className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs font-mono"
                    />
                  </div>
                </div>

                <div>
                  {renderFieldHeader("Product Title", "title", true)}
                  <input
                    data-testid="review-title-input"
                    type="text"
                    value={title}
                    onChange={(e) => {
                      setTitle(e.target.value);
                      setDirty(true);
                    }}
                    onBlur={() => dirty && saveAllEdits()}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-medium text-slate-900"
                  />
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <div>
                    {renderFieldHeader("Vendor / Brand", "vendor", true)}
                    <input
                      type="text"
                      value={vendor}
                      onChange={(e) => {
                        setVendor(e.target.value);
                        setDirty(true);
                      }}
                      className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                    />
                  </div>
                  <div>
                    {renderFieldHeader("Product Type", "product_type", true)}
                    <input
                      type="text"
                      value={productType}
                      onChange={(e) => {
                        setProductType(e.target.value);
                        setDirty(true);
                      }}
                      className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                    />
                  </div>
                  <div>
                    {renderFieldHeader("Shopify Category", "category")}
                    <input
                      type="text"
                      value={category}
                      onChange={(e) => {
                        setCategory(e.target.value);
                        setDirty(true);
                      }}
                      className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                    />
                  </div>
                </div>

                <div>
                  {renderFieldHeader("Short Summary Description", "short_description", true)}
                  <textarea
                    rows={2}
                    value={shortDesc}
                    onChange={(e) => {
                      setShortDesc(e.target.value);
                      setDirty(true);
                    }}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs leading-relaxed"
                  />
                </div>

                <div>
                  {renderFieldHeader("Key Collector Features (one per line)", "key_features")}
                  <textarea
                    rows={4}
                    value={featuresText}
                    onChange={(e) => {
                      setFeaturesText(e.target.value);
                      setDirty(true);
                    }}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs leading-relaxed"
                  />
                </div>

                <div>
                  {renderFieldHeader("Full HTML Description (Sanitized)", "full_description_html", true)}
                  <textarea
                    rows={5}
                    value={fullHtml}
                    onChange={(e) => {
                      setFullHtml(e.target.value);
                      setDirty(true);
                    }}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs font-mono leading-relaxed"
                  />
                </div>

                <div>
                  {renderFieldHeader("Normalized Tags (comma-separated)", "tags")}
                  <input
                    type="text"
                    value={tagsText}
                    onChange={(e) => {
                      setTagsText(e.target.value);
                      setDirty(true);
                    }}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                  />
                </div>

                {gc && Object.keys(gc.metafields || {}).length > 0 && (
                  <div className="pt-2 border-t border-slate-200">
                    <div className="text-xs font-semibold text-slate-700 mb-2">
                      Structured Collectible Metafields (Shopify `collectible.*` namespace)
                    </div>
                    <div className="grid grid-cols-2 gap-2 text-xs">
                      {Object.entries(gc.metafields).map(([k, v]) => (
                        <div
                          key={k}
                          className="rounded-lg bg-slate-50 border border-slate-200 px-2.5 py-1.5"
                        >
                          <div className="text-[11px] text-slate-500 font-mono">{k}</div>
                          <div className="font-medium text-slate-900 truncate">{String(v)}</div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
