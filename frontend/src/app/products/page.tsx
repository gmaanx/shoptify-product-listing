"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, PlusCircle, Search } from "lucide-react";
import { apiFetch, formatCurrency, ProductListItem } from "@/lib/api";
import { Button, Skeleton, StatusPill } from "@/components/ui";

export default function ProductLibraryPage() {
  const [items, setItems] = useState<ProductListItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [statusFilter, setStatusFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [queryInput, setQueryInput] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    const params = new URLSearchParams({
      page: String(page),
      page_size: "15",
    });
    if (statusFilter !== "all") params.set("status_filter", statusFilter);
    if (search) params.set("search", search);

    apiFetch<{
      items: ProductListItem[];
      total: number;
      total_pages: number;
    }>(`/api/products?${params.toString()}`)
      .then((res) => {
        setItems(res.items || []);
        setTotal(res.total || 0);
        setTotalPages(res.total_pages || 1);
      })
      .finally(() => setLoading(false));
  }, [page, statusFilter, search]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">
            Product Library ({total})
          </h1>
          <p className="text-sm text-slate-600 mt-0.5">
            Searchable repository of drafts, reviewed collectibles, and submitted Shopify listings
          </p>
        </div>

        <Link
          href="/products/new"
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-blue-700 hover:bg-blue-800 text-white text-sm font-medium"
        >
          <PlusCircle className="w-4 h-4" />
          <span>New Product</span>
        </Link>
      </div>

      {/* Search & Status Filter Toolbar */}
      <div className="rounded-xl border border-slate-200 bg-white p-3.5 flex flex-wrap items-center justify-between gap-3">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setPage(1);
            setSearch(queryInput.trim());
          }}
          className="flex items-center gap-2 flex-1 min-w-[240px]"
        >
          <div className="relative flex-1 max-w-md">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="search"
              placeholder="Search SKU, GTIN barcode, brand, or product title…"
              value={queryInput}
              onChange={(e) => setQueryInput(e.target.value)}
              className="w-full rounded-lg border border-slate-300 pl-9 pr-3 py-1.5 text-sm"
            />
          </div>
          <Button type="submit" variant="outline" size="sm">
            Search
          </Button>
        </form>

        <select
          aria-label="Filter by product state"
          value={statusFilter}
          onChange={(e) => {
            setPage(1);
            setStatusFilter(e.target.value);
          }}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium"
        >
          <option value="all">All states</option>
          <option value="draft">Draft</option>
          <option value="uploaded">Uploaded</option>
          <option value="needs_review">Needs Review</option>
          <option value="ready_for_submission">Approved / Ready</option>
          <option value="submitted">Submitted</option>
          <option value="failed">Failed</option>
        </select>
      </div>

      {loading ? (
        <Skeleton className="h-72" />
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-600">
          No products match your search criteria.
        </div>
      ) : (
        <div tabIndex={0} role="region" aria-label="Product catalog table" className="table-wrapper">
          <table className="responsive-stack-table text-left text-sm">
            <thead>
              <tr className="border-b border-slate-200 text-xs font-semibold text-slate-600">
                <th className="py-3 px-4">Collectible Product</th>
                <th className="py-3 px-3">SKU / GTIN</th>
                <th className="py-3 px-3">Price</th>
                <th className="py-3 px-3">Inventory</th>
                <th className="py-3 px-3">Workflow Status</th>
                <th className="py-3 px-3">Duplicate Signal</th>
                <th className="py-3 px-4 text-right">Workspace</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {items.map((p) => (
                <tr key={p.id} className="hover:bg-slate-50/80">
                  <td data-label="Product" className="py-3 px-4">
                    <div className="flex items-center gap-3">
                      {p.thumbnail_url ? (
                        <img
                          src={p.thumbnail_url}
                          alt={p.title}
                          className="w-11 h-11 rounded-md border border-slate-200 object-contain bg-white shrink-0"
                        />
                      ) : (
                        <div className="w-11 h-11 rounded-md border border-slate-200 bg-slate-100 shrink-0" />
                      )}
                      <div className="min-w-0">
                        <div className="font-medium text-slate-900 truncate max-w-xs">
                          {p.title}
                        </div>
                        <div className="text-xs text-slate-500">
                          {p.brand || "Unverified Brand"} · {p.condition}
                        </div>
                      </div>
                    </div>
                  </td>
                  <td data-label="SKU" className="py-3 px-3 font-mono text-xs tabular-nums">
                    <div>{p.sku}</div>
                    <div className="text-slate-500">{p.barcode || "—"}</div>
                  </td>
                  <td data-label="Price" className="py-3 px-3 text-xs font-semibold tabular-nums">
                    {formatCurrency(p.price)}
                  </td>
                  <td data-label="Qty" className="py-3 px-3 text-xs tabular-nums">
                    {p.inventory_quantity}
                  </td>
                  <td data-label="Status" className="py-3 px-3">
                    <StatusPill status={p.status} />
                  </td>
                  <td data-label="Duplicates" className="py-3 px-3 text-xs capitalize">
                    {p.duplicate_status.replace(/_/g, " ")}
                  </td>
                  <td data-label="Action" className="py-3 px-4 text-right">
                    <Link
                      href={`/products/${p.id}/review`}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-slate-300 bg-white hover:bg-slate-50 text-xs font-medium text-slate-800"
                    >
                      <span>Review</span>
                      <ArrowRight className="w-3 h-3" />
                    </Link>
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
