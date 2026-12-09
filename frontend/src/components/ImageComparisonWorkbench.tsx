"use client";

import React, { useRef, useState } from "react";
import {
  Download,
  Eye,
  Layers,
  RefreshCw,
  SlidersHorizontal,
  Sparkles,
  TriangleAlert,
  Upload,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { apiFetch, formatBytes, ProductDetail, ProductImage } from "@/lib/api";
import { Button, cn } from "@/components/ui";

interface Props {
  productId: number;
  images: ProductImage[];
  onProductUpdated: (updated: ProductDetail) => void;
}

export function ImageComparisonWorkbench({ productId, images, onProductUpdated }: Props) {
  const [selectedIdx, setSelectedIdx] = useState<number>(0);
  const [viewMode, setViewMode] = useState<"slider" | "side_by_side" | "processed" | "mask">("slider");
  const [sliderPos, setSliderPos] = useState<number>(50);
  const [zoom, setZoom] = useState<number>(1);
  const current = images[selectedIdx] || images[0];

  const [paddingPct, setPaddingPct] = useState<number>(
    current?.processed ? Math.round(current.processed.padding_ratio * 100) : 6
  );
  const [reprocessing, setReprocessing] = useState<boolean>(false);
  const [uploadingManual, setUploadingManual] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const manualFileInputRef = useRef<HTMLInputElement>(null);

  if (!current) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-6 text-center text-sm text-slate-600">
        No photographs uploaded for this product yet.
      </div>
    );
  }

  const proc = current.processed;

  const handleSelectImage = (idx: number) => {
    setSelectedIdx(idx);
    const nextProc = images[idx]?.processed;
    if (nextProc) {
      setPaddingPct(Math.round(nextProc.padding_ratio * 100));
    }
    setZoom(1);
  };

  const handleReprocess = async () => {
    setReprocessing(true);
    setError(null);
    try {
      const updated = await apiFetch<ProductDetail>(
        `/api/products/${productId}/images/${current.id}/reprocess`,
        {
          method: "POST",
          body: JSON.stringify({ padding_ratio: paddingPct / 100 }),
        }
      );
      onProductUpdated(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reprocess photograph.");
    } finally {
      setReprocessing(false);
    }
  };

  const handleManualOverrideUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploadingManual(true);
    setError(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const updated = await apiFetch<ProductDetail>(
        `/api/products/${productId}/images/${current.id}/manual-processed`,
        { method: "POST", body: form }
      );
      onProductUpdated(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Manual replacement upload failed.");
    } finally {
      setUploadingManual(false);
      if (manualFileInputRef.current) manualFileInputRef.current.value = "";
    }
  };

  return (
    <section className="rounded-xl border border-slate-200 bg-white overflow-hidden">
      {/* Header Toolbar */}
      <div className="px-4 py-3 border-b border-slate-200 bg-slate-50/80 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-slate-900">
            Authentic Studio Image Verification (2048 × 2048 RGB White)
          </h2>
          <p className="text-xs text-slate-600">
            Non-generative cutout preserving original physical packaging, paint details &amp; condition
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {(
            [
              ["slider", "Before / After Slider"],
              ["side_by_side", "Side-by-Side"],
              ["processed", "2048px Studio"],
              ["mask", "Foreground Mask"],
            ] as const
          ).map(([mode, label]) => (
            <button
              key={mode}
              type="button"
              onClick={() => setViewMode(mode)}
              className={cn(
                "px-2.5 py-1 text-xs font-medium rounded-md border transition-colors",
                viewMode === mode
                  ? "bg-slate-900 text-white border-slate-900"
                  : "bg-white text-slate-700 border-slate-300 hover:bg-slate-100"
              )}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {/* Viewport */}
      <div className="p-4">
        {error && (
          <div className="mb-3 rounded-lg border border-red-300 bg-red-50 px-3 py-2 text-xs text-red-900">
            {error}
          </div>
        )}

        <div className="relative rounded-lg border border-slate-200 bg-slate-100 overflow-auto max-h-[480px] flex items-center justify-center">
          {!proc ? (
            <div className="p-8 text-center">
              <img
                src={current.original_url}
                alt={current.original_filename}
                className="max-h-72 mx-auto rounded border border-slate-300 object-contain"
              />
              <p className="mt-3 text-xs text-slate-600">
                Not yet processed through the 2048×2048 pipeline. Click <strong>Reprocess 2048×2048</strong> below.
              </p>
            </div>
          ) : viewMode === "slider" ? (
            <div
              className="relative w-full max-w-[430px] aspect-square select-none overflow-hidden bg-white border border-slate-200 my-2"
              style={{ transform: `scale(${zoom})`, transformOrigin: "center center" }}
            >
              {/* Base layer: Processed 2048x2048 pure white */}
              <img
                src={proc.url}
                alt="Processed 2048x2048 studio output"
                className="absolute inset-0 w-full h-full object-contain bg-white"
              />
              {/* Clipped top layer: Original source photo */}
              <div
                className="absolute inset-0 overflow-hidden"
                style={{ clipPath: `inset(0 ${100 - sliderPos}% 0 0)` }}
              >
                <img
                  src={current.original_url}
                  alt="Original photograph"
                  className="w-full h-full object-contain bg-slate-800"
                />
              </div>
              {/* Vertical divider line */}
              <div
                className="absolute inset-y-0 w-0.5 bg-blue-600 pointer-events-none"
                style={{ left: `${sliderPos}%` }}
              >
                <div className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 px-1.5 py-0.5 rounded bg-blue-700 text-white text-[10px] font-semibold shadow">
                  ⇔
                </div>
              </div>
              <span className="absolute top-2 left-2 px-2 py-0.5 rounded bg-slate-900/80 text-white text-[10px] font-medium">
                Original ({current.width}×{current.height})
              </span>
              <span className="absolute top-2 right-2 px-2 py-0.5 rounded bg-emerald-800/90 text-white text-[10px] font-medium">
                Studio 2048×2048 RGB(255,255,255)
              </span>
            </div>
          ) : viewMode === "side_by_side" ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 w-full p-3">
              <div className="rounded-lg border border-slate-300 bg-slate-800 p-2 text-center">
                <div className="text-[11px] font-medium text-slate-200 mb-1.5">
                  Immutable Original ({current.width}×{current.height}px · {formatBytes(current.file_size_bytes)})
                </div>
                <img
                  src={current.original_url}
                  alt="Original"
                  className="max-h-72 mx-auto object-contain"
                  style={{ transform: `scale(${zoom})` }}
                />
              </div>
              <div className="rounded-lg border border-slate-300 bg-white p-2 text-center">
                <div className="text-[11px] font-medium text-slate-700 mb-1.5">
                  Processed ({proc.width}×{proc.height}px · {formatBytes(proc.file_size_bytes)})
                </div>
                <img
                  src={proc.url}
                  alt="Processed 2048x2048"
                  className="max-h-72 mx-auto object-contain bg-white"
                  style={{ transform: `scale(${zoom})` }}
                />
              </div>
            </div>
          ) : viewMode === "mask" ? (
            <div className="p-4 text-center studio-checkerboard w-full">
              {proc.mask_url ? (
                <img
                  src={proc.mask_url}
                  alt="Foreground segmentation alpha mask"
                  className="max-h-80 mx-auto border border-slate-300 rounded"
                  style={{ transform: `scale(${zoom})` }}
                />
              ) : (
                <p className="text-xs text-slate-600">Mask preview unavailable.</p>
              )}
              <p className="mt-2 text-xs text-slate-700 font-medium">
                Binary / Alpha Foreground Matte (White = Preserved Product Pixels, Black = Pure White Studio Canvas)
              </p>
            </div>
          ) : (
            <div className="p-3 bg-white w-full text-center">
              <img
                src={proc.url}
                alt="Processed 2048x2048"
                className="max-h-80 mx-auto object-contain border border-slate-200"
                style={{ transform: `scale(${zoom})` }}
              />
            </div>
          )}
        </div>

        {/* Comparison Slider Range Input */}
        {proc && viewMode === "slider" && (
          <div className="mt-2.5 flex items-center gap-3 px-1">
            <span className="text-xs font-medium text-slate-600 w-24">Original</span>
            <input
              type="range"
              aria-label="Before and after comparison split"
              min={0}
              max={100}
              value={sliderPos}
              onChange={(e) => setSliderPos(Number(e.target.value))}
              className="flex-1"
            />
            <span className="text-xs font-medium text-slate-600 w-24 text-right">2048px Studio</span>
          </div>
        )}

        {/* Controls Bar: Zoom, Adjustable Padding, Reprocess, Manual Override, Download */}
        <div className="mt-3 pt-3 border-t border-slate-200 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setZoom((z) => Math.max(1, Number((z - 0.5).toFixed(1))))}
              disabled={zoom <= 1}
              aria-label="Zoom out"
            >
              <ZoomOut className="w-3.5 h-3.5" />
            </Button>
            <span className="text-xs font-medium text-slate-700 tabular-nums w-12 text-center">
              {Math.round(zoom * 100)}%
            </span>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setZoom((z) => Math.min(2.5, Number((z + 0.5).toFixed(1))))}
              disabled={zoom >= 2.5}
              aria-label="Zoom in"
            >
              <ZoomIn className="w-3.5 h-3.5" />
            </Button>
          </div>

          <div className="flex items-center gap-2">
            <SlidersHorizontal className="w-3.5 h-3.5 text-slate-500" />
            <label htmlFor="padding-slider" className="text-xs font-medium text-slate-700">
              Margin: <span className="tabular-nums font-semibold">{paddingPct}%</span>
            </label>
            <input
              id="padding-slider"
              type="range"
              min={0}
              max={25}
              step={1}
              value={paddingPct}
              onChange={(e) => setPaddingPct(Number(e.target.value))}
              className="w-24"
            />
            <Button
              type="button"
              variant="outline"
              size="sm"
              loading={reprocessing}
              onClick={handleReprocess}
            >
              <RefreshCw className="w-3.5 h-3.5" />
              <span>Reprocess 2048×2048</span>
            </Button>
          </div>

          <div className="flex items-center gap-2">
            <input
              ref={manualFileInputRef}
              type="file"
              accept="image/png,image/jpeg,image/webp"
              onChange={handleManualOverrideUpload}
              className="hidden"
            />
            <Button
              type="button"
              variant="outline"
              size="sm"
              loading={uploadingManual}
              onClick={() => manualFileInputRef.current?.click()}
            >
              <Upload className="w-3.5 h-3.5" />
              <span>Manual Cutout</span>
            </Button>

            {proc && (
              <a
                href={proc.download_url}
                download
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-md border border-slate-300 bg-white text-slate-800 hover:bg-slate-50"
              >
                <Download className="w-3.5 h-3.5" />
                <span>Download PNG</span>
              </a>
            )}
          </div>
        </div>

        {/* Telemetry & Quality Diagnostics */}
        {proc && (
          <div className="mt-3 grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
            <div className="rounded-lg bg-slate-50 border border-slate-200 px-2.5 py-1.5">
              <div className="text-slate-500">Output Canvas</div>
              <div className="font-semibold text-slate-900 tabular-nums">
                {proc.width} × {proc.height} px
              </div>
            </div>
            <div className="rounded-lg bg-slate-50 border border-slate-200 px-2.5 py-1.5">
              <div className="text-slate-500">Segmentation Engine</div>
              <div className="font-semibold text-slate-900 truncate" title={proc.segmentation_backend}>
                {proc.segmentation_backend}
              </div>
            </div>
            <div className="rounded-lg bg-slate-50 border border-slate-200 px-2.5 py-1.5">
              <div className="text-slate-500">Edge Confidence</div>
              <div className="font-semibold text-slate-900 tabular-nums">
                {Math.round(proc.confidence_score * 100)}% (heuristic)
              </div>
            </div>
            <div className="rounded-lg bg-slate-50 border border-slate-200 px-2.5 py-1.5">
              <div className="text-slate-500">Duration &amp; Size</div>
              <div className="font-semibold text-slate-900 tabular-nums">
                {proc.processing_ms} ms · {formatBytes(proc.file_size_bytes)}
              </div>
            </div>
          </div>
        )}

        {proc && proc.quality_warnings.length > 0 && (
          <div className="mt-3 rounded-lg border border-amber-300 bg-amber-50 p-2.5 text-xs text-amber-950 space-y-1">
            <div className="font-semibold flex items-center gap-1.5">
              <TriangleAlert className="w-3.5 h-3.5 text-amber-700" />
              <span>Image Quality &amp; Edge Verification Notices</span>
            </div>
            <ul className="list-disc pl-5 space-y-0.5">
              {proc.quality_warnings.map((w, idx) => (
                <li key={idx}>{w}</li>
              ))}
            </ul>
          </div>
        )}

        {/* Multi-image Thumbnail Strip */}
        {images.length > 1 && (
          <div className="mt-3 pt-3 border-t border-slate-200 flex items-center gap-2 overflow-x-auto">
            {images.map((im, idx) => (
              <button
                key={im.id}
                type="button"
                onClick={() => handleSelectImage(idx)}
                className={cn(
                  "relative w-16 h-16 rounded-lg border overflow-hidden shrink-0 bg-white",
                  idx === selectedIdx
                    ? "border-blue-700 ring-2 ring-blue-700/30"
                    : "border-slate-200 hover:border-slate-400"
                )}
              >
                <img
                  src={im.processed?.url || im.thumbnail_url}
                  alt={im.original_filename}
                  className="w-full h-full object-contain"
                />
                {im.is_primary && (
                  <span className="absolute bottom-0 inset-x-0 bg-slate-900/85 text-white text-[9px] font-semibold text-center py-0.2">
                    Primary
                  </span>
                )}
              </button>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
