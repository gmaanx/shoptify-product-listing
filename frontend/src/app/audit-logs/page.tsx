"use client";

import React, { useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { Button, Skeleton } from "@/components/ui";

interface AuditRow {
  id: number;
  actor_email: string;
  actor_role: string;
  action: string;
  entity_type: string;
  entity_id: string | null;
  summary: string;
  ip_address: string | null;
  created_at: string | null;
}

export default function AuditLogsPage() {
  const [items, setItems] = useState<AuditRow[]>([]);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [actionFilter, setActionFilter] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    const params = new URLSearchParams({
      page: String(page),
      page_size: "25",
    });
    if (actionFilter) params.set("action_filter", actionFilter);

    apiFetch<{ items: AuditRow[]; total_pages: number }>(
      `/api/audit-logs?${params.toString()}`
    )
      .then((res) => {
        setItems(res.items || []);
        setTotalPages(res.total_pages || 1);
      })
      .finally(() => setLoading(false));
  }, [page, actionFilter]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">
            Security &amp; Operational Audit Ledger
          </h1>
          <p className="text-sm text-slate-600 mt-0.5">
            Immutable record of sign-ins, content edits, duplicate resolutions, human approvals, settings updates, and Shopify submissions
          </p>
        </div>

        <select
          aria-label="Filter audit action category"
          value={actionFilter}
          onChange={(e) => {
            setPage(1);
            setActionFilter(e.target.value);
          }}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium"
        >
          <option value="">All event categories</option>
          <option value="auth">Authentication</option>
          <option value="product">Product &amp; Content Edits</option>
          <option value="duplicate">Duplicate Resolutions</option>
          <option value="shopify">Shopify Submissions</option>
          <option value="settings">Settings &amp; Security</option>
          <option value="template">Prompt Templates</option>
        </select>
      </div>

      {loading ? (
        <Skeleton className="h-72" />
      ) : (
        <div tabIndex={0} role="region" aria-label="Audit events table" className="table-wrapper">
          <table className="responsive-stack-table text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 font-semibold text-slate-600">
                <th className="py-2.5 px-4">Timestamp (UTC)</th>
                <th className="py-2.5 px-3">Actor / Role</th>
                <th className="py-2.5 px-3">Action</th>
                <th className="py-2.5 px-3">Entity</th>
                <th className="py-2.5 px-4">Summary</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {items.map((row) => (
                <tr key={row.id} className="hover:bg-slate-50/70">
                  <td data-label="Time" className="py-2.5 px-4 font-mono text-slate-600 whitespace-nowrap tabular-nums">
                    {row.created_at
                      ? new Date(row.created_at).toLocaleString()
                      : "—"}
                  </td>
                  <td data-label="Actor" className="py-2.5 px-3">
                    <div className="font-medium text-slate-900">{row.actor_email}</div>
                    <div className="text-[11px] uppercase text-slate-500">{row.actor_role}</div>
                  </td>
                  <td data-label="Action" className="py-2.5 px-3 font-mono text-blue-800">
                    {row.action}
                  </td>
                  <td data-label="Entity" className="py-2.5 px-3 font-mono text-slate-700">
                    {row.entity_type}
                    {row.entity_id ? ` #${row.entity_id}` : ""}
                  </td>
                  <td data-label="Summary" className="py-2.5 px-4 text-slate-800">
                    {row.summary}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {totalPages > 1 && (
        <div className="flex items-center justify-between text-xs text-slate-600">
          <span>
            Page {page} of {totalPages}
          </span>
          <div className="flex gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={page <= 1}
              onClick={() => setPage((p) => p - 1)}
            >
              Previous
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={page >= totalPages}
              onClick={() => setPage((p) => p + 1)}
            >
              Next
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
