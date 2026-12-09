"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, Ban, RefreshCw, RotateCw } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { AlertBanner, Button, Skeleton, StatusPill } from "@/components/ui";

interface JobItem {
  id: number;
  product_id: number;
  product_sku: string;
  product_status: string;
  status: string;
  current_step: string;
  progress_pct: number;
  steps_completed: string[];
  total_duration_ms: number;
  error_message: string | null;
  created_at: string | null;
  attempts: {
    id: number;
    step_name: string;
    attempt_number: number;
    status: string;
    provider_used: string;
    duration_ms: number;
    error_detail: string | null;
  }[];
}

export default function ProcessingQueuePage() {
  const [statusFilter, setStatusFilter] = useState("all");
  const [jobs, setJobs] = useState<JobItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadJobs = useCallback(async () => {
    try {
      const data = await apiFetch<{ items: JobItem[] }>(
        `/api/jobs?status_filter=${statusFilter}&limit=40`
      );
      setJobs(data.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load queue.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    loadJobs();
    const timer = window.setInterval(loadJobs, 2500);
    return () => window.clearInterval(timer);
  }, [loadJobs]);

  const handleRetry = async (jobId: number) => {
    setError(null);
    try {
      await apiFetch(`/api/jobs/${jobId}/retry?run_async=true`, { method: "POST" });
      loadJobs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Retry failed.");
    }
  };

  const handleCancel = async (jobId: number) => {
    setError(null);
    try {
      await apiFetch(`/api/jobs/${jobId}/cancel`, { method: "POST" });
      loadJobs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cancel failed.");
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">
            Processing Queue &amp; Pipeline Reliability
          </h1>
          <p className="text-sm text-slate-600 mt-0.5">
            Bounded-concurrency state machine jobs with step-level persistence and duplicate-work-free retries
          </p>
        </div>

        <div className="flex items-center gap-2">
          <select
            aria-label="Job status filter"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium"
          >
            <option value="all">All jobs</option>
            <option value="running">Running</option>
            <option value="queued">Queued</option>
            <option value="completed">Completed</option>
            <option value="failed">Failed</option>
            <option value="cancelled">Cancelled</option>
          </select>
          <Button variant="outline" size="sm" onClick={loadJobs}>
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Refresh</span>
          </Button>
        </div>
      </div>

      {error && (
        <AlertBanner tone="error" title="Queue operation failed">
          {error}
        </AlertBanner>
      )}

      {loading ? (
        <div className="space-y-3">
          <Skeleton className="h-24" />
          <Skeleton className="h-24" />
        </div>
      ) : jobs.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-600">
          No processing jobs match the selected filter.
        </div>
      ) : (
        <div className="space-y-3">
          {jobs.map((job) => (
            <div
              key={job.id}
              className="rounded-xl border border-slate-200 bg-white p-4 space-y-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2.5">
                    <span className="text-sm font-semibold text-slate-900 tabular-nums">
                      Job #{job.id} · SKU {job.product_sku}
                    </span>
                    <StatusPill status={job.status} />
                    <span className="text-xs text-slate-500 tabular-nums">
                      {job.total_duration_ms > 0 ? `${job.total_duration_ms} ms` : "In progress"}
                    </span>
                  </div>
                  <div className="text-xs text-slate-600 mt-0.5">
                    Current Step: <strong>{job.current_step}</strong> · Completed Steps:{" "}
                    {job.steps_completed.length > 0 ? job.steps_completed.join(" → ") : "None"}
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  {(job.status === "failed" || job.status === "cancelled") && (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => handleRetry(job.id)}
                    >
                      <RotateCw className="w-3.5 h-3.5" />
                      <span>Resume Failed Step</span>
                    </Button>
                  )}

                  {(job.status === "queued" || job.status === "running") && (
                    <Button
                      variant="danger"
                      size="sm"
                      onClick={() => handleCancel(job.id)}
                    >
                      <Ban className="w-3.5 h-3.5" />
                      <span>Cancel</span>
                    </Button>
                  )}

                  <Link
                    href={`/products/${job.product_id}/review`}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-md border border-slate-300 bg-white hover:bg-slate-50 text-xs font-medium text-slate-800"
                  >
                    <span>Product</span>
                    <ArrowRight className="w-3 h-3" />
                  </Link>
                </div>
              </div>

              {job.error_message && (
                <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-900">
                  {job.error_message}
                </div>
              )}

              {job.attempts.length > 0 && (
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2 pt-1">
                  {job.attempts.map((a) => (
                    <div
                      key={a.id}
                      className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 text-xs"
                    >
                      <div className="flex items-center justify-between font-medium text-slate-900">
                        <span>{a.step_name.replace(/_/g, " ")}</span>
                        <span className="text-[11px] tabular-nums text-slate-500">
                          #{a.attempt_number} · {a.duration_ms}ms
                        </span>
                      </div>
                      <div className="text-[11px] text-slate-600 mt-0.5 truncate">
                        {a.status} · {a.provider_used}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
