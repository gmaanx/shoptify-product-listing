"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  ArrowRight,
  ClipboardPaste,
  FlaskConical,
  ImagePlus,
  Play,
  RotateCcw,
  Save,
  Star,
  Trash2,
  Upload,
} from "lucide-react";
import {
  apiFetch,
  formatBytes,
  getStoredToken,
  ProductDetail,
  validateBarcodeClient,
} from "@/lib/api";
import { AlertBanner, Button, cn } from "@/components/ui";

const DRAFT_STORAGE_KEY = "lf_intake_draft_v1";

interface LocalStagedFile {
  localId: string;
  file?: File;
  sampleSlug?: string;
  name: string;
  previewUrl: string;
  sizeBytes: number;
  width: number;
  height: number;
  isPrimary: boolean;
}

interface SampleSpec {
  slug: string;
  filename: string;
  label: string;
  rel_url: string;
  ean13: string;
  model_code: string;
}

const CONDITIONS = [
  "New - Factory Sealed",
  "New - Minor Box / Shelf Wear",
  "Open Box - Figure Unused",
  "Used - Complete in Box (CIB)",
  "Loose Collectible (No Packaging)",
];

export default function NewProductIntakePage() {
  const router = useRouter();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const replaceInputRef = useRef<HTMLInputElement>(null);
  const [replaceTargetId, setReplaceTargetId] = useState<string | null>(null);

  const [sku, setSku] = useState("");
  const [price, setPrice] = useState("39.99");
  const [inventoryQty, setInventoryQty] = useState("1");
  const [barcode, setBarcode] = useState("");
  const [brand, setBrand] = useState("");
  const [condition, setCondition] = useState(CONDITIONS[0]);
  const [notes, setNotes] = useState("");

  const [stagedImages, setStagedImages] = useState<LocalStagedFile[]>([]);
  const [samples, setSamples] = useState<SampleSpec[]>([]);
  const [dragActive, setDragActive] = useState(false);

  const [recoveredDraftBanner, setRecoveredDraftBanner] = useState(false);
  const [autoSaveTimestamp, setAutoSaveTimestamp] = useState<string | null>(null);
  const [serverDraftId, setServerDraftId] = useState<number | null>(null);

  const [uploadProgress, setUploadProgress] = useState<number>(0);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [savingDraft, setSavingDraft] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [warning, setWarning] = useState<string | null>(null);

  // Load demo samples & recover accidental refresh draft
  useEffect(() => {
    apiFetch<{ samples: SampleSpec[] }>("/api/samples")
      .then((d) => setSamples(d.samples || []))
      .catch(() => {});

    try {
      const saved = window.localStorage.getItem(DRAFT_STORAGE_KEY);
      if (saved) {
        const parsed = JSON.parse(saved);
        if (parsed.sku || parsed.barcode || parsed.brand || parsed.notes) {
          setSku(parsed.sku || "");
          setPrice(parsed.price || "39.99");
          setInventoryQty(parsed.inventoryQty || "1");
          setBarcode(parsed.barcode || "");
          setBrand(parsed.brand || "");
          setCondition(parsed.condition || CONDITIONS[0]);
          setNotes(parsed.notes || "");
          if (parsed.serverDraftId) setServerDraftId(parsed.serverDraftId);
          setRecoveredDraftBanner(true);
        }
      }
    } catch {
      // ignore localStorage error
    }
  }, []);

  // Automatic local draft persistence for crash/refresh recovery
  useEffect(() => {
    const timer = window.setTimeout(() => {
      try {
        if (!sku && !barcode && !brand && !notes) return;
        window.localStorage.setItem(
          DRAFT_STORAGE_KEY,
          JSON.stringify({
            sku,
            price,
            inventoryQty,
            barcode,
            brand,
            condition,
            notes,
            serverDraftId,
          })
        );
        setAutoSaveTimestamp(new Date().toLocaleTimeString());
      } catch {
        // ignore
      }
    }, 350);
    return () => window.clearTimeout(timer);
  }, [sku, price, inventoryQty, barcode, brand, condition, notes, serverDraftId]);

  const validateAndStageFiles = useCallback(
    async (incomingFiles: File[], replaceId?: string | null) => {
      setError(null);
      setWarning(null);
      const allowedTypes = ["image/jpeg", "image/png", "image/webp"];
      const nextItems: LocalStagedFile[] = [];

      for (const file of incomingFiles) {
        if (!allowedTypes.includes(file.type)) {
          setError(
            `Rejected '${file.name}': unsupported file format (${file.type || "unknown"}). Allowed: JPEG, PNG, WebP.`
          );
          continue;
        }
        if (file.size > 20 * 1024 * 1024) {
          setError(`Rejected '${file.name}': exceeds 20 MB maximum upload size.`);
          continue;
        }

        // Duplicate filename+size check in staged images
        const dup = stagedImages.find(
          (im) => im.name === file.name && im.sizeBytes === file.size && im.localId !== replaceId
        );
        if (dup) {
          setWarning(`Skipped duplicate photograph '${file.name}' already staged in intake.`);
          continue;
        }

        const objectUrl = URL.createObjectURL(file);
        try {
          const dims = await new Promise<{ w: number; h: number }>((resolve, reject) => {
            const img = new Image();
            img.onload = () => resolve({ w: img.naturalWidth, h: img.naturalHeight });
            img.onerror = () => reject(new Error("Corrupted or unreadable image data."));
            img.src = objectUrl;
          });
          if (dims.w < 200 || dims.h < 200) {
            URL.revokeObjectURL(objectUrl);
            setError(
              `Rejected '${file.name}': dimensions (${dims.w}×${dims.h}px) are below minimum 200×200px.`
            );
            continue;
          }
          nextItems.push({
            localId: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
            file,
            name: file.name,
            previewUrl: objectUrl,
            sizeBytes: file.size,
            width: dims.w,
            height: dims.h,
            isPrimary: false,
          });
        } catch {
          URL.revokeObjectURL(objectUrl);
          setError(`Rejected '${file.name}': corrupted or unsafe image payload.`);
        }
      }

      if (nextItems.length === 0) return;

      setStagedImages((prev) => {
        if (replaceId) {
          return prev.map((im) =>
            im.localId === replaceId
              ? { ...nextItems[0], isPrimary: im.isPrimary }
              : im
          );
        }
        const merged = [...prev, ...nextItems];
        if (!merged.some((m) => m.isPrimary) && merged.length > 0) {
          merged[0].isPrimary = true;
        }
        return merged;
      });
    },
    [stagedImages]
  );

  // Global Clipboard Paste listener (Ctrl+V screenshot/photo paste!)
  useEffect(() => {
    const handlePaste = (e: ClipboardEvent) => {
      const items = e.clipboardData?.items;
      if (!items) return;
      const pastedFiles: File[] = [];
      for (let i = 0; i < items.length; i++) {
        if (items[i].type.startsWith("image/")) {
          const f = items[i].getAsFile();
          if (f) {
            const named = new File([f], `clipboard_${Date.now()}.png`, { type: f.type });
            pastedFiles.push(named);
          }
        }
      }
      if (pastedFiles.length > 0) {
        validateAndStageFiles(pastedFiles);
      }
    };
    window.addEventListener("paste", handlePaste);
    return () => window.removeEventListener("paste", handlePaste);
  }, [validateAndStageFiles]);

  const handleStageDemoSample = (sample: SampleSpec) => {
    setError(null);
    if (stagedImages.some((s) => s.sampleSlug === sample.slug)) {
      setWarning(`Sample '${sample.filename}' is already staged.`);
      return;
    }
    if (!sku) {
      setSku(`DEMO-${sample.model_code}-${Math.floor(100 + Math.random() * 899)}`);
    }
    setStagedImages((prev) => {
      const next: LocalStagedFile = {
        localId: `sample-${sample.slug}`,
        sampleSlug: sample.slug,
        name: sample.filename,
        previewUrl: sample.rel_url,
        sizeBytes: 245000,
        width: 1100,
        height: 1320,
        isPrimary: prev.length === 0,
      };
      return [...prev, next];
    });
  };

  const setPrimary = (localId: string) => {
    setStagedImages((prev) =>
      prev.map((im) => ({ ...im, isPrimary: im.localId === localId }))
    );
  };

  const moveImage = (idx: number, dir: -1 | 1) => {
    setStagedImages((prev) => {
      const target = idx + dir;
      if (target < 0 || target >= prev.length) return prev;
      const copy = [...prev];
      const [item] = copy.splice(idx, 1);
      copy.splice(target, 0, item);
      return copy;
    });
  };

  const removeImage = (localId: string) => {
    setStagedImages((prev) => {
      const filtered = prev.filter((im) => im.localId !== localId);
      if (filtered.length > 0 && !filtered.some((im) => im.isPrimary)) {
        filtered[0].isPrimary = true;
      }
      return filtered;
    });
  };

  const clearRecoveredDraft = () => {
    window.localStorage.removeItem(DRAFT_STORAGE_KEY);
    setSku("");
    setPrice("39.99");
    setInventoryQty("1");
    setBarcode("");
    setBrand("");
    setNotes("");
    setServerDraftId(null);
    setStagedImages([]);
    setRecoveredDraftBanner(false);
  };

  const barcodeCheck = validateBarcodeClient(barcode);

  const persistProductAndUpload = async (runPipeline: boolean) => {
    setError(null);
    setWarning(null);

    if (!sku.trim()) {
      setError("SKU is required.");
      return;
    }
    const numPrice = Number(price);
    if (Number.isNaN(numPrice) || numPrice < 0 || (runPipeline && numPrice <= 0)) {
      setError("Enter a valid positive retail price (> $0.00).");
      return;
    }
    const numQty = Number(inventoryQty);
    if (!Number.isInteger(numQty) || numQty < 0) {
      setError("Inventory quantity must be a whole non-negative integer.");
      return;
    }
    if (!barcodeCheck.valid) {
      setError(barcodeCheck.message);
      return;
    }
    if (runPipeline && stagedImages.length === 0) {
      setError("Upload or select at least one product photograph before running automation.");
      return;
    }

    if (runPipeline) setSubmitting(true);
    else setSavingDraft(true);
    setUploadProgress(10);

    try {
      let product: ProductDetail;
      if (serverDraftId) {
        product = await apiFetch<ProductDetail>(`/api/products/${serverDraftId}`, {
          method: "PATCH",
          body: JSON.stringify({
            sku: sku.trim(),
            price: numPrice,
            inventory_quantity: numQty,
            barcode: barcode.trim() || "",
            brand: brand.trim() || "",
            condition,
            employee_notes: notes.trim() || "",
          }),
        });
      } else {
        product = await apiFetch<ProductDetail>("/api/products", {
          method: "POST",
          body: JSON.stringify({
            sku: sku.trim(),
            price: numPrice,
            inventory_quantity: numQty,
            barcode: barcode.trim() || null,
            brand: brand.trim() || null,
            condition,
            employee_notes: notes.trim() || null,
            is_draft: !runPipeline,
          }),
        });
        setServerDraftId(product.id);
      }

      setUploadProgress(35);

      // Upload staged files in exact user-selected order (primary or ordered)
      const ordered = [...stagedImages].sort((a, b) =>
        a.isPrimary === b.isPrimary ? 0 : a.isPrimary ? -1 : 1
      );

      const realFiles = ordered.filter((x) => x.file);
      const sampleItems = ordered.filter((x) => x.sampleSlug);

      for (const sItem of sampleItems) {
        await apiFetch(`/api/products/${product.id}/attach-sample/${sItem.sampleSlug}`, {
          method: "POST",
        });
      }

      if (realFiles.length > 0) {
        const formData = new FormData();
        realFiles.forEach((rf) => {
          if (rf.file) formData.append("files", rf.file, rf.name);
        });

        await new Promise<void>((resolve, reject) => {
          const xhr = new XMLHttpRequest();
          xhr.open("POST", `/api/products/${product.id}/images`);
          const tok = getStoredToken();
          if (tok) xhr.setRequestHeader("Authorization", `Bearer ${tok}`);
          const csrf = window.localStorage.getItem("lf_csrf_token");
          if (csrf) xhr.setRequestHeader("X-CSRF-Token", csrf);

          xhr.upload.onprogress = (evt) => {
            if (evt.lengthComputable) {
              const pct = 35 + Math.round((evt.loaded / evt.total) * 45);
              setUploadProgress(pct);
            }
          };
          xhr.onload = () => {
            if (xhr.status >= 200 && xhr.status < 300) {
              resolve();
            } else {
              try {
                const body = JSON.parse(xhr.responseText);
                reject(new Error(body.detail || `Upload failed (${xhr.status})`));
              } catch {
                reject(new Error(`Upload failed (${xhr.status})`));
              }
            }
          };
          xhr.onerror = () => reject(new Error("Network error during image upload."));
          xhr.send(formData);
        });
      }

      setUploadProgress(85);

      if (runPipeline) {
        await apiFetch(`/api/products/${product.id}/process?run_async=true`, {
          method: "POST",
        });
      }

      window.localStorage.removeItem(DRAFT_STORAGE_KEY);
      setUploadProgress(100);
      router.push(`/products/${product.id}/review`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save product intake.");
      setUploadProgress(0);
    } finally {
      setSubmitting(false);
      setSavingDraft(false);
    }
  };

  return (
    <div className="space-y-6 max-w-5xl">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">
            New Product Intake
          </h1>
          <p className="text-sm text-slate-600 mt-0.5">
            Upload authentic physical product photographs, enter commercial SKU/pricing, and launch 2048×2048 studio processing
          </p>
        </div>

        <div className="flex items-center gap-2 text-xs text-slate-500">
          {autoSaveTimestamp && (
            <span>Draft auto-saved locally at {autoSaveTimestamp}</span>
          )}
        </div>
      </div>

      {recoveredDraftBanner && (
        <AlertBanner
          tone="info"
          title="Unfinished intake draft recovered"
          action={
            <Button variant="outline" size="sm" onClick={clearRecoveredDraft}>
              <RotateCcw className="w-3.5 h-3.5" />
              <span>Discard Draft</span>
            </Button>
          }
        >
          Restored your unsaved SKU, pricing, and notes after page refresh. Re-attach photographs if needed.
        </AlertBanner>
      )}

      {error && (
        <AlertBanner tone="error" title="Intake validation error">
          {error}
        </AlertBanner>
      )}

      {warning && (
        <AlertBanner tone="warning" title="Photograph notice">
          {warning}
        </AlertBanner>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left 7 Cols: Photograph Upload, Clipboard Paste, Demo Sample Gallery & Ordering */}
        <div className="lg:col-span-7 space-y-4">
          <section className="rounded-xl border border-slate-200 bg-white p-5">
            <div className="flex items-center justify-between mb-3">
              <h2 className="text-sm font-semibold text-slate-900">
                1. Product Photographs (Immutable Source Assets)
              </h2>
              <span className="text-xs text-slate-500 inline-flex items-center gap-1">
                <ClipboardPaste className="w-3.5 h-3.5" />
                <span>Ctrl+V paste supported</span>
              </span>
            </div>

            {/* Accessible Drag & Drop Zone */}
            <div
              role="button"
              tabIndex={0}
              aria-label="Upload product photographs by clicking, dragging files, or pasting from clipboard"
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  fileInputRef.current?.click();
                }
              }}
              onClick={() => fileInputRef.current?.click()}
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                const dropped = Array.from(e.dataTransfer.files || []);
                if (dropped.length) validateAndStageFiles(dropped);
              }}
              className={cn(
                "rounded-xl border-2 border-dashed p-7 text-center cursor-pointer transition-colors",
                dragActive
                  ? "border-blue-600 bg-blue-50/70"
                  : "border-slate-300 hover:border-blue-500 hover:bg-slate-50"
              )}
            >
              <input
                ref={fileInputRef}
                data-testid="photo-file-input"
                type="file"
                accept="image/jpeg,image/png,image/webp"
                multiple
                className="hidden"
                onChange={(e) => {
                  const files = Array.from(e.target.files || []);
                  if (files.length) validateAndStageFiles(files);
                  e.target.value = "";
                }}
              />
              <input
                ref={replaceInputRef}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                className="hidden"
                onChange={(e) => {
                  const files = Array.from(e.target.files || []);
                  if (files.length && replaceTargetId) {
                    validateAndStageFiles([files[0]], replaceTargetId);
                  }
                  setReplaceTargetId(null);
                  e.target.value = "";
                }}
              />

              <ImagePlus className="w-8 h-8 mx-auto text-blue-700 mb-2" />
              <p className="text-sm font-semibold text-slate-900">
                Drop product photographs here, click to browse, or press Ctrl+V
              </p>
              <p className="text-xs text-slate-500 mt-1">
                JPEG, PNG, or WebP · Min 200×200px · Max 20 MB per photo · Originals preserved untouched
              </p>
            </div>

            {/* Quick Demo Sample Photographs */}
            {samples.length > 0 && (
              <div className="mt-4 pt-4 border-t border-slate-200">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-700 mb-2">
                  <FlaskConical className="w-3.5 h-3.5 text-amber-700" />
                  <span>Quick-Load Sample Collectible Box Photos (with Real Scannable GS1 Barcodes)</span>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {samples.map((s) => (
                    <button
                      key={s.slug}
                      type="button"
                      data-testid={`sample-btn-${s.slug}`}
                      onClick={() => handleStageDemoSample(s)}
                      className="flex items-center gap-2.5 p-2 rounded-lg border border-slate-200 hover:border-blue-400 hover:bg-blue-50/40 text-left transition-colors"
                    >
                      <img
                        src={s.rel_url}
                        alt={s.label}
                        className="w-10 h-10 rounded object-cover border border-slate-200 shrink-0"
                      />
                      <div className="min-w-0">
                        <div className="text-xs font-medium text-slate-900 truncate">
                          {s.label}
                        </div>
                        <div className="text-[11px] text-slate-500 font-mono">
                          EAN: {s.ean13}
                        </div>
                      </div>
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* Staged Photograph Grid with Reorder, Primary, Replace, Delete */}
            {stagedImages.length > 0 && (
              <div className="mt-4 pt-4 border-t border-slate-200">
                <div className="text-xs font-semibold text-slate-700 mb-2">
                  Staged Photographs ({stagedImages.length}) — Select primary &amp; order
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  {stagedImages.map((im, idx) => (
                    <div
                      key={im.localId}
                      className={cn(
                        "rounded-xl border p-2.5 flex items-center gap-3 bg-slate-50/70",
                        im.isPrimary ? "border-blue-600 bg-blue-50/30" : "border-slate-200"
                      )}
                    >
                      <img
                        src={im.previewUrl}
                        alt={im.name}
                        className="w-16 h-16 rounded-lg border border-slate-200 object-contain bg-white shrink-0"
                      />
                      <div className="min-w-0 flex-1">
                        <div className="text-xs font-semibold text-slate-900 truncate">
                          {im.name}
                        </div>
                        <div className="text-[11px] text-slate-500 tabular-nums">
                          {im.width}×{im.height}px · {formatBytes(im.sizeBytes)}
                        </div>
                        <div className="mt-1.5 flex flex-wrap items-center gap-1">
                          <button
                            type="button"
                            onClick={() => setPrimary(im.localId)}
                            className={cn(
                              "px-2 py-0.5 rounded text-[11px] font-medium border inline-flex items-center gap-1",
                              im.isPrimary
                                ? "bg-blue-700 text-white border-blue-700"
                                : "bg-white text-slate-700 border-slate-300 hover:bg-slate-100"
                            )}
                          >
                            <Star className="w-3 h-3" />
                            <span>{im.isPrimary ? "Primary" : "Set Primary"}</span>
                          </button>

                          <button
                            type="button"
                            aria-label="Move image earlier"
                            disabled={idx === 0}
                            onClick={() => moveImage(idx, -1)}
                            className="p-1 rounded border border-slate-300 bg-white text-slate-700 disabled:opacity-40"
                          >
                            <ArrowLeft className="w-3 h-3" />
                          </button>
                          <button
                            type="button"
                            aria-label="Move image later"
                            disabled={idx === stagedImages.length - 1}
                            onClick={() => moveImage(idx, 1)}
                            className="p-1 rounded border border-slate-300 bg-white text-slate-700 disabled:opacity-40"
                          >
                            <ArrowRight className="w-3 h-3" />
                          </button>
                          <button
                            type="button"
                            title="Replace image"
                            onClick={() => {
                              setReplaceTargetId(im.localId);
                              replaceInputRef.current?.click();
                            }}
                            className="p-1 rounded border border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
                          >
                            <Upload className="w-3 h-3" />
                          </button>
                          <button
                            type="button"
                            aria-label="Remove image"
                            onClick={() => removeImage(im.localId)}
                            className="p-1 rounded border border-red-200 bg-white text-red-700 hover:bg-red-50"
                          >
                            <Trash2 className="w-3 h-3" />
                          </button>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {uploadProgress > 0 && (
              <div className="mt-4">
                <div className="flex justify-between text-xs font-medium text-slate-700 mb-1">
                  <span>Uploading &amp; initializing pipeline…</span>
                  <span className="tabular-nums">{uploadProgress}%</span>
                </div>
                <div className="w-full h-2 rounded-full bg-slate-200 overflow-hidden">
                  <div
                    className="h-full bg-blue-700 transition-all duration-200"
                    style={{ width: `${uploadProgress}%` }}
                  />
                </div>
              </div>
            )}
          </section>
        </div>

        {/* Right 5 Cols: Commercial Metadata Form */}
        <div className="lg:col-span-5 space-y-4">
          <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
            <h2 className="text-sm font-semibold text-slate-900">
              2. Commercial &amp; Collectible Intake Details
            </h2>

            <div>
              <label htmlFor="intake-sku" className="block text-xs font-semibold text-slate-700 mb-1">
                SKU <span className="text-red-600">*</span>
              </label>
              <input
                id="intake-sku"
                type="text"
                required
                placeholder="e.g. GSC-NEN-733DX"
                value={sku}
                onChange={(e) => setSku(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono text-slate-900"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="intake-price" className="block text-xs font-semibold text-slate-700 mb-1">
                  Retail Price (USD) <span className="text-red-600">*</span>
                </label>
                <input
                  id="intake-price"
                  type="number"
                  step="0.01"
                  min="0.01"
                  required
                  value={price}
                  onChange={(e) => setPrice(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm tabular-nums text-slate-900"
                />
              </div>

              <div>
                <label htmlFor="intake-qty" className="block text-xs font-semibold text-slate-700 mb-1">
                  Inventory Qty <span className="text-red-600">*</span>
                </label>
                <input
                  id="intake-qty"
                  type="number"
                  step="1"
                  min="0"
                  required
                  value={inventoryQty}
                  onChange={(e) => setInventoryQty(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm tabular-nums text-slate-900"
                />
              </div>
            </div>

            <div>
              <label htmlFor="intake-barcode" className="block text-xs font-semibold text-slate-700 mb-1">
                Barcode / GTIN / UPC / EAN <span className="text-slate-400 font-normal">(Optional — auto-scanned from box photo)</span>
              </label>
              <input
                id="intake-barcode"
                type="text"
                placeholder="Leave blank to auto-scan from packaging photo"
                value={barcode}
                onChange={(e) => setBarcode(e.target.value)}
                className={cn(
                  "w-full rounded-lg border px-3 py-2 text-sm font-mono tabular-nums",
                  barcode && !barcodeCheck.valid
                    ? "border-red-500 bg-red-50"
                    : "border-slate-300 bg-white"
                )}
              />
              {barcode && (
                <p
                  className={cn(
                    "mt-1 text-xs",
                    barcodeCheck.valid ? "text-emerald-700" : "text-red-700"
                  )}
                >
                  {barcodeCheck.message}
                </p>
              )}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label htmlFor="intake-brand" className="block text-xs font-semibold text-slate-700 mb-1">
                  Brand / Manufacturer
                </label>
                <input
                  id="intake-brand"
                  type="text"
                  placeholder="e.g. Bandai, Hasbro, Funko"
                  value={brand}
                  onChange={(e) => setBrand(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
                />
              </div>

              <div>
                <label htmlFor="intake-condition" className="block text-xs font-semibold text-slate-700 mb-1">
                  Physical Condition
                </label>
                <select
                  id="intake-condition"
                  value={condition}
                  onChange={(e) => setCondition(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white text-slate-900"
                >
                  {CONDITIONS.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div>
              <label htmlFor="intake-notes" className="block text-xs font-semibold text-slate-700 mb-1">
                Staff Packaging &amp; Variant Notes
              </label>
              <textarea
                id="intake-notes"
                rows={3}
                placeholder="Note exclusive stickers, box grade, included bonus parts, or shelf wear…"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
              />
            </div>

            <div className="pt-2 flex flex-col gap-2">
              <Button
                type="button"
                data-testid="start-pipeline-btn"
                size="lg"
                className="w-full"
                loading={submitting}
                onClick={() => persistProductAndUpload(true)}
              >
                <Play className="w-4 h-4" />
                <span>Process 2048px Studio Images &amp; Generate Listing</span>
              </Button>

              <Button
                type="button"
                variant="outline"
                size="md"
                className="w-full"
                loading={savingDraft}
                onClick={() => persistProductAndUpload(false)}
              >
                <Save className="w-4 h-4" />
                <span>Save Draft Only</span>
              </Button>
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
