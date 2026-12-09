"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { FlaskConical, KeyRound, Lock, ShieldCheck } from "lucide-react";
import { apiFetch, setStoredSession } from "@/lib/api";
import { AlertBanner, Button } from "@/components/ui";

interface DemoAccount {
  email: string;
  role: string;
  label: string;
  demo_password_hint: string;
}

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("admin@collectiblesvault.local");
  const [password, setPassword] = useState("AdminDemo!2026");
  const [demoAccounts, setDemoAccounts] = useState<DemoAccount[]>([]);
  const [demoMode, setDemoMode] = useState<boolean>(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/auth/demo-accounts")
      .then((r) => r.json())
      .then((data) => {
        setDemoMode(Boolean(data.demo_mode));
        setDemoAccounts(data.accounts || []);
      })
      .catch(() => {});
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<{
        access_token: string;
        csrf_token: string;
      }>("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      setStoredSession(res.access_token, res.csrf_token);
      router.replace("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#f1f4f8] flex items-center justify-center p-4">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-7">
        <div className="flex items-center gap-3 mb-6">
          <div className="w-10 h-10 rounded-xl bg-slate-900 text-white flex items-center justify-center font-bold text-base">
            LF
          </div>
          <div>
            <h1 className="text-lg font-semibold text-slate-900">
              ListingFlow AI Workbench
            </h1>
            <p className="text-xs text-slate-600">
              Internal Toy &amp; Collectibles Shopify Automation
            </p>
          </div>
        </div>

        {error && (
          <div className="mb-4">
            <AlertBanner tone="error" title="Sign-in failed">
              {error}
            </AlertBanner>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label
              htmlFor="login-email"
              className="block text-xs font-semibold text-slate-700 mb-1"
            >
              Employee Email
            </label>
            <input
              id="login-email"
              type="email"
              required
              autoComplete="username"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 bg-white"
            />
          </div>

          <div>
            <label
              htmlFor="login-password"
              className="block text-xs font-semibold text-slate-700 mb-1"
            >
              Password
            </label>
            <input
              id="login-password"
              type="password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 bg-white"
            />
          </div>

          <Button type="submit" className="w-full" size="lg" loading={loading}>
            <Lock className="w-4 h-4" />
            <span>Sign In to Workspace</span>
          </Button>
        </form>

        {demoMode && demoAccounts.length > 0 && (
          <div className="mt-6 pt-5 border-t border-slate-200">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-900 mb-2">
              <FlaskConical className="w-3.5 h-3.5 text-amber-700" />
              <span>Demo Mode Evaluation Accounts (1-Click Fill)</span>
            </div>
            <div className="space-y-1.5">
              {demoAccounts.map((acc) => (
                <button
                  key={acc.email}
                  type="button"
                  onClick={() => {
                    setEmail(acc.email);
                    setPassword(acc.demo_password_hint);
                  }}
                  className="w-full text-left px-3 py-2 rounded-lg border border-slate-200 hover:border-blue-400 hover:bg-blue-50/50 transition-colors flex items-center justify-between gap-2"
                >
                  <div className="min-w-0">
                    <div className="text-xs font-medium text-slate-900 truncate">
                      {acc.label}
                    </div>
                    <div className="text-[11px] text-slate-500 truncate">
                      {acc.email}
                    </div>
                  </div>
                  <span className="px-2 py-0.5 rounded text-[10px] font-semibold uppercase bg-slate-100 text-slate-700 border border-slate-300 shrink-0">
                    {acc.role}
                  </span>
                </button>
              ))}
            </div>
            <p className="mt-2.5 text-[11px] text-slate-500 flex items-center gap-1">
              <ShieldCheck className="w-3.5 h-3.5 text-slate-400 shrink-0" />
              <span>
                PBKDF2-SHA256 (310k iterations) + RBAC + CSRF active. Disable Demo Mode in production.
              </span>
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
