"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  BarChart3,
  Boxes,
  CheckSquare,
  FileText,
  FlaskConical,
  LayoutDashboard,
  ListTodo,
  LogOut,
  PlusCircle,
  Settings,
  ShieldCheck,
  Store,
} from "lucide-react";
import {
  apiFetch,
  clearStoredSession,
  getStoredToken,
  ProductListItem,
  UserProfile,
} from "@/lib/api";
import { Button, cn } from "@/components/ui";

const NAV_ITEMS = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/products/new", label: "New Product", icon: PlusCircle },
  { href: "/queue", label: "Processing Queue", icon: ListTodo },
  { href: "/review", label: "Product Review", icon: CheckSquare },
  { href: "/products", label: "Product Library", icon: Boxes },
  { href: "/templates", label: "Prompt Templates", icon: FileText },
  { href: "/shopify", label: "Shopify Integration", icon: Store },
  { href: "/analytics", label: "Analytics", icon: BarChart3 },
  { href: "/settings", label: "Settings", icon: Settings },
  { href: "/audit-logs", label: "Audit Logs", icon: ShieldCheck },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [user, setUser] = useState<UserProfile | null>(null);
  const [demoMode, setDemoMode] = useState<boolean>(true);
  const [reviewQueueCount, setReviewQueueCount] = useState<number>(0);
  const [ready, setReady] = useState<boolean>(false);

  useEffect(() => {
    if (pathname.startsWith("/login")) {
      setReady(true);
      return;
    }
    const token = getStoredToken();
    if (!token) {
      router.replace("/login");
      return;
    }
    Promise.all([
      apiFetch<UserProfile>("/api/auth/me"),
      apiFetch<{ demo_mode: boolean }>("/api/health"),
      apiFetch<{ items: ProductListItem[]; total: number }>("/api/products?status_filter=needs_review&page_size=5"),
    ])
      .then(([me, health, rev]) => {
        setUser(me);
        setDemoMode(Boolean(health.demo_mode));
        setReviewQueueCount(rev.total || 0);
        setReady(true);
      })
      .catch(() => {
        router.replace("/login");
      });
  }, [pathname, router]);

  if (pathname.startsWith("/login")) {
    return <>{children}</>;
  }

  if (!ready) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50 text-slate-600 text-sm gap-2">
        <Activity className="w-4 h-4 animate-spin text-blue-700" />
        <span>Loading ListingFlow AI workspace…</span>
      </div>
    );
  }

  const handleSignOut = async () => {
    try {
      await apiFetch("/api/auth/logout", { method: "POST" });
    } catch {
      // ignore
    }
    clearStoredSession();
    router.replace("/login");
  };

  return (
    <div className="min-h-screen flex flex-col lg:flex-row bg-[#f8f9fb] text-slate-900">
      {/* Left Navigation Rail */}
      <aside className="w-full lg:w-64 lg:min-h-screen bg-[#f1f4f8] border-b lg:border-b-0 lg:border-r border-slate-200 flex flex-col justify-between shrink-0">
        <div>
          <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
            <Link href="/" className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-lg bg-slate-900 text-white flex items-center justify-center font-bold text-sm tracking-tight">
                LF
              </div>
              <div>
                <div className="text-sm font-semibold text-slate-900 leading-tight">
                  ListingFlow AI
                </div>
                <div className="text-[11px] text-slate-600">
                  Collectibles Catalog Ops
                </div>
              </div>
            </Link>
          </div>

          <div className="p-3">
            <Link
              href="/products/new"
              className="w-full mb-3 inline-flex items-center justify-center gap-2 px-3.5 py-2 rounded-lg bg-blue-700 hover:bg-blue-800 text-white text-sm font-medium transition-colors"
            >
              <PlusCircle className="w-4 h-4" />
              <span>New Product Intake</span>
            </Link>

            <nav aria-label="Primary Workspace Navigation" className="space-y-0.5">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon;
                const isReview =
                  item.href === "/review" &&
                  (pathname === "/review" || pathname.includes("/review"));
                const isActive =
                  isReview ||
                  (item.href === "/"
                    ? pathname === "/"
                    : item.href !== "/review" &&
                      (pathname === item.href ||
                        (item.href !== "/products" && pathname.startsWith(item.href))));

                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={cn(
                      "flex items-center justify-between px-3 py-2 rounded-lg text-sm transition-colors",
                      isActive
                        ? "bg-white text-blue-800 font-semibold border border-slate-200/90"
                        : "text-slate-700 hover:bg-slate-200/60 hover:text-slate-900"
                    )}
                  >
                    <span className="flex items-center gap-2.5">
                      <Icon
                        className={cn(
                          "w-4 h-4 shrink-0",
                          isActive ? "text-blue-700" : "text-slate-500"
                        )}
                      />
                      <span>{item.label}</span>
                    </span>
                    {item.href === "/review" && reviewQueueCount > 0 && (
                      <span className="px-1.5 py-0.5 text-[11px] font-semibold rounded-full bg-amber-100 text-amber-900 border border-amber-300 tabular-nums">
                        {reviewQueueCount}
                      </span>
                    )}
                  </Link>
                );
              })}
            </nav>
          </div>
        </div>

        {/* Authenticated Employee Footer */}
        <div className="p-3.5 border-t border-slate-200 bg-slate-200/40">
          {user && (
            <div className="flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="text-xs font-semibold text-slate-900 truncate">
                  {user.full_name}
                </div>
                <div className="flex items-center gap-1.5 mt-0.5">
                  <span className="px-1.5 py-0.2 rounded text-[10px] font-semibold uppercase bg-slate-800 text-white">
                    {user.role_name}
                  </span>
                  <span className="text-[11px] text-slate-600 truncate">
                    {user.email}
                  </span>
                </div>
              </div>
              <Button
                variant="ghost"
                size="sm"
                title="Sign out"
                aria-label="Sign out"
                onClick={handleSignOut}
              >
                <LogOut className="w-4 h-4" />
              </Button>
            </div>
          )}
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0">
        {demoMode && (
          <div
            data-testid="demo-mode-banner"
            className="bg-amber-50 border-b border-amber-200 px-6 py-2 flex flex-wrap items-center justify-between gap-2 text-xs text-amber-950"
          >
            <div className="flex items-center gap-2">
              <FlaskConical className="w-3.5 h-3.5 text-amber-700 shrink-0" />
              <span>
                <strong>DEMO MODE ACTIVE:</strong> Real local 2048×2048 image segmentation &amp; GS1 barcode decoding run live; AI listing copy uses deterministic fixtures and Shopify sync uses the Simulated Demo Store unless live API keys are configured.
              </span>
            </div>
            <Link
              href="/settings"
              className="font-semibold text-amber-900 underline underline-offset-2 hover:text-amber-700"
            >
              Configure Live Providers
            </Link>
          </div>
        )}

        <main className="flex-1 p-5 lg:p-7 max-w-[1440px] w-full mx-auto">
          {children}
        </main>
      </div>
    </div>
  );
}
