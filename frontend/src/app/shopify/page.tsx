"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { CheckCircle2, FlaskConical, PlugZap, Search, Store } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { AlertBanner, Button, Skeleton, StatusPill } from "@/components/ui";

interface ShopifyStatusPayload {
  connection: {
    connected: boolean;
    mode: string;
    is_simulated: boolean;
    shop_name: string;
    shop_domain: string;
    api_version: string;
    location_id: string;
    catalog_items_indexed?: number;
    required_scopes: string[];
    message: string;
  };
  submissions: {
    id: number;
    product_id: number;
    sku: string;
    mode: string;
    target_status: string;
    submission_state: string;
    shopify_product_gid: string | null;
    media_uploaded: boolean;
    inventory_assigned: boolean;
    retry_count: number;
    last_error: string | null;
    submitted_at: string | null;
  }[];
}

interface CatalogRecord {
  shopify_gid: string;
  title: string;
  sku: string;
  barcode: string | null;
  vendor: string;
  status: string;
  is_simulated: boolean;
}

export default function ShopifyIntegrationPage() {
  const [statusData, setStatusData] = useState<ShopifyStatusPayload | null>(null);
  const [catalog, setCatalog] = useState<CatalogRecord[]>([]);
  const [query, setQuery] = useState("");
  const [testing, setTesting] = useState(false);
  const [testToast, setTestToast] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAll = async (q = "") => {
    try {
      const [st, cat] = await Promise.all([
        apiFetch<ShopifyStatusPayload>("/api/shopify/status"),
        apiFetch<{ items: CatalogRecord[] }>(
          `/api/shopify/catalog${q ? `?sku=${encodeURIComponent(q)}&q=${encodeURIComponent(q)}` : ""}`
        ),
      ]);
      setStatusData(st);
      setCatalog(cat.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Shopify status.");
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleTestConnectivity = async () => {
    setTesting(true);
    setError(null);
    setTestToast(null);
    try {
      const res = await apiFetch<{ message: string; shop_name: string }>(
        "/api/shopify/test-connection",
        { method: "POST" }
      );
      setTestToast(`${res.shop_name}: ${res.message}`);
      loadAll(query);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Connection test failed.");
    } finally {
      setTesting(false);
    }
  };

  if (!statusData) return <Skeleton className="h-96" />;
  const conn = statusData.connection;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">
            Shopify Admin GraphQL Integration
          </h1>
          <p className="text-sm text-slate-600 mt-0.5">
            Draft-first GraphQL ({conn.api_version}) adapter with idempotent retries, staged media upload, and partial-failure recovery
          </p>
        </div>

        <div className="flex items-center gap-2">
          <Button variant="outline" loading={testing} onClick={handleTestConnectivity}>
            <PlugZap className="w-4 h-4" />
            <span>Test Connectivity</span>
          </Button>
          <Link
            href="/settings"
            className="inline-flex items-center px-3.5 py-2 rounded-lg bg-slate-900 text-white text-sm font-medium hover:bg-slate-800"
          >
            Configure Store Credentials
          </Link>
        </div>
      </div>

      {error && <AlertBanner tone="error" title="Shopify adapter error">{error}</AlertBanner>}
      {testToast && <AlertBanner tone="success" title="Connectivity Verified">{testToast}</AlertBanner>}

      {/* Connection Summary */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <Store className="w-5 h-5 text-blue-700" />
            <h2 className="text-base font-semibold text-slate-900">{conn.shop_name}</h2>
            {conn.is_simulated ? (
              <span className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-100 text-amber-900 border border-amber-300 inline-flex items-center gap-1">
                <FlaskConical className="w-3 h-3" />
                <span>Simulated Demo Store</span>
              </span>
            ) : (
              <span className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-100 text-emerald-900 border border-emerald-300 inline-flex items-center gap-1">
                <CheckCircle2 className="w-3 h-3" />
                <span>Live GraphQL Store</span>
              </span>
            )}
          </div>
          <span className="text-xs font-mono text-slate-600">{conn.shop_domain}</span>
        </div>

        <p className="text-xs text-slate-600">{conn.message}</p>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-1 text-xs">
          <div className="rounded-lg bg-slate-50 border border-slate-200 p-3">
            <div className="text-slate-500">GraphQL API Version</div>
            <div className="font-semibold font-mono text-slate-900 mt-0.5">{conn.api_version}</div>
          </div>
          <div className="rounded-lg bg-slate-50 border border-slate-200 p-3">
            <div className="text-slate-500">Target Inventory Location</div>
            <div className="font-semibold font-mono text-slate-900 mt-0.5 truncate">{conn.location_id}</div>
          </div>
          <div className="rounded-lg bg-slate-50 border border-slate-200 p-3">
            <div className="text-slate-500">Least-Privilege Scopes</div>
            <div className="font-mono text-[11px] text-slate-800 mt-0.5">
              {conn.required_scopes.join(", ")}
            </div>
          </div>
        </div>
      </section>

      {/* Catalog Lookup Inspector */}
      <section className="rounded-xl border border-slate-200 bg-white overflow-hidden">
        <div className="p-4 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">
              {conn.is_simulated ? "Simulated Demo Shopify Catalog" : "Live Shopify Catalog Lookup"}
            </h2>
            <p className="text-xs text-slate-600">
              Used automatically during intake and pre-submission duplicate rechecks
            </p>
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              loadAll(query);
            }}
            className="flex items-center gap-2"
          >
            <input
              type="search"
              placeholder="Lookup SKU or barcode…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
            />
            <Button type="submit" variant="outline" size="sm">
              <Search className="w-3.5 h-3.5" />
              <span>Query</span>
            </Button>
          </form>
        </div>

        <div tabIndex={0} role="region" aria-label="Shopify catalog records" className="table-wrapper border-0 rounded-none">
          <table className="responsive-stack-table text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 font-semibold text-slate-600">
                <th className="py-2.5 px-4">Shopify Product GID</th>
                <th className="py-2.5 px-3">Title</th>
                <th className="py-2.5 px-3">SKU / Barcode</th>
                <th className="py-2.5 px-3">Status</th>
                <th className="py-2.5 px-4">Environment</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {catalog.map((rec, idx) => (
                <tr key={`${rec.shopify_gid}-${idx}`}>
                  <td data-label="GID" className="py-2.5 px-4 font-mono text-slate-700">
                    {rec.shopify_gid}
                  </td>
                  <td data-label="Title" className="py-2.5 px-3 font-medium text-slate-900">
                    {rec.title}
                  </td>
                  <td data-label="SKU" className="py-2.5 px-3 font-mono tabular-nums">
                    {rec.sku} {rec.barcode ? `· ${rec.barcode}` : ""}
                  </td>
                  <td data-label="Status" className="py-2.5 px-3 font-semibold">
                    {rec.status}
                  </td>
                  <td data-label="Env" className="py-2.5 px-4">
                    {rec.is_simulated ? "Simulated Demo" : "Live Store"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Submission Reconciliation Ledger */}
      <section className="rounded-xl border border-slate-200 bg-white overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-200">
          <h2 className="text-sm font-semibold text-slate-900">
            Submission &amp; Idempotency Reconciliation History
          </h2>
        </div>
        {statusData.submissions.length === 0 ? (
          <div className="p-6 text-center text-xs text-slate-600">
            No Shopify submissions recorded yet.
          </div>
        ) : (
          <div tabIndex={0} role="region" aria-label="Shopify submissions" className="table-wrapper border-0 rounded-none">
            <table className="responsive-stack-table text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 font-semibold text-slate-600">
                  <th className="py-2.5 px-4">SKU</th>
                  <th className="py-2.5 px-3">Mode / Target</th>
                  <th className="py-2.5 px-3">State</th>
                  <th className="py-2.5 px-3">Product GID</th>
                  <th className="py-2.5 px-3">Media &amp; Inv</th>
                  <th className="py-2.5 px-4 text-right">Product</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {statusData.submissions.map((s) => (
                  <tr key={s.id}>
                    <td data-label="SKU" className="py-2.5 px-4 font-mono font-semibold">
                      {s.sku}
                    </td>
                    <td data-label="Mode" className="py-2.5 px-3 uppercase">
                      {s.mode} · {s.target_status}
                    </td>
                    <td data-label="State" className="py-2.5 px-3">
                      <StatusPill status={s.submission_state} />
                    </td>
                    <td data-label="GID" className="py-2.5 px-3 font-mono text-slate-600">
                      {s.shopify_product_gid || "—"}
                    </td>
                    <td data-label="Sync" className="py-2.5 px-3">
                      Img: {s.media_uploaded ? "OK" : "No"} · Inv:{" "}
                      {s.inventory_assigned ? "OK" : "No"} · Retries: {s.retry_count}
                    </td>
                    <td data-label="Open" className="py-2.5 px-4 text-right">
                      <Link
                        href={`/products/${s.product_id}/review`}
                        className="text-blue-700 font-semibold hover:underline"
                      >
                        Inspect
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
