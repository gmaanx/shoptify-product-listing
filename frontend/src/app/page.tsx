"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  CopyCheck,
  DollarSign,
  PackageCheck,
  PlusCircle,
  RefreshCw,
} from "lucide-react";
import { apiFetch, formatCurrency, ProductListItem } from "@/lib/api";
import { AlertBanner, Button, Skeleton, StatusPill } from "@/components/ui";

interface AnalyticsData {
  demo_mode: boolean;
  kpis: {
    total_products: number;
    seeded_demo_products: number;
    products_processed: number;
    awaiting_review: number;
    products_submitted: number;
    processing_failures: number;
    duplicates_flagged: number;
    avg_processing_ms: number;
    avg_image_processing_ms: number;
    failure_rate_pct: number;
    ai_requests_count: number;
    estimated_ai_cost_usd: number;
    cache_hit_rate_pct: number;
    manual_baseline_minutes: number;
    estimated_minutes_saved_total: number;
  };
  recent_failures: {
    job_id: number;
    product_id: number;
    step: string;
    error_message: string;
    created_at: string | null;
  }[];
  recent_activity: {
    id: number;
    actor_email: string;
    actor_role: string;
    action: string;
    entity_type: string;
    entity_id: string | null;
    summary: string;
    created_at: string | null;
  }[];
}

export default function DashboardPage() {
  const [days, setDays] = useState<number>(30);
  const [excludeSeeded, setExcludeSeeded] = useState<boolean>(false);
  const [analytics, setAnalytics] = useState<AnalyticsData | null>(null);
  const [reviewItems, setReviewItems] = useState<ProductListItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const loadDashboard = async () => {
    setLoading(true);
    setError(null);
    try {
      const [aData, pData] = await Promise.all([
        apiFetch<AnalyticsData>(
          `/api/analytics/summary?days=${days}&exclude_demo_seeded=${excludeSeeded}`
        ),
        apiFetch<{ items: ProductListItem[] }>("/api/products?page_size=6"),
      ]);
      setAnalytics(aData);
      setReviewItems(pData.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load operational metrics.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDashboard();
  }, [days, excludeSeeded]);

  const k = analytics?.kpis;

  return (
    <div className="space-y-6">
      {/* Header & Actions */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">
            Catalog Operations Dashboard
          </h1>
          <p className="text-sm text-slate-600 mt-0.5">
            Live throughput, review queue, duplicate prevention, and Shopify draft publishing telemetry
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <select
            aria-label="Date range filter"
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800"
          >
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
            <option value={365}>Last 12 months</option>
          </select>

          <label className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700 bg-white border border-slate-300 rounded-lg px-3 py-1.5 cursor-pointer">
            <input
              type="checkbox"
              checked={excludeSeeded}
              onChange={(e) => setExcludeSeeded(e.target.checked)}
            />
            <span>Exclude seeded demo items</span>
          </label>

          <Button variant="outline" size="sm" onClick={loadDashboard}>
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Refresh</span>
          </Button>

          <Link
            href="/products/new"
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-blue-700 hover:bg-blue-800 text-white text-sm font-medium"
          >
            <PlusCircle className="w-4 h-4" />
            <span>New Product</span>
          </Link>
        </div>
      </div>

      {error && (
        <AlertBanner tone="error" title="Dashboard telemetry error">
          {error}
        </AlertBanner>
      )}

      {k && k.seeded_demo_products > 0 && !excludeSeeded && (
        <AlertBanner tone="info" title="Seeded demonstration records included">
          Metrics currently include{" "}
          <strong className="tabular-nums">{k.seeded_demo_products}</strong>{" "}
          pre-seeded sample collectibles processed through the real local 2048×2048 CV pipeline. Toggle{" "}
          <em>&ldquo;Exclude seeded demo items&rdquo;</em> above to view only your newly created listings.
        </AlertBanner>
      )}

      {/* Operational KPI Strip */}
      {loading || !k ? (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3.5">
          {Array.from({ length: 8 }).map((_, idx) => (
            <Skeleton key={idx} className="h-24" />
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3.5">
          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-center justify-between text-xs font-medium text-slate-600">
              <span>Products Processed</span>
              <PackageCheck className="w-4 h-4 text-blue-700" />
            </div>
            <div className="mt-2 text-2xl font-semibold text-slate-900 tabular-nums">
              {k.products_processed}
            </div>
            <div className="mt-1 text-[11px] text-slate-500 tabular-nums">
              {k.total_products} total in workspace
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-center justify-between text-xs font-medium text-slate-600">
              <span>Awaiting Human Review</span>
              <Clock className="w-4 h-4 text-amber-600" />
            </div>
            <div className="mt-2 text-2xl font-semibold text-slate-900 tabular-nums">
              {k.awaiting_review}
            </div>
            <div className="mt-1 text-[11px] text-slate-500">
              Explicit approval required before sync
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-center justify-between text-xs font-medium text-slate-600">
              <span>Submitted to Shopify</span>
              <CheckCircle2 className="w-4 h-4 text-emerald-700" />
            </div>
            <div className="mt-2 text-2xl font-semibold text-slate-900 tabular-nums">
              {k.products_submitted}
            </div>
            <div className="mt-1 text-[11px] text-slate-500">
              Draft-first safe publishing policy
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-center justify-between text-xs font-medium text-slate-600">
              <span>Duplicates Flagged</span>
              <CopyCheck className="w-4 h-4 text-indigo-700" />
            </div>
            <div className="mt-2 text-2xl font-semibold text-slate-900 tabular-nums">
              {k.duplicates_flagged}
            </div>
            <div className="mt-1 text-[11px] text-slate-500">
              SKU, GTIN, pHash &amp; catalog signals
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-center justify-between text-xs font-medium text-slate-600">
              <span>Processing Failures</span>
              <AlertTriangle className="w-4 h-4 text-red-600" />
            </div>
            <div className="mt-2 text-2xl font-semibold text-slate-900 tabular-nums">
              {k.processing_failures}
            </div>
            <div className="mt-1 text-[11px] text-slate-500 tabular-nums">
              Job failure rate: {k.failure_rate_pct}%
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="text-xs font-medium text-slate-600">
              Avg Pipeline Duration
            </div>
            <div className="mt-2 text-2xl font-semibold text-slate-900 tabular-nums">
              {(k.avg_processing_ms / 1000).toFixed(2)}s
            </div>
            <div className="mt-1 text-[11px] text-slate-500 tabular-nums">
              Image CV avg: {k.avg_image_processing_ms} ms
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-center justify-between text-xs font-medium text-slate-600">
              <span>Estimated AI Cost</span>
              <DollarSign className="w-4 h-4 text-slate-500" />
            </div>
            <div className="mt-2 text-2xl font-semibold text-slate-900 tabular-nums">
              ${k.estimated_ai_cost_usd.toFixed(4)}
            </div>
            <div className="mt-1 text-[11px] text-slate-500 tabular-nums">
              {k.ai_requests_count} AI calls · {k.cache_hit_rate_pct}% cache hits
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="text-xs font-medium text-slate-600">
              Est. Staff Time Saved
            </div>
            <div className="mt-2 text-2xl font-semibold text-slate-900 tabular-nums">
              {k.estimated_minutes_saved_total} min
            </div>
            <div className="mt-1 text-[11px] text-slate-500 tabular-nums">
              Based on {k.manual_baseline_minutes}m manual baseline
            </div>
          </div>
        </div>
      )}

      {/* Main Split: Recent Products Queue + Operational Audit & Failure Stream */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-5">
        <section className="xl:col-span-2 rounded-xl border border-slate-200 bg-white overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-200 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900">
              Recent Product Listings &amp; Review Priority
            </h2>
            <Link
              href="/products"
              className="text-xs font-semibold text-blue-700 hover:text-blue-900 inline-flex items-center gap-1"
            >
              <span>View all products</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>

          {reviewItems.length === 0 ? (
            <div className="p-8 text-center text-sm text-slate-600">
              No products in the workspace yet. Click <strong>New Product</strong> to upload photographs and generate your first Shopify draft.
            </div>
          ) : (
            <div tabIndex={0} role="region" aria-label="Recent product listings" className="table-wrapper border-0 rounded-none">
              <table className="responsive-stack-table text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-xs font-semibold text-slate-600">
                    <th className="py-2.5 px-4">Product</th>
                    <th className="py-2.5 px-3">SKU / GTIN</th>
                    <th className="py-2.5 px-3">Price / Qty</th>
                    <th className="py-2.5 px-3">Status</th>
                    <th className="py-2.5 px-4 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {reviewItems.map((item) => (
                    <tr key={item.id} className="hover:bg-slate-50/80">
                      <td data-label="Product" className="py-3 px-4">
                        <div className="flex items-center gap-3">
                          {item.thumbnail_url ? (
                            <img
                              src={item.thumbnail_url}
                              alt={item.title}
                              className="w-10 h-10 rounded-md border border-slate-200 object-contain bg-white shrink-0"
                            />
                          ) : (
                            <div className="w-10 h-10 rounded-md border border-slate-200 bg-slate-100 shrink-0" />
                          )}
                          <div className="min-w-0">
                            <div className="font-medium text-slate-900 truncate max-w-[280px]">
                              {item.title}
                            </div>
                            <div className="text-xs text-slate-500 flex items-center gap-1.5">
                              <span>{item.condition}</span>
                              {item.is_demo_seeded && (
                                <span className="px-1.5 py-0.2 rounded bg-amber-100 text-amber-900 text-[10px] font-medium">
                                  Seeded Demo
                                </span>
                              )}
                            </div>
                          </div>
                        </div>
                      </td>
                      <td data-label="SKU" className="py-3 px-3 font-mono text-xs text-slate-800 tabular-nums">
                        <div>{item.sku}</div>
                        {item.barcode && <div className="text-slate-500">{item.barcode}</div>}
                      </td>
                      <td data-label="Price / Qty" className="py-3 px-3 text-xs tabular-nums">
                        <div className="font-semibold text-slate-900">
                          {formatCurrency(item.price)}
                        </div>
                        <div className="text-slate-500">{item.inventory_quantity} in stock</div>
                      </td>
                      <td data-label="Status" className="py-3 px-3">
                        <StatusPill status={item.status} />
                      </td>
                      <td data-label="Action" className="py-3 px-4 text-right">
                        <Link
                          href={`/products/${item.id}/review`}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-slate-300 bg-white hover:bg-slate-50 text-xs font-medium text-slate-800 whitespace-nowrap"
                        >
                          <span>Open Review</span>
                          <ArrowRight className="w-3 h-3" />
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Right Column: Actionable Failures & Live Audit Feed */}
        <div className="space-y-4">
          {analytics && analytics.recent_failures.length > 0 && (
            <section className="rounded-xl border border-red-200 bg-red-50/50 p-4">
              <h2 className="text-sm font-semibold text-red-950 mb-2">
                Actionable Processing Failures
              </h2>
              <div className="space-y-2">
                {analytics.recent_failures.map((f) => (
                  <div
                    key={f.job_id}
                    className="rounded-lg border border-red-200 bg-white p-2.5 text-xs"
                  >
                    <div className="flex items-center justify-between font-semibold text-slate-900">
                      <span>Job #{f.job_id} · Step: {f.step}</span>
                      <Link
                        href={`/products/${f.product_id}/review`}
                        className="text-blue-700 underline"
                      >
                        Inspect &amp; Retry
                      </Link>
                    </div>
                    <p className="mt-1 text-red-800 line-clamp-2">{f.error_message}</p>
                  </div>
                ))}
              </div>
            </section>
          )}

          <section className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-center justify-between mb-3">
              <h2 className="text-sm font-semibold text-slate-900">
                Recent Audit Activity
              </h2>
              <Link
                href="/audit-logs"
                className="text-xs font-semibold text-blue-700 hover:text-blue-900"
              >
                Full log
              </Link>
            </div>
            <div className="space-y-2.5">
              {(analytics?.recent_activity || []).slice(0, 7).map((evt) => (
                <div
                  key={evt.id}
                  className="text-xs border-b border-slate-100 last:border-b-0 pb-2 last:pb-0"
                >
                  <div className="font-medium text-slate-900">{evt.summary}</div>
                  <div className="text-[11px] text-slate-500 mt-0.5 flex items-center justify-between">
                    <span>
                      {evt.actor_email} ({evt.actor_role})
                    </span>
                    <span>{evt.action}</span>
                  </div>
                </div>
              ))}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
