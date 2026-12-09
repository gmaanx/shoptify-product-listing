"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, CheckCircle2, Clock } from "lucide-react";
import { apiFetch, formatCurrency, ProductListItem } from "@/lib/api";
import { Skeleton, StatusPill } from "@/components/ui";

export default function ReviewInboxPage() {
  const [items, setItems] = useState<ProductListItem[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiFetch<{ items: ProductListItem[] }>("/api/products?page_size=50")
      .then((res) => {
        const prioritized = (res.items || []).filter((p) =>
          ["needs_review", "ready_for_submission", "failed", "processing_images", "identifying_product", "generating_content"].includes(
            p.status
          )
        );
        setItems(prioritized.length > 0 ? prioritized : res.items || []);
      })
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">
          Human Review Queue
        </h1>
        <p className="text-sm text-slate-600 mt-0.5">
          Inspect 2048×2048 studio cutouts, confirm collectible editions, verify facts, and approve listings for Shopify draft creation
        </p>
      </div>

      {loading ? (
        <div className="space-y-3">
          <Skeleton className="h-20" />
          <Skeleton className="h-20" />
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-10 text-center">
          <CheckCircle2 className="w-8 h-8 text-emerald-700 mx-auto mb-2" />
          <h2 className="text-base font-semibold text-slate-900">
            All caught up — no listings awaiting review
          </h2>
          <p className="text-xs text-slate-600 mt-1 mb-4">
            Start a new collectible intake to generate studio photos and structured Shopify drafts.
          </p>
          <Link
            href="/products/new"
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-700 text-white text-sm font-medium"
          >
            <span>New Product Intake</span>
            <ArrowRight className="w-4 h-4" />
          </Link>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3">
          {items.map((item) => (
            <div
              key={item.id}
              className="rounded-xl border border-slate-200 bg-white p-4 flex flex-wrap items-center justify-between gap-4 hover:border-blue-300 transition-colors"
            >
              <div className="flex items-center gap-3.5 min-w-0">
                {item.thumbnail_url ? (
                  <img
                    src={item.thumbnail_url}
                    alt={item.title}
                    className="w-14 h-14 rounded-lg border border-slate-200 object-contain bg-white shrink-0"
                  />
                ) : (
                  <div className="w-14 h-14 rounded-lg border border-slate-200 bg-slate-100 shrink-0" />
                )}
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-sm text-slate-900 truncate">
                      {item.title}
                    </span>
                    <StatusPill status={item.status} />
                    {item.duplicate_status !== "no_duplicate" &&
                      item.duplicate_status !== "resolved" &&
                      item.duplicate_status !== "unchecked" && (
                        <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-red-50 text-red-800 border border-red-300">
                          Duplicate Check: {item.duplicate_status.replace(/_/g, " ")}
                        </span>
                      )}
                  </div>
                  <div className="text-xs text-slate-600 mt-1 flex flex-wrap items-center gap-3 tabular-nums">
                    <span className="font-mono">SKU: {item.sku}</span>
                    {item.barcode && <span className="font-mono">GTIN: {item.barcode}</span>}
                    <span>{formatCurrency(item.price)}</span>
                    <span>Qty: {item.inventory_quantity}</span>
                    <span>{item.image_count} photo(s)</span>
                  </div>
                </div>
              </div>

              <Link
                href={`/products/${item.id}/review`}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-blue-700 hover:bg-blue-800 text-white text-xs font-semibold shrink-0"
              >
                <Clock className="w-3.5 h-3.5" />
                <span>Open Review Workspace</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </Link>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
