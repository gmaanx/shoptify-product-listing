"use client";

import React, { useEffect, useState } from "react";
import { Lock, Save } from "lucide-react";
import { apiFetch, UserProfile } from "@/lib/api";
import { AlertBanner, Button, Skeleton } from "@/components/ui";

interface SafeSettings {
  demo_mode: boolean;
  ai_provider: string;
  gemini_api_key_masked: string;
  openai_api_key_masked: string;
  anthropic_api_key_masked: string;
  segmentation_provider: string;
  default_image_padding_ratio: number;
  research_provider: string;
  research_api_url: string;
  shopify_mode: string;
  shopify_shop_domain: string;
  shopify_api_version: string;
  shopify_location_id: string;
  shopify_access_token_masked: string;
  manual_listing_minutes_baseline: number;
}

export default function SettingsPage() {
  const [cfg, setCfg] = useState<SafeSettings | null>(null);
  const [user, setUser] = useState<UserProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [geminiKey, setGeminiKey] = useState("");
  const [openaiKey, setOpenaiKey] = useState("");
  const [shopifyToken, setShopifyToken] = useState("");

  useEffect(() => {
    Promise.all([
      apiFetch<SafeSettings>("/api/settings"),
      apiFetch<UserProfile>("/api/auth/me"),
    ])
      .then(([s, u]) => {
        setCfg(s);
        setUser(u);
      })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, []);

  if (loading || !cfg) return <Skeleton className="h-96" />;

  const isAdmin = Boolean(user?.permissions.can_manage_settings);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setSuccess(null);
    try {
      const payload: Record<string, unknown> = {
        demo_mode: cfg.demo_mode,
        ai_provider: cfg.ai_provider,
        segmentation_provider: cfg.segmentation_provider,
        default_image_padding_ratio: Number(cfg.default_image_padding_ratio),
        research_provider: cfg.research_provider,
        research_api_url: cfg.research_api_url,
        shopify_mode: cfg.shopify_mode,
        shopify_shop_domain: cfg.shopify_shop_domain,
        shopify_api_version: cfg.shopify_api_version,
        shopify_location_id: cfg.shopify_location_id,
        manual_listing_minutes_baseline: Number(cfg.manual_listing_minutes_baseline),
      };
      if (geminiKey.trim()) payload.gemini_api_key = geminiKey.trim();
      if (openaiKey.trim()) payload.openai_api_key = openaiKey.trim();
      if (shopifyToken.trim()) payload.shopify_access_token = shopifyToken.trim();

      const updated = await apiFetch<SafeSettings>("/api/settings", {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      setCfg(updated);
      setGeminiKey("");
      setOpenaiKey("");
      setShopifyToken("");
      setSuccess("Platform settings saved and secrets stored server-side.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update settings.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6 max-w-4xl">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">
          Platform &amp; Provider Configuration
        </h1>
        <p className="text-sm text-slate-600 mt-0.5">
          Manage Demo Mode, AI vision/content providers, 2048×2048 segmentation engine, and Shopify credentials
        </p>
      </div>

      {!isAdmin && (
        <AlertBanner tone="warning" title="Read-only View (Administrator role required)">
          You are signed in as <strong>{user?.role_name}</strong>. Secret tokens are masked and only Administrators can modify system configuration.
        </AlertBanner>
      )}

      {error && <AlertBanner tone="error" title="Configuration error">{error}</AlertBanner>}
      {success && <AlertBanner tone="success" title={success} />}

      <form onSubmit={handleSave} className="space-y-5">
        {/* Mode & Baseline */}
        <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
          <h2 className="text-sm font-semibold text-slate-900">
            1. Operational Mode &amp; Productivity Baseline
          </h2>

          <label className="flex items-center gap-2.5 text-sm font-medium text-slate-800 cursor-pointer">
            <input
              type="checkbox"
              disabled={!isAdmin}
              checked={cfg.demo_mode}
              onChange={(e) => setCfg({ ...cfg, demo_mode: e.target.checked })}
            />
            <span>
              Enable Demo Mode (uses real local 2048×2048 CV &amp; barcode decoding + deterministic AI fixtures &amp; Simulated Shopify Store)
            </span>
          </label>

          <div className="max-w-xs">
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Manual Listing Baseline (minutes per product)
            </label>
            <input
              type="number"
              step="0.5"
              min="1"
              max="120"
              disabled={!isAdmin}
              value={cfg.manual_listing_minutes_baseline}
              onChange={(e) =>
                setCfg({
                  ...cfg,
                  manual_listing_minutes_baseline: Number(e.target.value),
                })
              }
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm tabular-nums"
            />
          </div>
        </section>

        {/* Image Processing */}
        <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
          <h2 className="text-sm font-semibold text-slate-900">
            2. Non-Generative Studio Image Pipeline (2048 × 2048 RGB White)
          </h2>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Background Segmentation Engine
              </label>
              <select
                disabled={!isAdmin}
                value={cfg.segmentation_provider}
                onChange={(e) =>
                  setCfg({ ...cfg, segmentation_provider: e.target.value })
                }
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
              >
                <option value="auto">Auto (rembg U2-Net primary → OpenCV GrabCut fallback)</option>
                <option value="rembg">rembg Neural Matting Only</option>
                <option value="opencv_grabcut">OpenCV CIE-LAB GrabCut Only</option>
              </select>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Default Close-Crop Padding Ratio (0.00 – 0.35)
              </label>
              <input
                type="number"
                step="0.01"
                min="0"
                max="0.35"
                disabled={!isAdmin}
                value={cfg.default_image_padding_ratio}
                onChange={(e) =>
                  setCfg({
                    ...cfg,
                    default_image_padding_ratio: Number(e.target.value),
                  })
                }
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm tabular-nums"
              />
            </div>
          </div>
        </section>

        {/* AI & Research Providers */}
        <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
          <h2 className="text-sm font-semibold text-slate-900">
            3. AI Vision, Content &amp; Online Research Providers
          </h2>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                AI Provider
              </label>
              <select
                disabled={!isAdmin}
                value={cfg.ai_provider}
                onChange={(e) => setCfg({ ...cfg, ai_provider: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
              >
                <option value="demo">Deterministic Demo Fixtures (No API Key)</option>
                <option value="gemini">Google Gemini (2.5 Flash / Pro)</option>
                <option value="openai">OpenAI (GPT-4o-mini / GPT-4o)</option>
                <option value="claude">Anthropic Claude (3.5 Sonnet)</option>
              </select>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Research Provider
              </label>
              <select
                disabled={!isAdmin}
                value={cfg.research_provider}
                onChange={(e) =>
                  setCfg({ ...cfg, research_provider: e.target.value })
                }
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
              >
                <option value="demo">Local Demo Collectibles Catalog</option>
                <option value="custom_catalog_api">Authorized HTTPS Product Catalog API</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Gemini API Key ({cfg.gemini_api_key_masked || "Not set"})
              </label>
              <input
                type="password"
                disabled={!isAdmin}
                placeholder="Enter new key to update (never exposed back)"
                value={geminiKey}
                onChange={(e) => setGeminiKey(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                OpenAI API Key ({cfg.openai_api_key_masked || "Not set"})
              </label>
              <input
                type="password"
                disabled={!isAdmin}
                placeholder="Enter new key to update (never exposed back)"
                value={openaiKey}
                onChange={(e) => setOpenaiKey(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Authorized Research HTTPS Endpoint (SSRF-Protected)
            </label>
            <input
              type="url"
              disabled={!isAdmin}
              placeholder="https://catalog.supplier.example/v1/lookup"
              value={cfg.research_api_url}
              onChange={(e) =>
                setCfg({ ...cfg, research_api_url: e.target.value })
              }
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
            />
          </div>
        </section>

        {/* Shopify Credentials */}
        <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
          <h2 className="text-sm font-semibold text-slate-900">
            4. Shopify Store &amp; Admin GraphQL Credentials
          </h2>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Shopify Adapter Mode
              </label>
              <select
                disabled={!isAdmin}
                value={cfg.shopify_mode}
                onChange={(e) => setCfg({ ...cfg, shopify_mode: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
              >
                <option value="demo">Simulated Demo Store</option>
                <option value="live">Live Shopify Admin GraphQL API</option>
              </select>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Shop Domain
              </label>
              <input
                type="text"
                disabled={!isAdmin}
                value={cfg.shopify_shop_domain}
                onChange={(e) =>
                  setCfg({ ...cfg, shopify_shop_domain: e.target.value })
                }
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Inventory Location GID
              </label>
              <input
                type="text"
                disabled={!isAdmin}
                value={cfg.shopify_location_id}
                onChange={(e) =>
                  setCfg({ ...cfg, shopify_location_id: e.target.value })
                }
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Admin API Access Token ({cfg.shopify_access_token_masked || "Not set"})
              </label>
              <input
                type="password"
                disabled={!isAdmin}
                placeholder="shpat_... (masked at rest, never returned)"
                value={shopifyToken}
                onChange={(e) => setShopifyToken(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
              />
            </div>
          </div>
        </section>

        {isAdmin && (
          <Button type="submit" size="lg" loading={saving}>
            <Save className="w-4 h-4" />
            <span>Save Platform Configuration</span>
          </Button>
        )}
      </form>
    </div>
  );
}
