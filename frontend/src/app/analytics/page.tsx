"use client";

import React, { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { AlertBanner, Skeleton } from "@/components/ui";

interface AnalyticsResponse {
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
    prompt_tokens: number;
    completion_tokens: number;
    estimated_ai_cost_usd: number;
    cost_is_estimated: boolean;
    cache_hit_rate_pct: number;
    retry_count: number;
    manual_baseline_minutes: number;
    estimated_review_minutes_per_item: number;
    estimated_minutes_saved_total: number;
  };
  status_breakdown: Record<string, number>;
}

export default function AnalyticsPage() {
  const [days, setDays] = useState(30);
  const [statusFilter, setStatusFilter] = useState("all");
  const [excludeSeeded, setExcludeSeeded] = useState(false);
  const [data, setData] = useState<AnalyticsResponse | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    apiFetch<AnalyticsResponse>(
      `/api/analytics/summary?days=${days}&status_filter=${statusFilter}&exclude_demo_seeded=${excludeSeeded}`
    )
      .then(setData)
      .finally(() => setLoading(false));
  }, [days, statusFilter, excludeSeeded]);

  if (loading || !data) return <Skeleton className="h-96" />;
  const k = data.kpis;
  const maxStateCount = Math.max(1, ...Object.values(data.status_breakdown));

  return (
    <div className="space-y-6 max-w-5xl">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">
            Performance, Cost &amp; Productivity Analytics
          </h1>
          <p className="text-sm text-slate-600 mt-0.5">
            Derived strictly from stored database job timings, usage telemetry, and configurable manual baseline
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Analytics time range"
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium"
          >
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
          </select>

          <select
            aria-label="Analytics status filter"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium"
          >
            <option value="all">All workflow states</option>
            <option value="needs_review">Needs Review</option>
            <option value="ready_for_submission">Approved / Ready</option>
            <option value="submitted">Submitted</option>
            <option value="failed">Failed</option>
          </select>

          <label className="inline-flex items-center gap-1.5 text-xs font-medium bg-white border border-slate-300 rounded-lg px-3 py-1.5 cursor-pointer">
            <input
              type="checkbox"
              checked={excludeSeeded}
              onChange={(e) => setExcludeSeeded(e.target.checked)}
            />
            <span>Exclude seeded demo items</span>
          </label>
        </div>
      </div>

      <AlertBanner tone="info" title="Cost & Time-Saved Accounting Methodology">
        AI API costs are <strong>estimated</strong> from provider token counts (Demo Fixture calls incur $0.0000). Employee time saved compares the configurable manual baseline (<strong>{k.manual_baseline_minutes} min/listing</strong> in Settings) against actual measured pipeline processing duration plus a conservative {k.estimated_review_minutes_per_item}-minute human QA review allowance.
      </AlertBanner>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        {/* Pipeline & Cost Efficiency Ledger */}
        <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-3">
          <h2 className="text-sm font-semibold text-slate-900">
            Pipeline Latency, Caching &amp; API Cost Telemetry
          </h2>
          <dl className="divide-y divide-slate-100 text-xs">
            {[
              ["Average End-to-End Job Duration", `${k.avg_processing_ms} ms`],
              ["Average 2048×2048 Image CV Duration", `${k.avg_image_processing_ms} ms`],
              ["AI Requests Executed", String(k.ai_requests_count)],
              ["Prompt / Completion Tokens", `${k.prompt_tokens} / ${k.completion_tokens}`],
              ["Estimated AI Spend (USD)", `$${k.estimated_ai_cost_usd.toFixed(5)} (Estimated)`],
              ["Research & AI Cache Hit Rate", `${k.cache_hit_rate_pct}%`],
              ["Pipeline Failure Rate", `${k.failure_rate_pct}% (${k.retry_count} retries)`],
              ["Duplicate Listings Flagged", String(k.duplicates_flagged)],
            ].map(([label, val]) => (
              <div key={label} className="py-2.5 flex items-center justify-between">
                <dt className="text-slate-600">{label}</dt>
                <dd className="font-semibold text-slate-900 tabular-nums">{val}</dd>
              </div>
            ))}
          </dl>
        </section>

        {/* Measured Workflow State Distribution */}
        <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-3">
          <h2 className="text-sm font-semibold text-slate-900">
            Stored Product State Distribution
          </h2>
          {Object.keys(data.status_breakdown).length === 0 ? (
            <p className="text-xs text-slate-500">No products in selected filter range.</p>
          ) : (
            <div className="space-y-3 pt-1">
              {Object.entries(data.status_breakdown).map(([state, count]) => (
                <div key={state} className="space-y-1">
                  <div className="flex justify-between text-xs">
                    <span className="font-medium capitalize text-slate-800">
                      {state.replace(/_/g, " ")}
                    </span>
                    <span className="font-semibold tabular-nums text-slate-900">
                      {count}
                    </span>
                  </div>
                  <div className="w-full h-2.5 rounded-full bg-slate-100 overflow-hidden">
                    <div
                      className="h-full bg-blue-700 rounded-full"
                      style={{ width: `${Math.round((count / maxStateCount) * 100)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}

          <div className="mt-4 pt-4 border-t border-slate-200 text-xs space-y-1">
            <div className="flex justify-between">
              <span className="text-slate-600">Configurable Manual Baseline:</span>
              <strong className="tabular-nums">{k.manual_baseline_minutes} min / product</strong>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-600">Net Estimated Staff Time Saved:</span>
              <strong className="tabular-nums text-emerald-800">
                {k.estimated_minutes_saved_total} minutes ({(k.estimated_minutes_saved_total / 60).toFixed(1)} hrs)
              </strong>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
